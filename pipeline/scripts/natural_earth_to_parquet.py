"""Convert Natural Earth 10m shapefile zips to GeoParquet.

Usage:
    uv run --project pipeline python -I pipeline/scripts/natural_earth_to_parquet.py \
        data/raw/natural_earth data/interim/natural_earth

For every ne_10m_*.zip in RAW_DIR, writes OUT_DIR/<layer>.parquet (EPSG:4326,
column names lower-cased, invalid polygons repaired with make_valid, bbox
covering column for fast spatial filtering). Also writes two convenience files:

    ne_10m_rivers_all.parquet  global centerlines + North America + Europe
                               supplements, with a `source` column
    ne_10m_lakes_all.parquet   same for lakes

Shapefiles are read straight from the zips via GDAL's /vsizip/; nothing is
extracted and nothing shipped inside the archives is executed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import shapely

COMBINE = {
    "ne_10m_rivers_all": [
        ("ne_10m_rivers_lake_centerlines", "global"),
        ("ne_10m_rivers_north_america", "north_america"),
        ("ne_10m_rivers_europe", "europe"),
    ],
    "ne_10m_lakes_all": [
        ("ne_10m_lakes", "global"),
        ("ne_10m_lakes_north_america", "north_america"),
        ("ne_10m_lakes_europe", "europe"),
    ],
}

# Columns kept in the combined river/lake files (all exist in the three inputs).
COMBINED_COLS = [
    "featurecla", "scalerank", "min_zoom", "name", "name_alt", "name_en",
    "rivernum", "ne_id", "wikidataid",
]


def read_zip(zpath: Path) -> gpd.GeoDataFrame:
    layer = zpath.stem
    src = f"/vsizip/{zpath.resolve()}/{layer}.shp"
    gdf = gpd.read_file(src, engine="pyogrio", use_arrow=True, encoding="UTF-8")
    gdf.columns = [c.lower() if c != "geometry" else c for c in gdf.columns]
    gdf = gdf.set_geometry("geometry")
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        gdf = gdf.to_crs(4326) if gdf.crs is not None else gdf.set_crs(4326)
    geom = gdf.geometry.values
    gtypes = set(shapely.get_type_id(geom).tolist())
    if gtypes & {3, 6}:  # Polygon / MultiPolygon
        bad = ~shapely.is_valid(geom)
        if bad.any():
            print(f"  {layer}: repairing {int(bad.sum())} invalid polygons", file=sys.stderr)
            fixed = shapely.make_valid(geom[bad])
            # make_valid can yield GeometryCollections; keep polygonal parts
            fixed = [
                shapely.union_all(
                    [g for g in shapely.get_parts(f) if shapely.get_type_id(g) in (3, 6)]
                )
                if shapely.get_type_id(f) == 7
                else f
                for f in fixed
            ]
            geom = geom.copy()
            geom[bad] = fixed
            gdf = gdf.set_geometry(gpd.GeoSeries(geom, crs=4326, index=gdf.index))
    return gdf


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("raw_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    loaded: dict[str, gpd.GeoDataFrame] = {}
    summary = {}
    for z in sorted(args.raw_dir.glob("ne_10m_*.zip")):
        layer = z.stem
        gdf = read_zip(z)
        loaded[layer] = gdf
        out = args.out_dir / f"{layer}.parquet"
        gdf.to_parquet(out, compression="zstd", write_covering_bbox=True)
        summary[layer] = {
            "rows": len(gdf),
            "geom_types": sorted(set(gdf.geom_type.dropna())),
            "columns": len(gdf.columns),
            "bytes": out.stat().st_size,
        }
        print(f"{layer}: {len(gdf)} rows -> {out}")

    for name, parts in COMBINE.items():
        frames = []
        for layer, source in parts:
            if layer not in loaded:
                print(f"  skip {name}: missing {layer}", file=sys.stderr)
                frames = []
                break
            g = loaded[layer]
            cols = [c for c in COMBINED_COLS if c in g.columns]
            g = g[cols + ["geometry"]].copy()
            g.insert(0, "source", source)
            frames.append(g)
        if not frames:
            continue
        comb = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=4326)
        out = args.out_dir / f"{name}.parquet"
        comb.to_parquet(out, compression="zstd", write_covering_bbox=True)
        summary[name] = {"rows": len(comb), "bytes": out.stat().st_size}
        print(f"{name}: {len(comb)} rows -> {out}")

    (args.out_dir / "_summary.json").write_text(json.dumps(summary, indent=2))
    print(f"GDAL {pyogrio.__gdal_version_string__}")


if __name__ == "__main__":
    main()
