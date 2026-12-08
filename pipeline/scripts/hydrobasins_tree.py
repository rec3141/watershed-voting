"""Build the HydroBASINS parent/child tree across levels 1..12 and validate the
Pfafstetter digit-prefix nesting.

Reads the per-level GeoParquets written by merge_hydrobasins.py (attributes only)
and writes:
    <interim_dir>/tree.parquet            one row per basin per level
    <interim_dir>/nesting_report.json     validation statistics

Tree columns
    level, HYBAS_ID, PFAF_ID, parent_HYBAS_ID, parent_PFAF_ID, n_children,
    SUB_AREA, UP_AREA, NEXT_DOWN, COAST, ENDO, region,
    is_passthrough   this row is an identical copy of its parent (the parent has exactly
                     one child; from level 4 on HydroBASINS marks such a skipped
                     subdivision with a trailing 0 digit in PFAF_ID)
    first_level      coarsest level at which this exact basin appears (walks up the
                     pass-through chain; == level when not a pass-through)
    first_HYBAS_ID   HYBAS_ID of the basin at first_level (a stable key for the
                     de-duplicated basin)
    pfaf_n_pieces    number of features at this level sharing this PFAF_ID (2 where a
                     basin is cut by the antimeridian and stored in two regional files)

Parent rule: parent_PFAF_ID = PFAF_ID // 10, looked up among the PFAF_IDs of level L-1
(same region first; PFAF_ID alone if that is unambiguous).

Usage:
    uv run --project pipeline python -I pipeline/scripts/hydrobasins_tree.py data/interim/hydrobasins
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ATTRS = ["region", "level", "HYBAS_ID", "PFAF_ID", "NEXT_DOWN", "SUB_AREA", "UP_AREA", "COAST", "ENDO", "MAIN_BAS"]
REGION_CODE = {"af": 1, "eu": 2, "si": 3, "as": 4, "au": 5, "sa": 6, "na": 7, "ar": 8, "gr": 9}


def vc(s: pd.Series) -> dict[str, int]:
    return {str(k): int(v) for k, v in s.value_counts().sort_index().items()}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("interim_dir", type=Path)
    ap.add_argument("--area-rtol", type=float, default=1e-3, help="relative tolerance for area conservation")
    args = ap.parse_args()

    levels = {}
    for L in range(1, 13):
        df = pd.read_parquet(args.interim_dir / f"hybas_lev{L:02d}.parquet", columns=ATTRS)
        levels[L] = df
    report: dict = {"levels": {}, "transitions": {}}

    # ---- per-level checks -------------------------------------------------------------
    for L, df in levels.items():
        r: dict = {"n": int(len(df))}
        r["sub_area_sum_km2"] = float(df["SUB_AREA"].sum())
        r["sub_area_min_km2"] = float(df["SUB_AREA"].min())
        r["sub_area_median_km2"] = float(df["SUB_AREA"].median())
        r["sub_area_max_km2"] = float(df["SUB_AREA"].max())
        r["pfaf_dup"] = int(df["PFAF_ID"].duplicated().sum())
        dup = df.loc[df["PFAF_ID"].duplicated(keep=False)]
        r["pfaf_dup_region_combos"] = vc(dup.groupby("PFAF_ID")["region"].apply(lambda x: "+".join(sorted(x))))
        r["pfaf_dup_same_region"] = int(df.duplicated(["PFAF_ID", "region"]).sum())
        r["hybas_dup"] = int(df["HYBAS_ID"].duplicated().sum())
        ndig = df["PFAF_ID"].astype(str).str.len()
        r["pfaf_wrong_ndigits"] = int((ndig != L).sum())
        hid = df["HYBAS_ID"].astype(str)
        r["hybas_not_10_digits"] = int((hid.str.len() != 10).sum())
        r["hybas_region_digit_mismatch"] = int((hid.str[0].astype(int) != df["region"].map(REGION_CODE)).sum())
        r["hybas_level_digits_mismatch"] = int((hid.str[1:3].astype(int) != L).sum())
        r["hybas_side_digit_nonzero"] = int((df["HYBAS_ID"] % 10 != 0).sum())
        r["pfaf_first_digit_ne_region_code"] = int(
            (df["PFAF_ID"].astype(str).str[0].astype(int) != df["region"].map(REGION_CODE)).sum()
        )
        ids = set(df["HYBAS_ID"])
        nd = df.loc[df["NEXT_DOWN"] != 0]
        r["next_down_zero"] = int((df["NEXT_DOWN"] == 0).sum())
        r["next_down_dangling"] = int((~nd["NEXT_DOWN"].isin(ids)).sum())
        reg = dict(zip(df["HYBAS_ID"], df["region"]))
        r["next_down_cross_region"] = int((nd["NEXT_DOWN"].map(reg) != nd["region"]).sum())
        r["main_bas_cross_region"] = int((df["MAIN_BAS"].map(reg) != df["region"]).sum())
        r["last_digit_counts"] = vc(df["PFAF_ID"] % 10) if L > 1 else vc(df["PFAF_ID"])
        r["per_region"] = vc(df["region"])
        r["endo"] = vc(df["ENDO"])
        r["coast"] = vc(df["COAST"])
        report["levels"][L] = r

    # ---- parent links -------------------------------------------------------------------
    tree_parts = []
    for L in range(1, 13):
        df = levels[L].copy()
        if L == 1:
            df["parent_HYBAS_ID"] = pd.array([pd.NA] * len(df), dtype="Int64")
            df["parent_PFAF_ID"] = pd.array([pd.NA] * len(df), dtype="Int64")
        else:
            par = levels[L - 1][["PFAF_ID", "HYBAS_ID", "region", "SUB_AREA", "UP_AREA"]].rename(
                columns=lambda c: "p_" + c
            )
            df["parent_PFAF_ID"] = (df["PFAF_ID"] // 10).astype("Int64")
            # PFAF_ID is not globally unique: basins cut by the antimeridian are stored as
            # separate features (one per regional file, e.g. si + ar for Chukotka) that share
            # a PFAF_ID. Link to the parent piece in the same region first, then fall back to
            # a PFAF-only match when that is unambiguous.
            df = df.merge(par, how="left", left_on=["parent_PFAF_ID", "region"],
                          right_on=["p_PFAF_ID", "p_region"], validate="many_to_one")
            miss = df["p_HYBAS_ID"].isna()
            if miss.any():
                uniq = par.drop_duplicates("p_PFAF_ID", keep=False).set_index("p_PFAF_ID")
                for c in ["p_HYBAS_ID", "p_region", "p_SUB_AREA", "p_UP_AREA"]:
                    df.loc[miss, c] = df.loc[miss, "parent_PFAF_ID"].map(uniq[c])
                df.loc[miss & df["p_HYBAS_ID"].notna(), "p_PFAF_ID"] = df.loc[miss, "parent_PFAF_ID"]
                report.setdefault("cross_region_parent_links", {})[L] = int((miss & df["p_HYBAS_ID"].notna()).sum())
            df["parent_HYBAS_ID"] = df["p_HYBAS_ID"].astype("Int64")
        npieces = df.groupby("PFAF_ID")["HYBAS_ID"].transform("size")
        df["pfaf_n_pieces"] = npieces.astype("int8")
        tree_parts.append(df)

    # n_children / pass-through / transitions
    for i, L in enumerate(range(1, 13)):
        df = tree_parts[i]
        if L < 12:
            child = tree_parts[i + 1]
            cnt = child.groupby("parent_HYBAS_ID").size()
            df["n_children"] = df["HYBAS_ID"].map(cnt).fillna(0).astype("int16")
        else:
            df["n_children"] = np.int16(0)  # level 12 is the finest level distributed

    for i, L in enumerate(range(2, 13), start=1):
        parent = tree_parts[i - 1]
        child = tree_parts[i]
        nch_parent = dict(zip(parent["HYBAS_ID"], parent["n_children"]))
        child["p_n_children"] = child["parent_HYBAS_ID"].map(nch_parent)
        last = child["PFAF_ID"] % 10
        # "only" is decided per Pfafstetter unit (all pieces of a PFAF_ID together), so that
        # an antimeridian piece whose siblings sit in the other regional file is not
        # mistaken for a pass-through.
        kids_per_pfaf = child.groupby("parent_PFAF_ID")["PFAF_ID"].nunique()
        only = child["parent_PFAF_ID"].map(kids_per_pfaf).eq(1) & child["parent_HYBAS_ID"].notna()
        only = only.astype(bool)
        t_only_piece = (child["p_n_children"] == 1) & ~only
        same_area = np.isclose(child["SUB_AREA"], child["p_SUB_AREA"], rtol=1e-9, atol=1e-6)
        same_up = np.isclose(child["UP_AREA"], child["p_UP_AREA"], rtol=1e-9, atol=1e-6)
        same_suffix = (child["HYBAS_ID"] % 10_000_000) == (child["p_HYBAS_ID"] % 10_000_000)
        # pass-through = the parent's only child (identical basin repeated at this level).
        # From level 4 on HydroBASINS marks these with a trailing 0 digit; at 1->2 / 2->3
        # the manual coding can give a single child a non-zero digit (e.g. Greenland 9 -> 91).
        child["is_passthrough"] = only

        t: dict = {"parent_level": L - 1, "child_level": L}
        t["orphans_no_parent"] = int(child["parent_HYBAS_ID"].isna().sum())
        t["orphan_examples"] = child.loc[child["parent_HYBAS_ID"].isna(), "PFAF_ID"].head(10).tolist()
        t["child_parent_region_mismatch"] = int((child["region"] != child["p_region"]).sum())
        t["children_per_parent"] = vc(parent["n_children"])
        t["parents_with_gt9_children"] = int((parent["n_children"] > 9).sum())
        t["parents_childless"] = int((parent["n_children"] == 0).sum())
        t["childless_examples"] = parent.loc[parent["n_children"] == 0, "PFAF_ID"].head(10).tolist()
        t["passthrough"] = int(child["is_passthrough"].sum())
        t["passthrough_share_of_children"] = float(child["is_passthrough"].mean())
        t["passthrough_last_digit_zero"] = int((child["is_passthrough"] & (last == 0)).sum())
        t["passthrough_same_sub_area"] = int((child["is_passthrough"] & same_area).sum())
        t["passthrough_same_up_area"] = int((child["is_passthrough"] & same_up).sum())
        t["passthrough_same_hybas_suffix"] = int((child["is_passthrough"] & same_suffix).sum())
        t["single_child_nonzero_digit"] = int((only & (last != 0)).sum())
        t["single_child_nonzero_digit_examples"] = child.loc[only & (last != 0), "PFAF_ID"].head(10).tolist()
        t["zero_digit_with_siblings"] = int((~only & (last == 0)).sum())
        t["zero_digit_with_siblings_examples"] = child.loc[~only & (last == 0), "PFAF_ID"].head(10).tolist()
        t["single_child_within_region_piece_only"] = int(t_only_piece.sum())
        t["single_child_within_region_piece_only_examples"] = child.loc[t_only_piece, "PFAF_ID"].head(10).tolist()
        t["same_area_but_not_single_child"] = int((~only & same_area & child["parent_HYBAS_ID"].notna()).sum())
        # area conservation: sum(children SUB_AREA) == parent SUB_AREA
        s = child.groupby("parent_HYBAS_ID")["SUB_AREA"].sum()
        pa = parent.set_index("HYBAS_ID")["SUB_AREA"]
        has = pa.index.isin(s.index)
        rel = (s.reindex(pa.index[has]) - pa[has]).abs() / pa[has]
        t["area_conservation_max_rel_diff"] = float(rel.max())
        t["area_conservation_n_over_rtol"] = int((rel > args.area_rtol).sum())
        t["area_conservation_examples"] = [
            {"parent_PFAF_ID": int(parent.set_index("HYBAS_ID").loc[h, "PFAF_ID"]), "rel_diff": float(v)}
            for h, v in rel[rel > args.area_rtol].sort_values(ascending=False).head(10).items()
        ]
        # digit set completeness among non-pass-through families
        fam = child.loc[~child["is_passthrough"]].groupby("parent_HYBAS_ID")["PFAF_ID"].apply(
            lambda x: "".join(sorted(str(v % 10) for v in x))
        )
        t["digit_sets_top"] = {k: int(v) for k, v in fam.value_counts().head(12).items()}
        report["transitions"][f"{L - 1}->{L}"] = t

    tree_parts[0]["is_passthrough"] = False

    # first_level / first_HYBAS_ID along pass-through chains
    for i, L in enumerate(range(1, 13)):
        df = tree_parts[i]
        if L == 1:
            df["first_level"] = np.int8(1)
            df["first_HYBAS_ID"] = df["HYBAS_ID"]
        else:
            prev = tree_parts[i - 1].set_index("HYBAS_ID")
            pt = df["is_passthrough"].to_numpy()
            pfl = df["parent_HYBAS_ID"].map(prev["first_level"])
            pfid = df["parent_HYBAS_ID"].map(prev["first_HYBAS_ID"])
            df["first_level"] = np.where(pt, pfl, L).astype("int8")
            df["first_HYBAS_ID"] = np.where(pt, pfid, df["HYBAS_ID"]).astype("int64")

    cols = [
        "level", "HYBAS_ID", "PFAF_ID", "parent_HYBAS_ID", "parent_PFAF_ID", "n_children",
        "SUB_AREA", "UP_AREA", "NEXT_DOWN", "COAST", "ENDO", "region",
        "is_passthrough", "first_level", "first_HYBAS_ID", "pfaf_n_pieces",
    ]
    tree = pd.concat([d[cols] for d in tree_parts], ignore_index=True)
    tree["level"] = tree["level"].astype("int8")
    tree["is_passthrough"] = tree["is_passthrough"].astype(bool)
    out = args.interim_dir / "tree.parquet"
    tree.to_parquet(out, compression="zstd", index=False)

    # summary of unique (de-duplicated) basins
    report["unique_basins_total"] = int((~tree["is_passthrough"]).sum())
    report["rows_total"] = int(len(tree))
    report["unique_new_basins_per_level"] = {
        int(L): int(n) for L, n in tree.loc[~tree["is_passthrough"]].groupby("level").size().items()
    }
    (args.interim_dir / "nesting_report.json").write_text(json.dumps(report, indent=1, default=int))

    # ---- console summary ----------------------------------------------------------------
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB, {len(tree):,} rows)")
    print("lvl        n   pfaf_dup  wrong_ndig  nd_dangling  nd_xregion  sum_area_km2")
    for L, r in report["levels"].items():
        print(
            f"{L:3d} {r['n']:9,d} {r['pfaf_dup']:9d} {r['pfaf_wrong_ndigits']:10d} "
            f"{r['next_down_dangling']:11d} {r['next_down_cross_region']:10d} {r['sub_area_sum_km2']:14,.0f}"
        )
    print("\ntrans  orphans childless >9  passthru  pt_digit0  pt_same_area  pt_same_suffix  1child_nz  0dig_sib  area_bad  children/parent")
    for k, t in report["transitions"].items():
        print(
            f"{k:6s} {t['orphans_no_parent']:7d} {t['parents_childless']:9d} {t['parents_with_gt9_children']:3d} "
            f"{t["passthrough"]:9,d} {t["passthrough_last_digit_zero"]:10,d} {t["passthrough_same_sub_area"]:13,d} {t['passthrough_same_hybas_suffix']:15,d} "
            f"{t['single_child_nonzero_digit']:10d} {t['zero_digit_with_siblings']:9d} {t['area_conservation_n_over_rtol']:9d}  "
            f"{t['children_per_parent']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
