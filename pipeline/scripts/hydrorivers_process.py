#!/usr/bin/env python
"""HydroRIVERS v1.0 -> GeoParquet + discharge-threshold display subsets + level-12 outflow table.

Usage (from repo root):
  uv run --project pipeline python -I pipeline/scripts/hydrorivers_process.py \
      data/raw/hydrorivers/HydroRIVERS_v10.gdb.zip data/interim/hydrorivers \
      [--thresholds 1000,100,10,1] [--hybas-lev12 data/interim/hydrobasins/hybas_lev12.parquet]

SRC may be the downloaded .gdb.zip (read in place through GDAL /vsizip/), an extracted
HydroRIVERS_v10.gdb directory, or a shapefile.

Outputs in OUT_DIR:
  rivers_full.parquet          all ~8.48 M reaches, LineString, EPSG:4326, selected attributes
  rivers_dis_ge_<T>.parquet    subsets with DIS_AV_CMS >= T (for zoom-dependent display)
  l12_outflow.parquet          one row per HydroBASINS level-12 basin (HYBAS_L12). With
                               --hybas-lev12 every lev12 basin gets a row (incl. the ~1% without
                               reaches) plus a pour-point-corrected `outflow_cms` (see below).
  _summary.json                feature counts, file sizes, QA numbers
"""
from __future__ import annotations

import argparse
import json
import time
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import shapely

KEEP = [
    "HYRIV_ID", "NEXT_DOWN", "MAIN_RIV", "LENGTH_KM", "DIST_DN_KM", "UPLAND_SKM",
    "ENDORHEIC", "DIS_AV_CMS", "ORD_STRA", "ORD_CLAS", "ORD_FLOW", "HYBAS_L12",
]
DTYPES = {
    "HYRIV_ID": "int32", "NEXT_DOWN": "int32", "MAIN_RIV": "int32",
    "LENGTH_KM": "float32", "DIST_DN_KM": "float32", "UPLAND_SKM": "float32",
    "ENDORHEIC": "int8", "DIS_AV_CMS": "float32",
    "ORD_STRA": "int8", "ORD_CLAS": "int8", "ORD_FLOW": "int8",
    "HYBAS_L12": "int64",  # 10-digit ids exceed int32; source stores them as float64
}
PARQUET_KW = dict(compression="zstd", compression_level=9, write_covering_bbox=True,
                  row_group_size=200_000)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def resolve_src(src: str) -> str:
    p = Path(src)
    if p.suffix.lower() == ".zip":
        names = zipfile.ZipFile(p).namelist()
        gdbs = sorted({n.split(".gdb/")[0] + ".gdb" for n in names if ".gdb/" in n})
        if gdbs:
            return f"/vsizip/{p.resolve()}/{gdbs[0]}"
        shps = [n for n in names if n.lower().endswith(".shp")]
        return f"/vsizip/{p.resolve()}/{shps[0]}"
    return str(p)


def read_rivers(src: str) -> gpd.GeoDataFrame:
    layer = pyogrio.list_layers(src)[0][0]
    log(f"reading {src} layer={layer}")
    gdf = pyogrio.read_dataframe(src, layer=layer, columns=KEEP, use_arrow=True)
    log(f"read {len(gdf):,} reaches, crs={gdf.crs}")
    assert gdf["HYBAS_L12"].notna().all(), "null HYBAS_L12"
    assert (gdf["HYBAS_L12"] == np.floor(gdf["HYBAS_L12"])).all(), "non-integer HYBAS_L12"
    gdf = gdf.astype(DTYPES)
    nparts = shapely.get_num_geometries(gdf.geometry.values)
    log(f"geometry parts per feature: {dict(zip(*np.unique(nparts, return_counts=True)))}")
    if (nparts == 1).all():  # MultiLineString with one part -> LineString
        gdf[gdf.geometry.name] = gpd.GeoSeries(shapely.get_geometry(gdf.geometry.values, 0),
                                               index=gdf.index, crs=gdf.crs)
    if gdf.geometry.name != "geometry":
        gdf = gdf.rename_geometry("geometry")
    return gdf


def write(gdf: gpd.GeoDataFrame, path: Path) -> dict:
    gdf.to_parquet(path, index=False, **PARQUET_KW)
    return {"file": path.name, "features": int(len(gdf)), "bytes": path.stat().st_size,
            "length_km": round(float(gdf["LENGTH_KM"].sum()), 1)}


def l12_outflow(gdf: gpd.GeoDataFrame) -> tuple[pd.DataFrame, dict]:
    df = pd.DataFrame(gdf.drop(columns="geometry"))
    end = shapely.get_point(gdf.geometry.values, -1)  # lines are digitised downstream
    df["end_lon"] = shapely.get_x(end).astype("float64")
    df["end_lat"] = shapely.get_y(end).astype("float64")

    l12_of = pd.Series(df["HYBAS_L12"].values, index=df["HYRIV_ID"].values)
    dis_of = pd.Series(df["DIS_AV_CMS"].values, index=df["HYRIV_ID"].values)
    df["next_l12"] = df["NEXT_DOWN"].map(l12_of)  # NaN where NEXT_DOWN == 0
    df["is_exit"] = (df["NEXT_DOWN"] == 0) | (df["next_l12"] != df["HYBAS_L12"])

    g = df.groupby("HYBAS_L12", sort=True)
    base = pd.DataFrame({
        "n_reaches": g.size().astype("int32"),
        "river_length_km": g["LENGTH_KM"].sum().astype("float32"),
        "n_exits": g["is_exit"].sum().astype("int32"),
        "exit_dis_sum_cms": df[df["is_exit"]].groupby("HYBAS_L12")["DIS_AV_CMS"].sum()
                              .astype("float32"),
    })

    # Topological pour point: reach with the largest upstream area (always the most
    # downstream reach of the basin's main outlet, because UPLAND_SKM only grows downstream).
    out = (df.sort_values(["HYBAS_L12", "UPLAND_SKM", "DIS_AV_CMS"], ascending=[True, False, False])
             .drop_duplicates("HYBAS_L12").set_index("HYBAS_L12"))
    # Reach with max modelled discharge (what the task brief literally asks for).
    mx = (df.sort_values(["HYBAS_L12", "DIS_AV_CMS", "UPLAND_SKM"], ascending=[True, False, False])
            .drop_duplicates("HYBAS_L12").set_index("HYBAS_L12"))

    res = base.join(pd.DataFrame({
        "outlet_hyriv_id": out["HYRIV_ID"],
        "outlet_dis_cms": out["DIS_AV_CMS"],
        "max_dis_cms": mx["DIS_AV_CMS"],
        "max_dis_hyriv_id": mx["HYRIV_ID"],
        "main_riv": out["MAIN_RIV"],
        "main_riv_mouth_dis_cms": out["MAIN_RIV"].map(dis_of).astype("float32"),
        "outlet_upland_skm": out["UPLAND_SKM"],
        "outlet_dist_dn_km": out["DIST_DN_KM"],
        "outlet_next_down": out["NEXT_DOWN"],
        "outlet_next_l12": out["next_l12"].astype("Int64"),
        "outlet_ord_stra": out["ORD_STRA"],
        "outlet_ord_clas": out["ORD_CLAS"],
        "outlet_ord_flow": out["ORD_FLOW"],
        "endorheic": out["ENDORHEIC"],
        "outlet_lon": out["end_lon"],
        "outlet_lat": out["end_lat"],
    })).reset_index()

    diff = res["max_dis_cms"] > res["outlet_dis_cms"] * 1.001 + 0.001
    qa = {
        "l12_basins_with_reaches": int(len(res)),
        "l12_single_exit": int((res["n_exits"] == 1).sum()),
        "l12_multi_exit": int((res["n_exits"] > 1).sum()),
        "l12_max_dis_gt_outlet_dis": int(diff.sum()),
        "l12_max_dis_gt_outlet_dis_single_exit": int((diff & (res["n_exits"] == 1)).sum()),
        "l12_max_dis_gt_outlet_dis_endorheic": int((diff & (res["endorheic"] == 1)).sum()),
        "l12_max_dis_gt_outlet_dis_by_more_than_10pct": int(
            (res["max_dis_cms"] > res["outlet_dis_cms"] * 1.1 + 0.01).sum()),
        "l12_outlet_terminal": int((res["outlet_next_down"] == 0).sum()),
        "l12_outlet_dis_zero": int((res["outlet_dis_cms"] == 0).sum()),
        "outlet_dis_quantiles_cms": {str(q): round(float(res["outlet_dis_cms"].quantile(q)), 3)
                                     for q in (0.1, 0.25, 0.5, 0.75, 0.9, 0.99)},
    }
    # downstream-discharge decreases along the whole network (losing / evaporating reaches)
    nd = df["NEXT_DOWN"].values
    has = nd > 0
    qa["reaches_where_next_down_has_lower_dis"] = int(
        (dis_of.reindex(nd[has]).values < df["DIS_AV_CMS"].values[has]).sum())
    return res, qa


def read_hybas_lev12(path: str) -> pd.DataFrame:
    cols = ["HYBAS_ID", "NEXT_DOWN", "UP_AREA", "SUB_AREA", "PFAF_ID", "ENDO", "COAST"]
    if path.endswith(".parquet"):
        hb = pd.read_parquet(path, columns=cols)
    else:
        hb = pyogrio.read_dataframe(path, columns=cols, read_geometry=False)
    return hb.astype({"HYBAS_ID": "int64", "NEXT_DOWN": "int64", "PFAF_ID": "int64"})


def add_pour_point(gdf: gpd.GeoDataFrame, res: pd.DataFrame, hb: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Correct the outlet reach where HydroRIVERS' reach-to-basin assignment misses the pour point.

    Reaches are not split at basin boundaries, so the reach that crosses a basin's pour point is
    often assigned to the downstream basin; the basin then only "owns" upstream/tributary reaches
    and its max-UPLAND reach under-represents the outflow. Starting from that reach we walk
    NEXT_DOWN while UPLAND_SKM < 0.9 * HydroBASINS UP_AREA and keep the visited reach whose
    UPLAND_SKM is closest (log ratio) to UP_AREA. Lumped coastal basins (COAST=1) have no single
    pour point: their outflow_cms is the sum over all exiting reaches.
    """
    hbr = hb.rename(columns={"HYBAS_ID": "HYBAS_L12", "NEXT_DOWN": "hb_next_down",
                             "UP_AREA": "hb_up_area_skm", "SUB_AREA": "hb_sub_area_skm",
                             "PFAF_ID": "hb_pfaf_id", "ENDO": "hb_endo", "COAST": "hb_coast"})
    res = hbr.merge(res, on="HYBAS_L12", how="left")
    res["n_reaches"] = res["n_reaches"].fillna(0).astype("int32")
    res = res.astype({c: "Int32" for c in ["n_exits", "outlet_hyriv_id", "max_dis_hyriv_id",
                                           "main_riv", "outlet_next_down"]}
                     | {c: "Int8" for c in ["outlet_ord_stra", "outlet_ord_clas",
                                            "outlet_ord_flow", "endorheic"]})
    has = res["n_reaches"].values > 0

    hyriv = gdf["HYRIV_ID"].values
    pos = pd.Series(np.arange(len(gdf)), index=hyriv)
    up = gdf["UPLAND_SKM"].values.astype("float64")
    dis = gdf["DIS_AV_CMS"].values
    nxt = gdf["NEXT_DOWN"].map(pos).fillna(-1).astype("int64").values
    target = res["hb_up_area_skm"].values.astype("float64")

    start = np.where(has, res["outlet_hyriv_id"].map(pos).fillna(0).astype("int64").values, 0)
    cur, best = start.copy(), start.copy()
    with np.errstate(divide="ignore", invalid="ignore"):
        best_err = np.abs(np.log(up[cur] / target))
    active = has & (up[cur] < 0.9 * target) & (res["hb_coast"].values == 0)
    for _ in range(500):
        if not active.any():
            break
        nx = nxt[cur]
        active &= nx >= 0
        cur = np.where(active, nx, cur)
        with np.errstate(divide="ignore", invalid="ignore"):
            err = np.abs(np.log(up[cur] / target))
        better = active & (err < best_err)
        best = np.where(better, cur, best)
        best_err = np.where(better, err, best_err)
        active &= up[cur] < 0.9 * target

    moved = has & (best != start)
    res["pour_hyriv_id"] = pd.Series(np.where(has, hyriv[best], 0), dtype="Int32").where(has)
    res["pour_dis_cms"] = pd.Series(np.where(has, dis[best], np.nan), dtype="float32")
    res["pour_upland_skm"] = pd.Series(np.where(has, up[best], np.nan), dtype="float32")
    res["pour_from_downstream"] = moved
    coast = res["hb_coast"].values == 1
    res["outflow_cms"] = np.where(coast, res["exit_dis_sum_cms"], res["pour_dis_cms"]).astype("float32")
    res.loc[~has, "outflow_cms"] = np.float32(0)

    ratio_before = (res["outlet_upland_skm"] / res["hb_up_area_skm"])[has & ~coast]
    ratio_after = (res["pour_upland_skm"] / res["hb_up_area_skm"])[has & ~coast]
    big = (res["hb_up_area_skm"] > 10_000) & has & ~coast
    qa = {
        "hybas_lev12_basins": int(len(res)),
        "lev12_without_reaches": int((~has).sum()),
        "lev12_without_reaches_area_skm": round(float(res.loc[~has, "hb_sub_area_skm"].sum()), 1),
        "coastal_lev12": int(coast.sum()),
        "pour_moved_downstream": int(moved.sum()),
        "noncoastal_upland_ratio_lt_0.9_before": int((ratio_before < 0.9).sum()),
        "noncoastal_upland_ratio_lt_0.9_after": int((ratio_after < 0.9).sum()),
        "noncoastal_upland_ratio_gt_1.5_after": int((ratio_after > 1.5).sum()),
        "noncoastal_upland_ratio_quantiles_after": {
            str(q): round(float(ratio_after.quantile(q)), 3) for q in (0.01, 0.05, 0.5, 0.95, 0.99)},
        "big_basins_gt_10000skm_ratio_lt_0.9_before": int((ratio_before[big[has & ~coast]] < 0.9).sum()),
        "big_basins_gt_10000skm_ratio_lt_0.9_after": int((ratio_after[big[has & ~coast]] < 0.9).sum()),
        "river_next_l12_equals_hb_next_down": round(float(
            (res.loc[has, "outlet_next_l12"].fillna(0).astype("int64")
             == res.loc[has, "hb_next_down"]).mean()), 4),
    }
    return res, qa


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("out_dir")
    ap.add_argument("--thresholds", default="1000,100,10,1")
    ap.add_argument("--hybas-lev12", help="HydroBASINS standard lev12 table (parquet/shp) for pour-point QA")
    ap.add_argument("--skip-rivers", action="store_true", help="only (re)compute l12_outflow")
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    thresholds = [float(t) for t in a.thresholds.split(",")]

    gdf = read_rivers(resolve_src(a.src))
    summary: dict = {"source": a.src, "n_reaches": int(len(gdf)),
                     "total_length_km": round(float(gdf["LENGTH_KM"].sum()), 1),
                     "endorheic_reaches": int((gdf["ENDORHEIC"] == 1).sum()),
                     "terminal_reaches": int((gdf["NEXT_DOWN"] == 0).sum()),
                     "n_river_systems": int(gdf["MAIN_RIV"].nunique()),
                     "dis_zero_reaches": int((gdf["DIS_AV_CMS"] == 0).sum()),
                     "files": []}
    ids = set(gdf["HYRIV_ID"].values.tolist())
    nd = gdf["NEXT_DOWN"].values
    summary["dangling_next_down"] = int(sum(1 for x in nd[nd > 0] if x not in ids))

    if a.skip_rivers and (out / "_summary.json").exists():
        summary = json.loads((out / "_summary.json").read_text())
    else:
        log("writing rivers_full.parquet")
        summary["files"].append(write(gdf, out / "rivers_full.parquet") | {"threshold_cms": None})
        for t in thresholds:
            sub = gdf[gdf["DIS_AV_CMS"] >= t]
            name = f"rivers_dis_ge_{int(t) if t == int(t) else t}.parquet"
            log(f"writing {name} ({len(sub):,} reaches)")
            summary["files"].append(write(sub, out / name) | {"threshold_cms": t})

    log("computing l12 outflow")
    res, qa = l12_outflow(gdf)
    if a.hybas_lev12:
        res, qa2 = add_pour_point(gdf, res, read_hybas_lev12(a.hybas_lev12))
        qa |= qa2
    res.to_parquet(out / "l12_outflow.parquet", index=False, compression="zstd")
    summary["l12_outflow"] = qa | {"bytes": (out / "l12_outflow.parquet").stat().st_size}

    (out / "_summary.json").write_text(json.dumps(summary, indent=2))
    log(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
