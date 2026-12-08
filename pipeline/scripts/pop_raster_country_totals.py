"""Global and per-country totals of a population-count raster, compared with UN WPP.

This is the validation step for any gridded population source (GHS-POP, WorldPop,
...): sum the raster per country polygon, join to UN WPP country totals, and
report per-country ratios.

Methods (--method)
  centers (default): each populated cell goes to the polygon containing its centre
    (rasterised band by band); cells whose centre falls in no polygon (coastline /
    lake / mask mismatch, typically 0.3-1% of people, far more for small islands)
    go to the nearest polygon within --max-dist. Accounts for ~100% of the raster.
  exact: exactextract "sum" with fractional cell coverage; population outside all
    polygons is reported but not assigned.

Polygon/WPP reconciliation
  Country polygon sets do not split the world the same way WPP does. The
  default remap below is written for Natural Earth 10m admin-0 "countries"
  (key = ISO_A3_EH, falling back to ADM0_A3 where ISO_A3_EH is -99):
    * NE France includes GUF/GLP/MTQ/MYT/REU, NE Netherlands includes BES,
      NE New Zealand includes Tokelau -> compared against summed WPP totals;
    * Somaliland -> SOM, Northern Cyprus / UN buffer / UK bases -> CYP,
      Kosovo KOS -> XKX, Aland ALA -> FIN, Norfolk NFK -> AUS,
      Guantanamo USG -> CUB, Siachen KAS -> IND;
    * Antarctica, Spratlys, uninhabited dependencies etc. have no WPP row and
      are reported under "no_wpp".
  For geoBoundaries CGAZ use --iso-field shapeGroup (the remap is harmless).

Usage
  python -I pipeline/scripts/pop_raster_country_totals.py \
      --raster data/raw/worldpop/global_pop_2025_UC_1km_R2024B_v1.tif \
      --countries /vsizip/data/raw/natural_earth/ne_10m_admin_0_countries.zip \
      --wpp data/interim/un_wpp/country_pop.parquet --wpp-col pop_2025 \
      --out data/interim/worldpop/country_totals_UC_2025.parquet
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyogrio
import rasterio
from exactextract import exact_extract

# Polygon code -> WPP group code (applied after reading the key field).
REMAP = {
    "SOL": "SOM", "CYN": "CYP", "CNM": "CYP", "ESB": "CYP", "WSB": "CYP",
    "KOS": "XKX", "ALA": "FIN", "ALD": "FIN", "NFK": "AUS", "USG": "CUB",
    "KAS": "IND", "PSX": "PSE", "SAH": "ESH", "SDS": "SSD",
}
# WPP group code -> WPP ISO3 codes whose totals are summed for that polygon group.
WPP_MERGE = {
    "FRA": ["FRA", "GUF", "GLP", "MTQ", "MYT", "REU"],
    "NLD": ["NLD", "BES"],
    "NZL": ["NZL", "TKL"],
}


def raster_global_total(path: str) -> tuple[float, float]:
    """Return (sum of valid cells, sum of negative valid cells) in float64."""
    total = 0.0
    neg = 0.0
    with rasterio.open(path) as src:
        nod = src.nodata
        for _, win in src.block_windows(1):
            a = src.read(1, window=win, masked=False).astype("float64")
            m = np.isfinite(a)
            if nod is not None:
                m &= a != nod
            v = a[m]
            total += v.sum()
            neg += v[v < 0].sum()
    return total, neg


def center_sums(path: str, geoms, max_dist: float, band_rows: int = 600) -> tuple[np.ndarray, float, float]:
    """Assign every populated cell to the polygon containing its centre; cells whose
    centre is in no polygon (coastline/lake mismatch) go to the nearest polygon
    within max_dist (raster CRS units). Returns (per-polygon sums, reassigned pop,
    still-unassigned pop)."""
    import shapely
    from rasterio.features import rasterize
    from rasterio.windows import Window
    from rasterio.windows import transform as win_transform

    n = len(geoms)
    sums = np.zeros(n + 1, dtype="float64")  # index 0 = unassigned
    tree = shapely.STRtree(geoms)
    bounds = shapely.bounds(geoms)
    reassigned = unassigned = 0.0
    with rasterio.open(path) as src:
        nod = src.nodata
        for r0 in range(0, src.height, band_rows):
            h = min(band_rows, src.height - r0)
            win = Window(0, r0, src.width, h)
            a = src.read(1, window=win).astype("float64")
            valid = np.isfinite(a) & (a > 0)
            if nod is not None:
                valid &= a != nod
            if not valid.any():
                continue
            tr = win_transform(win, src.transform)
            top, bot = tr.f, tr.f + tr.e * h
            sel = np.nonzero((bounds[:, 1] <= top) & (bounds[:, 3] >= bot))[0]
            ids = np.zeros((h, src.width), dtype="int32")
            if len(sel):
                ids = rasterize(((geoms[i], int(i) + 1) for i in sel), out_shape=(h, src.width),
                                transform=tr, fill=0, dtype="int32", all_touched=False)
            np.add.at(sums, ids[valid], a[valid])
            left = valid & (ids == 0)
            if left.any():
                rr, cc = np.nonzero(left)
                xs = tr.c + (cc + 0.5) * tr.a
                ys = tr.f + (rr + 0.5) * tr.e
                vals = a[rr, cc]
                sums[0] -= vals.sum()  # undo the provisional add to index 0
                pts = shapely.points(xs, ys)
                qi, ti = tree.query_nearest(pts, max_distance=max_dist, all_matches=False)
                np.add.at(sums, ti + 1, vals[qi])
                got = vals[qi].sum()
                reassigned += got
                unassigned += vals.sum() - got
                sums[0] += vals.sum() - got
    return sums[1:], reassigned, unassigned


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raster", required=True)
    ap.add_argument("--countries", required=True, help="country polygons readable by pyogrio")
    ap.add_argument("--layer", default=None)
    ap.add_argument("--iso-field", default="ISO_A3_EH")
    ap.add_argument("--fallback-field", default="ADM0_A3",
                    help="used where iso-field is missing or -99 (Natural Earth)")
    ap.add_argument("--name-field", default="ADMIN")
    ap.add_argument("--wpp", required=True, help="country_pop.parquet from un_wpp_country_pop.py")
    ap.add_argument("--wpp-col", default="pop_2025")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--method", choices=["centers", "exact"], default="centers",
                    help="centers: cell-centre assignment + nearest-country for coastal leftovers "
                         "(complete; default). exact: exactextract fractional coverage (leftovers "
                         "reported but not assigned).")
    ap.add_argument("--max-dist", type=float, default=0.25,
                    help="max distance (raster CRS units; degrees for EPSG:4326) for nearest assignment")
    args = ap.parse_args()

    t0 = time.time()
    gtotal, gneg = raster_global_total(args.raster)
    print(f"raster global total: {gtotal:,.0f}  (negative cells sum {gneg:,.0f})  [{time.time()-t0:.0f}s]")

    fields = [f for f in {args.iso_field, args.fallback_field, args.name_field} if f]
    cols_avail = set(pyogrio.read_info(args.countries, layer=args.layer)["fields"])
    fields = [f for f in fields if f in cols_avail]
    gdf = pyogrio.read_dataframe(args.countries, layer=args.layer, columns=fields)
    with rasterio.open(args.raster) as src:
        rcrs = src.crs
    if gdf.crs is not None and rcrs is not None and gdf.crs != rcrs:
        gdf = gdf.to_crs(rcrs)

    code = gdf[args.iso_field].astype("string")
    if args.fallback_field in gdf:
        bad = code.isna() | code.isin(["-99", "", "-1"])
        code = code.where(~bad, gdf[args.fallback_field].astype("string"))
    gdf["group"] = code.replace(REMAP)
    gdf["fid"] = np.arange(len(gdf))

    t1 = time.time()
    if args.method == "exact":
        zs = exact_extract(args.raster, gdf[["fid", "group", "geometry"]], "sum",
                           include_cols=["fid", "group"], output="pandas", max_cells_in_memory=50_000_000)
        zs = zs.rename(columns={"sum": "raster_pop"})
    else:
        sums, moved, unassigned = center_sums(args.raster, gdf.geometry.values, args.max_dist)
        zs = pd.DataFrame({"fid": gdf["fid"], "group": gdf["group"], "raster_pop": sums})
        print(f"coastal/gap cells reassigned to nearest polygon: {moved:,.0f} "
              f"({moved / gtotal:.3%}); beyond {args.max_dist}: {unassigned:,.0f}")
    print(f"zonal sums for {len(zs)} polygons ({args.method}) [{time.time()-t1:.0f}s]")
    names = gdf[args.name_field] if args.name_field in gdf else gdf["group"]
    zs = zs.merge(pd.DataFrame({"fid": gdf["fid"], "pname": names.astype(str)}), on="fid", how="left")

    by_group = zs.groupby("group", as_index=False).agg(
        raster_pop=("raster_pop", "sum"),
        n_polygons=("fid", "size"),
        polygon_names=("pname", lambda s: "; ".join(sorted(s))),
    )

    wpp = pd.read_parquet(args.wpp)
    wpp = wpp[wpp["loc_type"] == "country"]
    iso_to_group = {iso: g for g, isos in WPP_MERGE.items() for iso in isos}
    wpp = wpp.assign(group=wpp["iso3"].map(lambda i: iso_to_group.get(i, i)))
    wpp_g = wpp.groupby("group", as_index=False).agg(
        wpp_pop=(args.wpp_col, "sum"), wpp_names=("name", lambda s: "; ".join(s)),
        region=("region", "first"), subregion=("subregion", "first"))

    res = by_group.merge(wpp_g, on="group", how="outer", indicator=True)
    res["status"] = res["_merge"].map({"both": "matched", "left_only": "no_wpp", "right_only": "no_polygon"})
    res = res.drop(columns="_merge")
    res["diff"] = res["raster_pop"] - res["wpp_pop"]
    res["ratio"] = res["raster_pop"] / res["wpp_pop"]
    res["log2_ratio"] = np.log2(res["ratio"].where(res["ratio"] > 0))
    res = res.sort_values("wpp_pop", ascending=False, na_position="last").reset_index(drop=True)

    in_poly = zs["raster_pop"].sum()
    m = res[res["status"] == "matched"]
    wpp_world = wpp[args.wpp_col].sum()
    print(f"sum inside polygons: {in_poly:,.0f}; outside any polygon: {gtotal - in_poly:,.0f} "
          f"({(gtotal - in_poly) / gtotal:.3%})")
    print(f"WPP world ({args.wpp_col}): {wpp_world:,.0f}; raster/WPP global ratio {gtotal / wpp_world:.4f}")
    print(f"matched groups: {len(m)}; no_wpp: {(res.status=='no_wpp').sum()} "
          f"(raster pop {res.loc[res.status=='no_wpp','raster_pop'].sum():,.0f}); "
          f"no_polygon: {(res.status=='no_polygon').sum()} "
          f"(WPP pop {res.loc[res.status=='no_polygon','wpp_pop'].sum():,.0f})")
    wape = m["diff"].abs().sum() / m["wpp_pop"].sum()
    print(f"weighted abs % error over matched groups: {wape:.2%}; "
          f"median |ratio-1|: {(m['ratio'] - 1).abs().median():.2%}")
    for thr in (0.05, 0.10, 0.25):
        big = m[(m["ratio"] - 1).abs() > thr]
        print(f"  groups with |ratio-1| > {thr:.0%}: {len(big)} (WPP pop {big['wpp_pop'].sum():,.0f})")
    show = m.reindex(m["diff"].abs().sort_values(ascending=False).index).head(15)
    with pd.option_context("display.width", 200, "display.max_columns", 10):
        print(show[["group", "wpp_names", "wpp_pop", "raster_pop", "ratio"]].to_string(index=False))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    res.attrs = {}
    res.to_parquet(args.out, index=False)
    print(f"wrote {args.out} [{time.time()-t0:.0f}s total]")


if __name__ == "__main__":
    main()
