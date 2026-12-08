"""Download BasinATLAS v1.0 (and docs) from figshare with parallel range requests.

figshare's ndownloader redirects to a Cloudflare R2 signed URL (valid ~10 s)
and each connection is throttled to ~150 KB/s, so a single curl stream takes
~5 h for the 2.7 GB geodatabase. Note: https://figshare.com/ndownloader/...
(the link on hydrosheds.org) answers HTTP 202 with an empty body to scripted
clients; https://ndownloader.figshare.com/files/<id> works.

This splits the file into fixed-size chunks, fetches them over several
connections (re-resolving the redirect on every attempt), stores each chunk
as <out>.parts/NNNNN, resumes partial chunks, concatenates, and verifies the
MD5 that the figshare API publishes.

Usage:
  python -I basinatlas_download.py <outdir> [--workers 12] [--chunk-mb 64] [--shp]

Default fetches BasinATLAS_Data_v10.gdb.zip + TechDoc + Catalog. --shp also
fetches the (larger, 4.3 GB) shapefile package.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import queue
import sys
import threading
import time
from pathlib import Path

import requests

UA = "watershed-voting-research/0.1"
ARTICLE_API = "https://api.figshare.com/v2/articles/9890531"  # HydroATLAS v1.0
WANT = {"BasinATLAS_Data_v10.gdb.zip", "HydroATLAS_TechDoc_v10.pdf", "BasinATLAS_Catalog_v10.pdf"}
SHP = "BasinATLAS_Data_v10_shp.zip"
EXTRA = {  # newer TechDoc revision only on hydrosheds.org (no MD5 published)
    "HydroATLAS_TechDoc_v10_1.pdf": "https://data.hydrosheds.org/file/technical-documentation/HydroATLAS_TechDoc_v10_1.pdf",
}


def fetch_chunk(url: str, path: Path, start: int, end: int, stats: dict, lock: threading.Lock) -> None:
    want = end - start + 1
    for attempt in range(1, 31):
        have = path.stat().st_size if path.exists() else 0
        if have == want:
            return
        if have > want:
            path.unlink()
            have = 0
        try:
            r = requests.get(url, headers={"User-Agent": UA, "Range": f"bytes={start + have}-{end}"},
                             stream=True, timeout=(30, 120), allow_redirects=True)
            if r.status_code != 206:
                raise IOError(f"HTTP {r.status_code} for range")
            with open(path, "ab") as f:
                for block in r.iter_content(1 << 16):
                    f.write(block)
                    with lock:
                        stats["bytes"] += len(block)
            r.close()
        except Exception as e:  # noqa: BLE001 - retry anything
            print(f"  chunk {path.name} attempt {attempt}: {e}", file=sys.stderr, flush=True)
            time.sleep(min(60, 5 * attempt))
    raise SystemExit(f"chunk {path.name} failed after retries")


def download(url: str, out: Path, size: int, md5: str | None, workers: int, chunk_mb: int) -> None:
    if out.exists() and out.stat().st_size == size:
        print(f"{out.name}: already complete", flush=True)
        return
    chunk = chunk_mb << 20
    parts = out.with_name(out.name + ".parts")
    parts.mkdir(parents=True, exist_ok=True)
    ranges = [(i, s, min(s + chunk, size) - 1) for i, s in enumerate(range(0, size, chunk))]
    q: queue.Queue = queue.Queue()
    for r in ranges:
        q.put(r)
    stats, lock = {"bytes": 0}, threading.Lock()

    def worker() -> None:
        while True:
            try:
                i, s, e = q.get_nowait()
            except queue.Empty:
                return
            fetch_chunk(url, parts / f"{i:05d}", s, e, stats, lock)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(workers)]
    t0 = time.time()
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        time.sleep(30)
        print(f"  {out.name}: {stats['bytes'] >> 20} MiB new, {stats['bytes'] / max(1, time.time() - t0) / 1e6:.2f} MB/s", flush=True)
    h = hashlib.md5()
    tmp = out.with_name(out.name + ".tmp")
    with open(tmp, "wb") as fo:
        for i, _, _ in ranges:
            with open(parts / f"{i:05d}", "rb") as fi:
                while block := fi.read(1 << 22):
                    fo.write(block)
                    h.update(block)
    if tmp.stat().st_size != size:
        raise SystemExit(f"{out.name}: size {tmp.stat().st_size} != {size}")
    if md5 and h.hexdigest() != md5:
        raise SystemExit(f"{out.name}: MD5 {h.hexdigest()} != {md5}")
    os.replace(tmp, out)
    for i, _, _ in ranges:
        (parts / f"{i:05d}").unlink()
    parts.rmdir()
    print(f"{out.name}: OK md5 {h.hexdigest()}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--chunk-mb", type=int, default=64)
    ap.add_argument("--shp", action="store_true")
    a = ap.parse_args()
    a.outdir.mkdir(parents=True, exist_ok=True)
    meta = requests.get(ARTICLE_API, headers={"User-Agent": UA}, timeout=60).json()
    want = WANT | ({SHP} if a.shp else set())
    for f in meta["files"]:
        if f["name"] in want:
            url = f"https://ndownloader.figshare.com/files/{f['id']}"
            download(url, a.outdir / f["name"], f["size"], f.get("computed_md5"), a.workers, a.chunk_mb)
    for name, url in EXTRA.items():
        out = a.outdir / name
        if not out.exists():
            r = requests.get(url, headers={"User-Agent": UA}, timeout=120)
            r.raise_for_status()
            out.write_bytes(r.content)
            print(f"{name}: {len(r.content)} bytes", flush=True)


if __name__ == "__main__":
    main()
