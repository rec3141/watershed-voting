# HydroRIVERS v1.0 + HydroLAKES v1.0: river network, modelled discharge, lakes

Research note for watershed-voting. Retrieved 2026-12-07.

## What they are

**HydroRIVERS v1.0** (Lehner & Grill 2013; tech doc Oct 2019) is the vector river network
extracted from the HydroSHEDS 15 arc-second (~500 m) flow-direction grid. A stream starts
wherever upstream area ≥ 10 km² **or** modelled mean discharge ≥ 0.1 m³/s. The network is
split into **reaches** (confluence to confluence) that carry:

* a topology pointer (`NEXT_DOWN`);
* the id of the river system's mouth reach (`MAIN_RIV`);
* upstream area and three stream orders;
* the long-term (1971–2000) **mean natural discharge** `DIS_AV_CMS`, from the 0.5° WaterGAP 2.2
  model downscaled to 15″. Against 3,003 GRDC gauges this gives R² = 0.99 and sMAPE 35%
  (13% for rivers ≥ 100 m³/s);
* the id of the **HydroBASINS level-12 basin** containing the reach (`HYBAS_L12`, standard
  no-lakes format v1c).

**There are no river names.**

**HydroLAKES v1.0** (Messager et al. 2016) holds shoreline polygons for **1,427,688** lakes and
reservoirs ≥ 10 ha, including the Caspian. Attributes cover area, volume, depth, residence
time, discharge through the lake, pour point, a GRanD reservoir link, and a sparse `Lake_name`.
There is no key linking it to HydroRIVERS. The river lines simply run through the lakes as flow
paths.

## Files produced

All outputs are GeoParquet 1.1 (EPSG:4326, WKB, zstd-9, bbox covering column) unless noted.
Rows are sorted by `HYRIV_ID`.

| File (`data/interim/hydrorivers/`) | Filter | Reaches | Length (km) | Vertices | Size |
|---|---|---:|---:|---:|---:|
| `rivers_full.parquet` | all | 8,477,883 | 35,849,512 | 48.3 M | 430.5 MB |
| `rivers_dis_ge_1000.parquet` | DIS_AV_CMS ≥ 1000 (≡ ORD_FLOW ≤ 3) | 61,732 | 195,592 | 0.27 M | 4.0 MB |
| `rivers_dis_ge_100.parquet` | ≥ 100 (≡ ORD_FLOW ≤ 4) | 273,191 | 860,675 | 1.25 M | 15.9 MB |
| `rivers_dis_ge_10.parquet` | ≥ 10 (≡ ORD_FLOW ≤ 5) | 857,210 | 2,778,580 | 4.09 M | 46.1 MB |
| `rivers_dis_ge_1.parquet` | ≥ 1 (≡ ORD_FLOW ≤ 6) | 2,383,921 | 9,005,482 | 12.8 M | 124.3 MB |
| `l12_outflow.parquet` (plain Parquet) | one row per HydroBASINS lev12 basin | 1,034,083 rows | | | 57.7 MB |
| `basin_outflow_by_level.parquet` (plain) | one row per HydroBASINS basin, levels 1–12 | 3,786,220 rows | | | 67.0 MB |
| `mouth_check.csv`, `top_river_mouths.csv` | sanity check, top 40 mouths by discharge | | | | |
| `_summary.json`, `basin_outflow_by_level_qa.json` | counts and QA numbers | | | | |

For reference, the ≥ 0.1 m³/s subset (ORD_FLOW ≤ 7) would hold 6,267,143 reaches. That file was
not written.

| File (`data/interim/hydrolakes/`) | Rows | Size |
|---|---:|---:|
| `hydrolakes_polys.parquet` (all 21 official attributes, MultiPolygon) | 1,427,688 | 953.8 MB |
| `_summary.json` | | |

Scripts (in `pipeline/scripts/`). They need nothing beyond the pipeline env, and each reads its
zip in place through GDAL `/vsizip/`, so no unzip is needed.

* `hydrorivers_process.py SRC OUT_DIR [--thresholds 1000,100,10,1] [--hybas-lev12 PATH] [--skip-rivers]`.
  It writes the full and subset GeoParquets and `l12_outflow.parquet`. With `--hybas-lev12` it also
  adds the pour-point correction and HydroBASINS columns. The full run takes about 1 min and peaks
  at about 10 GB RAM.
* `hydrorivers_rollup.py RIVERS L12_OUTFLOW OUT`: roll-up to levels 1–12, about 5 s.
* `hydrorivers_mouth_check.py RIVERS_SUBSET OUT_DIR`: the discharge sanity check.
* `hydrolakes_process.py SRC OUT_DIR`: lakes GeoParquet and statistics, about 20 s.

Commands used:

```
uv run --project pipeline python -I pipeline/scripts/hydrorivers_process.py \
  data/raw/hydrorivers/HydroRIVERS_v10.gdb.zip data/interim/hydrorivers \
  --hybas-lev12 data/interim/hydrobasins/hybas_lev12.parquet
uv run --project pipeline python -I pipeline/scripts/hydrorivers_rollup.py \
  data/interim/hydrorivers/rivers_full.parquet data/interim/hydrorivers/l12_outflow.parquet \
  data/interim/hydrorivers/basin_outflow_by_level.parquet
uv run --project pipeline python -I pipeline/scripts/hydrorivers_mouth_check.py \
  data/interim/hydrorivers/rivers_dis_ge_100.parquet data/interim/hydrorivers
uv run --project pipeline python -I pipeline/scripts/hydrolakes_process.py \
  data/raw/hydrolakes/HydroLAKES_polys_v10.gdb.zip data/interim/hydrolakes
```

`--hybas-lev12` reads the merged HydroBASINS table built by the hydrobasins agent
(`data/interim/hydrobasins/hybas_lev12.parquet`). Without it, `l12_outflow` only has the
uncorrected columns and covers only the 1,021,471 basins that contain reaches.

## Provenance

| Dataset | Version | URL | Retrieved | License / attribution | Size (bytes) | sha256 |
|---|---|---|---|---|---:|---|
| HydroRIVERS global, file geodatabase | v1.0 (tech doc Oct 2019) | https://data.hydrosheds.org/file/HydroRIVERS/HydroRIVERS_v10.gdb.zip (landing: https://www.hydrosheds.org/products/hydrorivers) | 2026-12-07 | HydroSHEDS v1 License Agreement (free for non-commercial and commercial use; attribution per Exhibit B; see Gotchas). Cite Lehner, B., Grill, G. (2013) *Hydrological Processes* 27(15): 2171–2186, https://doi.org/10.1002/hyp.9740. Data at www.hydrosheds.org | 618,394,759 | `c0938490d168c6aafdcb62e92a9a1e9b7e9188d20f91698a84d15afdbb5aa262` |
| HydroRIVERS Technical Documentation | v1.0 | https://data.hydrosheds.org/file/technical-documentation/HydroRIVERS_TechDoc_v10.pdf | 2026-12-07 | same | 534,461 | `4afcdb2b54b93793a0196c2795ffe8ba6e7364a2ef31ecc2f783a7dd3b5df573` |
| HydroSHEDS Technical Documentation (contains the license, Appendix A) | v1.4 | https://data.hydrosheds.org/file/technical-documentation/HydroSHEDS_TechDoc_v1_4.pdf | 2026-12-07 | same | 475,736 | `66d20ae9365c9c4a410a5af4bd27954ae6a736dce8f45f2fd1475f0fdfa407e4` |
| HydroLAKES polygons, file geodatabase | v1.0 | https://data.hydrosheds.org/file/hydrolakes/HydroLAKES_polys_v10.gdb.zip (landing: https://www.hydrosheds.org/products/hydrolakes) | 2026-12-07 | **CC BY 4.0**. Authors ask that the whole dataset not be re-hosted in its original format. Cite Messager, M.L., Lehner, B., Grill, G., Nedeva, I., Schmitt, O. (2016) *Nature Communications* 7: 13603, https://doi.org/10.1038/ncomms13603 | 762,519,774 | `1c1303a4882c597b769f4a2beae6c72804c52ad418a0b4078817cf1062116643` |
| HydroLAKES Technical Documentation | v1.0 | https://data.hydrosheds.org/file/technical-documentation/HydroLAKES_TechDoc_v10.pdf | 2026-12-07 | same | 989,557 | `3d1e30abb0691750127fd8e2ff6a149c83f36b93619fb44774476663e0f01f47` |

Download notes:

* No checksums are published. Both zips passed `zipfile.testzip()` (all member CRCs OK).
* data.hydrosheds.org sits behind Cloudflare and gives about 100–200 KB/s per connection.
  HTTP/2 streams were reset mid-transfer (`curl: (92)`).
* What worked: `--http1.1` and ranged 16 MB chunks over 4 connections per file. One range request
  came back as a full-file 200 instead of a 206, so check the HTTP code when chunking.
* The shapefile editions (`HydroRIVERS_v10_shp.zip`, 544 MB; `HydroLAKES_polys_v10_shp.zip`,
  820 MB) and 9 regional HydroRIVERS tiles are also available. They were not needed.

## Schema and key fields

### Rivers GeoParquet (all five files)

| Column | Type | Meaning |
|---|---|---|
| `HYRIV_ID` | int32 | Reach id. 8 digits; the first digit is the region (1 Africa, 2 Europe, 3 Siberia, 4 Asia, 5 Australasia, 6 S America, 7 N America, 8 Arctic, 9 Greenland) |
| `NEXT_DOWN` | int32 | Downstream reach; 0 = ocean or inland sink. All non-zero values resolve (0 dangling) |
| `MAIN_RIV` | int32 | `HYRIV_ID` of the river system's mouth reach. There are 156,162 systems, equal to the number of terminal reaches |
| `LENGTH_KM` | float32 | Reach length |
| `DIST_DN_KM` | float32 | Distance from the reach outlet to the sea or sink |
| `UPLAND_SKM` | float32 | Upstream area at the reach's downstream end (excludes nested endorheic areas) |
| `ENDORHEIC` | int8 | 1 = drains to an inland sink. 1,334,837 reaches (15.7%) |
| `DIS_AV_CMS` | float32 | Mean natural discharge 1971–2000, m³/s, rounded to 0.001. 378,625 reaches are exactly 0 (ORD_FLOW 10; mostly deserts and Greenland ice) |
| `ORD_STRA` | int8 | Strahler order 1–10 |
| `ORD_CLAS` | int8 | Classical order: 1 = main stem from mouth to source, up to 14 |
| `ORD_FLOW` | int8 | Log10 discharge class: 1 = ≥ 100,000 m³/s … 9 = 0.001–0.01, 10 = < 0.001. Counts 1..10: 360, 8,078, 53,294, 211,459, 584,019, 1,526,711, 3,883,222, 1,264,108, 568,007, 378,625 |
| `HYBAS_L12` | int64 | HydroBASINS v1c **standard (no lakes)** level-12 `HYBAS_ID`. The source stores it as float64; it was cast losslessly |
| `geometry` | LineString | Single part (the source is a MultiLineString with exactly 1 part everywhere). **Digitised in flow direction**: the last vertex of a reach equals the first vertex of `NEXT_DOWN`. Already generalised (about 5.7 vertices per reach) |

Dropped from the source: `DIST_UP_KM`, `CATCH_SKM`, `Shape_Length`.

### `l12_outflow.parquet` (one row per HydroBASINS lev12 basin)

* `HYBAS_L12`.
* From HydroBASINS: `hb_next_down`, `hb_up_area_skm`, `hb_sub_area_skm`, `hb_pfaf_id`
  (12 digits), `hb_endo`, `hb_coast`.
* Basin summary: `n_reaches`, `river_length_km`, `n_exits`, `exit_dis_sum_cms`.
* `outlet_*`: the reach with max `UPLAND_SKM` among reaches assigned to the basin. Columns:
  `outlet_hyriv_id`, `outlet_dis_cms`, `outlet_upland_skm`, `outlet_dist_dn_km`,
  `outlet_next_down`, `outlet_next_l12`, `outlet_ord_*`, `endorheic`, `outlet_lon/lat` (its
  downstream end).
* `max_dis_cms` and `max_dis_hyriv_id`: the literal "max DIS in the basin".
* `main_riv`: the river system of the outlet reach, plus `main_riv_mouth_dis_cms` (discharge at
  that system's mouth).
* `pour_hyriv_id`, `pour_dis_cms`, `pour_upland_skm`, `pour_from_downstream`: the pour-point
  correction described below.
* **`outflow_cms`**, the recommended value:
  * `pour_dis_cms` for normal basins;
  * `exit_dis_sum_cms` for lumped coastal basins (`hb_coast = 1`);
  * 0 for the 12,612 basins without reaches.

### `basin_outflow_by_level.parquet` (one row per HydroBASINS basin at levels 1–12)

* Identity: `level`, `PFAF_ID` (k digits; join to HydroBASINS lev-k `PFAF_ID`), `n_l12`.
* `n_outlets`: level-12 members whose HydroBASINS `NEXT_DOWN` leaves the basin.
* The largest outlet member: `outlet_l12`, `outlet_up_area_skm`, `outlet_endo`, `outlet_coast`.
* **`outflow_main_cms`**: `outflow_cms` of the largest outlet member.
* **`outflow_total_cms`**: sum over all outlet members.
* `main_riv`.
* Reach-topology cross-check: `reach_n_exits`, `reach_outlet_dis_cms`, `reach_total_exit_dis_cms`.

Row counts per level match HydroBASINS exactly: 9 / 61 / 291 / 1,341 / 4,732 / 16,396 / 57,645 /
190,675 / 508,190 / 941,012 / 1,031,785 / 1,034,083.

### HydroLAKES GeoParquet

All official columns are kept; the ArcGIS-only `OBJECTID`, `Shape_Length` and `Shape_Area` are dropped:

* `Hylak_id` (int32, 1…1,427,688), `Lake_name`, `Country`, `Continent`, `Poly_src`;
* `Lake_type` (1 lake, 2 reservoir, 3 regulated lake), `Grand_id`;
* `Lake_area` (km²), `Shore_len`, `Shore_dev`;
* `Vol_total`, `Vol_res`, `Vol_src`, `Depth_avg`;
* `Dis_avg` (m³/s at the pour point; −9999 for 793 lakes), `Res_time`;
* `Elevation`, `Slope_100`, `Wshd_area`, `Pour_long`, `Pour_lat`.

## Results

### Discharge sanity check (`mouth_check.csv`)

Method: snap a main-stem gauge point to the reach with the largest `UPLAND_SKM` within 0.1°, then
follow its `MAIN_RIV` to the mouth reach.

| River | HydroRIVERS at mouth (m³/s) | Published mean at mouth | Ratio | Main-stem gauge: HydroRIVERS vs published | Notes |
|---|---:|---:|---:|---|---|
| Amazon | 205,604 | 205,000–209,000 (Callède et al. 2010; Wikipedia list) | 0.98–1.00 | Óbidos 173,313 vs 163,000–166,000 (1902/1903 onward record; 173,273 for 1928–96) | Mouth reach ends at −51.08, −0.67, north of Marajó. Tocantins/Pará is a separate system (11,408) |
| Congo | 39,637 | 41,400 | 0.96 | Kinshasa 38,846 vs ~40,500 → 0.96 | |
| Ganges-Brahmaputra-Meghna | 40,393 | ~40,000 (combined GBM) | 1.01 | Brahmaputra at Bahadurabad 20,657 vs ~20,400 (Mirza: 643 km³/yr) → 1.01; Ganges at Farakka 13,312 | All flow routed to one Meghna mouth (90.63, 23.22); no Hooghly or Sundarbans distributaries |
| Yangtze | 31,068 | 31,900 | 0.97 | Datong 28,637 vs ~28,500 → 1.00 | Mouth sits at the head of the estuary (120.24 E, near Jiangyin), not at 121.9 E |
| Mississippi | 21,894 | 21,300 (Mississippi + Atchafalaya, 1980–2021); 16,570–16,800 at Baton Rouge | 1.03 vs combined | Vicksburg 18,975 vs 20,910 (2008–2023, a wet period) → 0.91 | No Atchafalaya split: the whole combined flow, Red River included, exits at the Mississippi mouth (upland 3.18 M km²) |
| Mackenzie | 9,232 | 9,910 | 0.93 | Arctic Red River 9,214 | North of 60° N: HYDRO1k-based, lower quality |
| Nelson | 2,750 | 2,370 (natural mean) / 3,500 (1984–2018 at Hudson Bay, regulated, includes the Churchill River Diversion) | 1.16 / 0.79 | Kettle Rapids 2,300 | Natural model flow, so no Churchill diversion; it falls between the natural and regulated figures |
| Rhine | 2,451 | 2,900 ("near mouth", Wikipedia; Rhine-Meuse delta) | 0.85 | Lobith 2,354 vs 2,290 → 1.03; Basel 1,066 vs 1,089 (1961–90) → 0.98 | All flow goes to the Nieuwe Waterweg (4.15, 51.96). No Waal/IJssel/Nederrijn split; the Meuse is a separate system |

Verdict:

* Gauge-level agreement is within ±10% at all 7 gauges that have a published mean (0.91–1.05).
* Mouth values are within −7% to +3%, except two cases where the published reference measures a
  different thing: the Rhine (Meuse-inclusive delta figure) and the Nelson (regulated or diverted
  flow).

References: Wikipedia "List of rivers by discharge" and the infoboxes for Mississippi, Nelson and
Rhine (retrieved 2026-12-07); Callède et al. 2010 (Amazon, via search summary); Mirza 1997
(Brahmaputra). Treat published means as ±5–10% themselves: periods and gauges differ.

### Largest river mouths by modelled discharge (`top_river_mouths.csv`, terminal reaches)

Names are identified from mouth coordinates.

1. Amazon 205,604
2. Ganges-Brahmaputra-Meghna 40,393
3. Congo 39,637
4. Orinoco 37,053
5. Yangtze 31,068
6. Mississippi 21,894
7. Yenisei 19,719
8. Paraná (head of the Río de la Plata) 18,311
9. Irrawaddy 17,182
10. Lena 15,804
11. Mekong 15,252
12. Ob 13,754
13. St Lawrence (mouth placed at Québec City) 12,344
14. Tocantins 11,408
15. Amur 10,900
16. Mackenzie 9,232
17. Pearl 9,175
18. Volga 8,111 (`ENDORHEIC = 0`: the Caspian counts as ocean)
19. Columbia 7,583
20. Magdalena 7,248
21. Niger 6,859
22. Danube 6,745
23. Yukon 6,493
24. Uruguay 6,423

The largest endorheic terminals (`ENDORHEIC = 1`):

| System | Upstream area (km²) | Modelled discharge (m³/s) | Note |
|---|---:|---:|---|
| Tarim → Lop Nur | 767,614 | 179 | |
| Chari → Lake Chad | 609,864 | 878 | |
| Okavango → Makgadikgadi | 601,948 | 103 | |
| Amu Darya → Aral Sea | 463,253 | 1,592 | natural flow |
| Lake Eyre | 442,136 | 1,034 | an overestimate: WaterGAP is weak in arid zones |

### Level-12 outflow and roll-up

* **Join coverage:** every `HYBAS_L12` (100%) exists in the HydroBASINS v1c standard lev12 table.
  Of the 1,034,083 lev12 basins, 1,021,471 (98.8%) contain at least one reach. The other 12,612 cover
  499,238 km²; 61% are lumped coastal and 32% endorheic, with median area 10 km².
* **Topology agrees:** the downstream lev12 basin of each basin's outlet reach equals HydroBASINS
  `NEXT_DOWN` for 98.5% of basins.
* **"Max DIS in basin" is not the pour point everywhere.**
  * 173,406 reaches (2%) have a downstream neighbour with *lower* discharge. These are losing
    rivers: evaporation and transmission losses in arid zones and wetlands.
  * Example: the Nile peaks at 3,569 m³/s upstream but has 1,934 at the mouth (30.39 E, 31.44 N).
    Other arid systems in North America, Africa, the Middle East and Australia have mouth/max ratios
    of 0.15–0.6.
  * In 53,456 lev12 basins, max DIS exceeds the outlet DIS (12,893 by more than 10%).
  * The table therefore defines the outlet **topologically**, as the reach with max `UPLAND_SKM`.
    Upstream area never decreases downstream. `max_dis_cms` is kept for comparison.
* **Pour-point correction.**
  * The problem: HydroRIVERS reaches are not split at basin boundaries. The reach that crosses a
    basin's pour point is often assigned to the *downstream* basin.
  * The symptom: before correction, 154,230 non-coastal lev12 basins (15.4%) had outlet-reach
    upstream area below 0.9 × HydroBASINS `UP_AREA`. Most are small, but 137 are large main-stem
    interbasins. Example: lev12 3120785940 has `UP_AREA` 2.26 M km², yet its only own reaches are a
    71 km² tributary, which would give 0.28 m³/s instead of the main stem's flow.
  * The fix: walk `NEXT_DOWN` from the basin's own outlet reach. Keep the visited reach whose
    `UPLAND_SKM` is closest to `UP_AREA` (log ratio), and stop once ≥ 0.9 × `UP_AREA`. This moved
    136,565 basins.
  * After the fix, the upstream-area ratio (pour reach / `UP_AREA`) has median 1.00, 5th percentile
    0.94, 95th percentile 1.06 and 99th percentile 1.19. 17,665 basins remain below 0.9 and 500 above 1.5.
  * The 97 large basins still below 0.9 are almost all desert endorheic **sinks** (`ENDO = 2`, e.g.
    the Sahara), where the reach network never reaches the sink. Their outflow is ~0 m³/s either way.
* **Lumped coastal basins** (`COAST = 1`, 27,104 lev12 basins) bundle many independent small rivers.
  They have no single pour point, so `outflow_cms` is the sum of all exiting reaches.
* `outflow_cms` quantiles over basins with reaches (uncorrected outlet DIS, similar): 10% 0.01,
  25% 0.23, median 1.7, 75% 8.9, 90% 57, 99% 2,050 m³/s.

**Roll-up results** (`basin_outflow_by_level.parquet`). The two methods agree within ±10% for
single-outlet basins carrying more than 1 m³/s:

| Levels | Agreement |
|---|---|
| 3–8 | 99.99–100% |
| 9 | 99.5% |
| 10–12 | ~89–91% (the gap is the pour-point correction, which only method A applies) |

Multi-outlet basins by level:

| Level | Multi-outlet basins | Out of |
|---:|---:|---:|
| 1 | 9 | 9 |
| 2 | 61 | 61 |
| 3 | 239 | 291 |
| 4 | 651 | 1,341 |
| 6 | 3,041 | 16,396 |
| 8 | 8,007 | 190,675 |

Multi-outlet basins are continents, coastal strips and island groups whose separate rivers reach
the sea independently. The Amazon becomes a single-outlet unit at level 3 (`PFAF_ID` 622), as do
the Congo (132) and Mississippi (742). The Rhine does so at level 4 (2326), and its
`outflow_main_cms` stays 2,451 down to level 7.

### HydroLAKES

* **1,427,688** lakes, all MultiPolygon, total area 2,926,723 km² (including the Caspian at
  377,002 km²).
* Lake type: 1,420,891 lakes, 6,687 reservoirs, 110 regulated lakes.
* By continent: North America 994,072; Europe 281,956; Asia 68,169; South America 54,048; Africa
  15,964; Oceania 13,479.
* Size: ≥ 0.5 km²: 365,837; ≥ 1 km²: 185,181; ≥ 10 km²: 16,689; ≥ 100 km²: 1,708; ≥ 500 km²: 347.
* **Named lakes: 3,022 (0.21% of lakes, 2,958 distinct names).** They hold **58.4% of total lake
  area**.

  | Size class (km²) | Lakes | Named | % named |
  |---|---:|---:|---:|
  | < 1 | 1,242,507 | 438 | 0.04 |
  | 1–10 | 168,492 | 747 | 0.4 |
  | 10–100 | 14,981 | 666 | 4.4 |
  | 100–500 | 1,361 | 824 | 60.5 |
  | 500–1000 | 169 | 169 | 100 |
  | ≥ 1000 | 178 | 178 | 100 |

  This matches the tech doc: names exist for all lakes ≥ 500 km², GRanD reservoirs (1,989 of the
  named lakes have a `Grand_id`; 1,907 are type 2) and some GLWD lakes.
* Name style:
  * mostly the bare name: "Superior", "Victoria", "Winnipeg", "Great Bear";
  * sometimes a full name: "South Holston Lake", "Robert Bourassa Reservoir";
  * ASCII-folded ("Pyhajarvi"); only 2 names contain non-ASCII characters (the ’ in
    "Pal’yeozero", "Tudakol’").
* Duplicates are common ("Pyhajarvi" ×4; "Victoria", "Lake George", "Long Lake" ×3).
* The largest unnamed lakes are 470–491 km², in Canada, Russia and Ukraine.
* Named lakes by continent: North America 1,461, Asia 816, Europe 385, South America 144, Africa
  112, Oceania 104.

## How to roll up to coarser levels (method)

HydroBASINS nests by Pfafstetter code: the level-k basin containing a lev12 basin has
`PFAF_ID = PFAF_ID_12 // 10**(12-k)`. A trailing or embedded `0` digit marks a skipped subdivision.
Prefix nesting was verified for all levels 1–11: the set of truncated lev12 codes equals the
set of `PFAF_ID`s in each `hybas_levNN.parquet`. Note that the
non-Pfafstetter `HYBAS_ID` does *not* encode ancestry.

Method A (recommended; implemented in `hydrorivers_rollup.py`):

1. Assign each lev12 basin to its level-k parent P.
2. The **outlet members** of P are the lev12 basins whose HydroBASINS `NEXT_DOWN` is 0 or lies
   outside P.
3. For a normal river basin there is exactly one outlet member: the most downstream lev12 basin.
   P's outflow is that basin's `outflow_cms` (its pour-point discharge). This is the brief's rule:
   a coarse basin's outflow equals the outflow of its most downstream lev12 basin.
4. Multi-outlet units, such as coastal strips, islands and continental aggregates at levels 1–3,
   report both:
   * `outflow_main_cms`: the outlet member with the largest `UP_AREA`;
   * `outflow_total_cms`: the sum over all outlet members, i.e. the total discharge to the sea or
     sinks.
5. Endorheic sinks inside P count as outlets. Their flow ends in P.

The same recipe works for **custom districts**, i.e. any union of lev12 basins produced by the
adaptive population cut:

* outlet members = members whose `NEXT_DOWN` is outside the set;
* outflow = that member's `outflow_cms`;
* if there are several outlets, sum them and report the largest as the "main river".

Method B (reach topology; a cross-check with no HydroBASINS attributes beyond `PFAF_ID`): a reach
exits P if its `NEXT_DOWN` reach is in another level-k basin. Take the exiting reach with max
`UPLAND_SKM`.

**Independent cross-check still to do:** BasinATLAS (HydroATLAS) `dis_m3_pyr` is the same
WaterGAP-downscaled discharge read at each HydroBASINS polygon's pour point, at every level. Once
`data/interim/basinatlas/` exists, compare it with `outflow_main_cms`. The two should agree closely,
and either can feed the site.

## Gotchas

* **No river names.** HydroRIVERS has none, and HydroLAKES names cover only 0.2% of lakes. For river
  labels, conflate another source with `MAIN_RIV` and `ORD_CLAS = 1` (the main stem):
  * Natural Earth `ne_10m_rivers_lake_centerlines` (already in `data/interim/natural_earth/`),
    joined by spatial proximity;
  * or OSM / Wikidata.
* **Natural, modelled, 1971–2000 flow.** There are no dams, withdrawals or diversions. Examples:
  * the Indus mouth shows 4,101 m³/s;
  * the Nelson lacks the Churchill River Diversion.

  Uncertainty is largest in snow- or glacier-fed, wetland and arid regions. Lake Eyre's 1,034 m³/s
  is a clear overestimate. Present the value as "modelled long-term average".
* **Single-flow-direction network.** There are no bifurcations or distributaries:
  * Atchafalaya, the Rhine branches, the Ganges distributaries and the Casiquiare are not split;
  * deltas send all flow to one mouth;
  * wide estuaries put the mouth at the estuary head (Yangtze near Jiangyin, St Lawrence at Québec,
    Paraná at the Río de la Plata head).
* **The Caspian counts as ocean.** The Volga, Ural and Kura have `ENDORHEIC = 0`. True endorheic
  systems are flagged 1 (15.7% of reaches; 31,785 terminal sinks).
* **Discharge can fall downstream** (2% of reaches). Use `UPLAND_SKM`, not `DIS_AV_CMS`, to find
  outlets. Never assume `max(DIS)` marks the pour point.
* **Reaches are not split at basin boundaries.** `HYBAS_L12` is "the basin the reach mostly lies
  in", which caused the pour-point issue above.
  * Use `outflow_cms` / `basin_outflow_by_level`, not the raw `outlet_dis_cms`, for per-basin values.
  * If you clip rivers to district polygons for display, clip the geometry instead of relying on
    `HYBAS_L12`.
* **HydroBASINS format.** `HYBAS_L12` refers to the **standard (no-lakes)** HydroBASINS v1c
  (`hybas_XX_lev12_v1c`), not the customised "with lakes" `hybas_lake_*` version, whose ids differ.
* **North of 60° N**, HydroSHEDS uses the coarser HYDRO1k, so river courses and areas are less
  accurate (Mackenzie, Siberia).
* **Zero discharge.** 378,625 reaches have `DIS_AV_CMS` 0 (Greenland ice, deserts). A log-scaled
  width needs a floor.
* **float32 precision.** Values are float32 (about 7 significant digits); the Amazon's
  205,603.69 carries about ±0.02. This is irrelevant here.
* **Lines run through lakes.** HydroRIVERS lines cross lake surfaces. Draw HydroLAKES polygons
  *above* the river layer, or mask rivers where they pass under lakes.
* **HydroLAKES quirks:**
  * `Continent` has 6 values (Greenland is folded in);
  * `Dis_avg` is −9999 where the pour point is off the HydroSHEDS land mask (793 lakes);
  * `Res_time` is −1 where `Dis_avg = 0`;
  * the polygons are full resolution (954 MB of GeoParquet), so simplify per zoom before tiling.
* **License: HydroRIVERS is *not* CC.** It uses the HydroSHEDS v1 License Agreement (Appendix A of
  the HydroSHEDS tech doc). It is free for commercial and non-commercial use, but:
  * the data may be distributed only *incorporated into derivative works*, "in no event … as a
    stand-alone product";
  * end users must be bound by terms "at least as protective";
  * the Exhibit B attribution notice is required.

  Rendering simplified, filtered vector tiles inside the site is a derivative work, which is the
  normal use. **Do not** offer the raw network (or an unfiltered PMTiles) as a download. Put this
  text (Exhibit B, abridged) in the site credits:
  > "This product incorporates data from the HydroSHEDS version 1 database which is © World
  > Wildlife Fund, Inc. (2006-2022) and has been used herein under license. WWF has not evaluated
  > the data as altered and incorporated within [watershed-voting], and therefore gives no warranty
  > regarding its accuracy, completeness, currency or suitability for any particular purpose.
  > Portions of the HydroSHEDS v1 database incorporate data which are the intellectual property
  > rights of © USGS (2006-2008), NASA (2000-2005), ESRI (1992-1998), CIAT (2004-2006), UNEP-WCMC
  > (1993), WWF (2004), Commonwealth of Australia (2007), and Her Royal Majesty and the British
  > Crown and are used under license. The HydroSHEDS v1 database and more information are available
  > at https://www.hydrosheds.org."

  Also cite Lehner & Grill 2013. HydroLAKES is CC BY 4.0: attribute it and do not re-host the
  original-format dataset.
* **Licence clauses that may matter later.** The HydroSHEDS licence also has a 2-year
  record-keeping clause and a no-publicity / no-WWF-logo clause. Neither is likely to matter for a
  credit line, but flag them if the project ever redistributes data.

## Recommendation for the pipeline

1. **River layer.** Build one PMTiles source with minzoom driven by `ORD_FLOW`, which is exactly
   equivalent to the discharge thresholds:

   | Zoom | Filter | Reaches | Vertices |
   |---|---|---:|---:|
   | z0–2 | `ORD_FLOW ≤ 3` (≥ 1000 m³/s) | 62 k | 0.27 M |
   | z3–4 | `≤ 4` (≥ 100) | 273 k | |
   | z5–6 | `≤ 5` (≥ 10) | 857 k | |
   | z7–8 | `≤ 6` (≥ 1) | 2.4 M | |
   | z9+ | `≤ 7` (≥ 0.1; 6.3 M) or everything (8.5 M) | | |

   * Keep only `HYRIV_ID`, `MAIN_RIV`, `ORD_FLOW` and `DIS_AV_CMS` (rounded to 2 significant
     digits) in tiles. Add `ORD_CLAS` if you want a main-stem emphasis.
   * Style width with a zoom-interpolated expression on `log10(DIS_AV_CMS)`, or simply on
     `ORD_FLOW`.
   * At low zooms, consider coalescing consecutive reaches with equal `MAIN_RIV` and `ORD_FLOW`
     before tiling, to cut feature counts.
   * Hovering a reach can highlight its whole river system with `MAIN_RIV`.
2. **Per-district discharge.** Use `basin_outflow_by_level.parquet`:
   * `outflow_main_cms` where `n_outlets == 1`;
   * otherwise `outflow_total_cms` plus "N separate outlets".

   For adaptive or custom districts made of lev12 basins, apply method A to the member set with
   `l12_outflow.outflow_cms`. Cross-check against BasinATLAS `dis_m3_pyr` when it lands.
3. **"Your river" text.** Each district's `main_riv` gives the river system it drains to.
   `main_riv_mouth_dis_cms` and `DIST_DN_KM` give "you are N km upstream of the sea on a river that
   delivers X m³/s".
4. **Lakes.**
   * Tile HydroLAKES as a polygon layer drawn above rivers: ≥ 10 km² (16.7 k) at z ≤ 6, ≥ 1 km²
     (185 k) at z7–9, everything at z10+.
   * Simplify per zoom.
   * Use `Lake_name` only as a label hint for large lakes. It is ASCII and often lacks "Lake". If
     multilingual labels matter, a Wikidata or Natural Earth lake-name join is better.
5. **Re-runs.** The `pipeline/scripts/hydrorivers_*.py` and `hydrolakes_process.py` scripts are
   deterministic. They read the raw zips in place, so the raw `data/raw/hydrorivers/` and
   `data/raw/hydrolakes/` directories (1.38 GB) are the only inputs to keep.
