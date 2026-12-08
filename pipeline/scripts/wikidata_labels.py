"""Fetch English labels + a few hydrology properties from Wikidata for QIDs.

Usage:
    uv run --project pipeline python -I pipeline/scripts/wikidata_labels.py \
        --out-raw data/raw/wikidata/ne_wikidata_raw.json \
        --out data/interim/wikidata/ne_wikidata.parquet \
        data/interim/natural_earth/ne_10m_rivers_all.parquet \
        data/interim/natural_earth/ne_10m_lakes_all.parquet \
        data/interim/natural_earth/ne_10m_geography_marine_polys.parquet \
        data/interim/natural_earth/ne_10m_geography_regions_polys.parquet

Collects every distinct `wikidataid` value in the input (Geo)Parquet files and
queries the public Wikidata Query Service (https://query.wikidata.org/sparql,
CC0 data, no login) in batches. Per QID it returns: English label, English
description, mouth (P403) QID+label, drainage basin (P4614) QID+label,
watershed area (P2053, km2), length (P2043, km). Raw SPARQL JSON responses are
saved for provenance.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import requests

ENDPOINT = "https://query.wikidata.org/sparql"
UA = "watershed-voting-research/0.1 (static watershed map; python-requests)"

QUERY = """
SELECT ?item ?label ?desc
       (SAMPLE(?m) AS ?mouth) (SAMPLE(?mL) AS ?mouthLabel)
       (SAMPLE(?b) AS ?basin) (SAMPLE(?bL) AS ?basinLabel)
       (MAX(?aKm2) AS ?areaKm2) (MAX(?lKm) AS ?lenKm)
WHERE {
  VALUES ?item { %s }
  OPTIONAL { ?item rdfs:label ?label FILTER(LANG(?label) = "en") }
  OPTIONAL { ?item schema:description ?desc FILTER(LANG(?desc) = "en") }
  OPTIONAL { ?item wdt:P403 ?m .
             OPTIONAL { ?m rdfs:label ?mL FILTER(LANG(?mL) = "en") } }
  OPTIONAL { ?item wdt:P4614 ?b .
             OPTIONAL { ?b rdfs:label ?bL FILTER(LANG(?bL) = "en") } }
  OPTIONAL { ?item p:P2053/psn:P2053/wikibase:quantityAmount ?aM2 .
             BIND(?aM2 / 1000000 AS ?aKm2) }
  OPTIONAL { ?item p:P2043/psn:P2043/wikibase:quantityAmount ?lM .
             BIND(?lM / 1000 AS ?lKm) }
}
GROUP BY ?item ?label ?desc
"""


def qids_from(paths: list[Path]) -> list[str]:
    ids: set[str] = set()
    for p in paths:
        cols = pq.read_schema(p).names
        if "wikidataid" not in cols:
            continue
        s = pq.read_table(p, columns=["wikidataid"]).column(0).to_pylist()
        ids.update(x.strip() for x in s if x and x.strip().startswith("Q"))
    return sorted(ids, key=lambda q: int(q[1:]))


def run(batch: list[str], session: requests.Session) -> dict:
    values = " ".join(f"wd:{q}" for q in batch)
    for attempt in range(6):
        try:
            r = session.post(
                ENDPOINT,
                data={"query": QUERY % values},
                headers={"Accept": "application/sparql-results+json", "User-Agent": UA},
                timeout=(15, 90),
            )
        except requests.RequestException as e:
            print(f"  {type(e).__name__}; retry in {10 * 2**attempt}s", flush=True)
            time.sleep(10 * 2**attempt)
            continue
        if r.status_code == 200:
            return r.json()
        wait = int(r.headers.get("Retry-After", 10 * 2**attempt))
        print(f"  HTTP {r.status_code}; retry in {wait}s", flush=True)
        time.sleep(wait)
    raise SystemExit("Wikidata query failed repeatedly")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+", type=Path)
    ap.add_argument("--out-raw", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--batch", type=int, default=100)
    args = ap.parse_args()

    qids = qids_from(args.inputs)
    print(f"{len(qids)} distinct QIDs")
    s = requests.Session()
    raw, rows = [], []
    for i in range(0, len(qids), args.batch):
        res = run(qids[i : i + args.batch], s)
        raw.append(res)
        for b in res["results"]["bindings"]:
            v = {k: b[k]["value"] for k in b}
            rows.append(
                {
                    "wikidataid": v["item"].rsplit("/", 1)[-1],
                    "wd_label_en": v.get("label"),
                    "wd_desc_en": v.get("desc"),
                    "wd_mouth": v.get("mouth", "").rsplit("/", 1)[-1] or None,
                    "wd_mouth_label": v.get("mouthLabel"),
                    "wd_basin": v.get("basin", "").rsplit("/", 1)[-1] or None,
                    "wd_basin_label": v.get("basinLabel"),
                    "wd_area_km2": float(v["areaKm2"]) if "areaKm2" in v else None,
                    "wd_length_km": float(v["lenKm"]) if "lenKm" in v else None,
                }
            )
        print(f"  {min(i + args.batch, len(qids))}/{len(qids)}", flush=True)
        time.sleep(1)
    args.out_raw.parent.mkdir(parents=True, exist_ok=True)
    args.out_raw.write_text(json.dumps(raw))
    df = pd.DataFrame(rows).drop_duplicates("wikidataid")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(args.out, index=False)
    print(f"{len(df)} rows -> {args.out}; with en label: {df.wd_label_en.notna().sum()}")


if __name__ == "__main__":
    main()
