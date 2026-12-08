"""Snap gauge stations to HydroRIVERS reaches (and thereby HydroBASINS level-12 basins).

Method (see docs/research/streamflow-gauges.md, "Snapping"):
  * start point = source-provided snapped outlet when available (GRDC-Caravan pour point,
    GSIM best outlet, EStreams snapped point), else reported coordinates;
  * candidates = reaches within R km, R = clip(5 * sqrt(A / 10 000 km2), 2, 15) km
    (5 km for a 10 000 km2 basin; 1 km if A unknown);
  * area error e = 0 if A_gauge lies within the reach's upstream-area interval
    [UPLAND_SKM - CATCH_SKM, UPLAND_SKM], else |ln(A_gauge / nearest end)|;
  * cost = e / ln(1.10) + d / R  (10 % area error ~ one search radius of distance);
  * without a reported area, mean flow vs DIS_AV_CMS is used instead (factor-2 window)
    and only within 1 km;
  * quality: high (<=5 %), medium (5-10 %), low (10-50 %), else unsnapped.

Usage:
  python -I snap_gauges_hydrorivers.py STATIONS_PARQUET HYDRORIVERS_GDB_ZIP OUT_PARQUET
"""

from __future__ import annotations

import argparse
import sys
import time

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import shapely

LN110 = np.log(1.10)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


def haversine_km(lon1, lat1, lon2, lat2):
    lon1, lat1, lon2, lat2 = map(np.radians, (lon1, lat1, lon2, lat2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * np.arcsin(np.sqrt(a))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("stations")
    ap.add_argument("rivers")
    ap.add_argument("out")
    a = ap.parse_args()

    st = gpd.read_parquet(a.stations)
    lon0 = st["lon_snap"].where(st["lon_snap"].notna() & st["lat_snap"].notna(), st["lon"]).values
    lat0 = st["lat_snap"].where(st["lon_snap"].notna() & st["lat_snap"].notna(), st["lat"]).values
    area = st["area_km2"].fillna(st["area_est_km2"]).values
    area = np.where(area > 0, area, np.nan)
    q = st["mean_flow_m3s"].values
    R = np.where(np.isfinite(area), np.clip(5 * np.sqrt(np.nan_to_num(area) / 1e4), 2, 15), 2.0)
    R = np.where(np.isfinite(area), R, 1.0)  # no area: only very close reaches, matched on flow

    src = a.rivers if a.rivers.endswith(".parquet") else f"/vsizip/{a.rivers}"
    log("reading HydroRIVERS ...")
    cols = ["HYRIV_ID", "NEXT_DOWN", "MAIN_RIV", "LENGTH_KM", "CATCH_SKM", "UPLAND_SKM",
            "DIS_AV_CMS", "HYBAS_L12"]
    if src.endswith(".parquet"):
        rv = gpd.read_parquet(src, columns=cols + ["geometry"])
    else:
        rv = pyogrio.read_dataframe(src, columns=cols, use_arrow=True)
    log(f"  {len(rv)} reaches; building STRtree ...")
    geoms = rv.geometry.values
    tree = shapely.STRtree(geoms)
    pts = shapely.points(lon0, lat0)
    rdeg = R / (111.32 * np.maximum(np.cos(np.radians(np.nan_to_num(lat0))), 0.05))
    log("querying candidates ...")
    pi, ri = tree.query(pts, predicate="dwithin", distance=rdeg)
    log(f"  {len(pi)} candidate pairs")
    near = shapely.get_coordinates(shapely.shortest_line(pts[pi], geoms[ri]))[1::2]
    d = haversine_km(lon0[pi], lat0[pi], near[:, 0], near[:, 1])
    up = rv["UPLAND_SKM"].values[ri]
    lo = np.maximum(up - rv["CATCH_SKM"].values[ri], 0.01)
    A = area[pi]
    e_area = np.where(A < lo, np.log(lo / A), np.where(A > up, np.log(A / up), 0.0))
    dis = rv["DIS_AV_CMS"].values[ri]
    e_flow = np.abs(np.log(np.maximum(q[pi], 1e-3) / np.maximum(dis, 1e-3)))
    has_a = np.isfinite(A)
    err = np.where(has_a, e_area, e_flow)
    cost = np.where(has_a, e_area / LN110, e_flow / np.log(2.0)) + d / R[pi]
    ok = (d <= R[pi]) & np.where(has_a, e_area <= np.log(1.5), np.isfinite(q[pi]) & (e_flow <= np.log(2.0)))
    cand = pd.DataFrame({"i": pi, "r": ri, "d": d, "err": err, "cost": cost})[ok]
    best = cand.sort_values(["i", "cost"]).groupby("i").head(1).set_index("i")
    # second-best within the same tolerance -> ambiguity indicator
    n_ok = cand.groupby("i").size()

    out = pd.DataFrame(index=np.arange(len(st)))
    out["uid"] = st["uid"].values
    r = best["r"].reindex(out.index)
    has = r.notna()
    rr = r[has].astype(int).values
    for c, nm in [("HYRIV_ID", "hyriv_id"), ("HYBAS_L12", "hybas_l12"), ("UPLAND_SKM", "reach_upland_km2"),
                  ("DIS_AV_CMS", "reach_dis_av_cms"), ("MAIN_RIV", "main_riv")]:
        out[nm] = pd.Series(pd.NA, index=out.index, dtype="Int64" if c in ("HYRIV_ID", "HYBAS_L12", "MAIN_RIV") else "Float64")
        out.loc[has, nm] = rv[c].values[rr]
    out["snap_dist_km"] = best["d"].reindex(out.index).astype("Float64")
    has_a_full = np.isfinite(area)
    out["snap_area_err"] = np.where(has_a_full, best["err"].reindex(out.index), np.nan)
    rel = np.exp(out["snap_area_err"].astype(float)) - 1
    out["snap_quality"] = np.select(
        [~has.values, ~has_a_full, rel <= 0.05, rel <= 0.10, rel <= 0.5],
        ["none", "flow_only", "high", "medium", "low"], "none")
    out.loc[has.values & ~has_a_full, "snap_quality"] = "flow_only"
    out["n_candidates_ok"] = n_ok.reindex(out.index).fillna(0).astype("int32")
    out["below_network"] = np.isfinite(area) & (area < 10)
    out["q_over_dis"] = (q / out["reach_dis_av_cms"].astype(float)).astype("Float64")
    out.to_parquet(a.out, index=False)
    log(f"wrote {a.out}")
    log(out["snap_quality"].value_counts().to_string())


if __name__ == "__main__":
    main()
