#!/usr/bin/env python
"""HydroLAKES v1.0 polygons -> GeoParquet, plus name-coverage and size statistics.

Usage (from repo root):
  uv run --project pipeline python -I pipeline/scripts/hydrolakes_process.py \
      data/raw/hydrolakes/HydroLAKES_polys_v10.gdb.zip data/interim/hydrolakes

SRC may be the .gdb.zip (read through GDAL /vsizip/), an extracted .gdb, or the shapefile.
Outputs in OUT_DIR:
  hydrolakes_polys.parquet   all 1,427,688 lake polygons, all official attributes, EPSG:4326
  _summary.json              counts (named lakes, by size class, by type, by continent)
"""
from __future__ import annotations

import argparse
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyogrio

DROP = ["OBJECTID", "Shape_Length", "Shape_Area"]  # ArcGIS artefacts, not part of HydroLAKES
DTYPES = {"Hylak_id": "int32", "Lake_type": "int8", "Grand_id": "int32", "Vol_src": "int8"}
AREA_BINS = [0, 1, 10, 100, 500, 1000, np.inf]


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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("out_dir")
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    src = resolve_src(a.src)
    layer = pyogrio.list_layers(src)[0][0]
    info = pyogrio.read_info(src, layer=layer)
    log(f"{src} layer={layer} n={info['features']:,} geom={info['geometry_type']} "
        f"fields={list(info['fields'])}")
    gdf = pyogrio.read_dataframe(src, layer=layer, use_arrow=True)
    gdf = gdf.drop(columns=[c for c in DROP if c in gdf.columns])
    gdf = gdf.astype({k: v for k, v in DTYPES.items() if k in gdf.columns})
    if gdf.geometry.name != "geometry":
        gdf = gdf.rename_geometry("geometry")
    log(f"read {len(gdf):,} lakes, crs={gdf.crs}")

    name = gdf["Lake_name"].fillna("").astype(str).str.strip()
    named = name != ""
    area = gdf["Lake_area"]
    gdf.to_parquet(out / "hydrolakes_polys.parquet", index=False, compression="zstd",
                   compression_level=9, write_covering_bbox=True, row_group_size=100_000)

    area_cls = pd.cut(area, AREA_BINS, right=False,
                      labels=["<1", "1-10", "10-100", "100-500", "500-1000", ">=1000"])
    by_area = pd.DataFrame({"lakes": area_cls.value_counts(sort=False),
                            "named": area_cls[named].value_counts(sort=False)})
    by_area["named_pct"] = (100 * by_area["named"] / by_area["lakes"]).round(1)
    by_type = pd.DataFrame({"lakes": gdf["Lake_type"].value_counts().sort_index(),
                            "named": gdf.loc[named, "Lake_type"].value_counts().sort_index()})
    by_cont = pd.DataFrame({"lakes": gdf["Continent"].value_counts(),
                            "named": gdf.loc[named, "Continent"].value_counts()}).fillna(0)
    geom_types = gdf.geometry.geom_type.value_counts().to_dict()
    nonascii = name[named].map(lambda s: not s.isascii())
    summary = {
        "source": a.src,
        "n_lakes": int(len(gdf)),
        "geometry_types": {k: int(v) for k, v in geom_types.items()},
        "named_lakes": int(named.sum()),
        "named_pct": round(100 * named.mean(), 3),
        "distinct_names": int(name[named].nunique()),
        "named_non_ascii": int(nonascii.sum()),
        "named_with_grand_id": int((named & (gdf["Grand_id"] > 0)).sum()),
        "total_area_km2": round(float(area.sum()), 1),
        "named_area_share_pct": round(100 * float(area[named].sum() / area.sum()), 2),
        "lakes_ge_area_km2": {str(t): int((area >= t).sum()) for t in (0.5, 1, 10, 100, 500)},
        "by_area_class_km2": by_area.astype({"lakes": int, "named": int}).to_dict(orient="index"),
        "by_lake_type": {str(k): {kk: int(vv) for kk, vv in v.items()}
                         for k, v in by_type.fillna(0).to_dict(orient="index").items()},
        "by_continent": {k: {kk: int(vv) for kk, vv in v.items()}
                         for k, v in by_cont.to_dict(orient="index").items()},
        "dis_avg_nodata": int((gdf["Dis_avg"] == -9999).sum()),
        "largest_unnamed": gdf.loc[~named].nlargest(5, "Lake_area")[
            ["Hylak_id", "Lake_area", "Country", "Pour_long", "Pour_lat"]].to_dict(orient="records"),
        "sample_names": name[named].sample(15, random_state=1).tolist(),
        "bytes": (out / "hydrolakes_polys.parquet").stat().st_size,
    }
    (out / "_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    log(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
