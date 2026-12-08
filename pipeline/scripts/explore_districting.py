"""Throwaway exploration for docs/research/districting-methods.md.

Runs the "basin is a district iff pop <= T < parent_pop" cut on the Pfafstetter tree with
BasinATLAS (GPW v4, 2010) population, and compares three hierarchies:

    pure     HydroBASINS levels 1-12 as distributed
    suffix   each sibling family 1..9 re-nested as {1, {2, {3, ... {8, 9}}}} (every virtual node
             is the complete watershed upstream of a main-stem point)
    adjmin   each sibling family re-nested by repeatedly joining the adjacent pair with the
             smallest combined population (contiguity-constrained agglomeration)

Seats per unit = ceil(pop / T) (zero for empty units). Prints counts and fairness metrics.

Usage:
    uv run --project pipeline python -I pipeline/scripts/explore_districting.py \
        data/raw/basinatlas/BasinATLAS_Data_v10.gdb.zip [--pop-col pop_ct_ssu]
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pyogrio


def load(gdb: Path, pop_col: str) -> dict[int, pd.DataFrame]:
    if gdb.is_dir() and not str(gdb).endswith(".gdb"):  # test mode: a folder of hybas_*.shp
        out = {}
        for L in range(1, 13):
            shp = next(gdb.glob(f"hybas_*_lev{L:02d}_v1c.shp"))
            df = pyogrio.read_dataframe(shp, read_geometry=False)
            df.columns = [c.upper() for c in df.columns]
            df["pop"] = df[pop_col.upper()].astype(float)
            df["PFAF_ID"] = df["PFAF_ID"].astype(np.int64)
            df["level"] = L
            out[L] = df
        return out
    src = f"/vsizip/{gdb}" if str(gdb).endswith(".zip") else str(gdb)
    layers = [name for name, _ in pyogrio.list_layers(src)]
    if str(gdb).endswith(".zip") and not any("lev" in n for n in layers):
        inner = [n for n in layers]
        raise SystemExit(f"no level layers found in {src}: {inner}")
    out = {}
    for L in range(1, 13):
        name = next(n for n in layers if n.lower().endswith(f"lev{L:02d}"))
        df = pyogrio.read_dataframe(
            src, layer=name, read_geometry=False,
            columns=["HYBAS_ID", "PFAF_ID", "SUB_AREA", "UP_AREA", "COAST", "ENDO", pop_col],
        )
        df = df.rename(columns={pop_col: "pop"})
        df["pop"] = df["pop"].clip(lower=0).astype(float)
        df["PFAF_ID"] = df["PFAF_ID"].astype(np.int64)
        df["level"] = L
        out[L] = df
    return out


def build_pure(levels: dict[int, pd.DataFrame]) -> pd.DataFrame:
    """One row per (level, basin). Leaf population is level 12; ancestors are sums, so the
    tree is exactly additive (BasinATLAS per-level zonal sums differ slightly)."""
    leaf = levels[12][["PFAF_ID", "pop"]].copy()
    leaf["pop"] = leaf["pop"].round()  # whole people, so near-empty units are empty
    rows = []
    for L in range(12, 0, -1):
        df = levels[L][["HYBAS_ID", "PFAF_ID", "SUB_AREA", "UP_AREA", "COAST", "ENDO", "pop"]].copy()
        df = df.rename(columns={"pop": "pop_atlas"})
        # Levels 1-7 repeat a few PFAF_IDs across regional files (Pfafstetter 353..., split between
        # the si and ar files); they are one Pfafstetter unit, so keep one row per code.
        df = df.sort_values("SUB_AREA", ascending=False).drop_duplicates("PFAF_ID")
        code12 = leaf["PFAF_ID"] // 10 ** (12 - L)
        agg = leaf.groupby(code12)["pop"].sum()
        df["pop"] = df["PFAF_ID"].map(agg).fillna(0.0)
        df["level"] = L
        df["parent"] = df["PFAF_ID"] // 10 if L > 1 else -1
        df["digit"] = df["PFAF_ID"] % 10
        rows.append(df)
    t = pd.concat(rows, ignore_index=True)
    key = dict(zip(zip(t.level, t.PFAF_ID), t["pop"]))
    world = float(t.loc[t.level == 1, "pop"].sum())
    t["ppop"] = [world if L == 1 else key[(L - 1, p)] for L, p in zip(t.level, t.parent)]
    t["leaf"] = t.level == 12
    # complete watershed = no inflow from other basins at the same level
    t["complete"] = (t.UP_AREA <= t.SUB_AREA * 1.001) | (t.COAST == 1)
    t["virtual"] = False
    return t


def augment(t: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Insert virtual nodes between each parent and its >2 children. Each virtual node is a
    run of consecutive Pfafstetter digits. Children's ppop is rewired to their new parent."""
    t = t.copy()
    t["uid"] = np.arange(len(t))
    # parent pop and completeness lookups
    pkey = {(L, c): (p, comp) for L, c, p, comp in zip(t.level, t.PFAF_ID, t["pop"], t.complete)}
    new_rows = []
    ppop = t["ppop"].to_numpy().copy()
    fam = t[t.level > 1].groupby(["level", "parent"])
    for (L, par), g in fam:
        if len(g) <= 2:
            continue
        g = g.sort_values("digit")
        idx = g["uid"].to_numpy()
        pops = g["pop"].to_numpy()
        digits = g["digit"].to_numpy()
        par_pop, par_complete = pkey[(L - 1, par)]
        if mode == "suffix":
            # zero digit (extra coastal child) keeps the parent as its parent
            nz = digits != 0
            ii, pp = idx[nz], pops[nz]
            m = len(ii)
            if m <= 2:
                continue
            suf = np.cumsum(pp[::-1])[::-1]  # suf[j] = pop of run j..m-1
            # V_j for j=1..m-2 (V_0 is the parent itself)
            for j in range(m):
                if j == 0:
                    ppop[ii[j]] = par_pop
                elif j < m - 1:
                    ppop[ii[j]] = suf[j]  # parent of child j is V_j (pop suf[j])
                else:
                    ppop[ii[j]] = suf[m - 2]
            for j in range(1, m - 1):
                new_rows.append((L, suf[j], suf[j - 1] if j > 1 else par_pop, par_complete))
        elif mode == "adjmin":
            # agglomerate adjacent pairs with smallest combined pop
            groups = [[k] for k in range(len(idx))]
            gp = list(pops.astype(float))
            gparent_slot = [None] * len(idx)  # index into local virtual list
            vlist = []  # (pop, members)
            node_of_group = [("leaf", k) for k in range(len(idx))]
            while len(groups) > 2:
                sums = [gp[a] + gp[a + 1] for a in range(len(groups) - 1)]
                a = int(np.argmin(sums))
                vid = len(vlist)
                vlist.append([sums[a], None, max(digits[groups[a] + groups[a + 1]])])
                for side in (a, a + 1):
                    kind, ref = node_of_group[side]
                    if kind == "leaf":
                        gparent_slot[ref] = vid
                    else:
                        vlist[ref][1] = vid
                groups[a: a + 2] = [groups[a] + groups[a + 1]]
                gp[a: a + 2] = [sums[a]]
                node_of_group[a: a + 2] = [("v", vid)]
            # the remaining two groups hang off the real parent
            for kind, ref in node_of_group:
                if kind == "leaf":
                    gparent_slot[ref] = None
                else:
                    vlist[ref][1] = None
            vpop = [v[0] for v in vlist]
            for k in range(len(idx)):
                s = gparent_slot[k]
                ppop[idx[k]] = par_pop if s is None else vpop[s]
            for v in vlist:
                pv = par_pop if v[1] is None else vpop[v[1]]
                # a run is a complete watershed iff it is a suffix (holds the headwater digit)
                # of a complete parent
                new_rows.append((L, v[0], pv, bool(par_complete and v[2] == digits.max())))
        else:
            raise ValueError(mode)
    t["ppop"] = ppop
    if new_rows:
        v = pd.DataFrame(new_rows, columns=["level", "pop", "ppop", "complete"])
        v["leaf"] = False
        v["virtual"] = True
        v["COAST"] = 0
        t = pd.concat([t, v], ignore_index=True)
    return t


def units_at(t: pd.DataFrame, T: float) -> pd.DataFrame:
    sel = ((t["pop"] <= T) & (t["ppop"] > T)) | (t["leaf"] & (t["pop"] > T))
    u = t.loc[sel, ["level", "pop", "leaf", "complete", "virtual", "COAST"]].copy()
    u["seats"] = np.ceil(u["pop"] / T)
    return u


def metrics(u: pd.DataFrame, P: float) -> dict:
    S = float(u.seats.sum())
    q = P / S
    rep = u[u.seats > 0]
    r = rep["pop"] / rep.seats  # pop per seat
    dev = r / q - 1
    w = rep["pop"]
    within = lambda x: float(w[dev.abs() <= x].sum() / P)
    mal = 0.5 * float((u.seats / S - u["pop"] / P).abs().sum())
    # Gini of seats-per-person across people
    x = (rep.seats / rep["pop"]).to_numpy()
    o = np.argsort(x)
    pw = (rep["pop"].to_numpy()[o]) / P
    sw = (rep.seats.to_numpy()[o]) / S
    cp = np.concatenate([[0], np.cumsum(pw)])
    cs = np.concatenate([[0], np.cumsum(sw)])
    gini = float(1 - np.sum((cp[1:] - cp[:-1]) * (cs[1:] + cs[:-1])))
    # Dauer-Kelsay: min population share electing a majority of seats
    o2 = np.argsort(r.to_numpy())
    cseat = np.cumsum(rep.seats.to_numpy()[o2])
    k = int(np.searchsorted(cseat, S / 2, side="right"))
    dk = float(rep["pop"].to_numpy()[o2][: k + 1].sum() / P)
    return {
        "units": len(u), "seats": int(S), "empty": int((u.seats == 0).sum()),
        "multi_member_units": int((u.seats > 1).sum()), "max_seats": int(u.seats.max()),
        "pop_in_multi": float(u.loc[u.seats > 1, "pop"].sum() / P),
        "tiny_units": float((dev < -0.9).mean()), "empty_units": float((u.seats == 0).mean()),
        "max_dev": float(dev.max()), "median_dev": float(np.median(dev)), "p10_dev": float(np.quantile(dev, 0.1)),
        "within10": within(0.10), "within25": within(0.25), "within50": within(0.50),
        "MAL": mal, "gini": gini, "dauer_kelsay": dk,
        "complete_pop": float(u.loc[u.complete, "pop"].sum() / P),
        "virtual_units": int(u.virtual.sum()),
        "mean_level": float(np.average(u.level, weights=u["pop"].clip(lower=1))),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("gdb", type=Path)
    ap.add_argument("--pop-col", default="pop_ct_ssu")
    ap.add_argument("--scale", type=float, default=1000.0,
                    help="multiply population by this (BasinATLAS pop_ct is in thousands)")
    ap.add_argument("--seats", default="100,435,1000,3000,10000,30000,100000")
    args = ap.parse_args()
    levels = load(args.gdb, args.pop_col)
    for df in levels.values():
        df["pop"] = df["pop"] * args.scale
    t = build_pure(levels)
    P = float(t.loc[t.level == 1, "pop"].sum())
    print(f"world pop (sum of level-12 leaves) = {P:,.0f}")
    for L in range(1, 13):
        s = t[t.level == L]
        atl = float(levels[L]["pop"].sum())
        print(f"L{L:02d} n={len(s):>9,d}  pop_atlas_sum={atl:,.0f}  median_pop={s['pop'].median():,.0f}  "
              f"max_pop={s['pop'].max():,.0f}  zero_pop={(s['pop'] == 0).mean():.1%}")
    leaf = t[t.leaf]
    l1 = t[t.level == 1].sort_values("PFAF_ID")
    print("level-1 pops:", {int(c): f"{p / 1e6:.1f}M" for c, p in zip(l1.PFAF_ID, l1["pop"])})
    top = leaf.nlargest(8, "pop")
    print("largest leaves:", [(int(c), f"{p / 1e6:.2f}M", f"{a:.0f}km2") for c, p, a in zip(top.PFAF_ID, top["pop"], top.SUB_AREA)])
    for T in [1e5, 2.5e5, 1e6, 2.5e6, 1e7]:
        big = leaf[leaf["pop"] > T]
        print(f"leaves with pop > {T:,.0f}: {len(big):,d}  pop share {big['pop'].sum() / P:.1%}  "
              f"seats if multi-member {int(np.ceil(big['pop'] / T).sum()):,d}  "
              f"extra seats {int((np.ceil(big['pop'] / T) - 1).sum()):,d}")
    trees = {"pure": t, "suffix": augment(t, "suffix"), "adjmin": augment(t, "adjmin")}
    for name, tt in trees.items():
        print(f"\n== {name}: {len(tt):,d} nodes ({int(tt.virtual.sum()):,d} virtual)")
        for N in [int(x) for x in args.seats.split(",")]:
            # find T with seats closest to N (seats(T) is non-increasing)
            lo, hi = 1.0, P
            for _ in range(60):
                mid = math.sqrt(lo * hi)
                if units_at(tt, mid).seats.sum() > N:
                    lo = mid
                else:
                    hi = mid
            T = hi
            m = metrics(units_at(tt, T), P)
            print(f"N~{N:>6d} T={T:>13,.0f} P/N={P / N:>13,.0f} " + " ".join(
                f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in m.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
