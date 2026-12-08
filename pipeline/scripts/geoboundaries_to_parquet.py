"""Convert geoBoundaries CGAZ GeoPackages to GeoParquet.

Usage:
    uv run --project pipeline python -I pipeline/scripts/geoboundaries_to_parquet.py \
        data/raw/geoboundaries/geoBoundariesCGAZ_ADM0.gpkg \
        data/raw/geoboundaries/geoBoundariesCGAZ_ADM1.gpkg \
        --out-dir data/interim/geoboundaries

The CGAZ GeoPackages declare an "Undefined geographic SRS" (WGS84 ellipsoid,
degrees); coordinates are lon/lat, so EPSG:4326 is assigned. Invalid polygons
are repaired with make_valid (polygonal parts kept). Output per input:
<out-dir>/cgaz_adm<N>.parquet with columns as distributed plus `iso3`
(= shapeGroup) and `valid_repaired`.
geoBoundaries attribution: "geoBoundaries" + link to www.geoboundaries.org;
cite Runfola et al. (2020) PLoS ONE 15(4): e0231866.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import pyogrio
import shapely


def polygonal(g):
    if g is None or shapely.get_type_id(g) in (3, 6):
        return g
    parts = [p for p in shapely.get_parts(g) if shapely.get_type_id(p) in (3, 6)]
    return shapely.union_all(parts) if parts else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+", type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for src in args.inputs:
        layer = pyogrio.list_layers(src)[0][0]
        g = gpd.read_file(src, layer=layer, engine="pyogrio", use_arrow=True)
        g = g.set_crs(4326, allow_override=True)
        minx, miny, maxx, maxy = g.total_bounds
        assert -180.5 <= minx and maxx <= 180.5 and -90.5 <= miny and maxy <= 90.5, g.total_bounds
        bad = ~shapely.is_valid(g.geometry.values)
        if bad.any():
            fixed = [polygonal(x) for x in shapely.make_valid(g.geometry.values[bad])]
            geom = g.geometry.values.copy()
            geom[bad] = fixed
            g = g.set_geometry(gpd.GeoSeries(geom, index=g.index, crs=4326))
        g["valid_repaired"] = bad
        g["iso3"] = g["shapeGroup"]
        n = re.search(r"ADM(\d)", src.name).group(1)
        out = args.out_dir / f"cgaz_adm{n}.parquet"
        g.to_parquet(out, compression="zstd", write_covering_bbox=True)
        print(f"{src.name}: {len(g)} features, {int(bad.sum())} repaired, "
              f"{g['shapeGroup'].nunique()} shapeGroups, types {sorted(set(g.geom_type.dropna()))}, null geoms {int(g.geometry.isna().sum())}, "
              f"bounds {np.round(g.total_bounds, 2)} -> {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
