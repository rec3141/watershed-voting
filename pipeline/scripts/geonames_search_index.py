"""Build compact static type-ahead indexes from a GeoNames cities dump and report their sizes.

The site can ship one of these files as an offline / no-third-party place-name search:
the browser downloads it once (gzip/brotli over HTTP), then prefix-matches locally.

Input: cities500.zip / cities1000.zip (or the extracted .txt) from
https://download.geonames.org/export/dump/ (CC BY 4.0, attribution "GeoNames").
Optional: admin1CodesASCII.txt (for "Springfield, Illinois"-style disambiguation).

Outputs in --out-dir, per population threshold N:
  places-p<N>.simple.tsv   one place per line, sorted by population (descending):
                           name, ascii-if-different, CC, admin1, lat, lon, population
  places-p<N>.tsv          compact format (recommended, ~40% smaller gzipped):
                           "#CC" header line starts each country; then one line per place:
                           name, ascii-if-different, admin1, dlat, dlon, pop, alts
                           dlat/dlon = integer delta of round(coord * 10**decimals) from the
                           previous line in the same country (first line: from 0);
                           pop = 2 significant figures, e.g. "14e5" (JS Number("14e5") works);
                           alts = up to --max-alt Latin-script alternate names joined by "|",
                           only for places with population >= --alt-min-pop (else empty).
                           Places are sorted by country, admin1, lat, lon; re-sort by
                           population in the browser after decoding.
  admin1.tsv               "CC.code<TAB>name" lookup shared by all thresholds (if --admin1 given)
Country names are not stored: browsers provide them via Intl.DisplayNames from the ISO code.

Usage:
  uv run --project pipeline [--with brotli] python -I pipeline/scripts/geonames_search_index.py \
      --cities data/raw/geonames/cities500.zip --out-dir <dir> \
      [--admin1 path/to/admin1CodesASCII.txt] [--thresholds 1000 5000 15000] \
      [--decimals 2] [--max-alt 100] [--alt-min-pop 100000]
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import math
import sys
import unicodedata
import zipfile
from pathlib import Path

COLS = [
    "geonameid", "name", "asciiname", "alternatenames", "latitude", "longitude",
    "feature_class", "feature_code", "country_code", "cc2", "admin1", "admin2",
    "admin3", "admin4", "population", "elevation", "dem", "timezone", "moddate",
]


def open_cities(path: Path) -> io.TextIOBase:
    if path.suffix == ".zip":
        zf = zipfile.ZipFile(path)
        txt = [n for n in zf.namelist() if n.endswith(".txt")]
        if len(txt) != 1:
            sys.exit(f"expected exactly one .txt in {path}, found {txt}")
        return io.TextIOWrapper(zf.open(txt[0]), encoding="utf-8", newline="")
    return open(path, encoding="utf-8", newline="")


def is_latin(s: str) -> bool:
    return all(not ch.isalpha() or unicodedata.name(ch, "").startswith("LATIN") for ch in s)


def fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).casefold()


def clean(s: str) -> str:
    return s.replace("\t", " ").replace("|", "/").replace("\n", " ")


def read_rows(path: Path) -> list[dict]:
    rows = []
    with open_cities(path) as fh:
        for rec in csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(rec) != len(COLS):
                continue
            r = dict(zip(COLS, rec))
            r["population"] = int(r["population"] or 0)
            r["lat"], r["lon"] = float(r["latitude"]), float(r["longitude"])
            r["ascii_out"] = "" if fold(r["name"]) == fold(r["asciiname"]) else r["asciiname"]
            rows.append(r)
    return rows


def alt_names(r: dict, max_alt: int) -> list[str]:
    seen = {fold(r["name"]), fold(r["asciiname"])}
    out = []
    for a in r["alternatenames"].split(","):
        a = a.strip()
        # skip codes (IATA "BOM", all caps), digits, apostrophe transliterations, very long forms
        if (not a or len(a) > 30 or not is_latin(a) or a.isupper()
                or any(ch.isdigit() for ch in a) or "'" in a or "\u2019" in a):
            continue
        k = fold(a)
        if k in seen:
            continue
        seen.add(k)
        out.append(clean(a))
        if len(out) >= max_alt:
            break
    return out


def sig2(p: int) -> str:
    if p < 100:
        return str(p)
    e = int(math.log10(p)) - 1
    m = round(p / 10**e)
    if m == 100:  # e.g. 99_960 rounds up to 100e3
        m, e = 10, e + 1
    return f"{m}e{e}"


def simple_lines(sel: list[dict], decimals: int) -> list[str]:
    out = []
    for r in sorted(sel, key=lambda r: -r["population"]):
        out.append("\t".join([
            clean(r["name"]), clean(r["ascii_out"]), r["country_code"], r["admin1"],
            f"{r['lat']:.{decimals}f}", f"{r['lon']:.{decimals}f}", str(r["population"]),
        ]))
    return out


def compact_lines(sel: list[dict], decimals: int, max_alt: int, alt_min_pop: int) -> list[str]:
    scale = 10**decimals
    out, cur, plat, plon = [], None, 0, 0
    for r in sorted(sel, key=lambda r: (r["country_code"], r["admin1"], r["lat"], r["lon"])):
        if r["country_code"] != cur:
            cur, plat, plon = r["country_code"], 0, 0
            out.append("#" + cur)
        la, lo = round(r["lat"] * scale), round(r["lon"] * scale)
        alts = alt_names(r, max_alt) if max_alt and r["population"] >= alt_min_pop else []
        fields = [clean(r["name"]), clean(r["ascii_out"]), r["admin1"], str(la - plat), str(lo - plon),
                  sig2(r["population"]), "|".join(alts)]
        out.append("\t".join(fields).rstrip("\t"))
        plat, plon = la, lo
    return out


def sizes(data: bytes) -> tuple[int, int, int | None]:
    gz = len(gzip.compress(data, compresslevel=9, mtime=0))
    try:
        import brotli  # optional: uv run --with brotli ...
        br = len(brotli.compress(data, quality=11))
    except ImportError:
        br = None
    return len(data), gz, br


def kb(n: int | None) -> str:
    return "n/a" if n is None else f"{n / 1024:,.0f} KB"


def write(path: Path, lines: list[str]) -> tuple[int, int, int | None]:
    data = ("\n".join(lines) + "\n").encode("utf-8")
    path.write_bytes(data)
    return sizes(data)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cities", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--admin1", type=Path)
    ap.add_argument("--thresholds", type=int, nargs="+", default=[1000, 5000, 15000])
    ap.add_argument("--decimals", type=int, default=2, help="lat/lon decimals (2 = ~1 km, 3 = ~110 m)")
    ap.add_argument("--max-alt", type=int, default=100, help="max alternate names per place (0 = none)")
    ap.add_argument("--alt-min-pop", type=int, default=100_000, help="only places this big get alternate names")
    args = ap.parse_args()

    rows = read_rows(args.cities)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    print(f"read {len(rows):,} rows from {args.cities}")
    print("| min population | places | format | raw | gzip -9 | brotli 11 |\n|---|---|---|---|---|---|")
    for t in sorted(args.thresholds):
        sel = [r for r in rows if r["population"] >= t]
        variants = [
            ("simple, no alt names", f"places-p{t}.simple.tsv", simple_lines(sel, args.decimals)),
            ("compact, no alt names", f"places-p{t}.noalt.tsv", compact_lines(sel, args.decimals, 0, 0)),
            (f"compact, alt names for pop >= {args.alt_min_pop:,}", f"places-p{t}.tsv",
             compact_lines(sel, args.decimals, args.max_alt, args.alt_min_pop)),
        ]
        for label, fname, lines in variants:
            raw, gz, br = write(args.out_dir / fname, lines)
            print(f"| {t:,} | {len(sel):,} | {label} | {kb(raw)} | {kb(gz)} | {kb(br)} |")

    if args.admin1:
        out = []
        with open(args.admin1, encoding="utf-8", newline="") as fh:
            for rec in csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
                if len(rec) >= 2:
                    out.append(f"{rec[0]}\t{clean(rec[1])}")
        raw, gz, br = write(args.out_dir / "admin1.tsv", out)
        print(f"| admin1 lookup | {len(out):,} | shared | {kb(raw)} | {kb(gz)} | {kb(br)} |")


if __name__ == "__main__":
    main()
