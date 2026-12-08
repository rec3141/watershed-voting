"""Fetch USGS stream-gauge metadata and water-year mean discharge, state by state.

Two public, no-key USGS services are used:
  1. USGS Water Data OGC API, monitoring-locations: every stream-type (ST) site
     in the state with drainage area (square miles) and HUC.
  2. USGS Water Data Statistics API (beta), observationIntervals: arithmetic mean
     of approved daily discharge per water year (interval_type=WY).

Raw responses are written untouched (gzip) under OUT_DIR/{sites,wy}/ so the
processing step (build_gauge_stations.py) can be rerun offline.

Usage:
  python -I fetch_usgs_gauges.py OUT_DIR [--workers 3] [--states 44,10]
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import gzip
import json
import sys
import time
from pathlib import Path

import requests

UA = {"User-Agent": "watershed-voting-research/0.1"}
ML_URL = "https://api.waterdata.usgs.gov/ogcapi/v0/collections/monitoring-locations/items"
STAT_URL = "https://api.waterdata.usgs.gov/statistics/v0/observationIntervals"

# State/territory FIPS -> USPS code (USPS code is only used in file names).
STATES = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT",
    "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL",
    "18": "IN", "19": "IA", "20": "KS", "21": "KY", "22": "LA", "23": "ME", "24": "MD",
    "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT", "31": "NE",
    "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND",
    "39": "OH", "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA", "54": "WV",
    "55": "WI", "56": "WY", "60": "AS", "66": "GU", "69": "MP", "72": "PR", "78": "VI",
}


def get(url: str, params, timeout: int = 600, tries: int = 6) -> requests.Response:
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
            if r.status_code == 200:
                return r
            if r.status_code in (404,) or (r.status_code == 400 and "No sites" in r.text):
                return r
            msg = f"HTTP {r.status_code}: {r.text[:200]}"
        except requests.RequestException as e:  # network hiccup
            msg = repr(e)
        wait = 15 * (i + 1)
        print(f"  retry {i + 1}/{tries} in {wait}s ({msg})", file=sys.stderr, flush=True)
        time.sleep(wait)
    raise RuntimeError(f"giving up on {url} {params}")


def fetch_sites(fips: str, usps: str, out: Path) -> str:
    """All stream-type monitoring locations in the state (OGC API), paginated."""
    done = out / "sites" / f"{fips}_{usps}.done"
    if done.exists():
        return f"{usps} sites: cached"
    url = ML_URL
    params = {
        "f": "json", "state_code": fips, "site_type_code": "ST", "limit": 10000,
        "skipGeometry": "true",
        "properties": "monitoring_location_name,drainage_area,contributing_drainage_area,"
                      "hydrologic_unit_code,state_code,country_code",
    }
    page, n = 0, 0
    while url:
        r = get(url, params)
        d = r.json() if r.status_code == 200 else {"features": [], "links": []}
        with gzip.open(out / "sites" / f"{fips}_{usps}_p{page:03d}.json.gz", "wt") as fh:
            json.dump(d, fh)
        n += len(d.get("features", []))
        nxt = [l["href"] for l in d.get("links", []) if l.get("rel") == "next"]
        url, params = (nxt[0], None) if nxt else (None, None)
        page += 1
    done.write_text(f"{n}\n")
    return f"{usps} sites: {n} ST locations in {page} pages"


def fetch_wy(fips: str, usps: str, out: Path, page_size: int = 500) -> str:
    done = out / "wy" / f"{fips}_{usps}.done"
    if done.exists():
        return f"{usps} wy: cached"
    params = {
        "state_code": f"US:{fips}", "parameter_code": "00060", "interval_type": "WY",
        "computation_type": "arithmetic_mean", "site_type_code": "ST",
        "page_size": page_size,
    }
    page, nfeat, token = 0, 0, None
    while True:
        dst = out / "wy" / f"{fips}_{usps}_p{page:03d}.json.gz"
        if dst.exists():  # resume
            d = json.loads(gzip.open(dst, "rt").read())
        else:
            p = dict(params)
            if token:
                p["next_token"] = token
            r = get(STAT_URL, p)
            if r.status_code != 200:
                d = {"features": [], "next": None, "_status": r.status_code}
            else:
                d = r.json()
            tmp = dst.with_suffix(".tmp")
            with gzip.open(tmp, "wt") as fh:
                json.dump(d, fh)
            tmp.rename(dst)
        nfeat += len(d.get("features", []))
        token = d.get("next")
        page += 1
        if not token:
            break
    done.write_text(f"{nfeat}\n")
    return f"{usps} wy: {nfeat} sites in {page} pages"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--states", default="", help="comma list of FIPS codes (default all)")
    a = ap.parse_args()
    (a.out_dir / "sites").mkdir(parents=True, exist_ok=True)
    (a.out_dir / "wy").mkdir(parents=True, exist_ok=True)
    states = {k: v for k, v in STATES.items() if not a.states or k in a.states.split(",")}

    for fips, usps in states.items():  # OGC API is quick; do it serially
        print(fetch_sites(fips, usps, a.out_dir), flush=True)

    # big states first so the pool finishes evenly
    order = sorted(states, key=lambda k: k not in ("06", "48", "53", "41", "08", "36", "42"))
    with cf.ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(fetch_wy, f, states[f], a.out_dir): f for f in order}
        for fu in cf.as_completed(futs):
            try:
                print(fu.result(), flush=True)
            except Exception as e:  # keep going; rerun resumes
                print(f"{states[futs[fu]]} wy FAILED: {e}", flush=True)


if __name__ == "__main__":
    main()
