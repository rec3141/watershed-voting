"""Sanity-check GHS-POP rasters: metadata, global totals and city-scale sums.

Usage (from repo root):
  uv run --project pipeline python -I pipeline/scripts/check_ghs_pop.py \
      data/raw/ghs_pop/GHS_POP_E20{20,25,30}_GLOBE_R2023A_4326_30ss_V1_0.tif \
      [--smod data/raw/ghs_smod/GHS_SMOD_E2025_GLOBE_R2023A_4326_30ss_V2_0.tif] \
      [--remote-3ss https://jrc-ghsl.s3.eu-central-1.amazonaws.com/ghs-pop/r2023a/4326/3asec/2025/GHS_POP_E2025_GLOBE_R2023A_4326_3ss_V1_0.tif]

Prints, per raster: CRS, pixel size, dtype, declared nodata, value range,
counts of very dense cells and the densest cell, global population total
(negative / nodata cells counted as 0), population in columns centred beyond
+-180 deg, and the population within 30 km of a few reference cities, both as
a lat/lon bounding box (+-30 km) and as a true 30 km great-circle disc (cells
whose centre lies within 30 km). City sums need a geographic CRS.

With --smod, also population by Degree-of-Urbanisation class, using the
population raster of the same epoch (grids must be identical). With
--remote-3ss, reads only the city windows of the 3 arcsec COG over HTTP range
requests (no full download) and prints the same city sums for comparison.
With --spikes, lists isolated implausibly dense cells (likely artefacts).
"""

from __future__ import annotations

import argparse
import math
import re
import sys

import numpy as np
import rasterio
from rasterio.env import Env
from rasterio.windows import Window, from_bounds

UA = "watershed-voting-research/0.1"
R_EARTH_KM = 6371.0088

CITIES = {
    # name: (lat, lon) of a conventional city centre
    "Tokyo": (35.6812, 139.7671),  # Tokyo Station
    "Lagos": (6.4550, 3.3841),  # Lagos Island
    "Dhaka": (23.8103, 90.4125),
    "Mexico City": (19.4326, -99.1332),  # Zocalo
    "Winnipeg": (49.8951, -97.1384),  # The Forks
}

SMOD_CLASSES = {
    30: "Urban centre",
    23: "Dense urban cluster",
    22: "Semi-dense urban cluster",
    21: "Suburban / peri-urban",
    13: "Rural cluster",
    12: "Low density rural",
    11: "Very low density rural",
    10: "Water",
}


def describe(ds) -> None:
    t = ds.transform
    print(f"  CRS          : {ds.crs}")
    print(f"  size (WxH)   : {ds.width} x {ds.height}")
    if ds.crs.is_geographic:
        print(f"  pixel size   : {t.a!r} x {t.e!r} deg  (= {t.a * 3600:.6f} arcsec)")
    else:
        print(f"  pixel size   : {t.a!r} x {t.e!r} {ds.crs.linear_units}")
    print(f"  origin       : ({t.c!r}, {t.f!r})")
    print(f"  bounds       : {tuple(round(b, 6) for b in ds.bounds)}")
    print(f"  dtype        : {ds.dtypes[0]}   declared nodata: {ds.nodata}")
    print(f"  block shape  : {ds.block_shapes[0]}  overviews: {ds.overviews(1)}  "
          f"compress: {ds.compression}  layout: {ds.tags(ns='IMAGE_STRUCTURE').get('LAYOUT')}")


def clean(a: np.ndarray, nodata) -> np.ndarray:
    a = a.astype(np.float64, copy=False)
    bad = ~np.isfinite(a) | (a < 0)
    if nodata is not None:
        bad |= a == nodata
    return np.where(bad, 0.0, a)


def global_stats(ds, strip_rows: int = 1024) -> dict:
    total = 0.0
    outside = 0.0  # population in columns whose centre lies outside [-180, 180]
    n_neg = n_nan = n_pos = 0
    vmin, vmax = math.inf, -math.inf
    neg_values = set()
    thresholds = (1_000, 10_000, 50_000)
    n_over = dict.fromkeys(thresholds, 0)
    max_at = (math.nan, math.nan)
    t = ds.transform
    xc = t.c + (np.arange(ds.width) + 0.5) * t.a
    out_cols = ((xc < -180) | (xc > 180)) if ds.crs.is_geographic else np.zeros(ds.width, bool)
    for r0 in range(0, ds.height, strip_rows):
        h = min(strip_rows, ds.height - r0)
        a = ds.read(1, window=Window(0, r0, ds.width, h))
        fin = np.isfinite(a)
        n_nan += int((~fin).sum())
        if fin.any():
            vmin = min(vmin, float(a[fin].min()))
            amax = float(a[fin].max())
            if amax > vmax:
                vmax = amax
                rr, cc = np.unravel_index(np.nanargmax(np.where(fin, a, -np.inf)), a.shape)
                max_at = (t.f + (r0 + rr + 0.5) * t.e, t.c + (cc + 0.5) * t.a)
        neg = fin & (a < 0)
        n_neg += int(neg.sum())
        if neg.any() and len(neg_values) < 10:
            neg_values.update(np.unique(a[neg])[:10].tolist())
        c = clean(a, ds.nodata)
        n_pos += int((c > 0).sum())
        for k in thresholds:
            n_over[k] += int((c > k).sum())
        total += float(c.sum(dtype=np.float64))
        if out_cols.any():
            outside += float(c[:, out_cols].sum(dtype=np.float64))
    return dict(total=total, min=vmin, max=vmax, n_neg=n_neg, n_nan=n_nan,
                n_pos=n_pos, neg_values=sorted(neg_values)[:10],
                outside=outside, n_out_cols=int(out_cols.sum()),
                n_over=n_over, max_at=max_at)


def city_window(ds, lat: float, lon: float, km: float):
    dlat = km / 111.32
    dlon = km / (111.32 * math.cos(math.radians(lat)))
    w = from_bounds(lon - dlon, lat - dlat, lon + dlon, lat + dlat, ds.transform)
    w = w.round_offsets().round_lengths()
    return w


def city_sums(ds, lat: float, lon: float, km: float = 30.0) -> tuple[float, float]:
    """Return (bbox_sum, disc_sum) for a +-km box and a km-radius disc."""
    w = city_window(ds, lat, lon, km)
    a = clean(ds.read(1, window=w, boundless=True, fill_value=0), ds.nodata)
    t = ds.window_transform(w)
    cols = t.c + (np.arange(a.shape[1]) + 0.5) * t.a
    rows = t.f + (np.arange(a.shape[0]) + 0.5) * t.e
    lon_g, lat_g = np.meshgrid(np.radians(cols), np.radians(rows))
    la0, lo0 = math.radians(lat), math.radians(lon)
    hav = (np.sin((lat_g - la0) / 2) ** 2
           + math.cos(la0) * np.cos(lat_g) * np.sin((lon_g - lo0) / 2) ** 2)
    d = 2 * R_EARTH_KM * np.arcsin(np.sqrt(hav))
    return float(a.sum()), float(a[d <= km].sum())


def print_cities(ds, label: str) -> None:
    if not ds.crs.is_geographic:
        print("  (city sums are only computed for geographic-CRS rasters)")
        return
    print(f"  City sums ({label}); bbox = +-30 km box, disc = 30 km radius:")
    for name, (lat, lon) in CITIES.items():
        b, d = city_sums(ds, lat, lon)
        print(f"    {name:<12} bbox {b / 1e6:8.3f} M   disc {d / 1e6:8.3f} M")


def isolated_spikes(ds, thr: float = 50_000, med_max: float = 3_000, ratio: float = 10,
                    strip_rows: int = 1024, show: int = 12) -> None:
    """Flag cells > thr whose 5x5 neighbourhood median is < med_max and < value/ratio.

    These are typically census-unit totals that GHS-POP piled into a few
    built-up pixels (e.g. 286k people in one rural cell in Fars, Iran).
    """
    t = ds.transform
    hits = []
    for r0 in range(0, ds.height, strip_rows):
        h = min(strip_rows, ds.height - r0)
        top, bot = max(0, r0 - 2), min(ds.height, r0 + h + 2)
        a = clean(ds.read(1, window=Window(0, top, ds.width, bot - top)), ds.nodata)
        off = r0 - top
        for rr, cc in np.argwhere(a[off:off + h] > thr):
            r = rr + off
            if cc < 2 or cc > ds.width - 3 or r < 2 or r > a.shape[0] - 3:
                continue
            nb = np.delete(a[r - 2:r + 3, cc - 2:cc + 3].ravel(), 12)
            med = float(np.median(nb))
            v = float(a[r, cc])
            if med < med_max and v > ratio * max(med, 1.0):
                hits.append((v, med, t.f + (r0 + rr + 0.5) * t.e, t.c + (cc + 0.5) * t.a))
    hits.sort(reverse=True)
    tot = sum(h[0] for h in hits)
    print(f"  isolated spikes (> {thr:,.0f}, 5x5 neighbour median < {med_max:,.0f}): "
          f"{len(hits)} cells holding {tot / 1e6:.2f} M people")
    for v, med, lat, lon in hits[:show]:
        print(f"    {v:10,.0f}  neighbour median {med:7,.0f}  at {lat:8.4f}, {lon:9.4f}")


def smod_breakdown(pop_path: str, smod_path: str, strip_rows: int = 1024) -> None:
    with rasterio.open(pop_path) as p, rasterio.open(smod_path) as s:
        print(f"\nSMOD: {smod_path}")
        describe(s)
        same = (p.width, p.height) == (s.width, s.height) and p.transform.almost_equals(s.transform)
        print(f"  grid identical to {pop_path.split('/')[-1]}: {same}")
        if not same:
            print("  (skipping population-by-class: grids differ)")
            return
        pop_by = {}
        cells_by = {}
        for r0 in range(0, p.height, strip_rows):
            h = min(strip_rows, p.height - r0)
            win = Window(0, r0, p.width, h)
            a = clean(p.read(1, window=win), p.nodata)
            c = s.read(1, window=win)
            vals, inv = np.unique(c, return_inverse=True)
            sums = np.bincount(inv.ravel(), weights=a.ravel())
            cnts = np.bincount(inv.ravel())
            for v, sm, cn in zip(vals.tolist(), sums.tolist(), cnts.tolist()):
                pop_by[v] = pop_by.get(v, 0.0) + sm
                cells_by[v] = cells_by.get(v, 0) + cn
        tot = sum(pop_by.values())
        print(f"  population by SMOD class (total {tot / 1e9:.4f} B):")
        for v in sorted(pop_by, reverse=True):
            print(f"    {v:>5} {SMOD_CLASSES.get(v, '(other/nodata)'):<26} "
                  f"{pop_by[v] / 1e9:8.4f} B  {100 * pop_by[v] / tot:6.2f}%   cells {cells_by[v]:>12,}")
        urban = sum(pop_by.get(k, 0) for k in (30, 23, 22, 21))
        print(f"  urban (21-30) share {100 * urban / tot:.2f}%; "
              f"urban centres (30) share {100 * pop_by.get(30, 0) / tot:.2f}%")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rasters", nargs="+", help="GHS-POP GeoTIFFs (any epoch/resolution)")
    ap.add_argument("--smod", help="GHS-SMOD GeoTIFF; paired with the given population raster of the same epoch")
    ap.add_argument("--remote-3ss", help="URL of a 3 arcsec GHS-POP COG to sample city windows from")
    ap.add_argument("--skip-global", action="store_true", help="skip full-raster totals")
    ap.add_argument("--spikes", action="store_true",
                    help="list isolated implausibly dense cells (likely disaggregation artefacts)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(line_buffering=True)
    with Env(GDAL_HTTP_USERAGENT=UA, GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
             CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif", GDAL_HTTP_MAX_RETRY="5",
             GDAL_HTTP_RETRY_DELAY="5", GDAL_NUM_THREADS="ALL_CPUS"):
        return run(args)


def run(args) -> int:
    for path in args.rasters:
        print(f"\n=== {path}")
        with rasterio.open(path) as ds:
            describe(ds)
            if not args.skip_global:
                g = global_stats(ds)
                print(f"  value range  : {g['min']:.4f} .. {g['max']:.2f}  "
                      f"(negative cells: {g['n_neg']:,} values {g['neg_values']}; NaN cells: {g['n_nan']:,})")
                print(f"  populated cells (>0): {g['n_pos']:,}; "
                      + "; ".join(f">{k:,}: {v:,}" for k, v in g['n_over'].items()))
                yx = "lat, lon" if ds.crs.is_geographic else "y, x"
                print(f"  max cell     : {g['max']:,.1f} at {yx} {g['max_at'][0]:.4f}, {g['max_at'][1]:.4f}")
                print(f"  GLOBAL TOTAL : {g['total']:,.0f}  ({g['total'] / 1e9:.4f} billion)")
                print(f"  pop in {g['n_out_cols']} column(s) centred outside +-180: {g['outside']:,.0f}")
            print_cities(ds, "local file")
            if args.spikes and ds.crs.is_geographic:
                isolated_spikes(ds)

    if args.smod:
        # pair SMOD with the population raster of the same epoch and grid
        epoch = re.search(r"_E(\d{4})_", args.smod)
        same = [r for r in args.rasters
                if epoch and f"_E{epoch.group(1)}_" in r and "_4326_" in r] if "_4326_" in args.smod else []
        same = same or [r for r in args.rasters if epoch and f"_E{epoch.group(1)}_" in r]
        smod_breakdown((same or args.rasters)[0], args.smod)

    if args.remote_3ss:
        print(f"\n=== remote COG (window reads only): {args.remote_3ss}")
        with rasterio.open("/vsicurl/" + args.remote_3ss) as ds:
            describe(ds)
            print_cities(ds, "3 arcsec COG")
    return 0


if __name__ == "__main__":
    sys.exit(main())
