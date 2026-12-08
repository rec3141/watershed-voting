"""Build a country-level population table from UN World Population Prospects 2024 CSVs.

Output: one row per WPP "Country/Area" (237 rows, all with an ISO3 code; Kosovo
uses the non-ISO code XKX) plus one row for the World (iso3 = "WLD", loc_id 900).
Populations are converted from thousands to persons (float64).

Columns
  iso3, loc_id, name, loc_type ("country" | "world"),
  subregion, region            UN M49 geographic subregion / region names,
  notes                        WPP footnote text (e.g. what a country total excludes),
  pop_<year>                   Medium variant, total population as of 1 July,
  pop_jan1_<year>              Medium variant, total population as of 1 January
                               (only if --demographic-indicators is given),
  pop_<year>_low / _high       Low / High variant, 1 July (projection years only).

Usage
  python -I pipeline/scripts/un_wpp_country_pop.py \
      --total data/raw/un_wpp/WPP2024_TotalPopulationBySex.csv.gz \
      --notes data/raw/un_wpp/WPP2024_Locations_notes.csv \
      [--demographic-indicators data/raw/un_wpp/WPP2024_Demographic_Indicators_Medium.csv.gz] \
      --out data/interim/un_wpp/country_pop.parquet \
      [--years 2020 2025 2030]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

WORLD_LOCID = 900
COUNTRY_LOCTYPE = 4
SUBREGION_LOCTYPE = 3
REGION_LOCTYPE = 2


def read_wpp(path: Path, usecols: list[str]) -> pd.DataFrame:
    # WPP CSVs carry a UTF-8 BOM; pyarrow-free plain pandas read is fine (~720k rows).
    return pd.read_csv(path, encoding="utf-8-sig", usecols=usecols, low_memory=False)


def footnote_lookup(notes_path: Path | None) -> dict[str, str]:
    if notes_path is None:
        return {}
    notes = pd.read_csv(notes_path, encoding="utf-8-sig", dtype=str)
    return dict(zip(notes["Notes"].str.strip(), notes["Text"].str.strip()))


def expand_notes(raw: object, lookup: dict[str, str]) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    keys = [k.strip() for k in raw.replace(";", ",").split(",") if k.strip()]
    return " | ".join(f"[{k}] {lookup.get(k, '?')}" for k in keys)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--total", required=True, type=Path, help="WPP2024_TotalPopulationBySex.csv.gz")
    ap.add_argument("--notes", type=Path, default=None, help="WPP2024_Locations_notes.csv (optional)")
    ap.add_argument("--demographic-indicators", type=Path, default=None,
                    help="WPP2024_Demographic_Indicators_Medium.csv.gz (optional; adds 1 January totals)")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--years", type=int, nargs="+", default=[2020, 2025, 2030])
    args = ap.parse_args()

    cols = ["LocID", "Notes", "ISO3_code", "LocTypeID", "ParentID", "Location",
            "Variant", "Time", "PopTotal"]
    df = read_wpp(args.total, cols)

    # Location dimension (one row per LocID) from the Medium variant.
    loc = (df[df["Variant"] == "Medium"]
           .drop_duplicates("LocID")
           .set_index("LocID")[["Notes", "ISO3_code", "LocTypeID", "ParentID", "Location"]])

    countries = loc[loc["LocTypeID"] == COUNTRY_LOCTYPE].copy()
    if countries["ISO3_code"].isna().any():
        missing = countries[countries["ISO3_code"].isna()]["Location"].tolist()
        raise SystemExit(f"Countries without ISO3: {missing}")

    # Northern America countries point at ParentID 918 (the M49 subregion), which has
    # no row of its own in the CSV; its region (LocID 905) has the same name.
    missing_parents = {918: "Northern America"}

    def parent_name(locid: float, want_type: int) -> str | None:
        if pd.notna(locid) and int(locid) in missing_parents and int(locid) not in loc.index:
            return missing_parents[int(locid)]
        # Walk up ParentID until a location of the wanted type is found.
        seen = 0
        cur = locid
        while pd.notna(cur) and int(cur) in loc.index and seen < 10:
            row = loc.loc[int(cur)]
            if row["LocTypeID"] == want_type:
                return row["Location"]
            cur = row["ParentID"]
            seen += 1
        return None

    lookup = footnote_lookup(args.notes)
    out = pd.DataFrame({
        "iso3": countries["ISO3_code"].astype(str),
        "loc_id": countries.index.astype("int32"),
        "name": countries["Location"].astype(str),
        "loc_type": "country",
        "subregion": [parent_name(p, SUBREGION_LOCTYPE) for p in countries["ParentID"]],
        "region": [parent_name(p, REGION_LOCTYPE) for p in countries["ParentID"]],
        "notes": [expand_notes(n, lookup) for n in countries["Notes"]],
    })
    world = pd.DataFrame([{
        "iso3": "WLD", "loc_id": WORLD_LOCID, "name": loc.loc[WORLD_LOCID, "Location"],
        "loc_type": "world", "subregion": None, "region": None, "notes": None,
    }])
    out = pd.concat([out, world], ignore_index=True).set_index("loc_id")

    def add_variant(variant: str, suffix: str) -> None:
        sub = df[(df["Variant"] == variant) & (df["Time"].isin(args.years))]
        wide = sub.pivot_table(index="LocID", columns="Time", values="PopTotal", aggfunc="first")
        for y in args.years:
            if y in wide.columns:
                out[f"pop_{y}{suffix}"] = wide[y].reindex(out.index) * 1000.0

    add_variant("Medium", "")

    if args.demographic_indicators is not None:
        di = read_wpp(args.demographic_indicators, ["LocID", "Variant", "Time", "TPopulation1Jan"])
        di = di[(di["Variant"] == "Medium") & (di["Time"].isin(args.years))]
        wide = di.pivot_table(index="LocID", columns="Time", values="TPopulation1Jan", aggfunc="first")
        for y in args.years:
            if y in wide.columns:
                out[f"pop_jan1_{y}"] = wide[y].reindex(out.index) * 1000.0

    add_variant("Low", "_low")
    add_variant("High", "_high")
    # Low/High equal Medium in estimate years; drop columns that are entirely redundant.
    for y in args.years:
        for suf in ("_low", "_high"):
            c = f"pop_{y}{suf}"
            if c in out and (out[c] - out[f"pop_{y}"]).abs().max() < 1e-6:
                out = out.drop(columns=c)

    out = out.reset_index()
    first = ["iso3", "loc_id", "name", "loc_type", "subregion", "region"]
    pop_cols = sorted([c for c in out.columns if c.startswith("pop_")],
                      key=lambda c: (("_low" in c or "_high" in c), ("jan1" in c), c))
    out = out[first + pop_cols + ["notes"]].sort_values(["loc_type", "iso3"]).reset_index(drop=True)

    # Sanity check: countries sum to World (WPP is additive).
    for y in args.years:
        c = f"pop_{y}"
        csum = out.loc[out["loc_type"] == "country", c].sum()
        wval = out.loc[out["loc_type"] == "world", c].iloc[0]
        rel = abs(csum - wval) / wval
        print(f"{y}: world {wval:,.0f}  sum(countries) {csum:,.0f}  rel diff {rel:.2e}")
        if rel > 1e-6:
            raise SystemExit(f"Country sum does not match World for {y}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(args.out, index=False)
    print(f"wrote {args.out}  rows={len(out)}  cols={list(out.columns)}")


if __name__ == "__main__":
    main()
