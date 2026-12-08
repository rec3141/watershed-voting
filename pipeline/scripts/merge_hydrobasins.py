"""Merge the 9 regional HydroBASINS v1c (standard, no lakes) shapefiles into one
global GeoParquet per Pfafstetter level.

Input layout (after unzipping each regional zip into its own folder):
    <raw_dir>/<region>/hybas_<region>_lev<LL>_v1c.shp     region in af ar as au eu gr na sa si

Output:
    <out_dir>/hybas_lev<LL>.parquet   (GeoParquet 1.1, WKB, zstd, bbox covering column)

All original attributes are kept (HYBAS_ID, NEXT_DOWN, NEXT_SINK, MAIN_BAS, DIST_SINK,
DIST_MAIN, SUB_AREA, UP_AREA, PFAF_ID, ENDO, COAST, ORDER, SORT) and two columns are
added: `region` (2-letter code) and `level` (1..12). Rows are sorted by PFAF_ID so
that each Pfafstetter parent's children are contiguous (and spatially clustered).
Geometries are written as distributed (no validity repair), except that longitudes are
clamped to [-180, 180]: a few Fiji vertices in the `au` file sit at 180.0006, which makes
any projection wrap those polygons around the globe (this is also what corrupted their
SUB_AREA values in the source). Use --no-clamp to keep them. See docs/research/hydrobasins.md.

Usage:
    uv run --project pipeline python -I pipeline/scripts/merge_hydrobasins.py \
        data/raw/hydrobasins data/interim/hydrobasins [--levels 1-12]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import shapely

REGIONS = ["af", "ar", "as", "au", "eu", "gr", "na", "sa", "si"]

# Expected columns and the dtype we store them as.
COLUMNS: dict[str, str] = {
    "HYBAS_ID": "int64",
    "NEXT_DOWN": "int64",
    "NEXT_SINK": "int64",
    "MAIN_BAS": "int64",
    "DIST_SINK": "float64",
    "DIST_MAIN": "float64",
    "SUB_AREA": "float64",
    "UP_AREA": "float64",
    "PFAF_ID": "int64",
    "ENDO": "int8",
    "COAST": "int8",
    "ORDER": "int8",
    "SORT": "int32",
}


def parse_levels(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def find_shp(raw_dir: Path, region: str, level: int) -> Path:
    name = f"hybas_{region}_lev{level:02d}_v1c.shp"
    cands = [p for p in (raw_dir / region).rglob("*.shp") if p.name.lower() == name]
    if len(cands) != 1:
        raise FileNotFoundError(f"expected exactly one {name} under {raw_dir / region}, found {cands}")
    return cands[0]


def read_region_level(shp: Path, region: str, level: int) -> gpd.GeoDataFrame:
    gdf = pyogrio.read_dataframe(shp, use_arrow=True)
    gdf.columns = [c.upper() if c != gdf.geometry.name else c for c in gdf.columns]
    # Some GDAL builds rename the reserved word ORDER to ORDER_
    if "ORDER_" in gdf.columns and "ORDER" not in gdf.columns:
        gdf = gdf.rename(columns={"ORDER_": "ORDER"})
    missing = [c for c in COLUMNS if c not in gdf.columns]
    if missing:
        raise ValueError(f"{shp}: missing columns {missing}; have {list(gdf.columns)}")
    extra = [c for c in gdf.columns if c not in COLUMNS and c != gdf.geometry.name]
    if extra:
        print(f"  note: {shp.name} has extra columns kept as-is: {extra}", file=sys.stderr)
    for c, dt in COLUMNS.items():
        col = gdf[c]
        if dt.startswith("int"):
            if col.isna().any():
                raise ValueError(f"{shp}: nulls in integer column {c}")
            vals = col.to_numpy()
            if np.issubdtype(vals.dtype, np.floating) and not np.all(vals == np.round(vals)):
                raise ValueError(f"{shp}: non-integer values in {c}")
        gdf[c] = col.astype(dt)
    gdf.insert(0, "region", region)
    gdf.insert(1, "level", np.int8(level))
    if gdf.crs is None or gdf.crs.to_epsg() != 4326:
        print(f"  note: {shp.name} CRS is {gdf.crs!r}; setting EPSG:4326 (WGS84 lon/lat per TechDoc)", file=sys.stderr)
        gdf = gdf.set_crs(4326, allow_override=True)
    return gdf


def clamp_lon(gdf: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, int, int]:
    """Clamp x to [-180, 180]. Returns (gdf, n_features_changed, n_vertices_changed)."""
    b = gdf.geometry.bounds
    hit = ((b["maxx"] > 180) | (b["minx"] < -180)).to_numpy()
    if not hit.any():
        return gdf, 0, 0
    geoms = gdf.geometry.values[hit]
    nv = int((np.abs(shapely.get_coordinates(geoms)[:, 0]) > 180).sum())
    fixed = shapely.transform(geoms, lambda c: np.column_stack([np.clip(c[:, 0], -180.0, 180.0), c[:, 1]]))
    gdf = gdf.copy()
    gdf.loc[hit, gdf.geometry.name] = fixed
    return gdf, int(hit.sum()), nv


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--levels", default="1-12")
    ap.add_argument("--row-group-size", type=int, default=50_000)
    ap.add_argument("--no-clamp", action="store_true", help="keep longitudes outside [-180, 180]")
    ap.add_argument("--regions", default=",".join(REGIONS), help="comma list (for testing; default all 9)")
    args = ap.parse_args()
    regions = args.regions.split(",")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for level in parse_levels(args.levels):
        t0 = time.time()
        parts = []
        for region in regions:
            shp = find_shp(args.raw_dir, region, level)
            parts.append(read_region_level(shp, region, level))
        gdf = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), geometry=parts[0].geometry.name, crs=4326)
        if gdf.geometry.name != "geometry":
            gdf = gdf.rename_geometry("geometry")
        if not args.no_clamp:
            gdf, nf, nv = clamp_lon(gdf)
            if nf:
                print(f"  level {level}: clamped {nv} vertices in {nf} features to [-180, 180]", flush=True)
        dup = gdf["HYBAS_ID"].duplicated().sum()
        if dup:
            raise ValueError(f"level {level}: {dup} duplicated HYBAS_ID across regions")
        gdf = gdf.sort_values(["PFAF_ID", "HYBAS_ID"], kind="stable").reset_index(drop=True)
        cols = ["region", "level", *COLUMNS.keys()]
        cols += [c for c in gdf.columns if c not in cols and c != "geometry"] + ["geometry"]
        gdf = gdf[cols]
        out = args.out_dir / f"hybas_lev{level:02d}.parquet"
        gdf.to_parquet(
            out,
            compression="zstd",
            geometry_encoding="WKB",
            write_covering_bbox=True,
            schema_version="1.1.0",
            row_group_size=args.row_group_size,
        )
        print(
            f"level {level:2d}: {len(gdf):>8,d} basins  "
            f"SUB_AREA sum {gdf['SUB_AREA'].sum():,.0f} km2  "
            f"-> {out} ({out.stat().st_size / 1e6:.1f} MB) in {time.time() - t0:.0f}s",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
