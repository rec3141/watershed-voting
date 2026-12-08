"""Resumable parallel HTTP range downloader.

Some hosts (e.g. the jrc-ghsl S3 bucket in eu-central-1) throttle each TCP
connection to ~10 KB/s from here, so a single curl stream is hopeless for
multi-hundred-MB files. This splits the file into fixed-size chunks, fetches
them concurrently with Range requests, writes each at its offset into
<out>.part, and records finished chunks in <out>.part.done so an interrupted
run resumes. On completion it renames to <out> and prints size and sha256.

Usage:
  uv run --project pipeline python -I pipeline/scripts/parallel_download.py URL OUT [--workers 24] [--chunk-mb 4]
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

UA = "watershed-voting-research/0.1"
_local = threading.local()


def session() -> requests.Session:
    s = getattr(_local, "s", None)
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = UA
        _local.s = s
    return s


def remote_size(url: str) -> int:
    r = session().get(url, headers={"Range": "bytes=0-0"}, timeout=120)
    r.raise_for_status()
    cr = r.headers.get("Content-Range")
    if not cr:
        raise SystemExit(f"server does not support ranges (status {r.status_code})")
    return int(cr.split("/")[-1])


def fetch_chunk(url: str, fd: int, start: int, end: int, tries: int = 50) -> int:
    pos = start
    for attempt in range(tries):
        try:
            with session().get(url, headers={"Range": f"bytes={pos}-{end}"},
                               stream=True, timeout=(60, 120)) as r:
                if r.status_code != 206:
                    raise IOError(f"HTTP {r.status_code}")
                for block in r.iter_content(256 * 1024):
                    os.pwrite(fd, block, pos)
                    pos += len(block)
            if pos == end + 1:
                return end + 1 - start
            raise IOError(f"short read {pos}/{end + 1}")
        except Exception as e:  # noqa: BLE001
            time.sleep(min(60, 2 + 2 * attempt))
            last = e
    raise RuntimeError(f"chunk {start}-{end} failed: {last}")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--chunk-mb", type=float, default=4)
    a = ap.parse_args(argv)

    if os.path.exists(a.out):
        print(f"exists: {a.out} size={os.path.getsize(a.out)} sha256={sha256_file(a.out)}", flush=True)
        return 0
    size = remote_size(a.url)
    chunk = int(a.chunk_mb * 1024 * 1024)
    n = (size + chunk - 1) // chunk
    part, donefile = a.out + ".part", a.out + ".part.done"
    lockf = open(a.out + ".part.lock", "w")
    try:  # refuse to run two downloaders on the same output
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(f"LOCKED: another process is downloading {a.out}; skipping", flush=True)
        return 2
    done: set[int] = set()
    if os.path.exists(donefile):
        done = {int(x) for x in open(donefile).read().split()}
    fd = os.open(part, os.O_RDWR | os.O_CREAT, 0o644)
    os.ftruncate(fd, size)
    todo = [i for i in range(n) if i not in done]
    print(f"{os.path.basename(a.out)}: {size:,} B in {n} chunks; {len(todo)} to fetch "
          f"with {a.workers} workers", flush=True)
    lock = threading.Lock()
    got = 0
    t0 = last = time.time()
    with open(donefile, "a") as df, ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(fetch_chunk, a.url, fd, i * chunk, min(size, (i + 1) * chunk) - 1): i
                for i in todo}
        for f in as_completed(futs):
            i = futs[f]
            got += f.result()
            with lock:
                df.write(f"{i}\n")
                df.flush()
                done.add(i)
            now = time.time()
            if now - last > 60:
                last = now
                print(f"  {os.path.basename(a.out)}: {len(done)}/{n} chunks, "
                      f"{got / (now - t0) / 1024:.0f} KB/s", flush=True)
    os.fsync(fd)
    os.close(fd)
    if len(done) != n:
        raise SystemExit("incomplete")
    os.replace(part, a.out)
    os.remove(donefile)
    os.remove(a.out + ".part.lock")
    print(f"DONE {a.out} size={size} sha256={sha256_file(a.out)} "
          f"elapsed={time.time() - t0:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
