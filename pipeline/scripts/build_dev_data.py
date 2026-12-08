"""Build dev GeoJSON for the site skeleton (a stand-in for basins.pmtiles until tiling lands).

Writes HydroBASINS levels 1..--max-level as a *collapsed* tree (one feature per distinct polygon,
pass-through chains merged into a level range l0..l1), carrying the feature properties from
docs/research/districting-methods.md §8.3, so the client written against these files works
unchanged on the real tiles:

    nid, ne   nested-set range (u contains v  <=>  nid_u <= nid_v < ne_u)
    l0, l1    level range of the collapsed node
    f         bit flags: 1 leaf · 4 manual grouping (levels 1-3) · 8 coastal lump · 16 endorheic
    pf        Pfafstetter code at l0 (string)
    pop, pp   population and parent population (exactly additive: leaves summed upward)
    a         area km² (HydroBASINS SUB_AREA)

In this dev build, "leaf" means "reaches --max-level", not level 12, so multi-member units are
much more common than they will be in the real build.

Population: GHS-POP zonal sums (exactextract) over the leaf polygons, summed up the tree.
Without --ghs, pop/pp are omitted and the site shows the basins without districting.

Usage (from the repo root):
  uv run --project pipeline python -I pipeline/scripts/build_dev_data.py \
      --ghs data/raw/ghs_pop/GHS_POP_E2025_GLOBE_R2023A_4326_30ss_V1_0.tif
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

FLAG_LEAF, FLAG_MANUAL, FLAG_COAST, FLAG_ENDO = 1, 4, 8, 16
# Simplification tolerance (degrees) by the level a polygon first appears at. Topology between
# neighbours is NOT preserved; slivers are acceptable in dev data, never in the real tiles.
TOL = {1: 0.08, 2: 0.06, 3: 0.04, 4: 0.03, 5: 0.025, 6: 0.02, 7: 0.012, 8: 0.008}


def drop_small_parts(geoms: gpd.GeoSeries, min_area: float) -> gpd.GeoSeries:
    """Remove island parts smaller than min_area (deg²), always keeping each feature's largest part."""
    import shapely

    out = []
    for g in geoms.values:
        parts = shapely.get_parts(g)
        if len(parts) <= 1:
            out.append(g)
            continue
        areas = shapely.area(parts)
        keep = (areas >= min_area) | (areas == areas.max())
        out.append(shapely.multipolygons(parts[keep]) if keep.sum() > 1 else parts[keep][0])
    return gpd.GeoSeries(out, index=geoms.index, crs=geoms.crs)


def collapse_tree(tree_path: Path, max_level: int) -> pd.DataFrame:
    cols = ["level", "HYBAS_ID", "PFAF_ID", "parent_HYBAS_ID", "SUB_AREA", "COAST", "ENDO",
            "first_HYBAS_ID", "region"]
    t = pd.read_parquet(tree_path, columns=cols)
    t = t[t.level <= max_level]
    span = t.groupby("first_HYBAS_ID")["level"].agg(l0="min", l1="max")
    first = t[t.HYBAS_ID == t.first_HYBAS_ID].set_index("HYBAS_ID")
    nodes = span.join(first[["PFAF_ID", "parent_HYBAS_ID", "SUB_AREA", "COAST", "ENDO", "region"]])
    nodes.index.name = "id"
    hyb2first = t.set_index("HYBAS_ID").first_HYBAS_ID
    # parent_HYBAS_ID is nullable (NA at level 1): map it to the parent's collapsed node id.
    nodes["parent"] = (nodes.parent_HYBAS_ID.astype("Float64").map(hyb2first)
                       .fillna(0).astype("int64"))
    nodes["leaf"] = nodes.l1 == max_level
    nodes = nodes.reset_index()

    kids = nodes[nodes.parent > 0].groupby("parent").size()
    bad = nodes[~nodes.leaf & ~nodes.id.isin(kids[kids >= 2].index)]
    if len(bad):
        print(f"warning: {len(bad)} non-leaf nodes with < 2 children")
    return nodes


def nested_set(nodes: pd.DataFrame) -> pd.DataFrame:
    """Depth-first numbering, children by Pfafstetter digit, so containment is a range test."""
    order = nodes.sort_values(["PFAF_ID", "region"])
    children: dict[int, list[int]] = {}
    for nid_, par in zip(order.id, order.parent):
        children.setdefault(int(par), []).append(int(nid_))
    nid, ne, counter = {}, {}, 0
    stack = [(r, False) for r in reversed(children.get(0, []))]
    while stack:
        v, done = stack.pop()
        if done:
            ne[v] = counter
            continue
        nid[v] = counter
        counter += 1
        stack.append((v, True))
        stack.extend((c, False) for c in reversed(children.get(v, [])))
    nodes["nid"] = nodes.id.map(nid)
    nodes["ne"] = nodes.id.map(ne)
    assert nodes.nid.notna().all(), "tree has nodes unreachable from the roots"
    return nodes


def load_geometry(hb: Path, nodes: pd.DataFrame) -> gpd.GeoDataFrame:
    parts = []
    for lvl, ids in nodes.groupby("l0").id:
        g = gpd.read_parquet(hb / f"hybas_lev{lvl:02d}.parquet", columns=["HYBAS_ID", "geometry"])
        parts.append(g[g.HYBAS_ID.isin(set(ids))])
    g = pd.concat(parts, ignore_index=True).rename(columns={"HYBAS_ID": "id"})
    return gpd.GeoDataFrame(nodes.merge(g, on="id", how="left"), geometry="geometry", crs="EPSG:4326")


def add_population(gdf: gpd.GeoDataFrame, ghs: Path) -> gpd.GeoDataFrame:
    from exactextract import exact_extract

    # Join by row order: exactextract keeps input order, but it can't carry 10-digit HYBAS_IDs
    # (pybind int cast fails) and it treats a column named "id" as its own feature index.
    leaves = gdf[gdf.leaf][["geometry"]].reset_index(drop=True)
    ids = gdf.loc[gdf.leaf, "id"].to_numpy()
    t = time.time()
    zs = exact_extract(str(ghs), leaves, "sum", output="pandas")
    assert len(zs) == len(ids), "exactextract dropped features"
    print(f"zonal sums over {len(leaves):,} leaves in {time.time() - t:.0f}s")
    leaf_pop = dict(zip(ids, np.nan_to_num(zs["sum"].to_numpy(), nan=0.0)))
    # Post-order sum: a child's l0 is always deeper than its parent's, so visiting nodes by
    # decreasing l0 finishes every child before its parent.
    tot = {v: (leaf_pop.get(v, 0.0) if lf else 0.0) for v, lf in zip(gdf.id, gdf.leaf)}
    for v, par in gdf.sort_values("l0", ascending=False)[["id", "parent"]].itertuples(index=False):
        if par:
            tot[par] += tot[v]
    gdf["pop"] = gdf.id.map(tot).round().astype("int64")
    P = int(gdf.loc[gdf.parent == 0, "pop"].sum())
    gdf["pp"] = gdf.parent.map(dict(zip(gdf.id, gdf["pop"]))).fillna(P).astype("int64")
    bad = (gdf["pp"] < gdf["pop"]).sum()
    assert bad == 0, f"{bad} nodes with pop > parent pop"
    print(f"world population in polygons: {P:,}")
    return gdf


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--hydrobasins", default="data/interim/hydrobasins", type=Path)
    ap.add_argument("--ghs", type=Path, help="GHS-POP GeoTIFF in EPSG:4326")
    ap.add_argument("--max-level", type=int, default=6)
    ap.add_argument("--rivers", default="data/interim/natural_earth/ne_10m_rivers_lake_centerlines.parquet",
                    type=Path)
    ap.add_argument("--borders", default="data/raw/natural_earth_extra/ne_10m_admin_0_boundary_lines_land.zip",
                    type=Path)
    ap.add_argument("--out", default="site/data/dev", type=Path)
    ap.add_argument("--precision", type=int, default=3, help="coordinate decimals")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    nodes = nested_set(collapse_tree(a.hydrobasins / "tree.parquet", a.max_level))
    gdf = load_geometry(a.hydrobasins, nodes)
    if a.ghs:
        gdf = add_population(gdf, a.ghs)

    gdf["f"] = (gdf.leaf * FLAG_LEAF + (gdf.l0 <= 3) * FLAG_MANUAL + (gdf.COAST == 1) * FLAG_COAST
                + (gdf.ENDO > 0) * FLAG_ENDO).astype("int64")
    gdf["pf"] = gdf.PFAF_ID.astype(str)
    gdf["a"] = gdf.SUB_AREA.round().astype("int64")
    for lvl, tol in TOL.items():
        m = gdf.l0 == lvl
        if m.any():
            g = drop_small_parts(gdf.loc[m, "geometry"], (3 * tol) ** 2)
            gdf.loc[m, "geometry"] = g.simplify(tol, preserve_topology=True)

    keep = ["nid", "ne", "l0", "l1", "f", "pf", "a"] + (["pop", "pp"] if a.ghs else [])
    out = gdf[keep + ["geometry"]].sort_values("nid")
    out.to_file(a.out / "basins.geojson", driver="GeoJSON", COORDINATE_PRECISION=a.precision)

    rv = gpd.read_parquet(a.rivers)
    rv = rv[rv.featurecla.str.contains("River|Lake Centerline", na=False)]
    rv = gpd.GeoDataFrame({"name": rv["name"].fillna(""), "sr": rv["scalerank"].astype("int64")},
                          geometry=rv.geometry.simplify(0.005), crs=rv.crs)
    rv.to_file(a.out / "rivers.geojson", driver="GeoJSON", COORDINATE_PRECISION=a.precision)

    bd = gpd.read_file(f"/vsizip/{a.borders}")
    bd = gpd.GeoDataFrame(geometry=bd.geometry.simplify(0.005), crs=bd.crs)
    bd.to_file(a.out / "borders.geojson", driver="GeoJSON", COORDINATE_PRECISION=a.precision)

    meta = {
        "built": time.strftime("%Y-%m-%d %H:%M"),
        "maxLevel": a.max_level,
        "nodes": int(len(out)),
        "leaves": int(gdf.leaf.sum()),
        "population": int(out.loc[out.l0 == 1, "pop"].sum()) if a.ghs else None,
        "popSource": f"GHS-POP ({a.ghs.name})" if a.ghs else None,
    }
    (a.out / "meta.json").write_text(json.dumps(meta, indent=1))
    for p in sorted(a.out.glob("*")):
        print(f"{p.stat().st_size / 1e6:8.2f} MB  {p}")


if __name__ == "__main__":
    main()
