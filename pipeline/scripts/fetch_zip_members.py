"""List or extract selected members of a remote ZIP using HTTP range requests.

Avoids downloading multi-GB archives (e.g. Caravan / GRDC-Caravan on Zenodo)
when only small members (attribute tables, shapefiles) are needed.

Usage:
  python -I fetch_zip_members.py URL --list [--grep attributes]
  python -I fetch_zip_members.py URL --out DIR --grep attributes/ [--grep shapefiles/]
"""

from __future__ import annotations

import argparse
import io
import sys
import zipfile
from pathlib import Path

import requests

UA = {"User-Agent": "watershed-voting-research/0.1"}


class HTTPRangeFile(io.RawIOBase):
    def __init__(self, url: str):
        self.url = url
        self.s = requests.Session()
        self.s.headers.update(UA)
        r = self.s.get(url, headers={"Range": "bytes=0-0"}, timeout=120, allow_redirects=True)
        if r.status_code != 206:
            raise RuntimeError(f"server does not support ranges: HTTP {r.status_code}")
        self.url = r.url
        self.size = int(r.headers["Content-Range"].split("/")[-1])
        self.pos = 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, off, whence=0):
        self.pos = {0: off, 1: self.pos + off, 2: self.size + off}[whence]
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        if n == 0 or self.pos >= self.size:
            return b""
        end = min(self.pos + n, self.size) - 1
        for attempt in range(6):
            try:
                r = self.s.get(self.url, headers={"Range": f"bytes={self.pos}-{end}"}, timeout=300)
                if r.status_code == 206:
                    break
            except requests.RequestException:
                pass
        else:
            raise RuntimeError("range read failed")
        self.pos += len(r.content)
        return r.content

    def readinto(self, b):
        data = self.read(len(b))
        b[: len(data)] = data
        return len(data)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--grep", action="append", default=[])
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    f = io.BufferedReader(HTTPRangeFile(a.url), buffer_size=1 << 20)
    z = zipfile.ZipFile(f)
    names = [i for i in z.infolist() if not a.grep or any(g in i.filename for g in a.grep)]
    if a.list or not a.out:
        for i in names:
            print(f"{i.file_size:>14} {i.filename}")
        print(f"{len(names)} members", file=sys.stderr)
        return
    for i in names:
        if i.is_dir():
            continue
        dst = a.out / i.filename
        if ".." in Path(i.filename).parts:
            raise ValueError(f"unsafe member path {i.filename}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() and dst.stat().st_size == i.file_size:
            continue
        with z.open(i) as src, open(dst, "wb") as out:
            out.write(src.read())
        print(f"{i.file_size:>14} {i.filename}", flush=True)


if __name__ == "__main__":
    main()
