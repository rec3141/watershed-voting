# HydroBASINS v1c: the backbone geometry

Research note for watershed-voting. Retrieved and processed 2026-12-07.

## What it is

HydroBASINS v1c (Lehner & Grill 2013) is WWF/McGill's global set of nested sub-basin polygons,
derived from the 15 arc-second (~500 m) HydroSHEDS v1 flow-direction grid. It gives 12 levels
of Pfafstetter-coded basins, from 9 continental units at level 1 down to about 1.03 million
sub-basins at level 12 (mean 130.6 km²). We downloaded the **standard format (no lakes)**,
levels 1–12, for all 9 regions. This is the same geometry that BasinATLAS/HydroATLAS attributes
join to by `HYBAS_ID` (see [basinatlas.md](basinatlas.md)).

How the polygons were built (TechDoc §2): a basin is split wherever two branches with ≥ 100 km²
upstream area meet. Sub-basins > 250 km² are cut further along the main stem. Small coastal
catchments are lumped into coastal units of up to 500 km² (700 km² north of 60°N), with nearby
small islands folded in. Quality is lower north of 60°N, where there is no SRTM and the DEM is
HYDRO1k.

How it is coded (TechDoc §2.2):

* **Levels 1–3 were assigned by hand.** Level 1 is 9 "continents": 1 Africa, 2 Europe,
  3 Siberia, 4 Asia, 5 Australia/Oceania, 6 South America, 7 North America, 8 North American
  Arctic, 9 Greenland. Level 2 splits each continent into ≤ 9 large units. At level 3 the
  largest river basins break out. Islands and endorheic regions were grouped by hand so they
  still nest.
* **From level 4 on it is standard Pfafstetter**: 4 largest tributaries get even digits and the
  inter-basins get odd digits, with two HydroBASINS twists:
  * a **trailing `0` means "not subdivided at this level"**, so the basin is repeated unchanged
    (these are the "pass-through" nodes below);
  * a `0` digit *alongside* siblings 1–9 marks a lumped **endorheic sink** (or a few coastal
    units), so a parent can have 10 children.

## Files produced

| Path | What | Size |
|---|---|---|
| `data/raw/hydrobasins/hybas_{af,ar,as,au,eu,gr,na,sa,si}_lev01-12_v1c.zip` | original downloads | 2.62 GB total |
| `data/raw/hydrobasins/<region>/hybas_<region>_lev<LL>_v1c.{shp,dbf,shx,prj,sbn,sbx,shp.xml}` | unzipped shapefiles (+ TechDoc PDF copy) | 8.8 GB with zips |
| `data/raw/hydrobasins/docs/` | HydroBASINS TechDoc v1c, HydroSHEDS TechDoc v1.4 (license text) | 0.7 MB |
| `data/raw/hydrobasins/SHA256SUMS.tsv`, `download_log.txt` | checksums and download log | |
| `data/interim/hydrobasins/hybas_lev01.parquet` … `hybas_lev12.parquet` | global GeoParquet per level (sizes in the table below) | 2.92 GB total |
| `data/interim/hydrobasins/tree.parquet` | parent/child table, 3,786,228 rows | 70.6 MB |
| `data/interim/hydrobasins/nesting_report.json`, `spatial_report.json`, `coverage_pop_ghs2025.json`, `*.log` | validation output | |

Scripts (all take data paths as arguments):

* `pipeline/scripts/download_hydrobasins.py`: parallel ranged downloader with resume, prints sha256.
* `pipeline/scripts/merge_hydrobasins.py`: 9 regions → one GeoParquet per level.
* `pipeline/scripts/hydrobasins_tree.py`: builds `tree.parquet` and checks prefix nesting.
* `pipeline/scripts/hydrobasins_spatial_checks.py`: validity, antimeridian, areas, spatial nesting,
  region overlaps and island coverage probes.
* `pipeline/scripts/hydrobasins_coverage_pop.py`: population outside coverage, given a
  population raster.

```sh
P="uv run --project pipeline python -I"
$P pipeline/scripts/download_hydrobasins.py data/raw/hydrobasins
for r in af ar as au eu gr na sa si; do unzip -q -o data/raw/hydrobasins/hybas_${r}_lev01-12_v1c.zip -d data/raw/hydrobasins/$r; done
$P pipeline/scripts/merge_hydrobasins.py data/raw/hydrobasins data/interim/hydrobasins   # ~40 s
$P pipeline/scripts/hydrobasins_tree.py data/interim/hydrobasins                        # ~10 s
$P pipeline/scripts/hydrobasins_spatial_checks.py data/interim/hydrobasins              # ~10 min
$P pipeline/scripts/hydrobasins_coverage_pop.py data/interim/hydrobasins \
   data/raw/ghs_pop/GHS_POP_E2025_GLOBE_R2023A_4326_30ss_V1_0.tif data/interim/hydrobasins/coverage_pop_ghs2025.json
```

## Provenance

Retrieved 2026-12-07 from the public HydroSHEDS download server (no login, no click-through).
Base URL: `https://data.hydrosheds.org/file/HydroBASINS/standard/`. File timestamps inside the
zips are 2014-07-25. The server reports a source last-modified date of 2022-04-10 and an upload
to the current CDN of 2024-12-06.

| Dataset | Version | URL | Size (bytes) | sha256 |
|---|---|---|---|---|
| HydroBASINS Africa (af) | v1c std, lev01-12 | …/standard/hybas_af_lev01-12_v1c.zip | 549,296,874 | `6b331a6e89d56c3a542dcee39a7e6e8700d0cf7c94083c5946c7db0d262a48d6` |
| HydroBASINS N. American Arctic (ar) | v1c | …/standard/hybas_ar_lev01-12_v1c.zip | 144,269,656 | `03412d62c4e77d81bc71802d30ab122122830e622b664fb75bb0ae6dc0de59ee` |
| HydroBASINS Central & SE Asia (as) | v1c | …/standard/hybas_as_lev01-12_v1c.zip | 376,386,706 | `5f2a9c384829b59a22b2857c79bc294602aaa29c8794abd1e7bd7cf01057cc4a` |
| HydroBASINS Australia & Oceania (au) | v1c | …/standard/hybas_au_lev01-12_v1c.zip | 194,799,278 | `0d92e803d5b18837c811d133be87ea1fc4a1b7362c974a694e423c9bbcb479b8` |
| HydroBASINS Europe & Middle East (eu) | v1c | …/standard/hybas_eu_lev01-12_v1c.zip | 360,873,795 | `26e11e89c5b2dc5088bffff0bfaa5d8ff51e94143b1b576c9eba8b5ccbff7be8` |
| HydroBASINS Greenland (gr) | v1c | …/standard/hybas_gr_lev01-12_v1c.zip | 47,908,359 | `86905f5d029f191f0446dd3010fb484af38e5223a354ebe8aff3fea163e07d0d` |
| HydroBASINS N. America & Caribbean (na) | v1c | …/standard/hybas_na_lev01-12_v1c.zip | 316,655,770 | `c33bc1e2201e2643ca991479658a422c0283fd35a8642db6dab498287ba9889d` |
| HydroBASINS South America (sa) | v1c | …/standard/hybas_sa_lev01-12_v1c.zip | 334,160,720 | `fb012e48419bda0a7f4d0ebc56efcd906ad0e3bde324b9c70fac9693e2d21a72` |
| HydroBASINS Siberia (si) | v1c | …/standard/hybas_si_lev01-12_v1c.zip | 291,137,752 | `e18f7b66b25ef49d63a0698f57614045f55d4fb8533f636ab655b6405db02f6a` |
| HydroBASINS Technical Documentation | v1.c (July 2014) | https://data.hydrosheds.org/file/technical-documentation/HydroBASINS_TechDoc_v1c.pdf | 269,329 | `5b042271b41cd855a3c72fc9156baae6bc73ad72297ccd0e8f9ae99a1241b570` |
| HydroSHEDS Technical Documentation (has the license, Appendix A) | v1.4 (April 2022) | https://data.hydrosheds.org/file/technical-documentation/HydroSHEDS_TechDoc_v1_4.pdf | 475,736 | `66d20ae9365c9c4a410a5af4bd27954ae6a736dce8f45f2fd1475f0fdfa407e4` |

Integrity: every zip passes `unzip -t` (CRC check). The server publishes a SHA-1 only for the
Greenland zip (`x-bz-content-sha1: 9e1e6b0296077dce1eaa60013c3d763a029f18e2`), and ours matches.
Each zip carries an identical copy of the TechDoc PDF (same sha256 as above).

### License and attribution

HydroBASINS is covered by the **HydroSHEDS version 1 License Agreement** (HydroSHEDS TechDoc
v1.4, Appendix A). The product page says the data are "freely available for scientific,
educational and commercial use". **It is not CC-BY.** It is a bespoke WWF license. The points
that matter for us:

* We may use, reproduce and display the data to build derivative works, and distribute them
  incorporated in those works (§2.1.1–2.1.2). A public map of derived districts fits this.
* "In no event shall Licensee license or distribute the Licensed Materials as a stand-alone
  product" (§2.1.2). **Don't ship the raw HydroBASINS layers as a download.** Publishing
  derived, attributed tiles inside the site is the intended use.
* Exhibit B gives a **required attribution** text, which goes on the site's about/credits page
  and in any data notes. Fill in the product name ("watershed-voting"):
  > This product watershed-voting incorporates data from the HydroSHEDS version 1 database which
  > is © World Wildlife Fund, Inc. (2006-2022) and has been used herein under license. WWF has not
  > evaluated the data as altered and incorporated within watershed-voting, and therefore gives no
  > warranty regarding its accuracy, completeness, currency or suitability for any particular
  > purpose. Portions of the HydroSHEDS v1 database incorporate data which are the intellectual
  > property rights of © USGS (2006-2008), NASA (2000-2005), ESRI (1992-1998), CIAT (2004-2006),
  > UNEP-WCMC (1993), WWF (2004), Commonwealth of Australia (2007), and Her Royal Majesty and the
  > British Crown and are used under license. The HydroSHEDS v1 database and more information are
  > available at https://www.hydrosheds.org.
* Citation (HydroBASINS TechDoc §4.2): *Lehner, B., Grill G. (2013): Global river hydrography
  and network routing: baseline data and new approaches to study the world's large river
  systems. Hydrological Processes, 27(15): 2171–2186. Data is available at www.hydrosheds.org.*
  Link to https://www.hydrosheds.org where possible.
* Other clauses: no endorsement or use of WWF marks without consent (§8), no warranty (§4),
  and the license can be terminated at WWF's discretion (§7). The records/audit clause (§10.7)
  is written for commercial redistributors.
  Flag for the project owner: the license is permissive in practice but **not an open license**.
  By the brief's rule ("accepting non-open terms") this is a judgment call. The download needs no
  click-through, and the brief named this dataset explicitly, so I went ahead. The owner should
  confirm they are comfortable with the WWF terms.

## Schema

### Per-level GeoParquet (`hybas_levLL.parquet`)

GeoParquet 1.1, WKB geometry, EPSG:4326 (WGS84 lon/lat), zstd, 50k-row row groups, with a
`bbox` covering column for spatial filtering. Rows are sorted by `PFAF_ID`, so siblings are
contiguous and spatially clustered.

| Column | Type | Meaning |
|---|---|---|
| `region` | str | regional file it came from: af ar as au eu gr na sa si (added) |
| `level` | int8 | 1–12 (added) |
| `HYBAS_ID` | int64 | unique ID, 10 digits: region code (1 af, 2 eu, 3 si, 4 as, 5 au, 6 sa, 7 na, 8 ar, 9 gr), 2-digit level, 6-digit HydroSHEDS sub-basin ID, side digit (always 0 in the standard format). Unique within a level, and globally because of the level digits |
| `NEXT_DOWN` | int64 | `HYBAS_ID` of the next downstream basin at the same level, 0 = outlet/sink. Endorheic sinks with `ENDO=2` and `NEXT_DOWN>0` are *virtual* links |
| `NEXT_SINK` | int64 | next downstream sink (endorheic sink or ocean outlet) |
| `MAIN_BAS` | int64 | outlet basin of the whole river system |
| `DIST_SINK`, `DIST_MAIN` | float64 | km along the river network to the next sink / main outlet |
| `SUB_AREA` | float64 | polygon area, km², 0.1 km² precision (see area gotchas) |
| `UP_AREA` | float64 | total upstream area including itself, km² |
| `PFAF_ID` | int64 | Pfafstetter code with *L* digits at level *L* |
| `ENDO` | int8 | 0 not endorheic, 1 part of an endorheic basin, 2 endorheic sink |
| `COAST` | int8 | 1 = lumped coastal unit |
| `ORDER` | int8 | classical stream order of the main river, 0 for coastal units |
| `SORT` | int32 | original record order (downstream → upstream) within the regional file |
| `geometry` | Polygon/MultiPolygon | |

Topology fields (`NEXT_DOWN`, `NEXT_SINK`, `MAIN_BAS`) are complete and self-consistent per
level: 0 dangling `NEXT_DOWN` and 0 cross-region links at every level. **Regions are
hydrologically independent**, so merging them doesn't break any river network.

### Tree (`tree.parquet`)

One row per basin per level (3,786,228 rows):
`level, HYBAS_ID, PFAF_ID, parent_HYBAS_ID, parent_PFAF_ID, n_children, SUB_AREA, UP_AREA,
NEXT_DOWN, COAST, ENDO, region`, plus

* `is_passthrough`: this row is an identical copy of its parent (see below);
* `first_level`, `first_HYBAS_ID`: the coarsest level at which this exact basin appears, and its
  ID there. Use `first_HYBAS_ID` to de-duplicate repeated basins;
* `pfaf_n_pieces`: 2 where one Pfafstetter unit is stored as two features (antimeridian, below).

`parent_PFAF_ID = PFAF_ID // 10`. The parent is looked up in the same region first. Every parent
was found in its own region, so the cross-region fallback was never needed. `parent_*` is null
at level 1. `n_children` is 0 at level 12, the finest level distributed.

## Feature counts, sizes, areas

| Level | Features | Distinct (non-pass-through) | Pass-through copies | Median SUB_AREA km² | p99 SUB_AREA km² | GeoParquet MB | OGC-invalid geoms |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10 | 10 | 0 | 14,431,875 | 29,131,773 | 19.0 | 10 |
| 2 | 62 | 61 | 1 (1.6%) | 1,886,402 | 7,233,084 | 25.1 | 56 |
| 3 | 292 | 291 | 1 (0.3%) | 274,443 | 3,102,377 | 32.8 | 209 |
| 4 | 1,342 | 1,179 | 163 (12.1%) | 56,832 | 678,585 | 50.7 | 416 |
| 5 | 4,734 | 3,827 | 907 (19.2%) | 17,472 | 163,094 | 74.5 | 708 |
| 6 | 16,397 | 13,149 | 3,248 (19.8%) | 5,318 | 41,413 | 111.6 | 1,192 |
| 7 | 57,646 | 46,542 | 11,104 (19.3%) | 1,537 | 10,926 | 173.6 | 1,957 |
| 8 | 190,675 | 150,420 | 40,255 (21.1%) | 476 | 3,064 | 274.3 | 3,230 |
| 9 | 508,190 | 376,314 | 131,876 (26.0%) | 201 | 968 | 417.9 | 5,177 |
| 10 | 941,012 | 635,892 | 305,120 (32.4%) | 138.5 | 444 | 560.6 | 6,671 |
| 11 | 1,031,785 | 150,031 | 881,754 (85.5%) | 135.4 | 249 | 587.1 | 6,919 |
| 12 | 1,034,083 | 3,918 | 1,030,165 (99.6%) | 135.3 | 248 | 588.1 | 6,932 |

* 3,786,228 basin-rows in all, but only **1,381,634 distinct polygons**. The other 2,404,594
  rows (63.5%) are pass-through copies. Level 12 adds just 3,918 new basins, and level 11 adds
  150,031, so for practical purposes **level 10–11 is already the finest breakdown** for most of the planet.
* Level-12 mean area is 130.6 km², the product-page figure. 45,741 level-12 basins are under
  10 km², 6,715 are under 1 km², and 31 have `SUB_AREA = 0.0`: one-pixel slivers of
  ~0.03–0.05 km² that round to zero. Ignoring the Fiji artifacts below, the largest level-12
  basin is 1,214 km², a lumped coastal unit in the Canadian Arctic (~89–91°W, 76–77°N).
* Level 1 has 10 features for the 9 continent codes, because Siberia (`3`) comes as two pieces
  (see antimeridian). Level 2 has 61 Pfafstetter units per continent:
  1:8, 2:9, 3:7, 4:9, 5:7, 6:7, 7:8, 8:6, 9:1.
  Level 3 has 291 units.
* By region at level 12: af 230,028; eu 137,658; si 99,680; as 160,508; au 83,929;
  sa 136,157; na 122,251; ar 46,882; gr 16,990.

**Global land area.** Computed from the geometry (equal-area projection on the authalic sphere,
R = 6,371,007.2 m), coverage is **134,816,054 km² at every level**. The one exception is level 7,
which is 52 km² short (an African gap, below). The WGS84-ellipsoid area (EPSG:6933) is 134,822,425
km². The `SUB_AREA` attribute does **not** sum consistently: 134.62 M km² at level 1, 134.90 M at
level 2, 134.97 M at levels 3–6, and 135.009 M at levels 8–12. The product page's "135.0 million
km²" matches the inflated attribute sum. The real covered area is ≈ **134.8 M km²**. The reason
is a handful of corrupt `SUB_AREA` values around Fiji (gotcha 1).

`SUB_AREA` is computed on a sphere. At level 8, per-feature area on the authalic sphere matches
it with median |deviation| 0.004% (p1–p99 ratio 0.9990–1.0011, basins > 10 km²). The
WGS84-geodesic area differs by up to ~1% depending on latitude (e.g. +0.8% in Greenland).

## Nesting validation

### Digit-prefix nesting (exhaustive, all 3.79 M rows)

**Every basin at level L+1 (L = 1..11) has a parent at level L with
`PFAF_ID == child_PFAF_ID // 10`.** There are 0 orphans, 0 childless parents (no basin
disappears), 0 child/parent region mismatches, and every PFAF_ID has exactly L digits. The
parent is always in the same regional file. HYBAS_ID structure checks out too: region digit,
level digits, side digit 0 and 10 digits throughout.

This includes **levels 1–3, which were coded by hand but still nest strictly by digit
prefix.** They just aren't "true" Pfafstetter, with tributaries on even digits and inter-basins
on odd. Each of the 9 level-1 continents has 1–9 children (Greenland has 1). One single-child pass-through at
1→2 (Greenland `9 → 91`) and one at 2→3 (Siberia `36 → 361`) carry a non-zero last digit,
because the trailing-0 convention only starts at level 4.

Children per parent, counted per feature, so the two antimeridian pieces count separately:

| Transition | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1→2 | 2 | | | | | 2 | 2 | 2 | 2 | |
| 2→3 | 2 | 6 | 17 | 9 | 8 | 5 | 5 | 4 | 6 | |
| 3→4 | 163 | | 1 | | 1 | 3 | 3 | 2 | 74 | 45 |
| 4→5 | 907 | 4 | 6 | 4 | 12 | 6 | 11 | 10 | 288 | 94 |
| 5→6 | 3,249 | 10 | 12 | 15 | 18 | 17 | 25 | 30 | 1,155 | 203 |
| 6→7 | 11,104 | 23 | 54 | 56 | 60 | 65 | 85 | 76 | 4,523 | 351 |
| 7→8 | 40,256 | 115 | 223 | 155 | 393 | 116 | 675 | 312 | 14,992 | 409 |
| 8→9 | 131,876 | 895 | 9,003 | 633 | 14,737 | 863 | 13,560 | 925 | 18,030 | 153 |
| 9→10 | 305,120 | 67,283 | 90,445 | 13,779 | 23,216 | 2,620 | 4,026 | 424 | 1,269 | 8 |
| 10→11 | 881,754 | 34,965 | 19,953 | 2,560 | 1,178 | 291 | 183 | 68 | 59 | 1 |
| 11→12 | 1,030,165 | 1,145 | 367 | 47 | 40 | 14 | 3 | 2 | 2 | |

* **Exactly 1 child** means a pass-through. **9** is the classic full Pfafstetter split. 2–8
  children are normal at fine levels, where small basins run out of tributaries; the digit set is
  then 1..n, e.g. `12`, `123`, `12345`.
* **10 children (digits 0–9) is the only case above 9**: 1,264 families, levels 3→4 to 10→11.
  None has more than 10. In all, 1,971 children carry a `0` digit *alongside* siblings, sometimes
  in smaller families such as `0123`. That `0` child is a lumped **endorheic sink** (`ENDO = 2`,
  1,833 of them) or a coastal unit (`COAST = 1`, 137). **Expect ≤ 10, not ≤ 9.**
* A parent never has 0 children, and digit `0` is never used for anything else.

### Spatial nesting

* **Exhaustive area check, every family at every level.** The sum of the children's geometric
  area equals the parent's to < 0.5 km² in all 2,752,145 parent families, with two exceptions:
  * Europe, level 2→3: about **224 km²** near 11.16°E 59.18°N (Glomma/Göta älv divide,
    Norway–Sweden) is in level-2 unit `24`, but at level 3 it belongs to `251`, a child of `25`.
    So `251` sticks 0.08% outside its parent.
  * Africa, level 6→7→8: a **52.6 km² hole in level 7** at 26.06°E 15.56°S (Zambia, Kafue
    area). No level-7 basin covers it, even though level-6 `122619` and level-8 `12261950` do.
    So the level-7 family of `122619` is 52.6 km² short, and the pass-through `12261950` is
    2% bigger than its level-7 "copy" `1226195`. This is the only pass-through whose area changes.
* **Sampled geometric containment** (400 random non-pass-through children per transition, seed
  42). Interior points of all their level-12 descendants must fall inside the parent, and from
  level 4 on, the exact overlay share of child area outside the parent is measured:
  * Leaf-point test: **0 points outside the parent at every transition except 2→3**, where 1
    leaf point (area share 9.3×10⁻⁴) of one child falls outside: the Norway–Sweden case above.
    In all, 2.5 M leaf points were tested: 1.02 M at 1→2, 1.03 M at 2→3, 329 k at 3→4, and
    down to 400 at 11→12.
  * Exact overlay, levels 4→5 … 11→12: the maximum share of child area outside the parent is
    1.2×10⁻¹⁴, i.e. float noise. 0 children exceed the 10⁻³ tolerance.
* **Regions don't overlap.** Neighbouring regional files (af–eu, ar–na, as–eu, as–si, eu–si,
  na–sa) touch along shared borders at level 12, with ≤ 10⁻¹⁰ km² of overlap in total.
* Boundaries are coincident across levels, since all levels are dissolves of the same level-0
  sub-basins. Children tile their parent with no slivers, apart from the two cases above.

## Pass-through nodes

When a basin is too small to subdivide at the next level, HydroBASINS repeats it unchanged with a
trailing `0` (TechDoc §2.2, "skips"). Counts are in the table above: 12–33% of features at
levels 4–10, 85.5% at level 11, 99.6% at level 12.

**How to detect them**, all equivalent in this data:

1. The parent has exactly one child **Pfafstetter code** (count child codes per `parent_PFAF_ID`,
   not features: see the antimeridian pieces). This is `tree.is_passthrough`.
2. From level 4 on: `PFAF_ID % 10 == 0` **and** it is the only child. A `0` with siblings is an
   endorheic sink, not a pass-through.
3. `SUB_AREA` and `UP_AREA` are identical to the parent's (all 2,404,594 pass-through rows
   except the African case above).
4. `HYBAS_ID % 10_000_000` equals the parent's (same 6-digit sub-basin ID + side digit; only the
   2 level digits differ). This holds for 100% of pass-throughs.
5. Geometry: identical up to float noise (max Hausdorff distance 3×10⁻¹⁴°), but **not
   byte-identical**. Only 16–99% of sampled copies are WKB-equal, and some aren't even
   `shapely.equals` because of 1e-14 coordinate jitter or a different ring start. Don't detect
   them by geometry hashing. Use the tree.

`tree.first_level` / `first_HYBAS_ID` collapse each chain of copies to its first appearance.
Of the 1,034,083 level-12 basins, 584,410 first appear at level 10, 246,819 at level 9 and
148,411 at level 11.

## Geometry validity

* No null or empty geometries. Types are Polygon and MultiPolygon. 1.5% of level-12 features are
  multipart, up to all 10 at level 1 (islands).
* **OGC-invalid geometries**: 6,932 at level 12 (0.67%), rising to 100% of level-1 continents
  (table above). Nearly all are `Ring Self-intersection`, the classic raster-derived artifact
  where two pixel corners touch. There are 1–3 `Interior is disconnected` per level from level 5
  on. Areas are unaffected. They're valid under ESRI's shapefile rules. **Run
  `shapely.make_valid` (or `buffer(0)`) before overlay, union or dissolve operations.**
  Tile builders and point-in-polygon tests cope fine as they are.
* The polygons are vectorized 15″ pixel edges. Mean vertices per feature are 161 k at level 1,
  3.5 k at level 4, 361 at level 7 and 76 at level 12, which is 78.7 M vertices and 588 MB of
  zstd GeoParquet at level 12. **Tiles will need simplification per zoom.** Because levels share
  boundaries, a topology-preserving simplifier (shared arcs, e.g. mapshaper/TopoJSON-style) avoids gaps between neighbours and
  between levels.

## Antimeridian (Siberia, Arctic, Fiji)

* **No polygon crosses ±180°** (0 features with a bbox wider than 180° at any level). Basins
  are cut at the meridian and the pieces are stored separately, sometimes in **different
  regional files**:
  * **Chukotka at negative longitudes** (−180 to −169.66°, 64.2–71.6°N, 117,001.5 km², 886
    level-12 basins, including the western-hemisphere part of Wrangel Island) is in the **`ar`
    file** (HYBAS_ID prefix 8) but carries **Siberian Pfafstetter codes** (prefix 3). At levels 1–7 the same PFAF_ID
    exists twice, as an `si` piece and an `ar` piece: `3, 35, 353, 3530, 35301, 35302, 353020,
    3530200`. For example, level-5 `35302` is 2,498.7 km² (si) + 5,236.9 km² (ar). From level 8
    on, the pieces have distinct codes. `tree.pfaf_n_pieces = 2` flags these rows.
    **PFAF_ID is therefore not unique per level** (9 duplicate rows in total), but
    `(PFAF_ID, region)` is.
  * **Western Aleutians west of 180°** (e.g. Attu, 172.9°E) are in the **`si` file** with
    Siberian codes (`355…`). The rest of the Aleutians and Alaska are in `ar`.
  * **Fiji**: Viti Levu and Vanua Levu are in `au`, which stops at 180°. **Fiji land east of 180°
    is missing**: the Lau group, and the eastern edge of Taveuni (Somosomo probe 2.7 km from the
    nearest basin).
* Four vertices in the `au` file sat at lon 180.0006. When projected (Web Mercator, equal-area,
  …) they wrap around the globe and turn three small Fiji polygons into globe-spanning slivers.
  **`merge_hydrobasins.py` clamps longitudes to [-180, 180]** (4 vertices, ≤ 70 m shift).
  Pass `--no-clamp` to keep the originals.
* For the web map, polygons already split at ±180 render without wrap-around artifacts. Basins
  straddling the antimeridian draw as two polygons sharing a key. To show them as one district, dissolve the
  pieces by `(level, PFAF_ID)` or join on `PFAF_ID`.

## What is not covered

* **Antarctica** is not included (southernmost coordinate −55.99°).
* **Remote oceanic islands** outside the 9 regional extents are missing entirely, including
  (point probes, listed in `spatial_report.json`): Hawaii, French Polynesia/Tahiti, Cook
  Islands, Niue, Pitcairn, Samoa and American Samoa, Tonga, Tokelau, Wallis & Futuna, Fiji's Lau
  group, Kiritimati (Line Is.), Chatham Is., Easter Island, Bermuda, Azores, Cape Verde,
  St Helena, Ascension, Tristan da Cunha, South Georgia, Mauritius, Réunion, Seychelles (Mahé),
  Maldives, Christmas Island (AU), Cocos, Diego Garcia, Kerguelen, Heard, Bouvet.
  **Covered**, for contrast: Tuvalu, Kiribati (Gilberts, Banaba), Marshall Is., Nauru, Fiji west
  of 180°, Vanuatu, Solomons, New Caledonia, FSM, Palau, Guam/Saipan, Galápagos, Falklands,
  Comoros, Malta, Singapore, Bahrain, Svalbard, Franz Josef Land, Jan Mayen, Faroes, Iceland,
  Macquarie, Lord Howe, Norfolk, Socotra, Andamans, Okinawa, Ogasawara, Wrangel Island, the
  Aleutians (Attu, Adak, Unalaska).
* **The Caspian Sea surface is not covered** (probe 142 km from the nearest basin): it is
  treated as a sink outside the polygons. Other lakes **are** inside basin polygons in the
  standard format (Victoria, Superior, Baikal, Titicaca, Great Salt Lake, Ladoga, Great Bear).
  Lake surfaces get sub-basins with valid topology but meaningless internal boundaries
  (TechDoc §2.3).
* **Population outside coverage** (GHS-POP R2023A 2025, 30″, from the ghs_pop agent's raster;
  pixel-centre rasterization of level 1, via `hydrobasins_coverage_pop.py`):
  **13.0 M of 8.192 B people (0.16%) fall outside every basin.**
  * 6.6 M are in 1° cells with no basin at all, i.e. the missing islands. The largest are
    the Hawaiian Islands ~1.46 M (Oʻahu ~1.08 M), Mauritius 1.25 M (+ Rodrigues 0.04 M),
    Réunion ~1.0 M, Cape Verde ~0.57 M, Maldives 0.31 M, Samoa + American Samoa ~0.26 M,
    Tahiti 0.24 M, Azores 0.18 M, Seychelles 0.11 M, Tonga 0.09 M and Bermuda 0.06 M.
  * 6.4 M are coastal fringe pixels in cells that do have basins: coastline mismatch,
    reclaimed land, ports and near-shore islets. The largest cells are Lima-Callao 0.26 M,
    Incheon/Seoul coast 0.17 M, Tianjin 0.13 M, Manila 0.08 M, Pearl River Delta 0.08 M, the
    Visayas ~0.24 M and Dakar 0.05 M.
* **Data quality north of 60°N is lower** (HYDRO1k DEM instead of SRTM, TechDoc §2).

## Gotchas

1. **Corrupt `SUB_AREA`/`UP_AREA` for Fiji and for level-1 Australia.** The pattern is
   consistent with the source areas having been computed on polygons that wrapped around the
   globe at 180°.

   | Level | PFAF_ID (au) | SUB_AREA = UP_AREA | area from geometry |
   |---|---|---:|---:|
   | 1 | 5 | 10,803,829.4 | 10,998,207.1 |
   | 2 | 55 | 141,098.2 | 53,244.5 |
   | 3–6 | 552, 5520, 55200, 552000 | 175,335.2 | 19,007.4 |
   | 7 | 5520007 / 5520008 / 5520009 | 65,263.4 / 115,569.9 / 7,104.7 | 6,232.2 / 14.1 / 158.3 |
   | 8 | 55200077 / 55200080 / 55200090 | 70,037.8 / 115,569.9 / 7,104.7 | 1,457.8 / 14.1 / 158.3 |
   | 9–12 | …771… / …800… / …900… | 71,330.5 / 115,569.9 / 7,104.7 | 165.2 / 14.1 / 158.3 |

   All of them are outlets (`NEXT_DOWN = 0`), so nothing downstream inherits the error. Every
   other feature matches its geometry to within 2% (or 1 km²) on the authalic sphere.
   **Recompute area from geometry**, e.g. `to_crs("+proj=cea +R=6371007.181")`, after clamping
   longitudes. Don't use `SUB_AREA` for density or totals.
2. **PFAF_ID is not unique within a level** because of the Chukotka antimeridian pieces (9
   duplicate rows, levels 1–7). Key on `HYBAS_ID`, or on `(region, PFAF_ID)`, and dissolve
   pieces when you need one node per Pfafstetter unit. HYBAS_ID's region digit is the *file*
   region, not the Pfafstetter continent: the `ar` pieces have HYBAS_ID 8… but PFAF 3….
3. **Pass-through copies** make up 63.5% of rows (99.6% at level 12). Their geometry is the
   same but not byte-identical, so detect them with the tree, not by hashing.
4. **Up to 10 children per parent**: `0` is a sibling digit for endorheic sinks (1,971 cases).
   Code that assumes digits 1–9 will drop them.
5. **Levels 1–3 are hand-made groupings, not watersheds.** A level-1 "continent" such as Africa
   contains basins draining to different oceans, plus islands and endorheic regions. From level 4
   on, odd digits are **inter-basins**: the local catchment of a stretch of main stem, which
   receives inflow from upstream rather than being a closed watershed. Only even digits are
   whole tributary basins. This matters for wording on the site ("your watershed" vs "your
   Pfafstetter unit").
6. **OGC-invalid rings** (0.7% at level 12, most of the coarse levels). Run `make_valid` before
   overlay or dissolve. The area change is ≤ 5×10⁻¹⁴ relative.
7. **Longitudes up to 180.0006** in the `au` source make projected polygons wrap. Clamp them;
   the merged parquets already are clamped.
8. **Coverage holes**: missing remote islands (6.6 M people), the coastal fringe (6.4 M people,
   pixel centres just outside the HydroSHEDS land mask), and the Caspian Sea. There is also the
   52.6 km² level-7 hole in Zambia.
9. **Virtual endorheic links**: `ENDO = 2` with `NEXT_DOWN > 0` is a virtual connection, used so
   that small closed basins route to the larger basin (TechDoc §3.2). For upstream/downstream
   population, decide whether to follow these links. They aren't surface flow.
10. **`HYBAS_ID` changes with level** (the level digits). To follow one basin across levels, use
    `first_HYBAS_ID` or `HYBAS_ID % 10_000_000`. The suffix is unchanged for pass-throughs, and
    for a subdivided basin it carries over to exactly one child: digit 1, the outlet
    inter-basin, in > 99% of cases (all but one parent at every level).
11. `SUB_AREA` has 0.1 km² precision. 31 one-pixel level-12 slivers have `SUB_AREA = 0`.
12. The **lake-surface sub-basins** in the standard format have arbitrary internal boundaries.
    That's harmless for population, but they look odd on a map. Overlay HydroLAKES for display.

## Recommendation for the pipeline

1. **Use HydroBASINS v1c standard levels 1–12 as the district tree, as merged here.** Prefix
   nesting is exact everywhere, and spatial nesting is exact apart from two tiny,
   documented exceptions (224 km² and 52.6 km²). BasinATLAS joins 1:1 on `HYBAS_ID`.
2. **Node key: `(level, PFAF_ID)`**, after dissolving the 9 si+ar antimeridian piece pairs at
   levels 1–7. Keep `HYBAS_ID` for joins to BasinATLAS and HydroRIVERS. `tree.parquet` gives
   parents, child counts and pass-through flags directly.
3. **Population: zonal stats once at level 12, then roll up by `parent_HYBAS_ID` (or PFAF
   prefix)**, as PLAN.md says. The roll-up makes every level consistent by construction, and the
   two small geometric exceptions don't matter for the sums. Zonal stats only need the 1,034,083
   level-12 leaves, because every coarser basin is a union of leaves.
4. **District rule `pop ≤ T < parent_pop` works with pass-throughs.** A copy has
   `pop == parent_pop`, so it's never selected while its parent qualifies, and only the topmost
   copy can be a district. For tiles, **emit each distinct polygon once with a level range
   `[first_level, last_level]`** instead of 12 copies. That's 1.38 M features instead of 3.79 M
   (−63%). Leaves (level 12, `n_children = 0`) with `pop > T` must become multi-member seats.
   Level-12 median area is 135 km², so dense cities will hit this.
5. **Areas from geometry**, not `SUB_AREA` (gotcha 1). Store an `area_km2` computed on the
   authalic sphere.
6. **Handle the 13 M uncovered people explicitly**:
   1. Coastal-fringe pixels: snap them to the nearest level-12 basin within ~10 km. Their
      ancestors follow automatically.
   2. Missing islands (6.6 M people): add synthetic island basins from a land-polygon source
      (Natural Earth 10 m land / geoBoundaries) as extra leaves under the nearest level-1–3
      unit, with a reserved code. Or show them as "outside the watershed map" with a clear
      note. **This needs a design decision.** Hawaiʻi, Mauritius, Réunion, Cape Verde, the
      Maldives and Polynesia would otherwise have no district.
7. **Tiles**: simplify per zoom with shared-arc (topology-preserving) simplification so
   neighbouring basins and nested levels stay gap-free. Show levels 1–3 only at low zooms, and
   label them as regions rather than watersheds (gotcha 5).
8. Credit WWF/HydroSHEDS with the Exhibit B text, cite Lehner & Grill (2013), and **don't offer
   the raw basin layers as a download** (license §2.1.2).

## Blockers

None. Everything was public, with no account, API key or click-through. The license is a
custom WWF agreement rather than an open license (see License above). The owner should confirm
it is acceptable.

## References

* Lehner, B., Grill, G. (2013). Global river hydrography and network routing: baseline data and
  new approaches to study the world's large river systems. *Hydrological Processes* 27(15):
  2171–2186. https://doi.org/10.1002/hyp.9740
* Lehner, B., Verdin, K., Jarvis, A. (2008). New global hydrography derived from spaceborne
  elevation data. *Eos* 89(10): 93–94.
* Verdin, K.L., Verdin, J.P. (1999). A topological system for delineation and codification of
  the Earth's river basins. *Journal of Hydrology* 218: 1–12.
* HydroBASINS product page: https://www.hydrosheds.org/products/hydrobasins
