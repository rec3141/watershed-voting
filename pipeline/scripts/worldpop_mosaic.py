"""Mosaic WorldPop Global2 per-country 30-arcsec rasters into one global GeoTIFF.

Per-country files (from worldpop_country_download.py) share WorldPop's global
mastergrid (30", origin -180 / +84). Cells on international borders can carry a
partial count in two countries' files, so cells are SUMMED (not overwritten) to
keep the mosaic total equal to the sum of the country totals.

Also writes per-file totals (= WorldPop's country totals) to a parquet.

Usage
  python -I pipeline/scripts/worldpop_mosaic.py \
      --indir data/raw/worldpop/R2024B_2025_UC_UA_1km \
      --out-tif data/interim/worldpop/worldpop_2025_UC_1km_R2024B_UA_mosaic.tif \
      --out-totals data/interim/worldpop/worldpop_2025_UC_1km_R2024B_UA_country_totals.parquet
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import from_origin
from rasterio.windows import Window

RES = 1.0 / 120.0  # 30 arc-seconds
NODATA = -99999.0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--indir", required=True, type=Path)
    ap.add_argument("--pattern", default="*.tif")
    ap.add_argument("--out-tif", required=True, type=Path)
    ap.add_argument("--out-totals", required=True, type=Path)
    ap.add_argument("--north", type=float, default=84.0)
    ap.add_argument("--south", type=float, default=-60.0)
    ap.add_argument("--band-rows", type=int, default=600)
    a = ap.parse_args()

    files = sorted(p for p in a.indir.glob(a.pattern) if not p.name.endswith(".tmp"))
    if not files:
        raise SystemExit("no input files")
    width = int(round(360 / RES))
    height = int(round((a.north - a.south) / RES))
    meta = []
    for p in files:
        with rasterio.open(p) as s:
            t = s.transform
            if abs(t.a - RES) > 1e-9 or abs(t.e + RES) > 1e-9:
                raise SystemExit(f"{p.name}: unexpected resolution {t.a}, {t.e}")
            col0 = (t.c + 180.0) / RES
            row0 = (a.north - t.f) / RES
            if abs(col0 - round(col0)) > 1e-3 or abs(row0 - round(row0)) > 1e-3:
                raise SystemExit(f"{p.name}: not aligned to the 30\" grid ({col0}, {row0})")
            meta.append({"path": p, "col0": int(round(col0)), "row0": int(round(row0)),
                         "w": s.width, "h": s.height, "nodata": s.nodata})
    print(f"{len(files)} files; mosaic {width} x {height}", flush=True)

    sums = {m["path"].name: 0.0 for m in meta}
    negs = {m["path"].name: 0.0 for m in meta}
    ncell = {m["path"].name: 0 for m in meta}
    wrap = {m["path"].name: False for m in meta}

    a.out_tif.parent.mkdir(parents=True, exist_ok=True)
    profile = dict(driver="GTiff", width=width, height=height, count=1, dtype="float32",
                   crs="EPSG:4326", transform=from_origin(-180.0, a.north, RES, RES),
                   nodata=NODATA, tiled=True, blockxsize=512, blockysize=512,
                   compress="deflate", predictor=3, zlevel=6, BIGTIFF="IF_SAFER")
    t0 = time.time()
    total = 0.0
    with rasterio.open(a.out_tif, "w", **profile) as dst:
        for r0 in range(0, height, a.band_rows):
            r1 = min(height, r0 + a.band_rows)
            acc = np.zeros((r1 - r0, width), dtype="float64")
            cov = np.zeros((r1 - r0, width), dtype=bool)
            for m in meta:
                fr0, fr1 = m["row0"], m["row0"] + m["h"]
                if fr1 <= r0 or fr0 >= r1:
                    continue
                lo, hi = max(r0, fr0), min(r1, fr1)
                with rasterio.open(m["path"]) as s:
                    arr = s.read(1, window=Window(0, lo - fr0, m["w"], hi - lo)).astype("float64")
                valid = np.isfinite(arr)
                if m["nodata"] is not None:
                    valid &= arr != m["nodata"]
                vals = np.where(valid, arr, 0.0)
                name = m["path"].name
                sums[name] += vals.sum()
                negs[name] += vals[vals < 0].sum()
                ncell[name] += int(valid.sum())
                # Place into the band, splitting at the antimeridian if needed.
                c0, c1 = m["col0"], m["col0"] + m["w"]
                segs = []
                if c0 < 0:
                    segs.append((0, -c0, width + c0, width))
                    segs.append((-c0, m["w"], 0, c1))
                    wrap[name] = True
                elif c1 > width:
                    segs.append((0, width - c0, c0, width))
                    segs.append((width - c0, m["w"], 0, c1 - width))
                    wrap[name] = True
                else:
                    segs.append((0, m["w"], c0, c1))
                for s0, s1, d0, d1 in segs:
                    acc[lo - r0:hi - r0, d0:d1] += vals[:, s0:s1]
                    cov[lo - r0:hi - r0, d0:d1] |= valid[:, s0:s1]
            total += acc[cov].sum()
            out = np.where(cov, acc, NODATA).astype("float32")
            dst.write(out, 1, window=Window(0, r0, width, r1 - r0))
            print(f"  rows {r0}-{r1}  running total {total:,.0f}  [{time.time() - t0:.0f}s]", flush=True)

    tot = pd.DataFrame({
        "file": list(sums),
        "iso3": [n[:3].upper() for n in sums],
        "raster_sum": [sums[n] for n in sums],
        "negative_sum": [negs[n] for n in sums],
        "valid_cells": [ncell[n] for n in sums],
        "crosses_antimeridian": [wrap[n] for n in sums],
    }).sort_values("iso3")
    a.out_totals.parent.mkdir(parents=True, exist_ok=True)
    tot.to_parquet(a.out_totals, index=False)
    print(f"sum of country files: {tot['raster_sum'].sum():,.0f}; mosaic total: {total:,.0f}")
    print(f"wrote {a.out_tif} and {a.out_totals} [{time.time() - t0:.0f}s]")


if __name__ == "__main__":
    main()
