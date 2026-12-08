"""Convert a GeoNames cities dump (cities500/cities1000/...) to GeoParquet.

Usage:
    uv run --project pipeline python -I pipeline/scripts/geonames_cities_to_parquet.py \
        --cities data/raw/geonames/cities500.zip \
        --admin1 data/raw/geonames/admin1CodesASCII.txt \
        --country-info data/raw/geonames/countryInfo.txt \
        --out data/interim/geonames/cities.parquet

Adds `admin1_name` (from admin1CodesASCII) and `country_name` (from countryInfo)
and a Point geometry (EPSG:4326). Rows are sorted by population, descending.
GeoNames data: CC BY 4.0, attribution "GeoNames" (https://www.geonames.org/).
"""

from __future__ import annotations

import argparse
import csv
import io
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd

COLS = [
    "geonameid", "name", "asciiname", "alternatenames", "latitude", "longitude",
    "feature_class", "feature_code", "country_code", "cc2", "admin1_code",
    "admin2_code", "admin3_code", "admin4_code", "population", "elevation", "dem",
    "timezone", "modification_date",
]
DTYPES = {
    "geonameid": "int64", "latitude": "float64", "longitude": "float64",
    "population": "int64", "dem": "int32",
}


def open_text(path: Path) -> io.TextIOBase:
    if path.suffix == ".zip":
        z = zipfile.ZipFile(path)
        txt = [n for n in z.namelist() if n.endswith(".txt") and "readme" not in n.lower()]
        if len(txt) != 1:
            raise SystemExit(f"expected one .txt in {path}, found {txt}")
        return io.TextIOWrapper(z.open(txt[0]), encoding="utf-8")
    return open(path, encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cities", type=Path, required=True)
    ap.add_argument("--admin1", type=Path)
    ap.add_argument("--country-info", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    with open_text(args.cities) as fh:
        df = pd.read_csv(
            fh, sep="\t", header=None, names=COLS, dtype=str, quoting=csv.QUOTE_NONE,
            keep_default_na=False, na_values=[""],
        )
    for c, t in DTYPES.items():
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(t)
    df["elevation"] = pd.to_numeric(df["elevation"], errors="coerce").astype("Int32")
    df["modification_date"] = pd.to_datetime(df["modification_date"], errors="coerce")

    if args.admin1:
        a1 = pd.read_csv(
            args.admin1, sep="\t", header=None, dtype=str, quoting=csv.QUOTE_NONE,
            names=["code", "admin1_name", "admin1_asciiname", "admin1_geonameid"],
            keep_default_na=False,
        )
        key = df["country_code"].fillna("") + "." + df["admin1_code"].fillna("")
        df["admin1_name"] = key.map(a1.set_index("code")["admin1_name"])

    if args.country_info:
        lines = [ln for ln in args.country_info.read_text(encoding="utf-8").splitlines()
                 if ln and not ln.startswith("#")]
        ci = pd.read_csv(io.StringIO("\n".join(lines)), sep="\t", header=None, dtype=str,
                         quoting=csv.QUOTE_NONE, keep_default_na=False)
        df["country_name"] = df["country_code"].map(ci.set_index(0)[4])

    df = df.sort_values("population", ascending=False, kind="stable").reset_index(drop=True)
    gdf = gpd.GeoDataFrame(
        df, geometry=gpd.points_from_xy(df["longitude"], df["latitude"]), crs=4326
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(args.out, compression="zstd", write_covering_bbox=True)
    print(f"{len(gdf):,} places -> {args.out}")
    print(gdf["feature_code"].value_counts().head(12).to_string())
    print("pop>=1000:", int((gdf.population >= 1000).sum()),
          " missing admin1_name:", int(gdf.get("admin1_name", pd.Series()).isna().sum()))


if __name__ == "__main__":
    main()
