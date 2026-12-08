"""Download WorldPop Global2 per-country rasters in parallel and write a manifest.

Why: data.worldpop.org ignores HTTP Range requests (it answers 200 with the full
body) and each connection is slow (~20-35 KB/s from here), so a single
multi-hundred-MB global mosaic cannot be resumed or split. The same data are
published per country; fetching those concurrently is ~N times faster, and each
file's sum is that country's total.

The URL template uses {ISO} (upper) and {iso} (lower), e.g.
  https://data.worldpop.org/GIS/Population/Global_2015_2030/R2024B/2025/{ISO}/v1/1km_ua/unconstrained/{iso}_pop_2025_UC_1km_R2024B_UA_v1.tif

Country codes come from the year directory listing (--listing-url) or a file.
Existing files whose size matches the server's Content-Length are skipped.
Writes <outdir>/manifest.csv (iso3, url, file, bytes, sha256, status).

Usage
  python -I pipeline/scripts/worldpop_country_download.py \
      --template '<url with {ISO} and {iso}>' \
      --listing-url https://data.worldpop.org/GIS/Population/Global_2015_2030/R2024B/2025/ \
      --outdir data/raw/worldpop/R2024B_2025_UC_UA_1km --workers 8
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

UA = "watershed-voting-research/0.1"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def list_isos(url: str) -> list[str]:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=120)
    r.raise_for_status()
    return sorted(set(re.findall(r'href="([A-Z]{3})/"', r.text)))


def fetch(iso: str, template: str, outdir: Path, tries: int = 8) -> dict:
    url = template.replace("{ISO}", iso).replace("{iso}", iso.lower())
    out = outdir / url.rsplit("/", 1)[-1]
    last = ""
    for attempt in range(tries):
        try:
            with requests.get(url, headers={"User-Agent": UA}, stream=True, timeout=(60, 180)) as r:
                if r.status_code == 404:
                    return {"iso3": iso, "url": url, "file": "", "bytes": 0, "sha256": "", "status": "404"}
                r.raise_for_status()
                clen = int(r.headers.get("Content-Length", -1))
                if out.exists() and clen > 0 and out.stat().st_size == clen:
                    return {"iso3": iso, "url": url, "file": out.name, "bytes": clen,
                            "sha256": sha256(out), "status": "exists"}
                tmp = out.with_suffix(out.suffix + ".tmp")
                n = 0
                with open(tmp, "wb") as f:
                    for block in r.iter_content(256 * 1024):
                        f.write(block)
                        n += len(block)
                if clen > 0 and n != clen:
                    raise IOError(f"short read {n}/{clen}")
                tmp.replace(out)
                return {"iso3": iso, "url": url, "file": out.name, "bytes": n,
                        "sha256": sha256(out), "status": "ok"}
        except Exception as e:  # noqa: BLE001
            last = repr(e)
            time.sleep(min(60, 5 * (attempt + 1)))
    return {"iso3": iso, "url": url, "file": "", "bytes": 0, "sha256": "", "status": f"failed: {last}"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", required=True)
    ap.add_argument("--outdir", required=True, type=Path)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--listing-url")
    g.add_argument("--isos-file", type=Path)
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    a.outdir.mkdir(parents=True, exist_ok=True)
    isos = list_isos(a.listing_url) if a.listing_url else a.isos_file.read_text().split()
    print(f"{len(isos)} country codes; fetching with {a.workers} workers", flush=True)
    rows = []
    t0 = time.time()
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(fetch, iso, a.template, a.outdir): iso for iso in isos}
        for i, f in enumerate(as_completed(futs), 1):
            row = f.result()
            rows.append(row)
            if i % 20 == 0 or not row["status"] in ("ok", "exists"):
                got = sum(r["bytes"] for r in rows)
                print(f"  {i}/{len(isos)} {row['iso3']} {row['status']}  "
                      f"{got / 1e6:.0f} MB, {got / max(1, time.time() - t0) / 1024:.0f} KB/s", flush=True)
    rows.sort(key=lambda r: r["iso3"])
    with open(a.outdir / "manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["iso3", "url", "file", "bytes", "sha256", "status"])
        w.writeheader()
        w.writerows(rows)
    ok = [r for r in rows if r["status"] in ("ok", "exists")]
    bad = [r for r in rows if r not in ok]
    print(f"DONE {len(ok)} files, {sum(r['bytes'] for r in ok) / 1e6:.1f} MB; "
          f"{len(bad)} not fetched: {[(r['iso3'], r['status'][:40]) for r in bad]}  "
          f"[{time.time() - t0:.0f}s]", flush=True)


if __name__ == "__main__":
    main()
