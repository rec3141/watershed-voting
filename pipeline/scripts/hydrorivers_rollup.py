#!/usr/bin/env python
"""Roll HydroRIVERS discharge up from level-12 to HydroBASINS Pfafstetter levels 1-12.

Usage (from repo root):
  uv run --project pipeline python -I pipeline/scripts/hydrorivers_rollup.py \
      data/interim/hydrorivers/rivers_full.parquet \
      data/interim/hydrorivers/l12_outflow.parquet \
      data/interim/hydrorivers/basin_outflow_by_level.parquet [--levels 1-12]

l12_outflow.parquet must have been built by hydrorivers_process.py with --hybas-lev12, so it
carries the HydroBASINS columns hb_pfaf_id / hb_next_down / hb_up_area_skm / hb_endo / hb_coast.

Level-k basin of a level-12 basin = first k digits of its 12-digit PFAF_ID (HydroBASINS nests by
appending one digit per level; a 0 digit marks a skipped subdivision).

Method A (basin topology; the recommended values):
  outlet members of P = level-12 basins in P whose HydroBASINS NEXT_DOWN is 0 or outside P.
  outflow_main_cms  = outflow_cms of the outlet member with the largest UP_AREA (its pour point)
  outflow_total_cms = sum of outflow_cms over all outlet members (multi-outlet / coastal units)
Method B (reach topology; cross-check): a reach exits P when NEXT_DOWN is 0 or in another
  level-k basin. reach_outlet_dis_cms = DIS of the exiting reach with the largest UPLAND_SKM;
  reach_total_exit_dis_cms = sum over exiting reaches.
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rivers_parquet")
    ap.add_argument("l12_outflow_parquet")
    ap.add_argument("out_parquet")
    ap.add_argument("--levels", default="1-12")
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.levels.split("-"))

    l12 = pd.read_parquet(a.l12_outflow_parquet, columns=[
        "HYBAS_L12", "hb_pfaf_id", "hb_next_down", "hb_up_area_skm", "hb_endo", "hb_coast",
        "outflow_cms", "main_riv"])
    rv = pd.read_parquet(a.rivers_parquet, columns=[
        "HYRIV_ID", "NEXT_DOWN", "UPLAND_SKM", "DIS_AV_CMS", "HYBAS_L12"])
    pf_of = pd.Series(l12["hb_pfaf_id"].values, index=l12["HYBAS_L12"].values)

    # basin-topology arrays
    l12_pf = l12["hb_pfaf_id"].values
    l12_nd_pf = l12["hb_next_down"].map(pf_of).fillna(-1).astype("int64").values  # -1 = no downstream
    # reach-topology arrays
    rv_pf = rv["HYBAS_L12"].map(pf_of).astype("int64").values
    pos = pd.Series(np.arange(len(rv)), index=rv["HYRIV_ID"].values)
    nd_pos = rv["NEXT_DOWN"].map(pos)
    has_next = nd_pos.notna().values
    nd_idx = nd_pos.fillna(0).astype("int64").values

    out, qa = [], {}
    for k in range(lo, hi + 1):
        div = 10 ** (12 - k)
        # --- method A
        P = l12_pf // div
        Pn = np.where(l12_nd_pf >= 0, l12_nd_pf // div, -1)
        d = l12.assign(P=P, is_out=(Pn != P))
        o = d[d["is_out"]]
        main = (o.sort_values(["P", "hb_up_area_skm"], ascending=[True, False])
                  .drop_duplicates("P").set_index("P"))
        A = pd.DataFrame({
            "n_l12": d.groupby("P").size().astype("int32"),
            "n_outlets": o.groupby("P").size().astype("int32"),
            "outlet_l12": main["HYBAS_L12"],
            "outlet_up_area_skm": main["hb_up_area_skm"].astype("float32"),
            "outlet_endo": main["hb_endo"].astype("int8"),
            "outlet_coast": main["hb_coast"].astype("int8"),
            "outflow_main_cms": main["outflow_cms"].astype("float32"),
            "outflow_total_cms": o.groupby("P")["outflow_cms"].sum().astype("float32"),
            "main_riv": main["main_riv"].astype("Int32"),
        })
        # --- method B
        Pr = rv_pf // div
        ex = ~has_next | (Pr[nd_idx] != Pr)
        e = rv.assign(P=Pr)[ex]
        em = (e.sort_values(["P", "UPLAND_SKM"], ascending=[True, False])
                .drop_duplicates("P").set_index("P"))
        B = pd.DataFrame({
            "reach_n_exits": e.groupby("P").size().astype("int32"),
            "reach_outlet_dis_cms": em["DIS_AV_CMS"],
            "reach_total_exit_dis_cms": e.groupby("P")["DIS_AV_CMS"].sum().astype("float32"),
        })
        res = A.join(B, how="left").rename_axis("PFAF_ID").reset_index()
        res["reach_n_exits"] = res["reach_n_exits"].astype("Int32")
        res.insert(0, "level", np.int8(k))
        out.append(res)

        single = (res["n_outlets"] == 1) & (res["outlet_coast"] == 0) & (res["outflow_main_cms"] > 1)
        rel = (res["reach_outlet_dis_cms"] / res["outflow_main_cms"])[single]
        qa[k] = {"basins": int(len(res)), "multi_outlet": int((res["n_outlets"] > 1).sum()),
                 "single_outlet_gt1cms": int(single.sum()),
                 "A_vs_B_within_10pct": round(float(((rel > 0.9) & (rel < 1.1)).mean()), 4)}
        log(f"level {k:2d}: {qa[k]}")
    pd.concat(out, ignore_index=True).to_parquet(a.out_parquet, index=False, compression="zstd")
    log(f"wrote {a.out_parquet}")
    qa_path = a.out_parquet.removesuffix(".parquet") + "_qa.json"
    with open(qa_path, "w") as f:
        json.dump(qa, f, indent=1)
    log(f"wrote {qa_path}")


if __name__ == "__main__":
    main()
