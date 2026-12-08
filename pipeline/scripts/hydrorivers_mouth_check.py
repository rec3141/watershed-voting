#!/usr/bin/env python
"""Sanity-check HydroRIVERS DIS_AV_CMS at the mouths (and a main-stem gauge) of major rivers.

Usage (from repo root):
  uv run --project pipeline python -I pipeline/scripts/hydrorivers_mouth_check.py \
      data/interim/hydrorivers/rivers_dis_ge_100.parquet data/interim/hydrorivers

For each river, a point on the main stem (a well-known gauge) is snapped to the reach with
the largest UPLAND_SKM within 0.1 deg; its MAIN_RIV gives the river system and the mouth
reach (HYRIV_ID == MAIN_RIV). Writes mouth_check.csv and top_river_mouths.csv.
Published means are long-term averages from the sources noted in docs/research/hydrorivers.md.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

# name, gauge name, gauge lon, lat, published mean at gauge (m3/s), published mean at mouth (m3/s)
CHECKS = [
    ("Amazon", "Obidos", -55.51, -1.92, 165_000, 206_000),
    ("Congo", "Kinshasa/Brazzaville", 15.30, -4.30, 40_500, 41_400),
    ("Ganges (-Brahmaputra-Meghna)", "Farakka", 87.92, 24.80, None, 40_000),
    ("Brahmaputra (-Ganges-Meghna)", "Bahadurabad", 89.70, 25.18, 20_400, 40_000),
    ("Yangtze", "Datong", 117.62, 30.77, 28_500, 31_900),
    ("Mississippi", "Vicksburg", -90.91, 32.32, 20_910, 21_300),
    ("Mackenzie", "Arctic Red River", -133.75, 67.46, None, 9_910),
    ("Nelson", "Kettle Rapids (Gillam)", -94.69, 56.39, None, 2_370),
    ("Rhine", "Lobith", 6.11, 51.85, 2_290, 2_900),
    ("Rhine", "Basel", 7.59, 47.56, 1_089, 2_900),
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rivers_parquet")
    ap.add_argument("out_dir")
    ap.add_argument("--top", type=int, default=40)
    a = ap.parse_args()
    out = Path(a.out_dir)

    g = gpd.read_parquet(a.rivers_parquet)
    by_id = g.set_index("HYRIV_ID")
    sidx = g.sindex
    rows = []
    for name, gauge, lon, lat, pub_g, pub_m in CHECKS:
        pt = shapely.Point(lon, lat)
        cand = g.iloc[sidx.query(pt.buffer(0.1), predicate="intersects")]
        if cand.empty:
            rows.append({"river": name, "gauge": gauge, "note": "no reach within 0.1 deg"})
            continue
        r = cand.sort_values("UPLAND_SKM", ascending=False).iloc[0]
        m = by_id.loc[r["MAIN_RIV"]]
        end = shapely.get_point(m.geometry, -1)
        rows.append({
            "river": name, "gauge": gauge,
            "gauge_hyriv_id": int(r["HYRIV_ID"]), "gauge_upland_skm": float(r["UPLAND_SKM"]),
            "gauge_dis_cms": float(r["DIS_AV_CMS"]), "published_gauge_cms": pub_g,
            "gauge_ratio": round(float(r["DIS_AV_CMS"]) / pub_g, 3) if pub_g else None,
            "main_riv": int(r["MAIN_RIV"]), "mouth_lon": round(end.x, 4), "mouth_lat": round(end.y, 4),
            "mouth_upland_skm": float(m["UPLAND_SKM"]), "mouth_dis_cms": float(m["DIS_AV_CMS"]),
            "published_mouth_cms": pub_m,
            "mouth_ratio": round(float(m["DIS_AV_CMS"]) / pub_m, 3) if pub_m else None,
            "endorheic": int(m["ENDORHEIC"]),
        })
    chk = pd.DataFrame(rows)
    chk.to_csv(out / "mouth_check.csv", index=False)
    with pd.option_context("display.width", 250, "display.max_columns", 30):
        print(chk.to_string(index=False))

    term = g[g["NEXT_DOWN"] == 0].copy()
    end = shapely.get_point(term.geometry.values, -1)
    term["mouth_lon"] = shapely.get_x(end).round(3)
    term["mouth_lat"] = shapely.get_y(end).round(3)
    top = (term.drop(columns="geometry").sort_values("DIS_AV_CMS", ascending=False).head(a.top)
               [["HYRIV_ID", "DIS_AV_CMS", "UPLAND_SKM", "ENDORHEIC", "mouth_lon", "mouth_lat"]])
    top.to_csv(out / "top_river_mouths.csv", index=False)
    print(top.to_string(index=False))


if __name__ == "__main__":
    main()
