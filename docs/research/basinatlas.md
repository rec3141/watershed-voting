# BasinATLAS v1.0 (HydroATLAS): population, discharge and environment per HydroBASINS polygon

Research note for watershed-voting. Retrieved 2026-12-07.

## TL;DR

* BasinATLAS v1.0 = **HydroBASINS v1c (standard, no lakes), levels 1–12, plus 281 precomputed
  attributes** (56 variables). Downloaded (2.70 GB GDB, MD5 verified) and extracted to
  `data/interim/basinatlas/basinatlas_lev{01..12}.parquet` (attributes only, keyed by `HYBAS_ID`,
  `PFAF_ID` kept; 787 MB total).
* **Joins 1:1 to the HydroBASINS v1c geometry** in `data/interim/hydrobasins/` at all 12 levels:
  identical HYBAS_ID sets (10 … 1,034,083 rows), and identical NEXT_DOWN, PFAF_ID, MAIN_BAS, ENDO,
  COAST, SUB_AREA, UP_AREA. No spatial work needed to attach population/flow to our basins.
* **Population** = GPW v4, **year 2010**, column `pop_ct_ssu`, **stored in thousands** (float32).
  Global total **6,924,156,397** at level 1 (all 12 levels agree within ~4,300 people of float32 rounding).
* **Discharge** = WaterGAP 2.2 naturalized **1971–2000 mean**, `dis_m3_pyr` (m³/s) at the pour point.
  Outlet values are within −6 % … +3 % of published mouth discharges for the Amazon, Congo,
  Mississippi, Ganges-Brahmaputra and Yangtze; the Nile is ~30 % low vs natural Aswan flow.
* Design-relevant finding: even at level 12 the densest basin (Mumbai) holds **7.57 M people**;
  **253 level-12 basins exceed 1 M** and 12,322 exceed 100 k (41 % of humanity). Adaptive descent
  needs multi-member seats or a finer subdivision below HydroBASINS level 12.

## What it is

BasinATLAS is the sub-basin half of **HydroATLAS v1.0** (Linke et al. 2019, *Scientific Data* 6:283).
It takes every polygon of **HydroBASINS v1c, standard format (no lakes), levels 1–12** (the paper cites
the HydroBASINS TechDoc v1.c) and appends **281 attributes for 56 variables** in six categories
(hydrology, physiography, climate, land cover, soils & geology, anthropogenic). All values were
computed on the 15 arc-second (~500 m) HydroSHEDS grid:

* `s…` columns: zonal statistics over the sub-basin polygon (ArcGIS 10.4 Zonal Statistics).
* `u…` columns: flow-accumulated over the entire upstream watershed and read at the sub-basin
  **pour point** (ArcGIS Flow Accumulation, with latitude area correction for averages).
* `p…` columns (discharge, degree of regulation): the single pixel value at the pour point.

Population pixels falling outside the HydroSHEDS land mask were moved to the nearest land pixel
(≤20 km), so coastal cities are not lost. The paper reports the global total is within 0.07 % of the
GPW source, the residual being mostly **Hawaii, which is absent from the HydroSHEDS land mask**.

## Results and sanity checks

All numbers below come from `pipeline/scripts/basinatlas_sanity.py` and are also written as CSVs in
`data/interim/basinatlas/`.

### Basin counts and population totals by level (GPW v4, 2010)

| level | basins | Σ pop (persons) | max basin pop | median | basins ≥ 1 M | basins with 0 pop |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10 | 6,924,156,397 | 3,496,646,000 | 388.8 M | 8 | 0 |
| 2 | 62 | 6,924,156,317 | 1,608,488,625 | 36.1 M | 48 | 0 |
| 3 | 292 | 6,924,156,359 | 636,625,250 | 3.11 M | 178 | 13 |
| 4 | 1,342 | 6,924,156,338 | 487,556,125 | 460,853 | 543 | 65 |
| 5 | 4,734 | 6,924,156,392 | 134,942,641 | 82,221 | 1,038 | 270 |
| 6 | 16,397 | 6,924,156,380 | 44,690,875 | 19,557 | 1,522 | 1,132 |
| 7 | 57,646 | 6,924,156,315 | 19,911,836 | 4,261 | 1,516 | 5,740 |
| 8 | 190,675 | 6,924,156,108 | 14,182,292 | 1,021 | 958 | 23,550 |
| 9 | 508,190 | 6,924,154,892 | 14,182,292 | 378 | 472 | 69,417 |
| 10 | 941,012 | 6,924,152,608 | 7,568,598 | 243 | 285 | 131,828 |
| 11 | 1,031,785 | 6,924,152,118 | 7,568,598 | 224 | 253 | 145,470 |
| 12 | 1,034,083 | 6,924,152,134 | 7,568,598 | 224 | 253 | 145,798 |

* **Global population at level 1: 6,924,156,397 people, year 2010** (GPW v4 Population Count,
  CIESIN 2016, not UN-adjusted). For comparison UN WPP puts 2010 at ~6.96–6.99 B.
* Land area Σ SUB_AREA ≈ 135.0 M km² (all land except Antarctica).
* Levels 11 and 12 barely subdivide (1,031,785 → 1,034,083); level 10 is effectively the
  finest *distinct* level in most regions.
* `pop_ct_usu` summed over outlets (NEXT_DOWN = 0) is **not** the global total (6.85 B at level 12,
  0.15 M at level 1) because upstream accumulation does not cross virtual endorheic links, and at
  levels 1–3 the polygon's "pour point" is one arbitrary coastal outlet. Use `pop_ct_ssu` sums.

### Top 20 most populous basins, level 6

Centroid = planar centroid of the polygon in lon/lat (read via an OGR WHERE filter). Place label is my
reading of the coordinates.

| # | HYBAS_ID | PFAF_ID | pop (M) | area km² | ppd /km² | lat, lon | country (GADM majority) | ≈ place |
|---:|---|---|---:|---:|---:|---|---|---|
| 1 | 4060044550 | 413017 | 44.69 | 33,267 | 1,382 | 35.38, 138.58 | Japan | Tokyo / Kanto |
| 2 | 5060008510 | 515013 | 39.84 | 26,393 | 1,525 | -6.85, 106.82 | Indonesia | Jakarta / W Java |
| 3 | 4060010150 | 435020 | 37.11 | 26,252 | 1,464 | 31.12, 120.14 | China | Shanghai / Taihu |
| 4 | 4060026610 | 453120 | 36.01 | 29,784 | 1,238 | 23.85, 87.74 | India | Kolkata / Hooghly |
| 5 | 4060012290 | 436300 | 32.92 | 18,090 | 1,937 | 23.08, 115.51 | China | Guangdong coast (Shenzhen–Shantou) |
| 6 | 4060041320 | 413011 | 31.93 | 76,937 | 433 | 35.23, 134.74 | Japan | Osaka / Kansai–Seto |
| 7 | 4060746720 | 456426 | 31.74 | 38,335 | 827 | 31.79, 74.46 | Pakistan | Lahore / Punjab |
| 8 | 5060009510 | 515015 | 29.30 | 30,423 | 993 | -6.86, 109.49 | Indonesia | Central Java north coast |
| 9 | 4060967130 | 452202 | 28.65 | 11,766 | 2,455 | 24.29, 90.24 | Bangladesh | Dhaka |
| 10 | 1060034270 | 173000 | 27.90 | 20,936 | 1,351 | 30.81, 31.52 | Egypt | Nile Delta |
| 11 | 4060909020 | 452456 | 27.78 | 30,936 | 896 | 26.79, 81.18 | India | Lucknow / Ganges plain |
| 12 | 5060028890 | 524091 | 26.95 | 16,711 | 1,738 | 13.92, 121.80 | Philippines | Manila / S Luzon |
| 13 | 1060034260 | 172111 | 24.42 | 25,335 | 1,009 | 29.22, 31.16 | Egypt | Cairo / lower Nile (Nile outlet) |
| 14 | 4060046380 | 437001 | 23.04 | 36,450 | 656 | 23.75, 120.97 | Taiwan | Taiwan |
| 15 | 6060758230 | 642789 | 22.37 | 10,938 | 2,055 | -23.38, -46.88 | Brazil | São Paulo (upper Tietê) |
| 16 | 7060073910 | 753240 | 21.74 | 9,602 | 2,260 | 19.60, -98.85 | Mexico | Valley of Mexico |
| 17 | 4060030580 | 454035 | 20.86 | 25,347 | 905 | 17.08, 73.54 | India | Mumbai / Konkan coast |
| 18 | 4060010380 | 435050 | 20.38 | 29,366 | 742 | 29.34, 121.21 | China | Ningbo / Zhejiang coast |
| 19 | 4060956230 | 452530 | 20.27 | 29,108 | 717 | 26.33, 89.07 | India | N Bengal / Brahmaputra |
| 20 | 4060012780 | 436500 | 19.91 | 8,124 | 2,608 | 23.07, 113.40 | China | Guangzhou / Pearl River Delta |

### Top 20 most populous basins, level 12

| # | HYBAS_ID | PFAF_ID | pop (M) | area km² | ppd /km² | lat, lon | country | ≈ place |
|---:|---|---|---:|---:|---:|---|---|---|
| 1 | 4120031150 | 454035990200 | 7.57 | 337 | 24,482 | 19.20, 72.85 | India | Mumbai (suburbs) |
| 2 | 4120031140 | 454035990100 | 6.61 | 321 | 23,792 | 19.05, 72.92 | India | Mumbai (city) |
| 3 | 6120030780 | 671075539000 | 3.97 | 430 | 9,992 | -12.12, -76.99 | Peru | Lima |
| 4 | 4120807120 | 452498100000 | 3.91 | 241 | 16,205 | 28.68, 77.11 | India | Delhi |
| 5 | 4121527790 | 436500021200 | 3.79 | 151 | 26,862 | 23.14, 113.28 | China | Guangzhou |
| 6 | 1120161700 | 172111315300 | 3.64 | 110 | 35,930 | 30.05, 31.23 | Egypt | Cairo |
| 7 | 2120009250 | 213010030000 | 3.48 | 184 | 19,433 | 41.03, 28.85 | Turkey | Istanbul |
| 8 | 4120012620 | 436300973600 | 3.43 | 345 | 10,625 | 22.40, 114.06 | Hong Kong | Hong Kong / Shenzhen |
| 9 | 5120029360 | 524091610000 | 3.42 | 138 | 24,948 | 14.61, 121.03 | Philippines | Manila |
| 10 | 4120962290 | 452202400100 | 3.34 | 116 | 28,673 | 23.78, 90.45 | Bangladesh | Dhaka |
| 11 | 5120029370 | 524091700000 | 3.27 | 149 | 23,886 | 14.69, 121.00 | Philippines | Manila (north) |
| 12 | 4120012670 | 436300975000 | 3.09 | 405 | 8,311 | 22.59, 113.90 | China | Shenzhen |
| 13 | 4121519920 | 452202230200 | 3.06 | 168 | 18,302 | 23.76, 90.33 | Bangladesh | Dhaka (west) |
| 14 | 6120014090 | 635900707000 | 2.97 | 314 | 10,035 | -22.89, -43.24 | Brazil | Rio de Janeiro |
| 15 | 5120009460 | 515013960000 | 2.88 | 234 | 12,279 | -6.25, 106.93 | Indonesia | Jakarta (east) |
| 16 | 4120726950 | 435020311100 | 2.88 | 88 | 32,503 | 31.25, 121.43 | China | Shanghai |
| 17 | 4120012610 | 436300973500 | 2.83 | 482 | 7,332 | 22.34, 114.26 | Hong Kong | Hong Kong / Kowloon |
| 18 | 4120020470 | 444055553000 | 2.83 | 396 | 7,531 | 1.31, 103.80 | Singapore | Singapore |
| 19 | 4121323370 | 431610005300 | 2.80 | 137 | 20,508 | 39.10, 117.21 | China | Tianjin |
| 20 | 4120044840 | 413017310200 | 2.79 | 180 | 15,689 | 35.70, 139.71 | Japan | Tokyo (central) |

### Discharge at the outlets of six great rivers vs published values

Outlet = the level-12 sub-basin with NEXT_DOWN = 0 for that MAIN_BAS (identical `dis_m3_pyr` at levels
3, 6 and 12, because the pour point is the river mouth at every level). Model values are naturalized
long-term 1971–2000 means; published values are observed means, so human abstraction and different
periods matter.

| River | outlet HYBAS_ID (L12) | UP_AREA km² | `dis_m3_pyr` | `pmn` (low month) | `pmx` (high month) | published m³/s | ratio |
|---|---|---:|---:|---:|---:|---:|---:|
| Amazon | 6120007000 | 5,912,760 | 205,605 | 125,377 | 290,310 | 209,000 ¹ | 0.98 |
| Congo | 1120020040 | 3,705,302 | 39,637 | 30,337 | 51,593 | 41,400 ¹ | 0.96 |
| Mississippi (+Atchafalaya) | 7120047060 | 3,179,500 | 21,894 | 11,662 | 37,481 | 21,300 ² | 1.03 |
| Nile | 1120034260 | 2,916,808 | 1,934 | 301 | 5,480 | ~2,830 ³ | 0.68 |
| Ganges-Brahmaputra-Meghna | 4120025450 | 1,574,224 | 40,390 | 6,789 | 100,347 | ~42,800 ⁴ | 0.94 |
| Yangtze | 4120009880 | 1,909,199 | 31,069 | 12,929 | 51,052 | 31,900 ¹ | 0.97 |

¹ Wikipedia "List of rivers by discharge" (mouth). ² Wikipedia *Mississippi River* infobox, delta incl.
Atchafalaya 1980–2021 (16,800 at Baton Rouge excluding the Atchafalaya); HydroSHEDS routes all flow to
the main mouth. ³ Natural (pre–High Dam) flow at Aswan ≈ 84–89 km³/yr; the Wikipedia list gives 3,075;
present-day outflow to the sea is far lower. WaterGAP's naturalized Nile (61 km³/yr) is low, a known
weakness for basins dominated by wetlands (Sudd) and arid reaches. ⁴ Wikipedia list: Ganges 15,800 +
Brahmaputra 27,000 (+ Upper Meghna 4,753); literature range ~38,000–44,000.

Linke et al. report validation against 3,003 GRDC gauges: R² = 0.99, +0.2 % bias, sMAPE 35 % overall,
13 % for rivers ≥ 100 m³/s. The catalog warns min/max are least reliable in snow-, glacier-, wetland- and
arid-dominated areas. Note `pmn`/`pmx` are the lowest/highest **long-term monthly mean**, not extremes.

### Adaptive descent with BasinATLAS population (preview for the districting design)

Descend from level 1 and stop at the first basin with pop ≤ T (or at level 12). Children are the
level-(n+1) basins whose `PFAF_ID // 10` equals the parent's `PFAF_ID` within the same region digit
(`HYBAS_ID // 1e9`). This reproduced the global total exactly at every target, so Pfafstetter nesting
by prefix is complete in v1c.

| target pop T | districts | still > T at level 12 | people in those | share | seats if ceil(pop/T) | median district pop |
|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | 148,508 | 12,322 | 2,840 M | 41.0 % | 172,172 | 25,910 |
| 250,000 | 85,149 | 2,597 | 1,400 M | 20.2 % | 89,806 | 49,639 |
| 500,000 | 52,168 | 814 | 808 M | 11.7 % | 53,472 | 81,293 |
| 760,000 (≈ US House) | 37,761 | 408 | 561 M | 8.1 % | 38,340 | 109,896 |
| 1,000,000 | 29,957 | 253 | 426 M | 6.2 % | 30,288 | 137,602 |

Two lessons: (1) HydroBASINS bottoms out at ~100–500 km² sub-basins, so dense cities need
multi-member seats or a finer catchment layer; (2) a Pfafstetter split is very uneven (9 children,
4 big tributaries + 5 inter-basins), so "stop when ≤ T" leaves the median district at only ~1/7 of T.
Merging adjacent siblings (consecutive Pfafstetter digits are hydrologically contiguous) would even
out district sizes.

### Join check against HydroBASINS v1c

Compared every level of `data/interim/hydrobasins/hybas_levNN.parquet` (merged by the HydroBASINS
agent from `hybas_??_lev01-12_v1c.zip`) with the BasinATLAS tables: 0 IDs only in one side at every
level; 0 differences in NEXT_DOWN, PFAF_ID, MAIN_BAS, ENDO, COAST; max |ΔSUB_AREA| = max |ΔUP_AREA| = 0.

## Columns to use (all levels have the same 294 columns)

Values are stored scaled/rounded to integers in places: **physical value = stored ÷ `scale`**
(`basinatlas_codebook.csv` has `scale` for every column). Year = the period the underlying data represent.

| Need | Column(s) | Unit as stored → divide by | Source, year |
|---|---|---|---|
| **Population count, sub-basin** | `pop_ct_ssu` | **thousands of people** (float32) → ×1000 | GPW v4 (CIESIN 2016), **2010** |
| Population count, upstream | `pop_ct_usu` | thousands → ×1000 | GPW v4, 2010 |
| **Population density** | `ppd_pk_sav` (sub-basin), `ppd_pk_uav` (upstream) | people/km² | GPW v4, 2010 |
| **Discharge at pour point** | `dis_m3_pyr` mean, `dis_m3_pmn` lowest month, `dis_m3_pmx` highest month | m³/s (float32) | WaterGAP 2.2 (2014) downscaled, naturalized **1971–2000** |
| **Runoff** | `run_mm_syr` | mm/yr | WaterGAP 2.2, 1971–2000 |
| **Urban extent** | `urb_pc_sse`, `urb_pc_use` | % of area in GHS-SMOD classes 2–3 | GHS-SMOD R2016A, **2015** |
| **GDP** | `gdp_ud_sav` per-capita (area-mean), `gdp_ud_ssu` total, `gdp_ud_usu` upstream total | 2011 int'l USD (PPP) | Kummu et al. 2018 v2, **2015** |
| **HDI** | `hdi_ix_sav` | ÷1000 | Kummu et al. 2018 v2, **2015** |
| Country | `gad_id_smj` → `basinatlas_legends.csv` (`legend = gad_id`) | id (224 used) | GADM v2.0, 2012 |
| Land cover | `glc_cl_smj` majority class; `glc_pc_s01..s22` / `u01..u22` % per class | class / % | GLC2000, 2000 |
| Forest / cropland / pasture / irrigated | `for_pc_sse`, `crp_pc_sse`, `pst_pc_sse`, `ire_pc_sse` (+ `_use`) | % | GLC2000 2000; EarthStat c.2000; HID 2005 |
| Elevation | `ele_mt_sav`, `smn`, `smx`, `uav` | m a.s.l. | EarthEnv-DEM90, 2000–2010 |
| Slope | `slp_dg_sav`, `slp_dg_uav` | ÷10 → degrees (−9999 in Greenland) | EarthEnv-DEM90 |
| **Protected areas** | `pac_pc_sse`, `pac_pc_use` | % | WDPA Oct 2014 |
| **Aridity** | `ari_ix_sav`, `ari_ix_uav` (P/PET) | ÷100 | Global Aridity Index v1, 1950–2000 |
| Climate moisture | `cmi_ix_syr` (−1…1) | ÷100 | WorldClim 1.4 + Global-PET |
| Temperature / precipitation | `tmp_dc_syr` (÷10 → °C), `pre_mm_syr` (mm/yr); monthly `_s01..s12` | | WorldClim 1.4, 1950–2000 |
| Climate zone | `clz_cl_smj` (18 GEnZ zones) | class | GEnS, ~2000 |
| Biome / ecoregion | `tbi_cl_smj` (14), `tec_cl_smj` (846), `fec_cl_smj` freshwater (426), `fmh_cl_smj` | class | TEOW 2017; FEOW 2008 |
| Human footprint | `hft_ix_s93`, `hft_ix_s09` | ÷10 → 0–50 | Venter et al. 2016; 1993 & 2009 |
| Night lights / roads | `nli_ix_sav` (÷100 → DN 0–63), `rdd_mk_sav` (m/km²) | | DMSP-OLS 2008; GRIP4 (~2018) |
| Lakes / reservoirs / dams | `lka_pc_sse` (÷10 → %), `rev_mc_usu` (Mm³), `dor_pc_pva` (÷10 → %) | | HydroLAKES; GRanD v1.1 |
| Wetlands / inundation | `wet_pc_sg1` (any wetland %), `wet_cl_smj`, `inu_pc_slt` | % / class | GLWD 2004; GIEMS-D15 1993–2004 |
| Glacier / permafrost / snow | `gla_pc_sse`, `prm_pc_sse`, `snw_pc_syr` | % | GLIMS; PZI; MODIS 2002–2015 |
| Topology (from HydroBASINS) | `HYBAS_ID`, `NEXT_DOWN`, `NEXT_SINK`, `MAIN_BAS`, `PFAF_ID`, `SUB_AREA`, `UP_AREA`, `DIST_SINK`, `DIST_MAIN`, `ENDO`, `COAST`, `ORDER`, `SORT` | km, km² | HydroBASINS v1c |

Column syntax: `<var>_<unit>_<spatial><dimension>`, e.g. `dis_m3_pyr` = discharge, m³/s, pour point,
annual average. Spatial keys: `s` sub-basin, `u` upstream, `p` pour point. Dimension keys: `av` mean,
`yr` annual, `mn`/`mx` min/max, `se` % extent, `su` sum, `mj` majority, `va` value, `01–12` month or class.

## Provenance

| Item | Version | URL | Retrieved | License / required citation | Size (bytes) | sha256 |
|---|---|---|---|---|---:|---|
| `BasinATLAS_Data_v10.gdb.zip` (12 layers + TechDoc + Catalog + Legends.xlsx) | HydroATLAS v1.0, figshare v1 (Dec 2019) | https://ndownloader.figshare.com/files/20082137 (article doi:10.6084/m9.figshare.9890531) | 2026-12-07 | CC-BY 4.0 collective database; each column CC-BY 4.0 or ODbL 1.0 (see catalog) | 2,695,658,577 | `afb0d645931bf87a6b2e5fe0d83be2a1ca7935eee0269c674398f1bafdecf878` (figshare MD5 `69af94baee68da5a3f80f09e7b85bd04` matched) |
| `HydroATLAS_TechDoc_v10.pdf` | v1.0 (2019) | https://ndownloader.figshare.com/files/20082110 | 2026-12-07 | as above | 1,024,082 | `c9abc3ae7436a858dc55168201ed3637e53046570029a252f286aa9e29b710af` |
| `HydroATLAS_TechDoc_v10_1.pdf` | v1.0.1 (June 2022) | https://data.hydrosheds.org/file/technical-documentation/HydroATLAS_TechDoc_v10_1.pdf | 2026-12-07 | as above | 3,656,999 | `0ad77c88140d8a0b569d79d5cceadf727b558a7e422a36b9c394cc593db2ccab` |
| `BasinATLAS_Catalog_v10.pdf` (attribute codebook, 57 pp.) | v1.0 | https://data.hydrosheds.org/file/technical-documentation/BasinATLAS_Catalog_v10.pdf (= figshare file 20082113, same MD5) | 2026-12-07 | as above | 60,341,549 | `c512796abee4cca0b41ee4b8700de5c95bbbbe32a66456189596e51c63ed5e47` |
| `HydroATLAS_v10_Legends.xlsx` (extracted from the zip) | v1.0 | inside the GDB zip | 2026-12-07 | as above | 83,700 | `314bcb7c1dcee3b55aaf3c843839cc9b39ebd37000753930c4610476009b848b` |
| `BasinATLAS_v10.gdb/` (unzipped from the zip, 5.6 GB) | v1.0 | inside the GDB zip | 2026-12-07 | as above | — | — |

**Required citation** (TechDoc §4.4): Linke, S., Lehner, B., Ouellet Dallaire, C., Ariwi, J., Grill, G.,
Anand, M., Beames, P., Burchard-Levine, V., Maxwell, S., Moidu, H., Tan, F., Thieme, M. (2019). Global
hydro-environmental sub-basin and river reach characteristics at high spatial resolution. *Scientific Data*
6: 283. https://doi.org/10.1038/s41597-019-0300-6. When an attribute is shown, cite its source too, in the
form *"Population data from GPW v4 (CIESIN 2016) have been used in the spatial format as provided by
BasinATLAS v1.0 (Linke et al. 2019)."* Link to http://www.hydrosheds.org/hydroatlas where possible.
Source citations we would need: GPW v4 (CIESIN 2016, doi:10.7927/H4X63JVC); WaterGAP (Döll, Kaspar &
Lehner 2003, J. Hydrol. 270:105–134) plus Lehner & Grill 2013 (Hydrol. Process. 27:2171–2186);
GHS-SMOD (Pesaresi & Freire 2016); GDP/HDI (Kummu, Taka & Guillaume 2018, Sci. Data 5:180004).
Several originals were "free for non-commercial use" (GRanD, Global-PET/Aridity, GLWD, WDPA, GADM 2.0,
FEOW, EarthStat PNV, karst) but were **relicensed by their authors to CC-BY 4.0 in HydroATLAS form**;
the SoilGrids, GRIP roads columns are ODbL 1.0 (share-alike on derived databases). Our likely columns
(pop, ppd, dis, run, urb, gdp, hdi, glc, ele, pac, ari, tbi) are all CC-BY 4.0.

## Schema notes for `data/interim/basinatlas/`

* `basinatlas_levNN.parquet` (NN = 01…12), zstd. One row per HYBAS_ID (unique, sorted), 294 columns:
  13 HydroBASINS core fields + 281 attributes. Values exactly as stored in the GDB (no rescaling).
  Changes vs the GDB: dropped ArcGIS-only `OBJECTID`, `Shape_Length`, `Shape_Area`; `HYBAS_ID`,
  `NEXT_DOWN`, `NEXT_SINK`, `MAIN_BAS`, `SORT`, `PFAF_ID` cast from float64 to int64 (the GDB stores them
  as doubles, and `PFAF_ID` is double at levels 10–12); `ORDER_` renamed to `ORDER` (as in HydroBASINS).
* `basinatlas_codebook.csv`: per column: variable id (H01…A09), name, spatial/dimension decoded,
  stored unit, `scale`, number of −9999 no-data values, source dataset, data year.
* `basinatlas_legends.csv`: long table (`legend`, `id`, `name`, `extra`) for the 11 class legends
  (`gad_id` countries, `glc_cl`, `clz_cl`, `cls_cl`, `pnv_cl`, `wet_cl`, `tbi_cl`, `tec_cl`, `fmh_cl`,
  `fec_cl`, `lit_cl`) from `HydroATLAS_v10_Legends.xlsx`.
* Sanity outputs: `basinatlas_pop_totals.csv`, `basinatlas_top_pop_lev06.csv`,
  `basinatlas_top_pop_lev12.csv`, `basinatlas_largest_outlets.csv`, `basinatlas_discharge_check.csv`,
  `basinatlas_adaptive_descent.csv`.

## Gotchas

1. **`pop_ct_*` is in thousands** (the catalog says "count (thousands)"), float32 with 3 decimals, so
   1 = 1,000 people and resolution is ~1 person at fine levels but coarser in huge basins
   (float32 ≈ 7 significant digits). Multiply by 1000 in float64 before summing.
2. **Population year is 2010** (GPW v4, 2010 round of censuses, extrapolated), not 2020. The other agents'
   GHS-POP/WorldPop zonal stats will be for newer years; expect ~+15 % growth globally since 2010,
   much more in sub-Saharan Africa. Use BasinATLAS as a structural cross-check, not as the headline
   population.
3. Hawaii is missing from the HydroSHEDS land mask (no basins), as are Antarctica and some very small
   islands. Any HydroBASINS-based districting inherits this; we need a fallback for people off the mask.
4. **Levels 1–3 pour-point/upstream values are meaningless** (`dis_m3_pyr` = 0 for the whole of Africa
   at level 1): low levels lump many basins and the "pour point" is one coastal outlet. Coastal
   lumped basins (`COAST = 1`, ~27 k at level 12) also have discharge for only one of their rivers.
   Use `dis_m3_pyr` only where `COAST = 0`, and preferably on the outlet of a `MAIN_BAS`.
5. `u…` (upstream) values for a polygon describe the main stem at its pour point, not every point in the
   polygon; do not sum them. They also do not cross virtual endorheic links (ENDO = 2 with NEXT_DOWN > 0).
6. **No-data = −9999** in `slp_dg_*` and `sgr_dk_sav` (all of Greenland, DEM gap), `cly/slt/snd/soc_*`
   (~105 k level-12 basins: ice, deserts, water), `snw_pc_*` (191 across levels), a few `cmi_ix_*`, and
   `wet_cl_smj` (= no wetland). Negative elevations and temperatures are real values, not no-data.
7. `gdp_ud_sav` is the **area mean of a per-capita grid**, not population-weighted. For per-capita GDP
   of a district compute Σ`gdp_ud_ssu` / Σ(pop) (population-weighted ratio Σssu/Σ(pop×sav) ≈ 1.05 at level 12; the
   GDP totals were built from per-capita × a 2015 population grid, while `pop_ct` is 2010). Global Σ`gdp_ud_ssu` = 1.08 × 10¹⁴ (2011 int'l $, 2015).
8. `hdi_ix_sav` = 1000 (HDI 1.0) in 258 level-12 basins (251 in India incl. Delhi, 7 Philippines;
   37 M people): an artifact of the source grid. Clamp or flag before display.
9. Majority statistics (`*_smj`: country, land cover, biome) suffer from the modifiable areal unit
   problem; `gad_id_smj` must not be used as a country border (Linke et al. warn explicitly).
10. Discharge is naturalized (no dams, no withdrawals) 1971–2000; for heavily used rivers (Nile, Indus,
    Colorado, Yellow) it overstates today's flow at the mouth, while the Nile shows WaterGAP is also
    low vs natural flow. Label it "modeled natural mean flow".
11. Download: `figshare.com/ndownloader/...` → HTTP 202 for scripts; use `ndownloader.figshare.com`.
    The per-connection throttle makes parallel ranges essential.
12. GDB IDs are float64; reading the GDB directly (pyogrio/GDAL OpenFileGDB) yields `HYBAS_ID` as float.
    Always cast to int64 before joining (the Parquet files already do).
13. Regions: HYBAS_ID's first digit is the region (1 Africa … 9 Greenland). `PFAF_ID` alone is not globally
    unique (e.g. level 1 has two polygons with PFAF_ID 3); key Pfafstetter nesting on (region, PFAF_ID).

## Recommendation for the pipeline

1. **Use BasinATLAS as the attribute layer for every HydroBASINS polygon.** Join on `HYBAS_ID`
   (verified 1:1 at all levels) — no zonal statistics needed for flow, climate, land cover, etc.
   Ship a curated subset into the site's tiles/JSON: `pop_ct_ssu`×1000 (labelled "2010"), `ppd_pk_sav`,
   `dis_m3_pyr` (+ pmn/pmx, only when COAST = 0), `run_mm_syr`, `urb_pc_sse`, `gdp_ud_ssu`, `hdi_ix_sav`
   (flag 1.0), `gad_id_smj` (as "mostly in <country>"), `glc_cl_smj`, `ele_mt_sav`, `pac_pc_sse`,
   `ari_ix_sav`, `tbi_cl_smj`, `hft_ix_s09`, plus attributions per the table above.
2. **Population:** do our own zonal stats with a current grid (GHS-POP 2020/2025 or WorldPop) on the
   level-12 polygons for the headline numbers and district sizing, and use `pop_ct_ssu` as a 2010
   cross-check (per-basin ratio new/old; flag basins where the ratio is wild, which usually means a
   coastline/mask mismatch). If we need a quick first prototype, BasinATLAS 2010 population is
   complete, consistent across levels and good enough to drive the adaptive descent.
3. **Districting design:** the descent preview above says HydroBASINS alone gives ~38 k districts at a
   760 k target but leaves 408 level-12 basins (561 M people) over target, and many districts far under
   target. Plan for (a) multi-member seats `ceil(pop/T)` in over-target leaves, and/or (b) a finer
   subdivision (e.g. RiverATLAS reach catchments, ~8.5 M reaches averaging a few tens of km², whose attributes
   include reach-catchment (`c`) statistics such as population, and which link to level 12 via
   `HYBAS_L12`; not downloaded or verified here, and no catchment polygons are published, so they would
   need our own delineation from the HydroSHEDS grids), and (c) merging adjacent Pfafstetter siblings to equalise sizes.
4. **Flow:** use `dis_m3_pyr` at each district's outlet as the "river you vote on" statistic; it is
   validated well for big rivers (−6 … +3 % here). For gauged rivers the gauges agent's observed data can
   override.
5. Keep reading from Parquet (787 MB, ~40 s to regenerate). The 5.6 GB unzipped GDB can be deleted:
   GDAL reads it straight from the zip via `/vsizip/` (tested: level 6 attributes in 0.4 s; both scripts
   accept the `.gdb.zip` path).

## Scripts

* `pipeline/scripts/basinatlas_download.py <outdir>` — parallel, resumable, MD5-checked figshare
  download (GDB + TechDoc + Catalog; `--shp` for the shapefile package).
* `pipeline/scripts/basinatlas_extract.py <gdb dir or .gdb.zip> <outdir> --legends <xlsx>` — writes the
  12 Parquet tables, codebook and legends CSV (~40 s).
* `pipeline/scripts/basinatlas_sanity.py <interim dir> <gdb dir or .gdb.zip>` — totals, top-N with
  centroids, outlet discharge vs published, adaptive-descent preview.

(The download actually used was an earlier copy of the same chunked downloader saved as
`pipeline/scripts/parallel_download.py`; another agent later overwrote that filename with its own
downloader, so the BasinATLAS version now lives in `basinatlas_download.py`.)

## Download notes

* Landing page: <https://www.hydrosheds.org/hydroatlas> → figshare article
  [10.6084/m9.figshare.9890531](https://doi.org/10.6084/m9.figshare.9890531). The figshare API
  (`https://api.figshare.com/v2/articles/9890531`) lists file ids, sizes and MD5s.
* **Why the earlier attempt got HTTP 202:** the hydrosheds.org links use
  `https://figshare.com/ndownloader/files/<id>`, which answers scripted clients with `202 Accepted` and an
  empty body (a bot-check interstitial). **`https://ndownloader.figshare.com/files/<id>`** returns a 302
  to a Cloudflare R2 signed URL (valid 10 s) and supports HTTP Range. File 20082137 *is* the GDB.
* That host throttles each connection to ~150–300 KB/s (≈5 h single-stream). 12 parallel 64 MB ranges
  gave 1.3–2.2 MB/s aggregate (≈30 min, while other agents shared the link).
* Chose the File Geodatabase package (2.70 GB) over the shapefile package (4.28 GB): same attributes,
  one table per level, readable by GDAL's OpenFileGDB driver (no ArcGIS).
* The TechDoc on hydrosheds.org is a newer revision (v1.0.1, June 2022) than figshare's (v1.0, 2019);
  both saved. The Catalog is identical on both hosts.
* No blockers: everything is public, no login, no terms click-through.
