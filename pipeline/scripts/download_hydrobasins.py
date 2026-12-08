"""Download the 9 regional HydroBASINS v1c standard (no lakes) zips, levels 1-12.

Uses parallel HTTP range requests (the CDN throttles per connection) and resumes:
a partial file's existing prefix is kept, the rest is fetched in chunks written in
place; finished chunks are tracked in <file>.parts.json until the file is complete.
Afterwards prints size + sha256 per file. Sequential `curl -L -C -` works too.

Usage:
    uv run --project pipeline python -I pipeline/scripts/download_hydrobasins.py data/raw/hydrobasins \
        [--regions af,ar,...] [--workers 12]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

BASE = "https://data.hydrosheds.org/file/HydroBASINS/standard/"
REGIONS = ["af", "ar", "as", "au", "eu", "gr", "na", "sa", "si"]
UA = {"User-Agent": "watershed-voting-research/0.1"}
CHUNK = 16 * 1024 * 1024


def head_size(url: str) -> int:
    r = requests.head(url, headers=UA, allow_redirects=True, timeout=60)
    r.raise_for_status()
    return int(r.headers["content-length"])


def fetch_range(url: str, path: Path, start: int, end: int, lock: threading.Lock) -> int:
    """Fetch bytes [start, end] inclusive into path at offset start. Returns bytes written."""
    for attempt in range(8):
        try:
            hdr = dict(UA, Range=f"bytes={start}-{end}")
            with requests.get(url, headers=hdr, stream=True, timeout=120) as r:
                if r.status_code != 206:
                    raise IOError(f"expected 206, got {r.status_code}")
                buf = b"".join(r.iter_content(1 << 20))
            if len(buf) != end - start + 1:
                raise IOError(f"short read {len(buf)} != {end - start + 1}")
            fd = os.open(path, os.O_WRONLY)
            try:
                os.pwrite(fd, buf, start)
            finally:
                os.close(fd)
            return len(buf)
        except Exception as e:  # noqa: BLE001
            wait = 10 * (attempt + 1)
            print(f"  retry {path.name} [{start}-{end}] in {wait}s: {e}", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"failed {url} [{start}-{end}]")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--regions", default=",".join(REGIONS))
    ap.add_argument("--workers", type=int, default=12)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    jobs = []  # (url, path, start, end, state_path)
    states: dict[Path, dict] = {}
    for reg in args.regions.split(","):
        name = f"hybas_{reg}_lev01-12_v1c.zip"
        url, path = BASE + name, args.out_dir / name
        total = head_size(url)
        state_path = path.with_name(path.name + ".parts.json")
        if path.exists() and path.stat().st_size == total and not state_path.exists():
            print(f"{name}: complete ({total:,} bytes)")
            continue
        if state_path.exists():
            st = json.loads(state_path.read_text())
        else:
            have = path.stat().st_size if path.exists() else 0  # contiguous prefix from an earlier curl
            st = {"total": total, "prefix": have, "done": []}
            with open(path, "ab") as f:
                f.truncate(total)
            state_path.write_text(json.dumps(st))
        states[state_path] = st
        done = {tuple(x) for x in st["done"]}
        for s in range(st["prefix"], total, CHUNK):
            e = min(s + CHUNK, total) - 1
            if (s, e) not in done:
                jobs.append((url, path, s, e, state_path))
        print(f"{name}: {total:,} bytes, prefix {st['prefix']:,}, {sum(1 for j in jobs if j[1] == path)} chunks to fetch")

    t0, got = time.time(), 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(fetch_range, u, p, s, e, lock): (p, s, e, sp) for (u, p, s, e, sp) in jobs}
        for i, fut in enumerate(as_completed(futs), 1):
            p, s, e, sp = futs[fut]
            got += fut.result()
            with lock:
                states[sp]["done"].append([s, e])
                sp.write_text(json.dumps(states[sp]))
            if i % 10 == 0 or i == len(futs):
                print(f"  {i}/{len(futs)} chunks, {got / 1e6:,.0f} MB at {got / 1e6 / (time.time() - t0):.2f} MB/s", flush=True)

    for sp, st in states.items():
        need = {(s, min(s + CHUNK, st["total"]) - 1) for s in range(st["prefix"], st["total"], CHUNK)}
        if need <= {tuple(x) for x in st["done"]}:
            sp.unlink()
    for reg in args.regions.split(","):
        path = args.out_dir / f"hybas_{reg}_lev01-12_v1c.zip"
        print(f"{path.name}\t{path.stat().st_size}\t{sha256(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
