# Secondary population sources: validation and calibration

Research for watershed-voting. Everything below was retrieved on **2026-12-07**.
The primary population source is GHS-POP R2023A, epoch 2025 (see "Country-level results"
[ghs-pop.md](ghs-pop.md)). This note covers the sources used to **check** it
(UN WPP 2024 country totals and WorldPop Global2), plus four others we looked at
and decided not to use (Kontur, LandScan, GPW, Meta HRSL).

## TL;DR

- **UN WPP 2024** is still the newest edition. There is no WPP 2026: the WPP
  download manifest lists only `WPP2024_*` files. We downloaded it (CC BY 3.0 IGO)
  and built `data/interim/un_wpp/country_pop.parquet`: 237 countries/areas plus a
  World row. World population on 1 July: **7,887,001,292** (2020),
  **8,231,613,070** (2025), **8,569,124,911** (2030).
- **WorldPop Global2 (2015–2030).** Unconstrained grids exist only in release
  **R2024B**. The newest release, **R2025A**, is published **constrained only**.
  - data.worldpop.org ignores HTTP Range requests and allows only about 20–35 KB/s
    per connection. So instead of the single-file global mosaics, we fetched the
    per-country 1 km "UA" (UN-adjusted) files in parallel and mosaicked them ourselves.
  - Global totals for 2025: **8,197,017,687** for R2024B unconstrained,
    **8,196,952,318** for R2025A constrained.
  - WorldPop country totals equal **WPP 2024 population on 1 January** by
    construction, so they are **not** an independent check of national totals,
    only of the distribution *within* countries.
- **Kontur** (H3, about 400 m), **LandScan**, **GPW v4.11** and **Meta HRSL**:
  researched; none is needed.
  - LandScan 2023+ sits behind a download form (email, sector, user type). Its
    2000–2022 archive is open on figshare.
  - GPW's Earthdata link worked without a login today, although NASA documents a
    login requirement.
  - HRSL is not global.
- **The validation step has already been run on GHS-POP E2025.**
  - Global: 8,191,988,536, which is −0.48% against WPP 2024 on 1 July 2025.
  - Country WAPE 1.61%.
  - 10 of 161 countries above 1 M people are off by more than 10%, mostly the WPP
    2022 → 2024 revisions (Gulf states, Yemen, Lebanon, North Macedonia, Namibia).
  - The Natural Earth polygon matching itself adds only about 0.2% error (measured on
    WorldPop, whose country totals are known exactly).
- **Recommendation.**
  - Build districts from GHS-POP.
  - Validate GHS-POP country sums against WPP 2024 (1 July 2025). The script for this
    is `pipeline/scripts/pop_raster_country_totals.py`.
  - Optionally calibrate each country to WPP 2024 with one scale factor per country.
  - Use WorldPop as an independent second opinion on **district** populations, and
    flag districts where the two disagree.

## 1. UN World Population Prospects 2024

- **Edition.** WPP 2024, the 28th edition, released 11 July 2024. The CSV files on
  the server have `Last-Modified: 13 Dec 2024` (a minor re-issue; release note rev1).
  The Population Division's 2026 output is thematic ("World Population Highlights
  2026: Youth"), not a new WPP.
- **Files downloaded** (`data/raw/un_wpp/`):
  - `WPP2024_TotalPopulationBySex.csv.gz`: total, male and female population on
    1 July, in thousands, for 1950–2100, for all 18 variants. It has 720,210 rows
    and these columns: `SortOrder, LocID, Notes, ISO3_code, ISO2_code, SDMX_code,
    LocTypeID, LocTypeName, ParentID, Location, VarID, Variant, Time, MidPeriod,
    PopMale, PopFemale, PopTotal, PopDensity`.
  - `WPP2024_Demographic_Indicators_Medium.csv.gz`: adds `TPopulation1Jan`, the
    population on **1 January**. This is the reference date WorldPop uses.
  - `WPP2024_Locations_notes.csv`: footnote texts, for example "data for China do
    not include Hong Kong, Macao, Taiwan" and "Serbia excludes Kosovo".
  - `WPP2024_Demographic_Indicators_notes.csv`: indicator definitions.
  - `WPP2024_Methodology-Report_Final.pdf`.
- **Processed output.** `data/interim/un_wpp/country_pop.parquet` is built by
  `pipeline/scripts/un_wpp_country_pop.py`. It has 238 rows: 237 `LocTypeID==4`
  "Country/Area" plus `WLD`.

  | column | meaning |
  |---|---|
  | `iso3` | ISO 3166-1 alpha-3. Kosovo uses the non-ISO **XKX**; the World row is `WLD`. |
  | `loc_id` | WPP numeric location ID (M49 code) |
  | `name`, `loc_type` | WPP name; `country` or `world` |
  | `subregion`, `region` | UN M49 geographic subregion and region (Northern America is both) |
  | `pop_2020`, `pop_2025`, `pop_2030` | Medium variant, **1 July**, in persons (float64) |
  | `pop_jan1_2020`, `pop_jan1_2025`, `pop_jan1_2030` | Medium variant, **1 January**, in persons |
  | `pop_2025_low/high`, `pop_2030_low/high` | Low and High variants on 1 July. For 2025 they are within ±0.3% of Medium. |
  | `notes` | Expanded WPP footnotes (what a total includes or excludes) |

- **Key numbers** (Medium variant, 1 July). The 237 countries/areas sum to the World
  value to within rounding (relative difference about 6e-10).

  | year | World | 1 January World |
  |---|---|---|
  | 2020 | 7,887,001,292 | 7,851,414,621 |
  | 2025 | 8,231,613,070 | 8,196,980,849 |
  | 2030 | 8,569,124,911 | 8,536,410,062 |

  The 2025 regional sums are: Asia 4,835 M, Africa 1,550 M, Europe 744 M, Latin
  America and the Caribbean 668 M, Northern America 388 M, Oceania 47 M.

## 2. WorldPop Global2, 2015–2030 (R2024B, R2025A)

- **Releases.** WorldPop's second-generation global series is annual from 2015 to
  2030 at 3″ (about 100 m), aggregated to 30″ (about 1 km).
  - **R2024B v1** (beta, March 2025) has both **constrained (CN)** and
    **unconstrained (UC)** grids, as per-country files and as global 1 km mosaics.
  - **R2025A v1** (alpha, release statement September 2025; files August 2025) is
    **constrained only**. Its file-naming table defines `type CN = Constrained` and
    nothing else.
  - The WorldPop REST API (`hub.worldpop.org/rest/data/pop`) lists no unconstrained
    R2025A alias. It does list `G2_UC_POP_R24B_100m`, `G2_CN_POP_R25A_1km` and
    `G2_MOS_POP_R25A_1km`.
  - An empty `R2025A/global/cog/` and `geozarr/` tree appeared on 2026-12-02.
    Cloud-optimised global files are probably coming, but none were there yet.
- **Global 1 km mosaics on the server**
  (`https://data.worldpop.org/GIS/Population/Global_2015_2030/<release>/<year>/0_Mosaicked/v1/`):

  | file | size | notes |
  |---|---|---|
  | `R2024B/2025/.../1km/unconstrained/global_pop_2025_UC_1km_R2024B_v1.tif` | 825 MiB (865,211,479 B) | the unconstrained global mosaic |
  | `R2024B/2025/.../1km_ua/unconstrained/global_pop_2025_UC_1km_R2024B_UA_v1.tif` | 723 MiB | "UA" variant (June 2025) |
  | `R2024B/2025/.../1km/constrained/global_pop_2025_CN_1km_R2024B_v1.tif` | 277 MiB | |
  | `R2025A/2025/.../1km/constrained/global_pop_2025_CN_1km_R2025A_v1.tif` | 276 MiB | |
  | `R2025A/2025/.../1km_ua/constrained/global_pop_2025_CN_1km_R2025A_UA_v1.tif` | 276 MiB | the file the WorldPop Hub links ("Download Entire Dataset", DOI 10.5258/SOTON/WP00845) |

  Unconstrained mosaics also exist for other years, for example
  `R2024B/2020/.../global_pop_2020_UC_1km_R2024B_v1.tif` (833 MiB).
- **Why we did not download those single files.**
  - data.worldpop.org advertises `Accept-Ranges: bytes` but answers Range requests
    with `200` and the full body, so downloads can be neither resumed nor split.
  - Each connection got about 20–35 KB/s, which would take about 8 hours for the
    825 MiB file. Four parallel connections to different files each kept roughly the
    same speed, so the limit is per connection.
  - So we downloaded the **per-country 1 km files** with 6 parallel connections per
    product (`pipeline/scripts/worldpop_country_download.py`). We then summed them
    onto the global grid (`pipeline/scripts/worldpop_mosaic.py`). All per-country
    files sit on the same 30″ mastergrid (origin −180°, +84°). Border cells are
    summed, not overwritten, so the mosaic total equals the sum of the country
    files exactly.
  - The servers also returned occasional `503`s under load; the downloader retries.
  - Per-country 1 km files exist only in the `1km_ua` flavour.
  - Per-country URL pattern: `.../R2024B/2025/{ISO}/v1/1km_ua/unconstrained/{iso}_pop_2025_UC_1km_R2024B_UA_v1.tif`
    and `.../R2025A/2025/{ISO}/v1/1km_ua/constrained/{iso}_pop_2025_CN_1km_R2025A_UA_v1.tif`.
- **What "UA" means.** No WorldPop document defines it. The R2024A mosaic release
  statement describes its 1 km mosaics as "adjusted to match the corresponding UNPD
  2024 estimates", so UA = UN-adjusted. We checked empirically:
  - **The UA per-country totals equal WPP 2024 1 January 2025 populations** (see "Country-level results"
    below), which is what the R2025A release statement says.
  - A non-UA 100 m file (Malta, R2025A CN) also sums to the 1 January value
    (542,820).
  - So for national totals the two flavours look interchangeable.
- **Method** (from the release statements).
  - "Top-down" random-forest dasymetric disaggregation (popRF). Census or official
    counts from the c.2010 and c.2020 rounds, at the finest available admin level,
    are spread over a 100 m mastergrid. The weights come from an RF density
    prediction using covariates: elevation and slope, climate, night lights, land
    cover, roads, water and protected areas.
  - Settlement model: GHSL BUILT-S and BUILT-V, Google Open Buildings v3, Microsoft
    building footprints and World Settlement Footprint.
  - Where censuses are missing, US Census Bureau subnational projections or UN COD
    population statistics are used.
  - National totals are forced to **WPP 2024, 1 January**.
  - Land and country mask: ESA WorldCover 10 m and LSIB v11.3 boundaries (US State
    Department). The grid covers 84°N–60°S. Nine uninhabited or static territories
    are not modelled: ATF, BVT, CPT, HMD, IOT, SGS, SPR, UMI, VAT.
  - Global2 models each year as an increment on the previous year, which removes the
    "donut effect" of the 2000–2020 Global1 series.
- **Format.** GeoTIFF, float32, people per cell, nodata −99999, EPSG:4326, cell size
  30″ (0.0083333°), LZW compression, tiled.
- **License.** CC BY 4.0. The Hub page adds that products derived from OSM or
  Microsoft data are ODbL; the population grids themselves are CC BY 4.0.
  - Citation for the R2025A 1 km set: Bondarenko M., Priyatikanto R.,
    Tejedor-Garavito N., Zhang W., McKeen T., Cunningham A., Woods T., Hilton J.,
    Cihan D., Nosatiuk B., Brinkhoff T., Tatem A., Sorichetta A. (2025). *The spatial
    distribution of population in 2015–2030 at a resolution of 30 arc (approximately
    1km at the equator) R2025A version v1.* Global Demographic Data Project, funded by
    The Bill and Melinda Gates Foundation (INV-045237). WorldPop, University of
    Southampton. doi:10.5258/SOTON/WP00845.
  - Cite the R2024B release statement for the unconstrained R2024B data.

## 3. Kontur Population (H3)

- **Latest release.** `kontur_population_20261201`, published on HDX on 2026-12-06.
- **Resolution.** H3 resolution 8 hexagons, nominally "400 m" (average cell area
  about 0.74 km²). Coarser versions exist at r6 ("3 km") and r4 ("22 km").
- **Format.** GeoPackage with layer `population`, fields `h3` and `population`;
  hexagon polygons in EPSG:3857.
  - Global r8 file: `kontur_population_20261201.gpkg.gz`, **2,645,955,734 B
    (2.46 GiB) gzipped**. Not downloaded.
  - r6 file: 188 MB.
  - r4 file: 6.7 MB. **Downloaded** to `data/raw/kontur/`, for the global total only.
- **Global total (r4, 20261201): 8,102,429,848** in 70,877 hexagons. That is
  1.6% below WPP 1 July 2025 and close to the WPP level for 2023.
- **Method.** A fusion of GHS-POP R2023A and Meta HRSL, refined with Microsoft
  buildings, LINZ buildings, Copernicus land cover and OSM (roads and quarries set
  to zero; water, forest, sand and glacier masked). Admin areas are rescaled where
  they "significantly differ" from UN WPP. The HDX metadata still cites a "2023
  Revision" of WPP, which looks stale. Hot spots are smoothed and counts are
  integerised.
- **License.** HDX lists **CC BY (International)**. Inputs include ODbL data
  (OpenStreetMap, Microsoft buildings, Geoalert), so check share-alike obligations
  before redistributing derived hexagons.
- **Caveat** (Kontur's own words). The dataset is "primarily designed to support
  visualization" for disaster.ninja and "may not be suitable" for other needs.
- **Verdict.** Not needed. It is essentially re-processed GHS-POP and HRSL, so it is
  not independent of our primary source.

## 4. LandScan (ORNL)

- **Product.** LandScan Global: 30″, annual since 1998 (public archive from 2000).
  It represents **ambient (24-hour average) population**, not residential population.
  Multi-variable dasymetric modelling with heavy manual editing. Country totals are
  normalised to US Census Bureau International Database / CIA World Factbook
  figures (Lebakula et al. 2025, *Sci Data* 12:495).
- **Newer products.** LandScan HD (3″, selected countries), **LandScan Mosaic**
  (announced 17 Sep 2026, building-level, with uncertainty) and the **LandScan Mosaic
  Time Series 1975–2024**.
- **Access.**
  - **2000–2022:** open on figshare, doi:10.6084/m9.figshare.28439699. The figshare
    record says **CC0**. There is one `landscan-global-YYYY-assets.zip` per year,
    131–146 MB each; for example the 2022 zip is 134,481,405 B with md5
    `787d1a74eb1eb243e36c9d8a68465233`. No login needed. Not downloaded.
  - **2023 onward, HD and Mosaic:** only from https://landscan.ornl.gov. Its download
    form asks for email, work sector and user type. That counts as registration under
    our rules, so we treat it as a **blocker**.
  - On 2026-12-07 landscan.ornl.gov also served an **expired TLS certificate**, and
    both curl and WebFetch refused it.
  - ORNL states CC BY 4.0 for portal data.
- **Format.** GeoTIFF, integer counts, 43,200 × 21,600 cells covering the full globe.
- **Verdict.** Do not use. Ambient population is the wrong concept for residential
  voting districts, and the recent years are gated.

## 5. GPW v4.11 (CIESIN / NASA SEDAC)

- **Product.** Gridded Population of the World v4, revision 11 (2018): population
  count and density for 2000, 2005, 2010, 2015 and 2020, at 30″ up to 1°. There is
  also a variant adjusted to **UN WPP 2015**.
- **Method.** Pure **areal weighting**: census counts from the 2010 round
  (2005–2014), extrapolated and spread uniformly over the land area of each input
  unit. No ancillary data. It is the input census layer for GHS-POP R2023A and HRSL.
- **Status and access.**
  - SEDAC got a stop-work order on 7 March 2025, and its contract ended 30 April 2025.
  - The data were rehoused in NASA Earthdata Cloud (collection
    `C3540918004-ESDIS`, DOI 10.7927/H4JW8BX5) and are frozen; there will be no new
    versions.
  - NASA's notice says an **Earthdata Login is required**. On 2026-12-07, however,
    `https://data.earthdata.nasa.gov/nasa-earth/human-dimensions/sedac-root/downloads/data/gpw-v4/gpw-v4-population-count-rev11/gpw-v4-population-count-rev11_2020_30_sec_tif.zip`
    answered `303` to a signed CloudFront URL, and a HEAD request on that URL
    returned `200` with 405,209,680 B and no credentials. Don't rely on this staying open.
  - The old sedac.ciesin.columbia.edu download URLs time out.
- **License.** CC BY 4.0 (from the CMR record). Citation: CIESIN (2018), *Gridded
  Population of the World, Version 4 (GPWv4): Population Count, Revision 11*.
  doi:10.7927/H4JW8BX5.
- **Verdict.** Not downloaded and not needed. It is useful only as the methods
  baseline for areal weighting.

## 6. Meta / CIESIN High Resolution Settlement Layer (HRSL)

- **Product.** "High Resolution Population Density Maps + Demographic Estimates".
  CIESIN census counts (GPWv4) are allocated to 1″ (about 30 m) cells where Maxar
  imagery from about 2016–2019 shows buildings.
  - Layers: general, women, men, children under five, youth 15–24, elderly 60+, and
    women of reproductive age.
- **Access.** Public S3 bucket `s3://dataforgood-fb-data/hrsl-cogs/` in us-east-1.
  No account needed; plain HTTPS works.
  - `hrsl_general/hrsl_general-latest.vrt` points to **237 float64 COG tiles,
    6.91 GB** in total, a mix of v1 and v1.5.x tiles.
  - All historical versions together come to 22.9 GB. The bucket was last updated
    in April 2023.
- **Coverage.** Not global. The tile index has **no tiles over most of Canada,
  Russia east of the Urals, and parts of interior and north-eastern China**. Because
  tiles are 10° squares, coverage within a tile can be partial too.
- **License.** CC BY 4.0 (AWS Open Data registry). Citation: Meta and CIESIN (2022),
  plus "imagery © 2016 Maxar" as required. The MIT licence on Meta's GitHub covers
  the code, not the maps.
- **Verdict.** Do not use. It has gaps, uses old imagery and old census inputs, and
  its float64 tiles at 30 m are heavy.

## Provenance table

| dataset | version | URL | license / required attribution | files (size, sha256) |
|---|---|---|---|---|
| UN WPP | 2024 (Medium variant + others) | https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/CSV_FILES/ | CC BY 3.0 IGO. Cite "United Nations, Department of Economic and Social Affairs, Population Division (2024). World Population Prospects 2024, Online Edition." | `WPP2024_TotalPopulationBySex.csv.gz` 16,980,593 B `66b84489fd7875b62de9b40d960b803b8c8439367c98deab89c2f770970925b9`<br>`WPP2024_Demographic_Indicators_Medium.csv.gz` 16,557,272 B `286ac36bb1415e2e1ade03acfef0a29f0e4c087e2f78e38c48f50c5df89082bc`<br>`WPP2024_Locations_notes.csv` 6,170 B `afaf6c08ff4336fe7dd4fded31b197fddb8526fd14746e17d487f39fe131b6d9`<br>`WPP2024_Demographic_Indicators_notes.csv` 4,370 B `c6063ba18b23e899c02bb7f9c78b6e410f25b30cb9d40b66eda032e1127bea49`<br>`WPP2024_Methodology-Report_Final.pdf` (https://population.un.org/wpp/assets/Files/) 2,903,334 B `4f172df6034ac84af1db50c98cebd8432cb8289e2a2a8954af5d5023edbbf23a` |
| WorldPop Global2 unconstrained, 1 km, UN-adjusted | R2024B v1, year 2025 | https://data.worldpop.org/GIS/Population/Global_2015_2030/R2024B/2025/{ISO}/v1/1km_ua/unconstrained/ | CC BY 4.0. Cite the WorldPop R2024B Global2 release (Bondarenko et al. 2025, WorldPop, Univ. of Southampton) | 255 per-country GeoTIFFs, 775,042,637 B in total. Per-file sha256 is in `data/raw/worldpop/R2024B_2025_UC_UA_1km/manifest.csv` |
| WorldPop Global2 constrained, 1 km, UN-adjusted | R2025A v1, year 2025 | https://data.worldpop.org/GIS/Population/Global_2015_2030/R2025A/2025/{ISO}/v1/1km_ua/constrained/ | CC BY 4.0. Cite Bondarenko et al. (2025), doi:10.5258/SOTON/WP00845 | 242 per-country GeoTIFFs, 382,088,870 B in total. Per-file sha256 is in `data/raw/worldpop/R2025A_2025_CN_UA_1km/manifest.csv` |
| WorldPop release statements | R2024B v1, R2025A v1 | https://data.worldpop.org/repo/prj/Global_2015_2030/{R2024B,R2025A}/doc/ | CC BY 4.0 | `Global2_Release_Statement_R2024B_v1.pdf` 580,046 B `e5de48d1b9b83e81494aaa1ccb6dcbbc93c21547c88b248136c6739e54ff25ed`<br>`Global2_Release_Statement_R2025A_v1.pdf` 568,633 B `1a23e31f49102b599026f29a8a36d62b5507d36131bd37b66ba834b5ad24f243` |
| Kontur Population | 20261201, H3 r4 (22 km) | https://geodata-eu-central-1-kontur-public.s3.amazonaws.com/kontur_datasets/kontur_population_20261201_r4.gpkg.gz (HDX: kontur-population-dataset-22km) | CC BY (HDX); inputs include ODbL data. Attribute Kontur plus the GHSL, Meta HRSL, Microsoft buildings, Copernicus LC, LINZ and © OpenStreetMap contributors | `kontur_population_20261201_r4.gpkg.gz` 6,678,719 B `b767356e2d8a59a177641127c736b2ddc4b4db4192a22071a10d2aec4783b60d` |
| Kontur Population (not downloaded) | 20261201, H3 r8 (400 m) | https://geodata-eu-central-1-kontur-public.s3.amazonaws.com/kontur_datasets/kontur_population_20261201.gpkg.gz | as above | 2,645,955,734 B (HDX metadata) |
| LandScan Global (not downloaded) | 2000–2022 archive, v1 (2025-03-25) | https://doi.org/10.6084/m9.figshare.28439699 ; 2023+ at https://landscan.ornl.gov (form) | figshare: CC0; ORNL: CC BY 4.0. Cite the per-year record, e.g. Sims K., Reith A., Bright E., McKee J., Rose A. (2022) *LandScan Global 2021*, ORNL, doi:10.48690/1527702, plus Lebakula et al. 2025 *Sci Data* 12:495 | 23 yearly zips of 131–146 MB each (md5 in the figshare API) |
| GPW v4.11 population count (not downloaded) | 4.11 (2018) | CMR `C3540918004-ESDIS`; https://doi.org/10.7927/H4JW8BX5 | CC BY 4.0. Cite CIESIN (2018) | 2020 30″ GeoTIFF zip: 405,209,680 B |
| Meta HRSL general (not downloaded) | latest VRT (v1 + v1.5.x tiles) | s3://dataforgood-fb-data/hrsl-cogs/hrsl_general/ (https://registry.opendata.aws/dataforgood-fb-hrsl/) | CC BY 4.0. Cite Meta & CIESIN (2022) plus "imagery © 2016 Maxar" | 237 COGs, 6.91 GB |

## Global totals compared

| source | reference date | total | vs WPP 2024 (same date) | how national totals are set |
|---|---|---|---|---|
| UN WPP 2024 | 1 Jul 2025 | 8,231,613,070 | – | demographic estimates and projections |
| UN WPP 2024 | 1 Jan 2025 | 8,196,980,849 | – | |
| WorldPop R2024B UC 1 km (UA) | 2025 (1 Jan) | 8,197,017,687 | +36,838 (+0.0004%) vs 1 Jan 2025 | forced to WPP 2024, 1 Jan |
| WorldPop R2025A CN 1 km (UA) | 2025 (1 Jan) | 8,196,952,318 | −28,531 (−0.0003%) vs 1 Jan 2025 | forced to WPP 2024, 1 Jan |
| GHS-POP R2023A, 4326 30″ | epoch 2025 | 8,191,988,536 | −39.6 M (−0.48%) vs 1 Jul 2025 | GPWv4.11 census inputs; integrates WPP **2022** country totals |
| Kontur | release 2026-12-01 | 8,102,429,848 | −1.6% vs 1 Jul 2025 | rescaled toward WPP where admin totals differ "significantly" |
| LandScan Global | annual | not computed (gated) | – | US Census Bureau IDB / CIA World Factbook |
| GPW v4.11 | 2020 | not computed | – | census extrapolation; separate variant adjusted to WPP 2015 |
| Meta HRSL | ~2015–2020 | not global | – | CIESIN / GPW census counts |

### Country-level results (run 2026-12-07)

**WorldPop per-country files vs WPP 2024 on 1 January 2025.** This compares each
file's sum directly, with no polygons involved.

- **R2024B unconstrained:** 236 of 237 WPP countries/areas are within 0.1%. The
  median ratio is 1.000000. The only exception is VAT, which is 0 against a WPP
  value of 501.
- **R2025A constrained:** 231 of 236 are within 0.1%. The exceptions are small Pacific
  states, presumably where the settlement mask misses people: FSM 0.67, KIR 0.94,
  PLW 0.98, TON 0.997, TUV 0.997.
- WorldPop also publishes files for ALA, CCK, CXR, NFK and SJM separately (WPP
  folds them into FIN, AUS and NOR), and for PCN.
- **Conclusion:** WorldPop national totals *are* WPP 2024 (1 January) by
  construction.

**Noise floor of the polygon method.**

- We ran `pop_raster_country_totals.py` on the WorldPop mosaics, whose true country
  totals are known exactly, so this measures the error added by Natural Earth
  polygons alone.
- `--method centers`:
  - Weighted absolute percentage error (WAPE) 0.21–0.23%, median |ratio−1| 0.13–0.14%.
  - 9–10 groups off by more than 10%, holding only about 1.6 M people. All are
    boundary-definition cases: Western Sahara (NE draws it, while WorldPop/LSIB
    assigns it to Morocco), Crimea (NE puts it in Russia, WPP in Ukraine: UKR 0.94,
    RUS 1.016), Israel/Palestine, Nepal 1.04, Somalia 1.02–1.03, tiny enclaves and
    city-states.
  - 0.80–0.84% of people had to be reassigned from outside all polygons.
- `--method exact` on the same raster: WAPE 1.01%, median 1.66%, and 67 groups above
  5%. The extra error comes from the 0.88% of people who fall outside all polygons.
  Use `centers`.

**GHS-POP R2023A E2025 vs WPP 2024 on 1 July 2025.** This is the validation step
itself, run on the other agent's `data/raw/ghs_pop/` file. Output:
`data/interim/un_wpp/validation_ghs_pop_E2025_vs_wpp2024_jul2025_NE_centers.parquet`.

- **Global total:** 8,191,988,536, which is **−0.48%** against WPP 2024. That fits
  GHS-POP being anchored to the older WPP 2022 revision. 0.95% of people were
  reassigned from coast and gap cells.
- **Overall agreement:** WAPE **1.61%**, median |ratio−1| **2.12%**.
- **Countries above 1 M people (161):**
  - 31 differ by more than 5%; together they hold 4.1% of the population of those
    161 countries.
  - **10 differ by more than 10%:** Yemen 0.86, UAE 0.84, Lebanon 0.87, Oman 0.89,
    Kuwait 0.87, Qatar 0.89, Namibia 0.88, Saudi Arabia 1.10, Central African
    Republic 1.09, North Macedonia 1.15.
  - These are almost all known WPP revisions (Gulf migrant populations, Lebanon and
    Yemen, new censuses in North Macedonia (2021) and Namibia (2023)), not spatial
    errors. Dividing by the WorldPop polygon ratio barely changes them, so polygon
    mismatch isn't the cause.
  - Other large-country ratios: India 0.994, China 1.006, Brazil 1.029, Pakistan
    0.978, DR Congo 0.964, Philippines 1.034, Nigeria 0.987, Ethiopia 0.976,
    South Africa 0.953, Côte d'Ivoire 0.927, Nepal 1.11 (about 1.06 after removing
    the polygon effect).
- **By region:** Africa 0.987, Asia 0.996, Europe 0.997, Latin America and the
  Caribbean 1.009, Northern America 0.989, Oceania 1.000.
- **Calibration factors** `k = WPP/GHS` for countries above 1 M people: median 1.007,
  5th–95th percentile 0.952–1.091, full range 0.868–1.189. All are inside the
  0.8–1.25 sanity band.
- **Small territories show large ratios** (Gibraltar, Saint Martin, Monaco, Sint
  Maarten, Seychelles, Cabo Verde 1.16). This is coastline and grid granularity, so
  ignore territories below 100 k people or treat them specially.

## Methods and known biases

- **Areal weighting vs dasymetric mapping.**
  - Every product here is *mass-preserving*: it reproduces its input admin-unit
    totals. They differ only in how they spread people *inside* each input unit.
  - GPW spreads them uniformly (areal weighting).
  - GHS-POP weights by built-up volume.
  - WorldPop weights by an RF-predicted density (unconstrained) or only within a
    settlement mask (constrained).
  - LandScan weights by many variables and edits by hand, and it models ambient
    population.
  - Consequence for us: for a watershed district much larger than the census units
    it overlaps, all sources agree up to their national totals. For districts the
    size of a sub-catchment, or that cut across large rural census units, the
    allocation model dominates, and sources can differ by tens of percent.
- **Census inputs and their age.**
  - GHS-POP R2023A takes its census geometry and counts from **GPWv4.11**: the 2010
    census round, extrapolated to 2025. Some countries' "latest census" is very old
    (for example Nigeria 2006, DR Congo 1984, Afghanistan 1979).
  - WorldPop Global2 uses the c.2020 round where available, plus US Census Bureau or
    UN COD estimates elsewhere. Its subnational *proportions* are therefore usually
    newer than GHS-POP's.
- **National totals come from different vintages.**
  - GHS-POP: WPP 2022.
  - WorldPop: WPP 2024 on 1 January.
  - Kontur: some WPP revision.
  - LandScan: US Census Bureau IDB.
  - So a GHS-POP vs WPP 2024 comparison mostly measures the **WPP 2022 → 2024
    revision**, plus any polygon mismatch, rather than an error in GHS-POP's spatial
    model.
- **GHS-POP vs WorldPop in Africa and other dispersed rural areas.**
  - GHS-BUILT (Sentinel-2 and Landsat) under-detects small, low-contrast rural
    dwellings such as thatch, mud brick and scattered compounds.
  - GHS-POP therefore pulls population into the detected towns. Where a census unit
    has no detected built-up area, it falls back to near-uniform spreading.
  - WorldPop R2024B/R2025A adds Google Open Buildings v3 and Microsoft footprints,
    which capture many of those structures.
  - So expect WorldPop to put more people in rural sub-catchments and GHS-POP more in
    peri-urban and urban cells.
  - Unconstrained WorldPop also leaks small counts onto every land cell (deserts,
    forests); constrained WorldPop puts zero outside mapped settlements.
- **Rural undercount debate.** Láng-Ritter, Keskinen & Tenkanen (2025, *Nature
  Communications*, doi:10.1038/s41467-025-56906-7) found that five global grids
  underestimate rural populations by 53% (WorldPop) to 84% (GHS-POP) at 307
  dam-resettlement sites. The dataset producers (Uhl et al.) have published a rebuttal
  disputing the design, and the GHSL site hosts a rural-population disclaimer page.
  Treat the finding as *contested*. It still argues for showing uncertainty on
  sparsely populated districts.
- **Urban cores and informal settlements.** All the grids tend to under-represent
  dense informal settlements. Constrained or building-based models concentrate people
  in the right places but can miss unmapped areas.
- **Ambient vs residential.** LandScan and LandScan Mosaic put daytime workers into
  business districts. Voting districts need **residential** counts: GHS-POP,
  WorldPop, GPW, HRSL and Kontur.
- **Grid mechanics.**
  - 30″ cells shrink with latitude. Always work with **counts**, never densities,
    and aggregate with *sum*, never bilinear resampling.
  - WorldPop's mastergrid ends at 84°N and 60°S and drops coastline cells that are
    more than 75% water. GHS-POP covers the full globe.
  - Each product uses a different coastline and country mask (ESA WorldCover/LSIB,
    GHSL land mask, Natural Earth), so a few tenths of a percent of people can fall
    outside any one polygon set.

## Which source to use for what

| use | source | why |
|---|---|---|
| Population per basin, for adaptive district selection | **GHS-POP R2023A E2025** (100 m or 1 km) | Project decision: global, CC BY 4.0, consistent with GHS-SMOD and BUILT, open S3 mirror |
| Authoritative national totals; public-facing "world/country population" numbers | **UN WPP 2024**, 1 July 2025 | Official reference; CC BY 3.0 IGO |
| Calibration (optional) | WPP 2024 ÷ GHS-POP per-country sums | Brings district totals onto the latest UN numbers |
| Independent second opinion on **district** populations; an uncertainty flag | **WorldPop R2024B UC** (and/or **R2025A CN**) 1 km mosaic | Different allocation model, newer census inputs, building footprints. *Not* independent for national totals (forced to WPP 2024). |
| Hexagon visualisation, if ever needed | Kontur r8 | Already H3, but derived from GHS and HRSL; ODbL inputs |
| Not used | LandScan (ambient; gated), GPW (areal weighting; frozen 2020), HRSL (gaps; old) | – |

## Recommended validation step: GHS-POP country totals vs UN WPP

Implemented in `pipeline/scripts/pop_raster_country_totals.py`. It has already
been run on both WorldPop mosaics and on GHS-POP E2025 (results above). The GHS-POP
run takes about 2.5 minutes:

```bash
uv run --project pipeline python -I pipeline/scripts/pop_raster_country_totals.py \
  --raster data/raw/ghs_pop/GHS_POP_E2025_GLOBE_R2023A_4326_30ss_V1_0.tif \
  --countries /vsizip/data/raw/natural_earth/ne_10m_admin_0_countries.zip \
  --wpp data/interim/un_wpp/country_pop.parquet --wpp-col pop_2025 \
  --out data/interim/validation/ghs_pop_2025_vs_wpp2024.parquet   # path of the pipeline's choosing
```

Output columns:

| column | meaning |
|---|---|
| `group` | reconciled country code |
| `raster_pop` | population summed from the raster |
| `n_polygons`, `polygon_names` | the NE features merged into the group |
| `wpp_pop`, `wpp_names` | WPP total and the WPP entities summed into the group |
| `region`, `subregion` | UN M49 region and subregion |
| `status` | `matched`, `no_wpp` or `no_polygon` |
| `diff`, `ratio`, `log2_ratio` | raster minus WPP, raster ÷ WPP, log2 of the ratio |

1. **Global sum.** Sum the raster block by block in float64, skipping nodata and
   non-finite values, and record negative values if any. Compare with the WPP World
   total for the same date. GHS-POP came out at −0.48% against WPP 2024, roughly the
   size of the WPP 2022 → 2024 revision for 2025.
2. **Country polygons.** Use Natural Earth 10m admin-0 *countries* (public domain;
   another agent has it in `data/raw/natural_earth/`).
   - Key on `ISO_A3_EH`, falling back to `ADM0_A3` where it is `-99`.
   - Remap: Somaliland → SOM; Northern Cyprus, the UN buffer zone and the UK bases →
     CYP; Kosovo `KOS` → **XKX**; Åland → FIN; Norfolk → AUS; Guantánamo → CUB;
     Siachen → IND.
   - **Sum WPP** for countries NE draws as one polygon: France = FRA+GUF+GLP+MTQ+MYT+REU;
     Netherlands = NLD+BES; New Zealand = NZL+TKL.
   - The NE features with no WPP row are Antarctica, the Spratlys, Bir Tawil,
     uninhabited reefs and dependencies; they are reported as `no_wpp`.
   - geoBoundaries CGAZ ADM0 (`shapeGroup`) is an alternative. It follows US
     State Department lines, as WorldPop's LSIB mask does.
3. **Assign cells to countries.** The default `--method centers` rasterizes the
   polygons band by band and gives each populated cell to the country containing its
   centre.
   - Cells whose centre is in **no polygon** (coastline, lake or mask mismatch) go to
     the **nearest** country within 0.25°.
   - Why this step matters: in testing, about 0.6% of people fell outside NE
     polygons. Without reassignment, small island states lost 10–25% of their
     population (Aruba 0.83, Anguilla 0.75) and the UAE lost 6%. With reassignment
     they match to within 0.1%.
   - `--method exact` (exactextract `sum`, fractional coverage) is also available. It
     splits border cells by area but only *reports* the population outside all
     polygons.
   - At 30″ the two methods agree within a fraction of a percent for large countries.
4. **Compare with WPP 2024 at the matching date.** GHS-POP's epoch has no exact date,
   so use 1 July (`pop_2025`); use `pop_jan1_2025` for WorldPop.
   - Report per country: `ratio = raster/WPP`, `diff`, `log2_ratio`.
   - Report globally: the weighted absolute percentage error, the median |ratio−1|,
     the countries with |ratio−1| > 5%, 10% and 25%, the 15 largest absolute
     differences, and sums by region.
5. **Acceptance.**
   - Global total within ±2% of WPP.
   - Every country above 1 M people within ±10%, or explained. Expected explanations
     are WPP 2022 → 2024 revisions, disputed or merged territories, and polygon
     mismatch.
   - Ignore territories below 100 k people.
   - Save the table under `data/interim/validation/` and a short summary in the
     pipeline docs.
6. **Calibration (optional, recommended for published numbers).**
   - Build a per-country factor `k_c = WPP2024_1Jul2025_c / GHS_c` and rasterize it
     onto the GHS grid using the same country polygons, with k = 1 outside polygons.
   - Multiply. District populations are then sums of calibrated cells. This keeps
     GHS-POP's within-country pattern and matches the UN totals.
   - Keep raw and calibrated values side by side. Cap or inspect any k outside
     0.8–1.25 before using it.
7. **District-level cross-check with WorldPop.**
   - After districts are built, run exactextract `sum` of the WorldPop mosaic over
     the same district polygons.
   - Compare with GHS-POP, after calibration if used, and compare WorldPop against
     WPP on 1 January so the date offset doesn't count.
   - Flag districts where |log2(WorldPop/GHS)| > 0.32 (about ±25%) as
     "population uncertain". Show the range on the site.

## Gotchas

- **WPP CSV details.**
  - The files carry a UTF-8 BOM (read with `encoding="utf-8-sig"`).
  - `PopTotal` is in **thousands**.
  - The CSVs include aggregates (regions, income groups, SDG groups). Filter
    `LocTypeID == 4` for countries/areas; `LocTypeID == 1` (LocID 900) is the World.
  - Northern America countries point at `ParentID 918`, which has no row of its own.
  - `Medium` covers 1950–2100 without a break, so estimates and projections join
    seamlessly. Low and High exist only for 2024 onward.
- **WPP country definitions** (see the `notes` column).
  - China excludes HKG, MAC and TWN.
  - France, the Netherlands, the UK, the US, Denmark and New Zealand exclude their
    overseas territories.
  - Norway includes Svalbard and Jan Mayen; Finland includes Åland; Serbia excludes
    Kosovo (XKX).
  - Cyprus, Georgia, Moldova, Ukraine and Azerbaijan refer to the whole country,
    including areas outside government control.
  - Polygon datasets draw some of these differently; see the remap above.
- **Reference dates.** WPP's headline is **1 July**; WorldPop uses **1 January**.
  The gap is half a year of growth, which is up to 1.5% in fast-growing countries.
  Compare like with like.
- **WorldPop download behaviour.**
  - data.worldpop.org does not honour Range requests, so `curl -C -` restarts from
    zero and parallel chunked downloaders hang on the first request.
  - It returns occasional `503` under load.
  - Use per-country files with a few parallel connections.
  - A `.tmp` file in the per-country directory means a download was interrupted;
    re-running the downloader skips completed files.
- **WorldPop naming.** `CN` = constrained, `UC` = unconstrained, `UA` = UN-adjusted
  (inferred).
  - R2025A has no UC.
  - Per-country 1 km files exist only as `1km_ua`.
  - The global mosaics exist in both `1km` and `1km_ua`.
  - The year directories list 255 codes. These include WorldPop pseudo-codes for
    disputed areas (XDI, XIB, XIK, XMA, XSI) and uninhabited territories.
  - R2025A returns 404 for 13 of them (ATF, BVT, CPT, HMD, IOT, SGS, UMI, VAT and the
    five X-codes).
  - R2024B UC has files for all 255, but those 13 are all zero.
  - Both releases include ALA, CCK, CXR, NFK, SJM and PCN as separate files, which
    WPP folds into FIN, AUS and NOR, or omits (PCN).
- **WorldPop per-country files overlap at borders**: a border 1 km cell can hold a
  partial count in two files. Sum them, don't overwrite them (`worldpop_mosaic.py`
  does this). A GDAL VRT of the country files would under-count borders slightly.
- **Kontur.** Hexagons are in EPSG:3857. Reading `.gpkg.gz` through `/vsigzip/`
  writes a `.properties` index file next to the archive; delete it or point GDAL at
  a copy.
- **HRSL.** Tiles are float64 with NaN nodata. Several versions coexist in the
  bucket; use the `-latest.vrt` to pick the right tiles.
- **LandScan.** The portal's TLS certificate had expired on the retrieval date. Don't
  work around it with `-k`; the open figshare archive covers 2000–2022 anyway.

## Blockers

- **LandScan Global 2023 onward, LandScan HD and LandScan Mosaic.** Available only
  through https://landscan.ornl.gov, whose download form collects email, work sector
  and user type. That counts as registration, so we did not attempt it. The site's
  TLS certificate was also expired on 2026-12-07. The 2000–2022 archive on figshare
  is open (CC0).
- **GPW v4.11.** Officially needs an Earthdata Login since the SEDAC data moved to
  Earthdata Cloud. The direct link happened to work without one today. Not needed
  for the pipeline.
- **WorldPop single-file global mosaics.** Not blocked, but impractical: there is no
  Range support and the throughput per connection is slow. We used the per-country
  files instead.

## Files created

- `pipeline/scripts/un_wpp_country_pop.py`: WPP CSV → `country_pop.parquet`.
- `pipeline/scripts/worldpop_country_download.py`: parallel per-country WorldPop
  downloader that writes a sha256 manifest.
- `pipeline/scripts/worldpop_mosaic.py`: per-country WorldPop files → global 30″
  GeoTIFF plus a country-totals parquet.
- `pipeline/scripts/pop_raster_country_totals.py`: raster vs WPP validation (global
  sum; country sums by cell centre with nearest-country reassignment, or by
  exactextract; NE ↔ WPP reconciliation).
- **Raw data.**
  - `data/raw/un_wpp/`: 5 files.
  - `data/raw/worldpop/R2024B_2025_UC_UA_1km/`: 255 tifs plus `manifest.csv`.
  - `data/raw/worldpop/R2025A_2025_CN_UA_1km/`: 242 tifs plus `manifest.csv`.
  - The two WorldPop release statement PDFs.
  - `data/raw/kontur/kontur_population_20261201_r4.gpkg.gz`.
- **Interim data.**
  - `data/interim/un_wpp/country_pop.parquet`.
  - `data/interim/un_wpp/validation_ghs_pop_E2025_vs_wpp2024_jul2025_NE_centers.parquet`.
  - `data/interim/worldpop/worldpop_2025_UC_1km_R2024B_UA_mosaic.tif` (553 MB) and
    `..._country_totals.parquet`.
  - `data/interim/worldpop/worldpop_2025_CN_1km_R2025A_UA_mosaic.tif` (284 MB) and
    `..._country_totals.parquet`.
  - The mosaics are float32, nodata −99999, EPSG:4326, 43,200 × 17,280 cells
    covering 84°N–60°S, DEFLATE-compressed and tiled. They are our reconstruction
    from the per-country files, not WorldPop's own mosaic files.
  - `data/interim/worldpop/validation_{UC_R2024B,CN_R2025A}_2025_vs_wpp_jan1_NE_*.parquet`:
    the noise-floor runs.
