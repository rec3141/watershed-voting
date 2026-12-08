"""Which countries (or admin-1 units) does each basin span? Area shares per basin.

Usage:
    uv run --project pipeline python -I pipeline/scripts/basin_country_overlay.py \
        --basins data/interim/hydrobasins/hybas_lev06.parquet \
        --admin data/interim/natural_earth/ne_10m_admin_0_countries.parquet \
        --key adm0_a3 --label name \
        --out data/interim/basin_names/basin_countries_lev06.parquet

Areas are computed in EPSG:6933 (WGS 84 / NSIDC EASE-Grid 2.0 Global, equal
area). Only basins that intersect two or more admin units are intersected
exactly; the rest get a single unit with share 1.0. Units with a share below
--min-share (default 0.5%) are dropped as boundary slivers and the remaining
shares renormalised. Basin area outside every admin polygon (sea, lakes in
some datasets, gaps) is reported as `unassigned_share`.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

EA = "EPSG:6933"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--basins", required=True, type=Path)
    ap.add_argument("--admin", required=True, type=Path)
    ap.add_argument("--key", default="adm0_a3")
    ap.add_argument("--label", default="name")
    ap.add_argument("--min-share", type=float, default=0.005)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    t0 = time.time()

    b = gpd.read_parquet(args.basins, columns=["HYBAS_ID", "PFAF_ID", "geometry"])
    a = gpd.read_parquet(args.admin, columns=[args.key, args.label, "geometry"])
    a = a.rename(columns={args.key: "unit", args.label: "unit_name"})
    pairs = gpd.sjoin(b, a, predicate="intersects", how="left")
    n = pairs.groupby("HYBAS_ID")["unit"].nunique()
    multi_ids = n.index[n >= 2]
    print(f"{len(b):,} basins; {len(multi_ids):,} touch >= 2 units (bbox/intersects); "
          f"{int((n == 0).sum()):,} touch none")

    single = pairs[~pairs["HYBAS_ID"].isin(multi_ids)][["HYBAS_ID", "unit", "unit_name"]]
    single = single.drop_duplicates("HYBAS_ID").copy()
    single["share"] = np.where(single["unit"].notna(), 1.0, np.nan)

    bm = b[b["HYBAS_ID"].isin(multi_ids)].to_crs(EA)
    am = a[a["unit"].isin(pairs.loc[pairs["HYBAS_ID"].isin(multi_ids), "unit"])].to_crs(EA)
    am["geometry"] = shapely.make_valid(am.geometry.values)
    ov = gpd.overlay(bm, am, how="intersection", keep_geom_type=True)
    ov["a"] = ov.geometry.area
    ov = ov.groupby(["HYBAS_ID", "unit", "unit_name"], as_index=False)["a"].sum()
    barea = bm.set_index("HYBAS_ID").geometry.area
    ov["share_of_basin"] = ov["a"] / ov["HYBAS_ID"].map(barea)
    ov["share"] = ov["a"] / ov.groupby("HYBAS_ID")["a"].transform("sum")
    ov = ov[ov["share"] >= args.min_share].copy()
    ov["share"] = ov["share"] / ov.groupby("HYBAS_ID")["share"].transform("sum")
    unassigned = 1 - ov.groupby("HYBAS_ID")["share_of_basin"].sum()

    long = pd.concat([single[["HYBAS_ID", "unit", "unit_name", "share"]],
                      ov[["HYBAS_ID", "unit", "unit_name", "share"]]], ignore_index=True)
    long = long.sort_values(["HYBAS_ID", "share"], ascending=[True, False])
    agg = long.dropna(subset=["unit"]).groupby("HYBAS_ID").agg(
        units=("unit", list), unit_names=("unit_name", list), shares=("share", list),
        n_units=("unit", "size"))
    out = b[["HYBAS_ID", "PFAF_ID"]].merge(agg, left_on="HYBAS_ID", right_index=True, how="left")
    out["n_units"] = out["n_units"].fillna(0).astype(int)
    out["unassigned_share"] = out["HYBAS_ID"].map(unassigned).fillna(0.0).clip(lower=0)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(args.out, index=False)
    vc = out["n_units"].value_counts().sort_index()
    print("basins by number of units spanned:", vc.to_dict())
    print(f"-> {args.out} in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
