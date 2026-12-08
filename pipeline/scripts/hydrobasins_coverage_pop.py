"""How many people live outside HydroBASINS coverage?

Rasterizes the level-1 HydroBASINS polygons (pixel-centre rule) onto the grid of a
population raster (e.g. GHS-POP 30 arc-second, EPSG:4326) band by band and sums the
population in pixels not covered by any basin. Also aggregates the uncovered population to
1-degree cells and lists the largest ones, split into cells that contain some basin
coverage ("coastal fringe", i.e. coastline mismatch) and cells with none ("no basin at all",
i.e. islands or areas HydroBASINS omits).

Usage:
    uv run --project pipeline python -I pipeline/scripts/hydrobasins_coverage_pop.py \
        data/interim/hydrobasins data/raw/ghs_pop/GHS_POP_E2025_GLOBE_R2023A_4326_30ss_V1_0.tif \
        data/interim/hydrobasins/coverage_pop_ghs2025.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
import shapely
from rasterio.features import rasterize
from rasterio.windows import Window


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("interim_dir", type=Path)
    ap.add_argument("pop_raster", type=Path)
    ap.add_argument("out_json", type=Path)
    ap.add_argument("--rows", type=int, default=480, help="raster rows per band")
    args = ap.parse_args()

    g = gpd.read_parquet(args.interim_dir / "hybas_lev01.parquet", columns=["PFAF_ID", "region", "geometry"])
    geoms = g.geometry.values
    total = covered = 0.0
    cells: dict[tuple[int, int], list[float]] = {}  # (lat_floor, lon_floor) -> [outside_pop, covered_pixels]
    with rasterio.open(args.pop_raster) as src:
        H, W = src.height, src.width
        for r0 in range(0, H, args.rows):
            win = Window(0, r0, W, min(args.rows, H - r0))
            pop = src.read(1, window=win).astype("float64")
            pop[~np.isfinite(pop) | (pop < 0)] = 0.0
            if pop.sum() == 0:
                continue
            tr = src.window_transform(win)
            left, top = tr.c, tr.f
            bottom = top + tr.e * win.height
            box = (left - 1, bottom - 0.01, left + tr.a * W + 1, top + 0.01)
            clipped = shapely.clip_by_rect(geoms, *box)
            clipped = [c for c in clipped if not c.is_empty]
            if clipped:
                mask = rasterize(((c, 1) for c in clipped), out_shape=pop.shape, transform=tr, fill=0, dtype="uint8")
            else:
                mask = np.zeros(pop.shape, dtype="uint8")
            total += pop.sum()
            covered += pop[mask == 1].sum()
            out = np.where(mask == 0, pop, 0.0)
            rows, cols = np.nonzero(out > 0)
            if len(rows):
                lat = np.floor(top + tr.e * (rows + 0.5)).astype(int)
                lon = np.floor(left + tr.a * (cols + 0.5)).astype(int)
                vals = out[rows, cols]
                key = (lat + 90) * 1000 + (lon + 180)
                uk, inv = np.unique(key, return_inverse=True)
                sums = np.bincount(inv, weights=vals)
                for k, s in zip(uk.tolist(), sums.tolist()):
                    cells.setdefault((k // 1000 - 90, k % 1000 - 180), [0.0, 0])[0] += s
            # coverage presence per 1-degree cell
            rr, cc = np.nonzero(mask[:: 30, :: 30])
            for la, lo in set(zip(np.floor(top + tr.e * (rr * 30 + 0.5)).astype(int).tolist(),
                                  np.floor(left + tr.a * (cc * 30 + 0.5)).astype(int).tolist())):
                if (la, lo) in cells:
                    cells[(la, lo)][1] += 1
            print(f"rows {r0}-{r0 + win.height}: total {total / 1e6:,.1f} M, outside {(total - covered) / 1e6:,.2f} M", flush=True)

    outside = total - covered
    items = sorted(cells.items(), key=lambda kv: -kv[1][0])
    no_basin = [(k, v[0]) for k, v in items if v[1] == 0]
    fringe = [(k, v[0]) for k, v in items if v[1] > 0]
    res = {
        "pop_raster": str(args.pop_raster.name),
        "total_pop": total, "covered_pop": covered, "outside_pop": outside,
        "outside_share": outside / total,
        "outside_in_cells_without_any_basin": float(sum(v for _, v in no_basin)),
        "outside_in_cells_with_basins": float(sum(v for _, v in fringe)),
        "top_cells_without_basin": [{"lat": k[0], "lon": k[1], "pop": round(v)} for k, v in no_basin[:40]],
        "top_cells_with_basin": [{"lat": k[0], "lon": k[1], "pop": round(v)} for k, v in fringe[:20]],
    }
    args.out_json.write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if not k.startswith("top")}, indent=1))
    print("largest uncovered 1-degree cells with no basin at all:")
    for c in res["top_cells_without_basin"][:25]:
        print(f"  {c['lat']:+4d} {c['lon']:+5d}  {c['pop']:>10,d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
