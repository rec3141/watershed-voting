"""Prototype: give HydroBASINS basins human-friendly names.

Names come from Natural Earth (NE) 10m river centerlines (global + North America
+ Europe supplements, English labels from Wikidata via NE `wikidataid`), NE
lakes and marine polygons, and GeoNames cities. NE rivers are conflated onto
the HydroRIVERS network; each basin is then named after the river that flows
along its Pfafstetter main stem ("trunk"), with Upper/Middle/Lower qualifiers
and the largest city as a disambiguator.

Usage (repo root):
    uv run --project pipeline python -I pipeline/scripts/name_basins_prototype.py \
        --hybas 'data/interim/hydrobasins/hybas_lev{lev:02d}.parquet' \
        --rivers data/interim/hydrorivers/rivers_full.parquet \
        --ne-dir data/interim/natural_earth \
        --wikidata data/interim/wikidata/ne_wikidata.parquet \
        --cities data/interim/geonames/cities.parquet \
        --root-pfaf 712 --max-level 8 --probe=-97.14,49.90 \
        --out data/interim/basin_names/proto_712.parquet

--hybas is a template with {lev}; it may point at the merged GeoParquet files or
at the raw regional shapefiles, e.g.
'/vsizip/data/raw/hydrobasins/hybas_na_lev01-12_v1c.zip/hybas_na_lev{lev:02d}_v1c.shp'.
--rivers may be GeoParquet or anything GDAL reads (e.g. the HydroRIVERS gdb).

The root basin (PFAF_ID at some level R) and all of its descendants at levels
R..max-level are named. Everything metric is done in a Lambert azimuthal
equal-area projection centred on the root basin.
"""

from __future__ import annotations

import argparse
import difflib
import re
import time
import unicodedata
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import shapely

# ---------------------------------------------------------------- parameters
SNAP_DIST_M = 3000        # NE centerline sample -> HydroRIVERS reach search radius
SAMPLE_STEP_M = 1000      # spacing of NE sample points
MIN_UPLAND_SKM = 50       # only reaches at least this big can receive NE names
COMPARABLE_UPLAND = 0.5   # candidates within SNAP_DIST must have >= this x max upland
MIN_NAMED_FRAC = 0.15     # a trunk name must cover >= this fraction of trunk length ...
MIN_NAMED_KM = 20         # ... or at least this many km
LAKE_TRUNK_FRAC = 0.5     # trunk >= this fraction inside one named lake -> lake name
CITY_FROM_LEVEL = 6       # always append "(city)" from this level on
DOMINANT_SHARE = 0.5      # COAST=1 group named after its largest river if it drains >= this
COAST_BUFFER_M = 20_000   # coastal basins: buffer used to find the bordering sea
CITY_NEAR_M = 5_000       # a much bigger place this close to the basin may be its qualifier
CITY_NEAR_FACTOR = 3
NEAREST_MAX_M = 100_000   # "near <place>" fallback search radius
WHOLE_RIVER_SPAN = 0.8    # trunk covers >= this share of the named river -> no qualifier
LAKE_BASIN_FACTOR = 3     # basin area > this x lake area -> "<lake> Basin"
QUALS = {
    2: ["Lower", "Upper"],
    3: ["Lower", "Middle", "Upper"],
    4: ["Lower", "Lower Middle", "Upper Middle", "Upper"],
    5: ["Lower", "Lower Middle", "Middle", "Upper Middle", "Upper"],
}
GENERIC = re.compile(
    r"\b(?:river|creek|brook|canal|wash|run|fork|branch|stream|bayou|rio|río|rivière|fleuve|"
    r"lake|reservoir|channel|kill|burn|beck|water|slough|draw|arroyo|wadi)\b",
    re.I,
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- loading
def pfaf_range(root: int, level: int) -> tuple[int, int]:
    r = len(str(root))
    f = 10 ** (level - r)
    return root * f, (root + 1) * f


def read_basins(template: str, level: int, root: int, geometry: bool = True) -> gpd.GeoDataFrame:
    src = template.format(lev=level)
    lo, hi = pfaf_range(root, level)
    if src.endswith(".parquet"):
        filt = [("PFAF_ID", ">=", lo), ("PFAF_ID", "<", hi)]
        if geometry:
            g = gpd.read_parquet(src, filters=filt)
        else:
            g = pd.read_parquet(src, columns=["HYBAS_ID", "PFAF_ID"], filters=filt)
    else:
        g = pyogrio.read_dataframe(
            src, where=f"PFAF_ID >= {lo} AND PFAF_ID < {hi}", read_geometry=geometry,
            use_arrow=True,
        )
    g.columns = [c.upper() if c != "geometry" else c for c in g.columns]
    for c in ("HYBAS_ID", "NEXT_DOWN", "PFAF_ID", "MAIN_BAS"):
        if c in g:
            g[c] = g[c].astype("int64")
    g["level"] = level
    return g


def read_rivers(src: str, bbox: tuple[float, float, float, float]) -> gpd.GeoDataFrame:
    cols = ["HYRIV_ID", "NEXT_DOWN", "MAIN_RIV", "LENGTH_KM", "DIST_DN_KM", "UPLAND_SKM",
            "DIS_AV_CMS", "HYBAS_L12"]
    if src.endswith(".parquet"):
        g = gpd.read_parquet(src, columns=cols + ["geometry"], bbox=bbox)
    else:
        g = pyogrio.read_dataframe(src, columns=cols, bbox=bbox, use_arrow=True)
        g = g.rename_geometry("geometry") if g.geometry.name != "geometry" else g
    g["HYBAS_L12"] = g["HYBAS_L12"].astype("int64")
    g["HYRIV_ID"] = g["HYRIV_ID"].astype("int64")
    g["NEXT_DOWN"] = g["NEXT_DOWN"].astype("int64")
    return g


# ---------------------------------------------------------------- NE names
def _fold(x: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", x.lower())
                   if not unicodedata.combining(c))


def consistent(ne_name, wd_label) -> bool:
    """Does the Wikidata label plausibly name the same river as NE's name?
    Substring match on the first word, or a close spelling ("Schelde"/"Scheldt")."""
    if not (isinstance(ne_name, str) and isinstance(wd_label, str)):
        return False
    a, b = _fold(ne_name), _fold(wd_label)
    if a.split()[0] in b:
        return True
    return difflib.SequenceMatcher(None, a.split()[0], b.split()[0]).ratio() >= 0.75


def river_display_names(ne: gpd.GeoDataFrame, wd: pd.DataFrame | None) -> pd.Series:
    """English display name: Wikidata label if it is consistent with the NE name,
    else NE name + ' River' unless the name already has a generic term."""
    base = ne["name_en"].where(ne["name_en"].notna(), ne["name"])
    # NE name_en is unreliable for some features (e.g. 'Red of the South' on the
    # Red River of the North); prefer `name` as the anchor.
    anchor = ne["name"].where(ne["name"].notna(), base)
    out = anchor.copy()
    if wd is not None:
        lab = ne["wikidataid"].map(wd.set_index("wikidataid")["wd_label_en"])
        ok = np.array([consistent(a, b) for a, b in zip(anchor, lab)], dtype=bool)
        # one consistent feature vouches for every NE feature with the same QID
        # (NE calls the Alpine Rhine "Rhein" and the rest "Rhine", both Q584)
        good_q = set(ne.loc[ok, "wikidataid"])
        ok = ok | (ne["wikidataid"].isin(good_q).to_numpy() & lab.notna().to_numpy())
        out = out.where(~ok, lab)
    else:
        ok = np.zeros(len(ne), dtype=bool)
    # trust Wikidata labels as they are ("Rhine", "Nile"); NE short names get " River"
    need = (~ok) & out.notna() & ~out.fillna("").str.contains(GENERIC, regex=True) & \
        (ne["featurecla"] != "Canal")
    out = out.where(~need, out + " River")
    return out


def conflate(ne: gpd.GeoDataFrame, rivers: gpd.GeoDataFrame) -> pd.DataFrame:
    """Vote NE names onto HydroRIVERS reaches.

    Sample each named NE line every SAMPLE_STEP_M. For each sample, candidate
    reaches are those within SNAP_DIST_M; keep candidates whose upstream area is
    at least COMPARABLE_UPLAND x the largest candidate's (so points on a big river
    never vote for a small tributary next to it), then take the nearest. Each
    reach's name is the name with most votes."""
    big = rivers[rivers["UPLAND_SKM"] >= MIN_UPLAND_SKM]
    lines = ne.explode(index_parts=False).reset_index(drop=True)
    lines = lines[lines.geometry.length > 0]
    pts, owner = [], []
    for i, geom in zip(lines.index, lines.geometry.values):
        n = max(2, int(np.ceil(geom.length / SAMPLE_STEP_M)) + 1)
        d = np.linspace(0, geom.length, n)
        pts.append(shapely.line_interpolate_point(geom, d))
        owner.append(np.full(n, i))
    pts = np.concatenate(pts)
    owner = np.concatenate(owner)
    tree = shapely.STRtree(big.geometry.values)
    pi, ri = tree.query(pts, predicate="dwithin", distance=SNAP_DIST_M)
    cand = pd.DataFrame({"p": pi, "r": ri})
    cand["dist"] = shapely.distance(pts[pi], big.geometry.values[ri])
    cand["up"] = big["UPLAND_SKM"].values[ri]
    cand["maxup"] = cand.groupby("p")["up"].transform("max")
    cand = cand[cand["up"] >= COMPARABLE_UPLAND * cand["maxup"]]
    best = cand.loc[cand.groupby("p")["dist"].idxmin()]
    best["ne_idx"] = owner[best["p"].values]
    best["name"] = lines.loc[best["ne_idx"], "display_name"].values
    best["qid"] = lines.loc[best["ne_idx"], "wikidataid"].values
    best["rank"] = lines.loc[best["ne_idx"], "scalerank"].values
    best["HYRIV_ID"] = big["HYRIV_ID"].values[best["r"].values]
    votes = best.groupby(["HYRIV_ID", "name"]).agg(n=("p", "size"), qid=("qid", "first"),
                                                    scalerank=("rank", "min"))
    votes = votes.reset_index().sort_values(["HYRIV_ID", "n"], ascending=[True, False])
    top = votes.drop_duplicates("HYRIV_ID")
    return top.set_index("HYRIV_ID")[["name", "qid", "scalerank", "n"]]


# ---------------------------------------------------------------- trunks
def main_child_map(rivers: pd.DataFrame) -> dict[int, int]:
    """parent reach -> upstream child with the largest upstream area (Hack /
    Pfafstetter main stem)."""
    r = rivers[rivers["NEXT_DOWN"] > 0]
    idx = r.groupby("NEXT_DOWN")["UPLAND_SKM"].idxmax()
    return dict(zip(idx.index.astype("int64"), r.loc[idx.values, "HYRIV_ID"].astype("int64")))


def trunk_of(reaches: pd.DataFrame, child: dict[int, int]) -> list[int]:
    """Reach ids along the basin's main stem, outlet first."""
    if reaches.empty:
        return []
    inside = set(reaches["HYRIV_ID"].tolist())
    out = int(reaches.sort_values(["UPLAND_SKM", "DIST_DN_KM"], ascending=[False, True])
              ["HYRIV_ID"].iloc[0])
    path = [out]
    while True:
        nxt = child.get(path[-1])
        if nxt is None or nxt not in inside:
            return path
        path.append(nxt)


# ---------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hybas", required=True, help="path template with {lev}")
    ap.add_argument("--rivers", required=True)
    ap.add_argument("--ne-dir", required=True, type=Path)
    ap.add_argument("--wikidata", type=Path)
    ap.add_argument("--cities", required=True, type=Path)
    ap.add_argument("--root-pfaf", required=True, type=int)
    ap.add_argument("--max-level", type=int, default=8)
    ap.add_argument("--probe", default="-97.14,49.90", help="lon,lat to print the chain for")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()

    root = args.root_pfaf
    R = len(str(root))
    levels = list(range(R, args.max_level + 1))

    # basins --------------------------------------------------------------
    basins = pd.concat([read_basins(args.hybas, lv, root) for lv in levels], ignore_index=True)
    basins = gpd.GeoDataFrame(basins, geometry="geometry", crs=4326)
    rootgeom = basins.loc[basins["level"] == R, "geometry"].union_all()
    c = rootgeom.centroid
    laea = f"+proj=laea +lat_0={c.y:.4f} +lon_0={c.x:.4f} +datum=WGS84 +units=m +no_defs"
    bbox = tuple(rootgeom.bounds)
    log(f"root {root}: {len(basins)} basins at levels {levels}; bbox {np.round(bbox, 2)}")
    l12 = read_basins(args.hybas, 12, root, geometry=False)[["HYBAS_ID", "PFAF_ID"]]
    pfaf12 = dict(zip(l12["HYBAS_ID"], l12["PFAF_ID"]))

    # rivers ----------------------------------------------------------------
    rivers = read_rivers(args.rivers, bbox)
    rivers = rivers[rivers["HYBAS_L12"].isin(pfaf12)].copy()
    rivers["pfaf12"] = rivers["HYBAS_L12"].map(pfaf12).astype("int64")
    rivers = rivers.to_crs(laea)
    log(f"{len(rivers):,} HydroRIVERS reaches in root basin")

    # NE names ----------------------------------------------------------------
    wd = pd.read_parquet(args.wikidata) if args.wikidata and args.wikidata.exists() else None
    pad = (bbox[0] - 1, bbox[1] - 1, bbox[2] + 1, bbox[3] + 1)
    ne = gpd.read_parquet(args.ne_dir / "ne_10m_rivers_all.parquet", bbox=pad)
    ne = ne[ne["name"].notna() & (ne["name"].str.strip() != "")].copy()
    ne["display_name"] = river_display_names(ne, wd)
    ne = ne.to_crs(laea)
    votes = conflate(ne, rivers)
    rivers = rivers.join(votes, on="HYRIV_ID")
    if wd is not None:
        # sanity check against Wikidata: reject a name whose matched reaches are far
        # bigger than the river Wikidata describes (NE's Europe supplement labels the
        # whole Loir "Conie" and the Berounka "Uhlava", both small tributaries)
        st = rivers[rivers["name"].notna()].groupby(["name", "qid"]).agg(
            len_km=("LENGTH_KM", "sum"), up75=("UPLAND_SKM", lambda x: x.quantile(0.75)))
        st = st.join(wd.set_index("wikidataid")[["wd_area_km2", "wd_length_km"]], on="qid")
        bad = ((st["wd_area_km2"].notna() & (st["up75"] > 4 * st["wd_area_km2"] + 100)) |
               (st["wd_length_km"].notna() & (st["len_km"] > 5 * st["wd_length_km"] + 30)))
        bad = st[bad].reset_index()
        if len(bad):
            log("rejected (Wikidata size mismatch): " + "; ".join(
                f"{r.name} {r.qid} matched {r.len_km:.0f} km/{r.up75:.0f} km2 vs WD "
                f"{r.wd_length_km} km/{r.wd_area_km2} km2" for r in bad.itertuples()))
            drop = rivers.set_index(["name", "qid"]).index.isin(
                list(zip(bad["name"], bad["qid"])))
            rivers.loc[drop, ["name", "qid", "scalerank", "n"]] = np.nan
    log(f"NE: {len(ne)} named lines; {rivers['name'].notna().sum():,} reaches received a name "
        f"({rivers.loc[rivers['name'].notna(), 'LENGTH_KM'].sum():,.0f} km)")

    lakes = gpd.read_parquet(args.ne_dir / "ne_10m_lakes_all.parquet", bbox=pad)
    lakes = lakes[lakes["name"].notna()].to_crs(laea).reset_index(drop=True)
    lakes["geometry"] = lakes.geometry.buffer(0)
    lake_tree = shapely.STRtree(lakes.geometry.values)
    # reach -> named lake containing the reach midpoint (-1 = none). Names voted onto
    # in-lake reaches (NE 'Lake Centerline' features carry river names through lakes)
    # are kept for the record but ignored for river naming and river extents.
    midpts = shapely.line_interpolate_point(rivers.geometry.values, 0.5, normalized=True)
    pi, li = lake_tree.query(midpts, predicate="within")
    lake_idx = np.full(len(rivers), -1)
    lake_idx[pi] = li
    rivers["lake_idx"] = lake_idx
    rivers["rname"] = rivers["name"].where(rivers["lake_idx"] < 0)

    wide = (bbox[0] - 8, max(bbox[1] - 8, -90), bbox[2] + 8, min(bbox[3] + 8, 90))
    marine = gpd.read_parquet(args.ne_dir / "ne_10m_geography_marine_polys.parquet", bbox=wide)
    marine = marine[marine["name"].notna()].copy()
    # clip to the window before projecting so far-away oceans do not distort
    marine["geometry"] = marine.geometry.clip_by_rect(*wide)
    marine = marine[~marine.geometry.is_empty].to_crs(laea)
    marine = marine.reset_index(drop=True)
    marine["area"] = marine.geometry.area
    marine_tree = shapely.STRtree(marine.geometry.values)
    regions = gpd.read_parquet(args.ne_dir / "ne_10m_geography_regions_polys.parquet", bbox=pad)
    regions = regions.to_crs(laea)
    regions["name"] = [n.title() if isinstance(n, str) and n.isupper() else n
                       for n in regions["name"]]
    adm0 = gpd.read_parquet(args.ne_dir / "ne_10m_admin_0_countries.parquet", bbox=pad,
                            columns=["name", "iso_a3", "adm0_a3", "geometry"]).to_crs(laea)
    adm1 = gpd.read_parquet(args.ne_dir / "ne_10m_admin_1_states_provinces.parquet", bbox=pad,
                            columns=["name", "adm0_a3", "geometry"]).to_crs(laea)
    cities = gpd.read_parquet(args.cities, bbox=pad,
                              columns=["name", "population", "country_code", "admin1_name",
                                       "feature_code", "geometry"])
    # drop neighbourhoods (PPLX) and historical/abandoned/destroyed places. Places
    # with unknown population (0) stay in as last-resort locality qualifiers.
    cities = cities[~cities["feature_code"].isin(["PPLX", "PPLH", "PPLQ", "PPLW"])]
    cities = cities.sort_values("population", ascending=False).to_crs(laea)

    basins = basins.to_crs(laea)
    basins["area_km2"] = basins.geometry.area / 1e6

    # per-basin attributes --------------------------------------------------
    child = main_child_map(rivers)
    rv = rivers.set_index("HYRIV_ID")
    lake_of = dict(zip(rivers["HYRIV_ID"].tolist(), rivers["lake_idx"].tolist()))
    # extent of every named river (outside lakes), per (MAIN_RIV, name)
    named = rivers[rivers["rname"].notna()]
    ext = named.groupby(["MAIN_RIV", "rname"])["DIST_DN_KM"].agg(["min", "max"])

    # city qualifier: largest place inside the basin, unless a place within
    # CITY_NEAR_M of the basin is >= CITY_NEAR_FACTOR x bigger (city centre just
    # across the divide, e.g. Winnipeg for its suburbs' basins)
    bsub = basins[["HYBAS_ID", "geometry"]]
    cin = gpd.sjoin(cities, bsub, predicate="within")
    cin = cin.sort_values("population", ascending=False).drop_duplicates("HYBAS_ID")
    cin = cin.set_index("HYBAS_ID")[["name", "population"]]
    cnear = gpd.sjoin(cities, bsub, predicate="dwithin", distance=CITY_NEAR_M)
    cnear = cnear.sort_values("population", ascending=False).drop_duplicates("HYBAS_ID")
    cnear = cnear.set_index("HYBAS_ID")[["name", "population"]]
    city_of = cin.reindex(bsub["HYBAS_ID"])
    better = cnear["population"].reindex(city_of.index) >= \
        CITY_NEAR_FACTOR * city_of["population"].fillna(0)
    city_of[better] = cnear.reindex(city_of.index)[better]
    city_of = city_of.dropna()
    # nearest place of any size (for wilderness basins; used only to disambiguate)
    rp = gpd.GeoDataFrame(bsub[["HYBAS_ID"]], geometry=bsub.geometry.representative_point(),
                          crs=laea)
    nearest = gpd.sjoin_nearest(rp, cities[["name", "geometry"]], max_distance=NEAREST_MAX_M)
    nearest = nearest.drop_duplicates("HYBAS_ID").set_index("HYBAS_ID")["name"]

    # countries by area share
    ov = gpd.overlay(bsub, adm0[["name", "geometry"]], how="intersection", keep_geom_type=True)
    ov["a"] = ov.geometry.area
    ov["share"] = ov["a"] / ov.groupby("HYBAS_ID")["a"].transform("sum")
    ov = ov[ov["share"] >= 0.005].sort_values(["HYBAS_ID", "share"], ascending=[True, False])
    countries = ov.groupby("HYBAS_ID").apply(
        lambda d: [f"{n} ({s:.0%})" for n, s in zip(d["name"], d["share"])], include_groups=False)
    ov1 = gpd.overlay(bsub, adm1[["name", "geometry"]], how="intersection", keep_geom_type=True)
    ov1["a"] = ov1.geometry.area
    ov1 = ov1.sort_values(["HYBAS_ID", "a"], ascending=[True, False])
    n_adm1 = ov1[ov1["a"] > 1e6].groupby("HYBAS_ID").size()
    main_adm1 = ov1.drop_duplicates("HYBAS_ID").set_index("HYBAS_ID")["name"]

    recs = []
    for b in basins.itertuples():
        lv, pf = b.level, b.PFAF_ID
        div = 10 ** (12 - lv)
        reaches = rivers[(rivers["pfaf12"] // div) == pf]
        trunk = trunk_of(reaches, child)
        tr = rv.loc[trunk] if trunk else rv.iloc[0:0]
        trunk_km = float(tr["LENGTH_KM"].sum())
        need = min(MIN_NAMED_KM, MIN_NAMED_FRAC * trunk_km)
        rec = dict(HYBAS_ID=b.HYBAS_ID, PFAF_ID=pf, level=lv, area_km2=round(b.area_km2),
                   coast=int(b.COAST), endo=int(b.ENDO), trunk_km=round(trunk_km, 1),
                   outlet_upland_skm=float(tr["UPLAND_SKM"].iloc[0]) if len(tr) else np.nan)
        kind, base, qid, pos = None, None, None, np.nan

        # 1) lake: >= LAKE_TRUNK_FRAC of the trunk inside one named lake, or the
        #    basin drains out of a lake (leading run of in-lake trunk reaches)
        if len(tr):
            li = tr["lake_idx"].to_numpy()
            ln = tr["LENGTH_KM"].to_numpy()
            pick = -1
            if (li >= 0).any():
                per = pd.Series(ln[li >= 0]).groupby(li[li >= 0]).sum()
                if per.max() >= LAKE_TRUNK_FRAC * trunk_km:
                    pick = int(per.idxmax())
                elif li[0] >= 0 and lake_of.get(int(tr["NEXT_DOWN"].iloc[0]), -1) != li[0]:
                    # the basin drains *out of* the lake (the reach below the outlet is
                    # not in the same lake): Lake Winnipeg basin, not the Saskatchewan,
                    # whose trunk merely ends inside the lake polygon
                    run = 0.0
                    for k in range(len(li)):
                        if li[k] != li[0]:
                            break
                        run += ln[k]
                    if run >= need:
                        pick = int(li[0])
            if pick >= 0:
                kind, base = "lake", lakes["name"].values[pick]
                qid = lakes["wikidataid"].values[pick]
                # a basin much bigger than its lake is that lake's drainage basin
                if b.geometry.area > LAKE_BASIN_FACTOR * lakes.geometry.values[pick].area:
                    base = f"{base} Basin"

        # 2) river: first name met walking up from the outlet that covers enough trunk.
        # Lumped coastal groups (COAST=1, common at levels 1-4) qualify only when one
        # river system drains most of the group.
        dominant = len(tr) and float(tr["UPLAND_SKM"].iloc[0]) >= DOMINANT_SHARE * b.area_km2
        if kind is None and (b.COAST == 0 or dominant) and len(tr):
            nm = tr[tr["rname"].notna()]
            if len(nm):
                tot = nm.groupby("rname")["LENGTH_KM"].sum()
                rank = nm.groupby("rname")["scalerank"].min()
                order = list(dict.fromkeys(nm["rname"].tolist()))  # outlet-first
                # among names covering enough trunk, the most important (lowest NE
                # scalerank) wins, ties to the longest. Keeps "Red" (rank 7) over the
                # longer Assiniboine (rank 8), and "Rhine" over the delta's "Lek".
                ok_names = [n for n in order if tot[n] >= need]
                if ok_names:
                    best_rank = min(rank[n] for n in ok_names)
                    order = [n for n in ok_names if rank[n] == best_rank]
                    # tie on scalerank: the longest on the trunk ("Rhine" vs delta "Lek")
                    order = sorted(order, key=lambda n: -tot[n])
                for n in order:
                    if tot[n] >= need:
                        kind, base = "river", n
                        seg = nm[nm["rname"] == n]
                        q = seg["qid"].dropna()
                        qid = q.iloc[0] if len(q) else None
                        mr = int(seg["MAIN_RIV"].iloc[0])
                        lo, hi = ext.loc[(mr, n)]
                        mid = (seg["DIST_DN_KM"].min() + seg["DIST_DN_KM"].max()) / 2
                        pos = 0.5 if hi - lo < 1 else float((mid - lo) / (hi - lo))
                        # whole-river basin: trunk spans most of the named river
                        span = (seg["DIST_DN_KM"].max() - seg["DIST_DN_KM"].min()) / max(hi - lo, 1)
                        rec["river_span"] = round(float(span), 2)
                        rec["main_riv"] = mr
                        break

        # 3) coast
        if kind is None and b.COAST == 1:
            # the sea the basin borders most: largest overlap with a 20 km buffer
            ring = b.geometry.buffer(COAST_BUFFER_M)
            hits = marine_tree.query(ring, predicate="intersects")
            if len(hits):
                ov_a = shapely.area(shapely.intersection(marine.geometry.values[hits], ring))
                m = marine.iloc[hits[int(np.argmax(ov_a))]]
            else:
                m = marine.iloc[int(np.argmin(marine.geometry.distance(b.geometry).values))]
            kind, base, qid = "coast", f"{m['name']} Coast", m["wikidataid"]
            if len(tr) and tr["rname"].notna().any():
                rec["largest_river"] = tr.loc[tr["rname"].notna(), "rname"].iloc[0]

        # 4) a named lake inside the basin; closed basins -> geographic region
        if kind is None:
            hits = lake_tree.query(b.geometry, predicate="intersects")
            # only lakes lying mostly inside the basin
            hits = [h for h in hits if shapely.intersection(lakes.geometry.values[h], b.geometry).area
                    >= 0.5 * lakes.geometry.values[h].area]
            if len(hits):
                big = max(hits, key=lambda h: lakes.geometry.values[h].area)
                kind, base = "lake_basin", f"{lakes['name'].values[big]} Basin"
                qid = lakes["wikidataid"].values[big]
        if kind is None and b.ENDO > 0:
            hit = regions[regions.geometry.contains(b.geometry.representative_point())]
            if len(hit):
                kind, base = "closed", f"{hit.iloc[0]['name']} closed basin"

        rec.update(kind=kind, base_name=base, name_qid=qid, position=pos)
        if b.HYBAS_ID in city_of.index:
            cty = city_of.loc[b.HYBAS_ID]
            rec.update(city=cty["name"], city_pop=int(cty["population"]))
        rec["near_place"] = nearest.get(b.HYBAS_ID)
        rec["admin1_main"] = main_adm1.get(b.HYBAS_ID)
        rec["n_admin1"] = int(n_adm1.get(b.HYBAS_ID, 0))
        rec["countries"] = countries.get(b.HYBAS_ID, [])
        rec["n_countries"] = len(rec["countries"])
        c = b.geometry.representative_point()
        rec["_x"], rec["_y"] = c.x, c.y
        recs.append(rec)

    df = pd.DataFrame(recs)
    for col in ("city", "city_pop", "river_span", "main_riv", "largest_river"):
        if col not in df:
            df[col] = np.nan
    df["parent_pfaf"] = np.where(df["level"] > R, df["PFAF_ID"] // 10, -1)

    # 5) unnamed: inherit the nearest named ancestor as "<river> tributaries"
    by = df.set_index("PFAF_ID")
    for i in df.index[df["kind"].isna()]:
        p = df.at[i, "parent_pfaf"]
        while p in by.index and pd.isna(by.at[p, "kind"]) and p > 0:
            p = by.at[p, "parent_pfaf"]
        if p in by.index and by.at[p, "kind"] in ("river", "lake"):
            df.at[i, "kind"] = "tributary"
            df.at[i, "base_name"] = f"{by.at[p, 'base_name']} tributaries"
        else:
            df.at[i, "kind"] = "place"
            df.at[i, "base_name"] = (f"{df.at[i, 'city']} area" if isinstance(df.at[i, "city"], str)
                                     else f"{df.at[i, 'admin1_main']} (unnamed)")

    # 6) Upper/Middle/Lower: rank by position among basins of one level that are
    #    named after the same river (same name, same MAIN_RIV system)
    df["qualifier"] = ""
    whole = df["river_span"].fillna(0) >= WHOLE_RIVER_SPAN
    cand = df[(df["kind"] == "river") & ~whole]
    for _, g in cand.groupby(["level", "base_name", "main_riv"]):
        n = len(g)
        if n == 1:
            continue
        if n <= 5:
            ranks = g["position"].rank(method="first").astype(int) - 1
            labels = [QUALS[n][r] for r in ranks]
        else:
            labels = [QUALS[5][int(min(4, max(0, p * 5)))] for p in g["position"]]
        df.loc[g.index, "qualifier"] = labels
    df["short_name"] = (df["qualifier"] + " " + df["base_name"]).str.strip()
    coarse_river = (df["kind"] == "river") & (df["level"] < CITY_FROM_LEVEL)
    df.loc[coarse_river, "short_name"] = df.loc[coarse_river, "short_name"] + " Basin"

    # 7) disambiguate: city, else "near <place>", else compass point, else PFAF id
    df["display_name"] = df["short_name"]
    dup = df.duplicated(["level", "display_name"], keep=False)
    # skip the city when the name already contains it ("Lake Winnipeg (Winnipeg)")
    has_city = df["city"].notna() & (df["kind"] != "place") & ~pd.Series(
        [isinstance(c, str) and c in n for c, n in zip(df["city"], df["short_name"])],
        index=df.index)
    add = (dup | (df["level"] >= CITY_FROM_LEVEL)) & has_city
    df.loc[add, "display_name"] = df.loc[add, "short_name"] + " (" + df.loc[add, "city"] + ")"
    dup = df.duplicated(["level", "display_name"], keep=False)
    add = dup & ~has_city & df["near_place"].notna() & ~pd.Series(
        [isinstance(c, str) and c in n for c, n in zip(df["near_place"], df["display_name"])],
        index=df.index)
    df.loc[add, "display_name"] = df.loc[add, "display_name"] + " (near " + \
        df.loc[add, "near_place"] + ")"
    dup = df.duplicated(["level", "display_name"], keep=False)
    for _, g in df[dup].groupby(["level", "display_name"]):
        ang = np.degrees(np.arctan2(g["_y"] - g["_y"].mean(), g["_x"] - g["_x"].mean()))
        pts = ["east", "northeast", "north", "northwest", "west", "southwest", "south",
               "southeast"]
        out = []
        for d, a in zip(g["display_name"], ang):
            w = pts[int(((a + 22.5) % 360) // 45)]
            # "(Winnipeg)" -> "(Winnipeg, north)"; "Lake X" -> "Lake X (north)"
            out.append(f"{d[:-1]}, {w})" if d.endswith(")") else f"{d} ({w})")
        df.loc[g.index, "display_name"] = out
    left = df.duplicated(["level", "display_name"], keep=False)
    df.loc[left, "display_name"] = df.loc[left, "display_name"] + " [" + \
        df.loc[left, "PFAF_ID"].astype(str) + "]"
    df = df.drop(columns=["_x", "_y"])

    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(args.out, index=False)
    log(f"wrote {len(df)} names -> {args.out}")
    print(df.groupby("level")["kind"].value_counts().unstack(fill_value=0).to_string())
    print("unique display names per level:",
          df.groupby("level")["display_name"].nunique().to_dict(),
          "rows:", df.groupby("level").size().to_dict())

    # probe chain
    lon, lat = map(float, args.probe.split(","))
    pt = gpd.GeoSeries(gpd.points_from_xy([lon], [lat]), crs=4326).to_crs(laea).iloc[0]
    hit = basins[basins.geometry.contains(pt)][["HYBAS_ID"]].merge(df, on="HYBAS_ID")
    print(f"\nchain at {lon},{lat}:")
    for r in hit.sort_values("level").itertuples():
        print(f"  L{r.level:<2} {r.PFAF_ID:<10} {r.kind:<10} {r.display_name:<45} "
              f"{r.area_km2:>9,} km2  {', '.join(r.countries)}")


if __name__ == "__main__":
    main()
