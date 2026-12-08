"""Sanity checks on extracted BasinATLAS v1.0 attribute tables.

  1. global population totals per level (sub-basin sums and outlet upstream sums)
  2. top-N most populous basins at chosen levels, with centroid lat/lon
     (geometry read only for those few HYBAS_IDs via an OGR WHERE filter)
  3. the largest river-basin outlets (NEXT_DOWN == 0) with modeled discharge,
     and six named rivers compared against published mouth discharges
  4. adaptive descent: descend the Pfafstetter tree from level 1 until a basin
     holds <= target people (or level 12 is reached) and count districts

Usage:
  python -I basinatlas_sanity.py <interim dir with basinatlas_levNN.parquet>
                                 <BasinATLAS_v10.gdb dir or .gdb.zip>
                                 [--top 20] [--levels 6 12] [--targets 100000 ...]

Writes CSVs next to the parquet files: basinatlas_pop_totals.csv,
basinatlas_top_pop_levNN.csv, basinatlas_largest_outlets.csv,
basinatlas_discharge_check.csv, basinatlas_adaptive_descent.csv.
"""

from __future__ import annotations

import argparse
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pyogrio

# centroids in lon/lat are only used as rough labels
warnings.filterwarnings("ignore", message="Geometry is in a geographic CRS")
warnings.filterwarnings("ignore", message="organizePolygons")

# Level-12 outlet sub-basins (NEXT_DOWN == 0, identified by UP_AREA and location)
# and published long-term mean discharge at the mouth (m3/s).
RIVERS = {
    "Amazon": (6120007000, 209_000, "Wikipedia 'List of rivers by discharge' (mouth)"),
    "Congo": (1120020040, 41_400, "Wikipedia 'List of rivers by discharge' (mouth)"),
    "Mississippi (+Atchafalaya)": (7120047060, 21_300, "Wikipedia Mississippi River infobox: delta incl. Atchafalaya, 1980-2021; 16,800 at Baton Rouge excl. Atchafalaya"),
    "Nile": (1120034260, 2_830, "natural flow at Aswan before High Dam, ~84-89 km3/yr; Wikipedia list gives 3,075; present-day outflow to sea is far lower"),
    "Ganges-Brahmaputra-Meghna": (4120025450, 42_800, "Wikipedia list: Ganges 15,800 + Brahmaputra 27,000 (Upper Meghna +4,753); literature range ~38,000-44,000"),
    "Yangtze": (4120009880, 31_900, "Wikipedia 'List of rivers by discharge' (mouth)"),
}

def resolve(src: Path) -> str:
    """Path to the .gdb, reading through /vsizip/ when given the zip."""
    if src.suffix == ".zip":
        import zipfile
        with zipfile.ZipFile(src) as z:
            gdbs = sorted({n.split(".gdb/")[0] + ".gdb" for n in z.namelist() if ".gdb/" in n})
        return f"/vsizip/{src.resolve()}/{gdbs[0]}"
    return str(src)


def centroids(path: str, level: int, ids: list[int]) -> pd.DataFrame:
    layer = f"BasinATLAS_v10_lev{level:02d}"
    where = f"HYBAS_ID IN ({','.join(str(int(i)) for i in ids)})"
    g = pyogrio.read_dataframe(path, layer=layer, columns=["HYBAS_ID"], where=where)
    # representative_point is guaranteed inside the polygon (centroids of
    # crescent-shaped coastal basins can fall in the sea)
    rp = g.geometry.representative_point()
    c = g.geometry.centroid
    return pd.DataFrame({"HYBAS_ID": g["HYBAS_ID"].astype("int64"),
                         "lat": c.y.round(3), "lon": c.x.round(3),
                         "inside_lat": rp.y.round(3), "inside_lon": rp.x.round(3)})


def country_lookup(interim: Path) -> dict[int, str]:
    """gad_id_smj -> country name, from basinatlas_legends.csv (written by basinatlas_extract.py)."""
    f = interim / "basinatlas_legends.csv"
    if not f.exists():
        return {}
    lg = pd.read_csv(f)
    lg = lg[lg["legend"] == "gad_id"]
    return dict(zip(lg["id"].astype(int), lg["name"]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("interim", type=Path)
    ap.add_argument("gdb", type=Path)
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--levels", type=int, nargs="+", default=[6, 12])
    ap.add_argument("--targets", type=int, nargs="+", default=[100_000, 250_000, 500_000, 760_000, 1_000_000])
    a = ap.parse_args()
    path = resolve(a.gdb)
    names = country_lookup(a.interim)
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 200)

    # 1. population totals ------------------------------------------------
    rows = []
    lev = {}
    for n in range(1, 13):
        df = pd.read_parquet(a.interim / f"basinatlas_lev{n:02d}.parquet")
        lev[n] = df
        outlets = df[df["NEXT_DOWN"] == 0]
        # pop_ct_* are stored in THOUSANDS of people (float32); sum in float64
        pop = df["pop_ct_ssu"].astype("float64") * 1000
        rows.append({"level": n, "n_basins": len(df), "pop_sum_persons": round(pop.sum()),
                     "pop_usu_sum_at_outlets_persons": round(outlets["pop_ct_usu"].astype("float64").sum() * 1000),
                     "sub_area_km2_sum": round(float(df["SUB_AREA"].sum())),
                     "max_pop_persons": round(pop.max()), "median_pop_persons": round(pop.median()),
                     "mean_pop_persons": round(pop.mean()),
                     "n_pop_zero": int((df["pop_ct_ssu"] == 0).sum()),
                     "n_pop_ge_1M": int((pop >= 1e6).sum())})
    tot = pd.DataFrame(rows)
    tot.to_csv(a.interim / "basinatlas_pop_totals.csv", index=False)
    print("\n== population totals by level\n", tot.to_string(index=False))

    # 2. top-N most populous basins --------------------------------------
    for n in a.levels:
        df = lev[n]
        top = df.nlargest(a.top, "pop_ct_ssu")[["HYBAS_ID", "PFAF_ID", "MAIN_BAS", "SUB_AREA", "UP_AREA",
                                                "pop_ct_ssu", "ppd_pk_sav", "urb_pc_sse" if "urb_pc_sse" in df else "urb_pc_cse",
                                                "dis_m3_pyr", "gad_id_smj"]].copy()
        top.insert(2, "pop_persons", (top["pop_ct_ssu"].astype("float64") * 1000).round().astype("int64"))
        top = top.merge(centroids(path, n, top["HYBAS_ID"].tolist()), on="HYBAS_ID", how="left")
        if names:
            top["country"] = top["gad_id_smj"].map(names)
        top.insert(0, "rank", range(1, len(top) + 1))
        top.to_csv(a.interim / f"basinatlas_top_pop_lev{n:02d}.csv", index=False)
        print(f"\n== top {a.top} level-{n} basins by pop_ct_ssu\n", top.to_string(index=False))

    # 3. largest outlets & discharge --------------------------------------
    out_rows = []
    for n in (1, 3, 6, 12):
        df = lev[n]
        big = df[df["NEXT_DOWN"] == 0].nlargest(15, "UP_AREA")
        for _, r in big.iterrows():
            out_rows.append({"level": n, "HYBAS_ID": int(r["HYBAS_ID"]), "PFAF_ID": int(r["PFAF_ID"]),
                             "MAIN_BAS": int(r["MAIN_BAS"]), "UP_AREA": float(r["UP_AREA"]),
                             "SUB_AREA": float(r["SUB_AREA"]), "COAST": int(r["COAST"]), "ENDO": int(r["ENDO"]),
                             "dis_m3_pyr": float(r["dis_m3_pyr"]), "dis_m3_pmn": float(r["dis_m3_pmn"]),
                             "dis_m3_pmx": float(r["dis_m3_pmx"]), "pop_usu_persons": round(float(r["pop_ct_usu"]) * 1000),
                             "gad_id_smj": int(r["gad_id_smj"])})
    big = pd.DataFrame(out_rows)
    c12 = centroids(path, 12, big.loc[big.level == 12, "HYBAS_ID"].tolist())
    big = big.merge(c12, on="HYBAS_ID", how="left")
    if names:
        big["country"] = big["gad_id_smj"].map(names)
    big.to_csv(a.interim / "basinatlas_largest_outlets.csv", index=False)
    print("\n== largest outlets (NEXT_DOWN==0) by UP_AREA\n", big.to_string(index=False))

    # 3b. named rivers vs published mean discharge at the mouth -------------
    l12 = lev[12].set_index("HYBAS_ID")
    cmp_rows = []
    for river, (hid, ref, note) in RIVERS.items():
        r = l12.loc[hid]
        cmp_rows.append({"river": river, "HYBAS_ID_lev12_outlet": hid, "UP_AREA_km2": round(float(r["UP_AREA"])),
                         "dis_m3_pyr": round(float(r["dis_m3_pyr"])), "dis_m3_pmn": round(float(r["dis_m3_pmn"])),
                         "dis_m3_pmx": round(float(r["dis_m3_pmx"])), "published_m3s": ref,
                         "ratio": round(float(r["dis_m3_pyr"]) / ref, 3), "published_note": note})
    cmp = pd.DataFrame(cmp_rows)
    cmp.to_csv(a.interim / "basinatlas_discharge_check.csv", index=False)
    print("\n== outlet discharge vs published\n", cmp.drop(columns="published_note").to_string(index=False))

    # 4. adaptive descent: how many districts for a target population ------
    # Children of a level-n basin are the level-(n+1) basins whose PFAF_ID
    # without its last digit equals the parent's PFAF_ID (within a region:
    # PFAF_ID alone is not globally unique, so key on HYBAS_ID // 1e9 too).
    for n in lev:
        lev[n] = lev[n].assign(region=lev[n]["HYBAS_ID"] // 10**9,
                               pop=lev[n]["pop_ct_ssu"].astype("float64") * 1000)
    ad_rows = []
    for T in a.targets:
        final, frontier = [], lev[1][["region", "PFAF_ID", "pop"]].assign(level=1)
        while len(frontier):
            stop = (frontier["pop"] <= T) | (frontier["level"] == 12)
            final.append(frontier[stop])
            go = frontier[~stop]
            if not len(go):
                break
            n = int(go["level"].iloc[0])
            ch = lev[n + 1][["region", "PFAF_ID", "pop"]].assign(parent=lambda d: d["PFAF_ID"] // 10)
            ch = ch.merge(go[["region", "PFAF_ID"]].rename(columns={"PFAF_ID": "parent"}), on=["region", "parent"])
            frontier = ch.drop(columns="parent").assign(level=n + 1)
        f = pd.concat(final)
        over = f[f["pop"] > T]
        ad_rows.append({"target_pop": T, "districts": len(f), "populated_districts": int((f["pop"] > 0).sum()),
                        "still_over_target_at_lev12": len(over),
                        "pop_in_over_target_M": round(over["pop"].sum() / 1e6, 1),
                        "share_pop_over_target": round(over["pop"].sum() / f["pop"].sum(), 3),
                        "seats_if_ceil(pop/T)": int(np.ceil(f["pop"] / T).clip(lower=1).sum()),
                        "median_district_pop": round(f.loc[f["pop"] > 0, "pop"].median()),
                        "pop_total_check": round(f["pop"].sum()),
                        "levels_used": f["level"].value_counts().sort_index().to_dict()})
    ad = pd.DataFrame(ad_rows)
    ad.to_csv(a.interim / "basinatlas_adaptive_descent.csv", index=False)
    print("\n== adaptive descent by target population\n", ad.to_string(index=False))


if __name__ == "__main__":
    main()
