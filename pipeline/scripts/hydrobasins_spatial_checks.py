"""Spatial QA for the merged HydroBASINS GeoParquets.

Checks (results to stdout and <interim_dir>/spatial_report.json):
  1. geometry validity per level (count + reason categories), geometry types, vertex counts
  2. extent and antimeridian handling (features whose bbox spans > 180 deg of longitude)
  3. polygon area on the authalic sphere vs the SUB_AREA attribute (every feature), plus
     EPSG:6933 / WGS84-geodesic comparisons on selected levels; exhaustive geometric
     area conservation (children sum == parent) with outside-share for failing families
  4. spatial nesting on a random sample of children (level L+1) per transition:
     (a) interior points of all their level-12 descendants must lie in the parent;
     (b) from level 4 on, exact overlay: share of child area outside the parent
  5. overlaps between regions (finest level, border zone only)
  6. coverage of small / remote islands and high latitudes (point probes)

Needs tree.parquet from hydrobasins_tree.py for parent links.

Usage:
    uv run --project pipeline python -I pipeline/scripts/hydrobasins_spatial_checks.py \
        data/interim/hydrobasins [--sample 400] [--area-levels 1,4,8,12]
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

# (name, lon, lat) approximate settlement / island-interior coordinates
PROBES = [
    ("Male, Maldives", 73.509, 4.175), ("Funafuti, Tuvalu", 179.194, -8.521),
    ("South Tarawa, Kiribati", 172.979, 1.329), ("Kiritimati, Kiribati", -157.47, 1.87),
    ("Banaba, Kiribati", 169.53, -0.86), ("Majuro, Marshall Is.", 171.38, 7.09),
    ("Yaren, Nauru", 166.92, -0.547), ("Nuku'alofa, Tonga", -175.2, -21.139),
    ("Apia, Samoa", -171.76, -13.833), ("Pago Pago, Am. Samoa", -170.70, -14.276),
    ("Fakaofo, Tokelau", -171.25, -9.37), ("Mata-Utu, Wallis", -176.17, -13.28),
    ("Suva, Fiji (Viti Levu)", 178.44, -18.141), ("Labasa, Fiji (Vanua Levu)", 179.39, -16.43),
    ("Somosomo, Fiji (Taveuni)", 179.97, -16.77), ("Lakeba, Fiji (Lau group, lon<0)", -178.8, -18.2),
    ("Port Vila, Vanuatu", 168.32, -17.734), ("Honiara, Solomon Is.", 159.95, -9.43),
    ("Noumea, New Caledonia", 166.45, -22.27), ("Papeete, Tahiti", -149.57, -17.535),
    ("Avarua, Rarotonga", -159.78, -21.207), ("Alofi, Niue", -169.92, -19.06),
    ("Adamstown, Pitcairn", -130.1, -25.07), ("Palikir, Pohnpei", 158.16, 6.92),
    ("Koror, Palau", 134.48, 7.34), ("Hagatna, Guam", 144.75, 13.476), ("Saipan", 145.75, 15.18),
    ("Honolulu, Hawaii", -157.858, 21.307), ("Hanga Roa, Easter I.", -109.43, -27.15),
    ("Puerto Ayora, Galapagos", -90.31, -0.745), ("Hamilton, Bermuda", -64.78, 32.29),
    ("Ponta Delgada, Azores", -25.67, 37.74), ("Praia, Cape Verde", -23.51, 14.93),
    ("Jamestown, St Helena", -5.72, -15.925), ("Georgetown, Ascension", -14.41, -7.93),
    ("Tristan da Cunha", -12.31, -37.067), ("Stanley, Falklands", -57.85, -51.69),
    ("Grytviken, S. Georgia", -36.51, -54.28), ("Kerguelen", 70.22, -49.35),
    ("Heard Island", 73.5, -53.1), ("Bouvet Island", 3.4, -54.42),
    ("Victoria, Seychelles", 55.45, -4.62), ("Port Louis, Mauritius", 57.50, -20.16),
    ("Saint-Denis, Reunion", 55.45, -20.88), ("Moroni, Comoros", 43.26, -11.70),
    ("Valletta, Malta", 14.51, 35.90), ("Monaco", 7.42, 43.74), ("Singapore", 103.82, 1.35),
    ("Manama, Bahrain", 50.58, 26.22), ("Longyearbyen, Svalbard", 15.63, 78.22),
    ("Franz Josef Land", 55.0, 80.6), ("Jan Mayen", -8.5, 71.0),
    ("Torshavn, Faroe", -6.77, 62.01), ("Reykjavik, Iceland", -21.94, 64.15),
    ("Nuuk, Greenland", -51.72, 64.18), ("Anadyr, Chukotka", 177.5, 64.73),
    ("Uelen, Chukotka (lon<0)", -169.8, 66.16), ("Provideniya, Chukotka", -173.23, 64.42),
    ("Wrangel Island", -179.7, 71.2), ("Adak, Aleutians", -176.64, 51.88),
    ("Attu, Aleutians (lon>0)", 173.2, 52.9), ("Unalaska, Aleutians", -166.54, 53.87),
    ("Utqiagvik, Alaska", -156.79, 71.29), ("Alert, Ellesmere", -62.35, 82.5),
    ("Tiksi, Siberia", 128.87, 71.64), ("Norilsk", 88.2, 69.35), ("Hobart, Tasmania", 147.33, -42.88),
    ("Macquarie Island", 158.94, -54.5), ("Waitangi, Chatham Is.", -176.56, -43.95),
    ("Lord Howe I.", 159.08, -31.55), ("Norfolk I.", 167.95, -29.03),
    ("Christmas I. (AU)", 105.68, -10.42), ("West Island, Cocos", 96.83, -12.19),
    ("Diego Garcia", 72.42, -7.31), ("Socotra", 53.9, 12.5), ("Port Blair, Andaman", 92.73, 11.62),
    ("Naha, Okinawa", 127.68, 26.21), ("Chichijima, Ogasawara", 142.19, 27.09),
    ("McMurdo, Antarctica", 166.67, -77.85), ("Esperanza, Antarctic Peninsula", -56.99, -63.4),
    ("Hong Kong Island", 114.17, 22.28), ("Manhattan, NYC", -73.97, 40.78),
    ("Venice", 12.335, 45.438), ("Dhaka", 90.41, 23.81), ("Amsterdam", 4.90, 52.37),
    # large water bodies: are lake surfaces inside basin polygons?
    ("Caspian Sea (centre)", 50.5, 42.0), ("Lake Victoria (centre)", 33.0, -1.0),
    ("Lake Superior (centre)", -87.5, 47.6), ("Lake Baikal (centre)", 108.0, 53.5),
    ("Lake Titicaca (centre)", -69.4, -15.8), ("Great Salt Lake (centre)", -112.5, 41.1),
    ("Lake Ladoga (centre)", 31.5, 60.8), ("Great Bear Lake (centre)", -121.0, 66.0),
]


SPHERE_CEA = "+proj=cea +lon_0=0 +lat_ts=0 +R=6371007.181 +units=m +no_defs"  # equal-area on authalic sphere


def clamp(g: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    b = g.geometry.bounds
    hit = ((b["maxx"] > 180) | (b["minx"] < -180)).to_numpy()
    if not hit.any():
        return g
    g = g.copy()
    g.loc[hit, "geometry"] = shapely.transform(
        g.geometry.values[hit], lambda c: np.column_stack([np.clip(c[:, 0], -180.0, 180.0), c[:, 1]]))
    return g


def haversine_km(lon1, lat1, lon2, lat2):
    r = 6371.0088
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dl = np.radians(lon2 - lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def reason_category(s: str) -> str:
    return re.sub(r"\[.*\]", "", s).strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("interim_dir", type=Path)
    ap.add_argument("--sample", type=int, default=400, help="children sampled per level transition")
    ap.add_argument("--area-levels", default="1,4,8,12")
    ap.add_argument("--outside-tol", type=float, default=1e-3, help="max share of child area outside parent")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    d = args.interim_dir
    rng = np.random.default_rng(args.seed)
    area_levels = {int(x) for x in args.area_levels.split(",") if x}
    tree = pd.read_parquet(d / "tree.parquet")
    report: dict = {"levels": {}, "nesting": {}, "region_overlap": {}, "probes": []}

    geoms: dict[int, gpd.GeoDataFrame] = {}
    sph_area: dict[int, pd.Series] = {}
    report["geom_area_conservation"] = {}

    def load(L: int) -> gpd.GeoDataFrame:
        if L not in geoms:
            geoms[L] = gpd.read_parquet(d / f"hybas_lev{L:02d}.parquet",
                                        columns=["region", "HYBAS_ID", "PFAF_ID", "SUB_AREA", "geometry"])
        return geoms[L]

    # ---- 1-3: validity, extent, antimeridian, area --------------------------------------
    for L in range(1, 13):
        t0 = time.time()
        g = load(L)
        geom = g.geometry.values
        r: dict = {"n": int(len(g))}
        r["null"] = int(g.geometry.isna().sum())
        r["empty"] = int(shapely.is_empty(geom).sum())
        r["types"] = dict(Counter(shapely.get_type_id(geom).tolist()))
        r["types"] = {("Polygon" if k == 3 else "MultiPolygon" if k == 6 else str(k)): v for k, v in r["types"].items()}
        r["vertices_total"] = int(shapely.get_num_coordinates(geom).sum())
        r["parts_max"] = int(shapely.get_num_geometries(geom).max())
        valid = shapely.is_valid(geom)
        r["invalid"] = int((~valid).sum())
        if r["invalid"]:
            reasons = shapely.is_valid_reason(geom[~valid])
            r["invalid_reasons"] = dict(Counter(reason_category(x) for x in reasons).most_common())
            r["invalid_by_region"] = dict(Counter(g.loc[~valid, "region"]).most_common())
            r["invalid_examples"] = [
                {"HYBAS_ID": int(h), "PFAF_ID": int(p), "reason": s}
                for h, p, s in zip(g.loc[~valid, "HYBAS_ID"].head(5), g.loc[~valid, "PFAF_ID"].head(5), reasons[:5])
            ]
            mv = shapely.make_valid(geom[~valid])
            a0 = shapely.area(geom[~valid])
            a1 = shapely.area(mv)
            r["make_valid_max_rel_area_change"] = float(np.max(np.abs(a1 - a0) / np.maximum(a0, 1e-12)))
            r["make_valid_result_types"] = dict(Counter(shapely.get_type_id(mv).tolist()))
        b = shapely.bounds(geom)
        r["bounds"] = [float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 2].max()), float(b[:, 3].max())]
        width = b[:, 2] - b[:, 0]
        am = width > 180
        r["bbox_wider_than_180"] = int(am.sum())
        r["bbox_wider_than_180_by_region"] = dict(Counter(g.loc[am, "region"]))
        r["bbox_wider_than_180_examples"] = g.loc[am, "PFAF_ID"].head(8).astype(int).tolist()
        r["touch_pm180"] = int(((b[:, 0] <= -179.99999) | (b[:, 2] >= 179.99999)).sum())
        r["touch_pm180_by_region"] = dict(Counter(g.loc[(b[:, 0] <= -179.99999) | (b[:, 2] >= 179.99999), "region"]))
        # area on the authalic sphere (what SUB_AREA follows), for every feature
        r["features_lon_outside_pm180"] = int(((shapely.bounds(geom)[:, 2] > 180) | (shapely.bounds(geom)[:, 0] < -180)).sum())
        g_cl = clamp(g)  # projections wrap x > 180 around the globe; clamp before any area calc
        sph = g_cl.to_crs(SPHERE_CEA).geometry.area.to_numpy() / 1e6
        sph_area[L] = pd.Series(sph, index=g["HYBAS_ID"].to_numpy())
        sa_all = g["SUB_AREA"].to_numpy()
        bad = np.abs(sa_all - sph) > np.maximum(1.0, 0.02 * sph)
        r["sphere_area_sum_km2"] = float(sph.sum())
        r["sub_area_sum_km2"] = float(sa_all.sum())
        r["attr_vs_geom_area_mismatch"] = int(bad.sum())
        r["attr_vs_geom_area_mismatch_by_region"] = dict(Counter(g.loc[bad, "region"]))
        r["attr_vs_geom_area_mismatch_excess_km2"] = float((sa_all - sph)[bad].sum())
        r["attr_vs_geom_area_mismatch_examples"] = [
            {"HYBAS_ID": int(h), "PFAF_ID": int(p), "SUB_AREA": float(a), "sphere_area": round(float(x), 1),
             "bbox": [round(float(v), 3) for v in shapely.bounds(gg)]}
            for h, p, a, x, gg in zip(g.loc[bad, "HYBAS_ID"].head(8), g.loc[bad, "PFAF_ID"].head(8),
                                      sa_all[bad][:8], sph[bad][:8], geom[bad][:8])
        ]
        if L in area_levels:
            ea = g_cl.to_crs(6933)
            a = ea.geometry.area.to_numpy() / 1e6
            sa = g["SUB_AREA"].to_numpy()
            pos = sa > 0
            ratio = a[pos] / sa[pos]
            r["sub_area_zero"] = int((~pos).sum())
            r["sub_area_zero_ea_area_max_km2"] = float(a[~pos].max()) if (~pos).any() else 0.0
            # geodesic (WGS84 ellipsoid) area on a sample, to tell which area SUB_AREA follows
            from pyproj import Geod
            geod = Geod(ellps="WGS84")
            k = rng.choice(np.flatnonzero(pos), size=min(300, int(pos.sum())), replace=False)
            gd = np.array([abs(geod.geometry_area_perimeter(x)[0]) / 1e6 for x in g_cl.geometry.values[k]])
            r["geodesic_over_subarea_median_sample"] = float(np.median(gd / sa[k]))
            r["ea6933_over_geodesic_median_sample"] = float(np.median(a[k] / gd))
            r["ea6933_area_sum_km2"] = float(a.sum())
            r["sub_area_sum_km2"] = float(g["SUB_AREA"].sum())
            r["ea_over_subarea_median"] = float(np.median(ratio))
            r["ea_over_subarea_p01_p99"] = [float(np.percentile(ratio, 1)), float(np.percentile(ratio, 99))]
            r["ea_area_by_region_km2"] = {k: float(v) for k, v in pd.Series(a).groupby(g["region"].values).sum().items()}
        report["levels"][L] = r
        print(f"level {L:2d}: sphere area {r['sphere_area_sum_km2']:,.0f} km2, SUB_AREA {r['sub_area_sum_km2']:,.0f}; "
              f"attr/geom mismatches {r['attr_vs_geom_area_mismatch']} {r['attr_vs_geom_area_mismatch_by_region']} "
              f"excess {r['attr_vs_geom_area_mismatch_excess_km2']:,.0f} km2")
        print(f"level {L:2d}: n={r['n']:,} invalid={r['invalid']} types={r['types']} "
              f"bbox>180={r['bbox_wider_than_180']} {r['bbox_wider_than_180_by_region']} "
              f"bounds={np.round(r['bounds'], 3).tolist()} ({time.time() - t0:.0f}s)", flush=True)
        if r["invalid"]:
            print(f"          reasons={r['invalid_reasons']} by_region={r['invalid_by_region']}")
        if "ea6933_area_sum_km2" in r:
            print(f"          EA area {r['ea6933_area_sum_km2']:,.0f} km2 vs SUB_AREA {r['sub_area_sum_km2']:,.0f}; "
                  f"median EA/SUB_AREA {r['ea_over_subarea_median']:.4f}; geodesic/SUB_AREA "
                  f"{r['geodesic_over_subarea_median_sample']:.4f}; SUB_AREA==0: {r['sub_area_zero']}")

    # ---- 3b: geometric area conservation (exhaustive): sum of children == parent ----------
    for L in range(1, 12):
        t0 = time.time()
        tr = tree.loc[tree["level"] == L + 1, ["HYBAS_ID", "parent_HYBAS_ID"]].copy()
        tr["a"] = tr["HYBAS_ID"].map(sph_area[L + 1])
        s_ch = tr.groupby("parent_HYBAS_ID")["a"].sum()
        pa = sph_area[L].reindex(s_ch.index.astype("int64"))
        diff = s_ch.to_numpy() - pa.to_numpy()
        rel = np.abs(diff) / pa.to_numpy()
        bad = (np.abs(diff) > 0.5) & (rel > 1e-4)
        bad_ids = s_ch.index[bad].astype("int64").to_numpy()
        res = {"families": int(len(s_ch)), "n_bad": int(bad.sum()), "max_abs_diff_km2": float(np.abs(diff).max()),
               "examples": []}
        # for failing families, measure how much of each child lies outside its parent
        if len(bad_ids):
            par = load(L).set_index("HYBAS_ID")
            ch = load(L + 1).join(tree.loc[tree["level"] == L + 1].set_index("HYBAS_ID")[["parent_HYBAS_ID"]],
                                  on="HYBAS_ID")
            for pid in bad_ids[:25]:
                pg = shapely.make_valid(par.loc[pid].geometry)
                kids = ch.loc[ch["parent_HYBAS_ID"] == pid]
                kg = shapely.make_valid(kids.geometry.values)
                out = shapely.area(shapely.difference(kg, pg)) / shapely.area(kg)
                res["examples"].append({
                    "parent_PFAF_ID": int(par.loc[pid, "PFAF_ID"]), "region": par.loc[pid, "region"],
                    "parent_sphere_km2": round(float(sph_area[L][pid]), 1),
                    "children_sphere_km2": round(float(s_ch[pid]), 1),
                    "max_child_outside_share": round(float(out.max()), 4),
                })
        report["geom_area_conservation"][f"{L}->{L + 1}"] = res
        print(f"geom area {L:2d}->{L + 1:2d}: {res['n_bad']} of {res['families']} families off by >0.5 km2 & >1e-4; "
              f"max |diff| {res['max_abs_diff_km2']:.1f} km2 {res['examples'][:3]} ({time.time() - t0:.0f}s)", flush=True)

    # ---- 4: spatial nesting sample ------------------------------------------------------
    leaf = load(12)
    leaf_pts = shapely.point_on_surface(leaf.geometry.values)
    leaf_area = sph_area[12].reindex(leaf["HYBAS_ID"].to_numpy()).to_numpy()
    for L in range(1, 12):
        t0 = time.time()
        par = load(L).set_index("HYBAS_ID")
        ch_all = load(L + 1)
        tr = tree.loc[tree["level"] == L + 1].set_index("HYBAS_ID")
        ch_all = ch_all.join(tr[["parent_HYBAS_ID", "is_passthrough"]], on="HYBAS_ID")
        cand = ch_all.loc[~ch_all["is_passthrough"] & ch_all["parent_HYBAS_ID"].notna()]
        n = min(args.sample, len(cand))
        if n == 0:
            report["nesting"][f"{L}->{L + 1}"] = {"n_sampled": 0, "note": "all children are pass-throughs"}
            print(f"nesting {L:2d}->{L + 1:2d}: no non-pass-through children", flush=True)
            continue
        samp = cand.iloc[rng.choice(len(cand), size=n, replace=False)]
        pids = samp["parent_HYBAS_ID"].astype("int64").to_numpy()
        # repair + prepare each distinct parent once (coarse parents have ~1e6 vertices)
        upar = {}
        for pid in np.unique(pids):
            gp = par.loc[pid].geometry
            gp = gp if shapely.is_valid(gp) else shapely.make_valid(gp)
            shapely.prepare(gp)
            upar[pid] = gp
        pg_ok = np.array([upar[p] for p in pids], dtype=object)
        # (a) leaf-point test, all levels: interior points of every level-12 descendant of the
        #     sampled child must fall inside the parent (area-weighted share outside)
        div = 10 ** (12 - (L + 1))
        leaf_key = leaf["PFAF_ID"].to_numpy() // div
        out_w, out_n, tot_n = [], 0, 0
        for j, (cpf, creg) in enumerate(zip(samp["PFAF_ID"].to_numpy(), samp["region"].to_numpy())):
            m = (leaf_key == cpf) & (leaf["region"].to_numpy() == creg)
            inside = shapely.contains(pg_ok[j], leaf_pts[m])
            w = leaf_area[m]
            out_w.append(float(w[~inside].sum() / w.sum()) if w.sum() > 0 else 0.0)
            out_n += int((~inside).sum())
            tot_n += int(m.sum())
        out_w = np.array(out_w)
        res = {"n_sampled": int(n), "leaf_points_tested": tot_n, "leaf_points_outside_parent": out_n,
               "leaf_area_share_outside_max": float(out_w.max())}
        # (b) exact overlay from level 4 parents down (coarser parents have millions of vertices)
        if L >= 4:
            cg = samp.geometry.values
            cg_ok = np.where(shapely.is_valid(cg), cg, shapely.make_valid(cg))
            inter = shapely.area(shapely.intersection(cg_ok, pg_ok))
            outside = 1 - inter / shapely.area(cg_ok)
            fail = outside > args.outside_tol
            res.update({
                "outside_share_max": float(outside.max()), "outside_share_p99": float(np.percentile(outside, 99)),
                "n_outside_gt_tol": int(fail.sum()),
                "fail_examples": [{"child_PFAF_ID": int(c), "outside_share": float(o)}
                                  for c, o in zip(samp.loc[fail, "PFAF_ID"].head(5), outside[fail][:5])],
            })
        report["nesting"][f"{L}->{L + 1}"] = res
        msg = (f"nesting {L:2d}->{L + 1:2d}: sampled {n} children, {tot_n:,} leaf points, {out_n} outside parent "
               f"(max area share {res['leaf_area_share_outside_max']:.2e})")
        if L >= 4:
            msg += f"; overlay max outside share {res['outside_share_max']:.2e}, >tol {res['n_outside_gt_tol']}"
        print(msg + f" ({time.time() - t0:.0f}s)", flush=True)

    # ---- 5: region overlaps at the finest level -----------------------------------------
    t0 = time.time()
    g12 = load(12)
    regions = sorted(g12["region"].unique())
    rb = {r: g12.loc[g12["region"] == r].total_bounds for r in regions}
    for i, ra in enumerate(regions):
        for rbn in regions[i + 1:]:
            a, b = rb[ra], rb[rbn]
            box = shapely.box(max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))
            if a[0] > b[2] or b[0] > a[2] or a[1] > b[3] or b[1] > a[3]:
                continue
            A = g12.loc[(g12["region"] == ra)]
            B = g12.loc[(g12["region"] == rbn)]
            A = A.loc[A.intersects(box)]
            B = B.loc[B.intersects(box)]
            if len(A) == 0 or len(B) == 0:
                continue
            tree_b = shapely.STRtree(B.geometry.values)
            ia, ib = tree_b.query(A.geometry.values, predicate="intersects")
            if len(ia) == 0:
                report["region_overlap"][f"{ra}-{rbn}"] = {"touching_pairs": 0, "overlap_km2_approx": 0.0}
                continue
            ga = shapely.make_valid(A.geometry.values[ia])
            gb = shapely.make_valid(B.geometry.values[ib])
            ov = shapely.area(shapely.intersection(ga, gb))  # deg^2
            lat = shapely.get_y(shapely.centroid(shapely.intersection(ga, gb)))
            km2 = ov * (111.32 ** 2) * np.cos(np.radians(np.nan_to_num(lat)))
            report["region_overlap"][f"{ra}-{rbn}"] = {
                "touching_pairs": int(len(ia)), "pairs_with_area_gt_0.01km2": int((km2 > 0.01).sum()),
                "overlap_km2_approx": float(km2.sum()),
            }
    print(f"region overlaps (lev12): {report['region_overlap']} ({time.time() - t0:.0f}s)", flush=True)

    # ---- 6: island / high-latitude probes -----------------------------------------------
    pts = shapely.points([p[1] for p in PROBES], [p[2] for p in PROBES])
    st = shapely.STRtree(g12.geometry.values)
    idx_in = st.query(pts, predicate="within")
    inside = set(idx_in[0].tolist())
    near_idx, dist_deg = st.query_nearest(pts, return_distance=True, all_matches=False)
    nearest_tree = dict(zip(near_idx[0].tolist(), near_idx[1].tolist()))
    for k, (name, lon, lat) in enumerate(PROBES):
        j = nearest_tree[k]
        line = shapely.shortest_line(pts[k], g12.geometry.values[j])
        x2, y2 = shapely.get_coordinates(line)[1]
        dkm = 0.0 if k in inside else float(haversine_km(lon, lat, x2, y2))
        rec = {"name": name, "lon": lon, "lat": lat, "inside": k in inside, "nearest_km": round(dkm, 2),
               "nearest_region": g12["region"].iloc[j], "nearest_PFAF_ID": int(g12["PFAF_ID"].iloc[j])}
        report["probes"].append(rec)
    n_in = sum(p["inside"] for p in report["probes"])
    print(f"probes: {n_in}/{len(PROBES)} inside a level-12 basin")
    for p in report["probes"]:
        if not p["inside"]:
            print(f"   MISS {p['name']:<32s} nearest {p['nearest_km']:8.1f} km ({p['nearest_region']})")

    (d / "spatial_report.json").write_text(json.dumps(report, indent=1, default=str))
    print(f"wrote {d / 'spatial_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
