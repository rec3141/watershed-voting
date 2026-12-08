# Naming basins, plus contextual boundary layers

Research date: 2026-12-07. Scope: human-friendly names for HydroBASINS districts, and
political-boundary overlays to compare against ("your watershed district spans 3 countries").

Scripts written (all take data paths as arguments):

| script | does |
|---|---|
| `pipeline/scripts/natural_earth_to_parquet.py` | NE 10m shapefile zips → GeoParquet (read in place via `/vsizip/`), plus combined river and lake files |
| `pipeline/scripts/geonames_cities_to_parquet.py` | GeoNames `cities500.zip` (+admin1, countryInfo) → `cities.parquet` |
| `pipeline/scripts/wikidata_labels.py` | English labels, mouth, basin, area and length from Wikidata for every NE `wikidataid` |
| `pipeline/scripts/name_basins_prototype.py` | the naming algorithm below, run on one root basin |
| `pipeline/scripts/basin_country_overlay.py` | per-basin country (or admin-1) area shares, any level, NE or CGAZ |
| `pipeline/scripts/geoboundaries_to_parquet.py` | CGAZ GeoPackage → GeoParquet (assigns EPSG:4326, repairs geometry) |

## TL;DR

* **Downloaded and converted:**
  * Natural Earth 10m, 14 layers: rivers + NA/EU supplements, lakes + supplements, land, ocean, coastline, regions, marine polygons, admin-0/1, populated places. Public domain.
  * GeoNames `cities500`, admin1, admin2, countryInfo (CC BY 4.0).
  * geoBoundaries CGAZ ADM0 + ADM1 (162 + 144 MB gpkg; attribution required).
  * A Wikidata label/mouth/area lookup for the 5,016 QIDs referenced by NE (CC0).
* **Wikidata** has about 430k rivers but only about 2.4k named basin items and essentially no basin geometry. Its value is clean English labels and size/mouth facts, joined through NE's `wikidataid`.
* **OSM** has the most river names (1.2 M named river ways), but public Overpass is overloaded, and bulk access means the 96 GB planet. A derived name table would also be ODbL share-alike.
* **GADM** is non-commercial only: don't use it.
* **Recommended naming algorithm, prototyped on the Nelson/Red basin and on Western Europe:**
  1. Conflate NE river names onto HydroRIVERS by size-aware snapping, validated against Wikidata length and area.
  2. Name each HydroBASINS basin after the river on its Pfafstetter trunk, with lake, coast, closed-basin and tributary fallbacks.
  3. Rank Upper/Middle/Lower by distance along the named river.
  4. Add the largest city as the qualifier.

  Example output: "Lower Red River (Winnipeg, north)", "Upper Rhine (Zürich)", "Bay of Biscay Coast (La Rochelle)".
* **Quality:** good down to level 6. At levels 7–8, 30–45% of basins become "<river> tributaries (<place>)" until a richer river-name source is added.
* **"Spans N countries"** applies to 34% / 13% / 5% of level-4 / 6 / 8 basins (NE admin-0).

## 1. What was downloaded

### 1.1 Natural Earth 10m (public domain)

Downloaded 14 zips into `data/raw/natural_earth/`. They come from `https://naciscdn.org/naturalearth/10m/{physical,cultural}/<name>.zip`, the CDN behind the naturalearthdata.com download links. All were converted to GeoParquet in `data/interim/natural_earth/<name>.parquet`: EPSG:4326, zstd, GeoParquet bbox covering column, column names lower-cased. `make_valid` was applied to the 6 invalid polygons (1 in admin_0, 1 in admin_1, 2 in lakes, 1 in lakes_north_america, 1 in ocean). Two convenience files were also written:

* `ne_10m_rivers_all.parquet`: 7,695 lines. It combines the global centerlines (1,473), the North America supplement (4,897) and the Europe supplement (1,325), with a `source` column and the shared columns `featurecla, scalerank, min_zoom, name, name_alt, name_en, rivernum, ne_id, wikidataid`.
* `ne_10m_lakes_all.parquet`: 3,284 polygons, built the same way (global 1,355, North America 1,162, Europe 767).

I added `geography_marine_polys`, which was not on the original list. It names seas, gulfs, bays and straits, which is exactly what coastal interbasins need ("Gulf of Bothnia Coast"). It is 0.9 MB.

| layer | rows | named | with `wikidataid` | NE version | notes |
|---|---:|---:|---:|---|---|
| rivers_lake_centerlines | 1,473 | 1,387 | 1,290 | 5.0.0 | scalerank 0–12, mostly 6–8; names lack the word "River" (`Red`, `Mississippi`) |
| rivers_north_america | 4,897 | 3,688 | 2,867 | 5.0.0 | scalerank 10–12; adds smaller rivers; 74 names also occur in the global file |
| rivers_europe | 1,325 | 549 | 521 | 5.0.0 | scalerank 10–12; less than half named |
| lakes (+NA, +EU supplements) | 3,284 | 2,061 | 1,419 | 5.0.0 | `name` has the full name ("Lake Winnipeg") |
| geography_marine_polys | 306 | 295 | 271 | 5.1.0 | featurecla: sea 71, gulf 61, bay 60, strait 36, sound 21, channel 16, … |
| geography_regions_polys | 1,047 | 1,047 | 956 | 5.0.0 | islands, ranges, plateaus, deserts, basins, … |
| admin_0_countries | 258 | 258 | – | 5.1.1 | de facto boundaries; ISO_A3 is `-99` for some units, so use `adm0_a3` |
| admin_1_states_provinces | 4,596 | 4,596 | – | 5.1.1 | 251 countries; `iso_3166_2`, `gn_id` (GeoNames id), names in about 30 languages |
| populated_places | 7,342 | 7,342 | 7,192 | 5.1.2 | `pop_max`, `pop_min`, `adm1name`, `wikidataid` |
| land / ocean / coastline | 11 / 1 / 4,133 | – | – | 5.1.1 / 5.1.1 / 5.0.0-pre9 | |

### 1.2 GeoNames (CC BY 4.0)

`data/raw/geonames/`: `cities500.zip` (237,728 places), `admin1CodesASCII.txt` (3,865 rows), `admin2Codes.txt`, `countryInfo.txt` (252 countries). I chose `cities500` over `cities1000` because it is a strict superset: places with population > 500, plus admin seats down to PPLA3. Filter `population >= 1000` to get cities1000-like content (149,592 rows). The geocoding agent's `geonames_search_index.py` reads the same `data/raw/geonames/cities500.zip`.
`data/interim/geonames/cities.parquet` holds all 19 GeoNames columns (snake_case), plus `admin1_name`, `country_name` and Point geometry, sorted by population descending. It is 33 MB with the alternate names column.

### 1.3 Wikidata labels for Natural Earth features (CC0)

`data/raw/wikidata/ne_wikidata_raw.json` holds the raw SPARQL JSON responses. `data/interim/wikidata/ne_wikidata.parquet` has one row per QID found in NE rivers, lakes, marine and region polygons: 5,016 QIDs. Columns: `wd_label_en` (4,926 non-null), `wd_desc_en`, `wd_mouth` + `wd_mouth_label` (P403; 2,301), `wd_basin` + `wd_basin_label` (P4614; 2,162), `wd_area_km2` (P2053; 1,861) and `wd_length_km` (P2043; 3,074).

### 1.4 geoBoundaries CGAZ (attribution required)

CGAZ ("Comprehensive Global Administrative Zones") is the gap-filled, simplified global composite of geoBoundaries, built for formal releases. Disputed areas follow US Department of State definitions. The files live in Git LFS at `https://github.com/wmgeolab/geoBoundaries/tree/main/releaseData/CGAZ`. Download them via `https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/releaseData/CGAZ/geoBoundariesCGAZ_ADM{0,1,2}.{gpkg,zip,geojson,topojson}`. The CGAZ files were last changed in commit `4004e96433` (2024-04-20); the latest tagged release is v6.0.0 (2023-09-14).

| file | bytes (from LFS pointer) | downloaded |
|---|---:|---|
| ADM0 .gpkg | 162,144,256 | yes |
| ADM0 .zip (shapefile) / .geojson | 103,997,008 / 401,198,724 | no |
| ADM1 .gpkg | 144,470,016 | yes |
| ADM1 .zip | 103,470,246 | no |
| ADM2 .gpkg | 240,824,320 | no (can be fetched later if ADM2 overlays are wanted) |
| ADM2 .zip | 155,911,064 | no |

GitHub LFS throttles each connection to about 25 KB/s from here. The files were fetched with 10 parallel range requests (`pipeline/scripts/parallel_download.py`, written by another agent) in about 6 minutes each. The sha256 of both downloads matches the LFS pointer oid.
`pipeline/scripts/geoboundaries_to_parquet.py` writes `data/interim/geoboundaries/cgaz_adm0.parquet` (218 features, 112 MB: 198 ADM0 + 20 DISP) and `cgaz_adm1.parquet` (3,224 features, 104 MB).

**License.** The geoBoundaries site says gbOpen data are "available under licenses compatible with CC-BY 4.0 or ODbL", that attribution is required, and that each boundary carries its own source and license evidence. The CGAZ composite has no single license statement; the repo license is "Other". Required attribution for websites: "geoBoundaries" with a link to www.geoboundaries.org, prominently on the page that uses the data. Citation: Runfola, D. et al. (2020) *geoBoundaries: A global database of political administrative boundaries.* PLoS ONE 15(4): e0231866. Because some sources are ODbL, treat a distributed derivative of CGAZ conservatively: attribute, and note that share-alike may apply. Natural Earth admin layers are public domain and avoid the question entirely.

## 2. Provenance

All retrieved on 2026-12-07. Natural Earth files: `https://naciscdn.org/naturalearth/10m/<theme>/<file>`, where theme is `physical` or `cultural`. The CDN's Last-Modified dates are 2021-12-08 (5.0.x layers) and 2022-05-13 (5.1.x layers).

| dataset / file | version | URL | license & attribution | bytes | sha256 |
|---|---|---|---|---:|---|
| NE ne_10m_rivers_lake_centerlines.zip | 5.0.0 | …/physical/ne_10m_rivers_lake_centerlines.zip | Public domain. Attribution not required; courtesy credit "Made with Natural Earth" | 2,079,507 | `ded71b01870855ccfe19b51f2ec14c9bb48fae23c0e9f3c11974d426433b5c38` |
| NE ne_10m_rivers_north_america.zip | 5.0.0 | …/physical/… | PD | 3,216,024 | `7fbe85a2acbf1f3ef4361a16bb39677ad1ea86f888be1689f7a4caeafc7529e8` |
| NE ne_10m_rivers_europe.zip | 5.0.0 | …/physical/… | PD | 599,000 | `c730ccb4cbe21c1f03d006de4032a0dc69ade342de941d10aa1facab59019dbf` |
| NE ne_10m_lakes.zip | 5.0.0 | …/physical/… | PD | 2,349,685 | `0803a06f9c3cb4671d89b68c48b142aad9366ba40f665245e12a913fbc61722a` |
| NE ne_10m_lakes_north_america.zip | 5.0.0 | …/physical/… | PD | 671,964 | `96c824a2f2646ea8b16fe6711f7906ba690788a547f51e391654c8e94271ffba` |
| NE ne_10m_lakes_europe.zip | 5.0.0 | …/physical/… | PD | 185,079 | `c0b1f0da4dce6af3b27c49b3ed11a664d801ff3d140ca5b9814e7e85a35c1de1` |
| NE ne_10m_land.zip | 5.1.1 | …/physical/… | PD | 3,269,070 | `e547d749445eaa0964aba76738090ec88f5e63c4585122170f98c67a7ea922dc` |
| NE ne_10m_ocean.zip | 5.1.1 | …/physical/… | PD | 3,189,765 | `db626fcd5d50b096b156c78a2cc95011b39f32a61b4e47d147e3f7a77b8b2719` |
| NE ne_10m_coastline.zip | 5.0.0-pre9 | …/physical/… | PD | 3,069,451 | `bfa04cdbcbef07ef90dfca1dabb48062eca29900a113df0f389303e255484017` |
| NE ne_10m_geography_regions_polys.zip | 5.0.0 | …/physical/… | PD | 2,038,519 | `cb7b9db200284ed1551f20eacc7f3333e9b5f311c19f7cb2670694529f688682` |
| NE ne_10m_geography_marine_polys.zip | 5.1.0 | …/physical/… | PD | 940,563 | `a2d3395904c41e718e02c3ec5bc988712164c524c236fad32d95d282ca303b2a` |
| NE ne_10m_admin_0_countries.zip | 5.1.1 | …/cultural/… | PD | 4,930,492 | `ce1ac7036499a0edd641fbc093cd209a98f96a49d2eca8480aaacad35138a7f6` |
| NE ne_10m_admin_1_states_provinces.zip | 5.1.1 | …/cultural/… | PD | 14,909,524 | `efc59726337323058f9446210adc96673179cd344e053666ee3d28cb58ba2b05` |
| NE ne_10m_populated_places.zip | 5.1.2 | …/cultural/… | PD | 2,811,199 | `cd149186f03d2603e0410da399b980a4357d0ac32d3a2305a49ed3dffcc41d7b` |
| GeoNames cities500.zip | dump of 2026-12-07 (Last-Modified 02:46 GMT) | https://download.geonames.org/export/dump/cities500.zip | CC BY 4.0. Credit "GeoNames" with a link to https://www.geonames.org/ | 13,952,501 | `16f8d6af2fc976d7a3f0de3deeb0864d2d26c0a3cfe7ab4349d1230c32981965` |
| GeoNames admin1CodesASCII.txt | same | …/export/dump/admin1CodesASCII.txt | CC BY 4.0 | 151,571 | `2e4867f5397acb056ea26377601b57af37cb4c81399770225018e9e439e91ad3` |
| GeoNames admin2Codes.txt | same | …/export/dump/admin2Codes.txt | CC BY 4.0 | 2,371,543 | `7777f97cd30112d82330156b68a68fdf5dcc9be5ec4e410577776b7486e4a7da` |
| GeoNames countryInfo.txt | same | …/export/dump/countryInfo.txt | CC BY 4.0 | 32,112 | `79f8f59ea01cbb40438bf1856dd6c2ff201f03f8fc72d0530b2646aaf603ef04` |
| GeoNames readme.txt | same | …/export/dump/readme.txt | – | 8,843 | `b1957379b6c1242c700c98ac9a8aa0a09f56c3c0a50ee72175527005f48ef2c5` |
| Wikidata SPARQL results for 5,016 NE QIDs | live query, 2026-12-07 ~18:08 local | https://query.wikidata.org/sparql | CC0 (no attribution required; "Wikidata" credit is courteous) | 2,461,165 | `e7976ab7f336e681c25bd04a1a5c77df1c2b4f01b91a423ff65f854f581b2e57` |
| geoBoundaries CGAZ ADM0 geoBoundariesCGAZ_ADM0.gpkg | gB main @ 4004e96433 (CGAZ last updated 2024-04-20) | https://media.githubusercontent.com/media/wmgeolab/geoBoundaries/main/releaseData/CGAZ/geoBoundariesCGAZ_ADM0.gpkg | Attribution required: "geoBoundaries" + link; cite Runfola et al. 2020 (PLoS ONE 15(4): e0231866). Sources CC BY 4.0- or ODbL-compatible | 162,144,256 | `6bdeb27072cf3759edfe9d31e037ebaf2481d9e0fa5ad18c1036346e42b4c41a` |
| geoBoundaries CGAZ ADM1 geoBoundariesCGAZ_ADM1.gpkg | same | …/geoBoundariesCGAZ_ADM1.gpkg | same | 144,470,016 | `d2f2f7854e887c99a23f2ad1c9e7627c05db15ecc4d9f94972c0d193d255a63d` |

Not downloaded, recorded for reference:

| dataset | URL | size | license |
|---|---|---:|---|
| geoBoundaries CGAZ ADM2 | …/releaseData/CGAZ/geoBoundariesCGAZ_ADM2.gpkg | 240,824,320 (zip 155,911,064) | as CGAZ |
| GeoNames allCountries.zip (all features incl. hydrographic) | https://download.geonames.org/export/dump/allCountries.zip | 422,594,958 | CC BY 4.0 |
| GeoNames cities1000.zip (subset of cities500) | https://download.geonames.org/export/dump/cities1000.zip | 11,115,652 | CC BY 4.0 |
| OSM planet PBF (planet-261130) | https://planet.openstreetmap.org/pbf/planet-latest.osm.pbf | 96,205,223,744 | ODbL 1.0, "© OpenStreetMap contributors" |
| Wikidata JSON dump | https://dumps.wikimedia.org/wikidatawiki/entities/latest-all.json.bz2 | 104,191,333,713 (2026-12-02) | CC0 |
| GADM | https://gadm.org | – | non-commercial only; no redistribution. **Excluded** |

## 3. Schema / key fields

**Natural Earth rivers** (`ne_10m_rivers_all.parquet`):
* `name` is the short local or English name, without a generic term ("Red", "Rhine", "Paraná").
* `name_en` is an English variant, but don't trust it: see gotchas.
* `name_alt` holds alternates.
* `featurecla` is `River`, `Lake Centerline`, `River (Intermittent)`, `Intermittent River` or `Canal`.
* `scalerank` and `min_zoom` give importance: 0 is the biggest; the supplements are 10–12.
* `rivernum` is the NE river id; parts of the same river share it.
* `wikidataid` links the feature to Wikidata.
* The per-feature `name_xx` columns (about 30 languages) are kept in the per-layer files.

**Natural Earth lakes**: `name` ("Lake Winnipeg"), `featurecla` (`Lake`, `Reservoir`, `Alkaline Lake`), `scalerank`, `wikidataid`, `name_xx`.

**Natural Earth marine polygons**: `name` ("Hudson Bay"), `featurecla` (ocean, sea, gulf, bay, strait, sound, channel, fjord, lagoon, …), `scalerank`, `wikidataid`.

**Natural Earth admin_0**:
* `adm0_a3` (always filled), `iso_a3_eh`, `iso_a3`, `iso_a2`, `name`, `name_long`, `sovereignt`, `type`, `pop_est`.
* `iso_a3` is `-99` for 22 units, including France and Norway; `iso_a3_eh` fixes those two, but stays `-99` for Kosovo, Somaliland, N. Cyprus, etc.
* Also `name_xx` and `fclass_xx` (point-of-view classifications).

**Natural Earth admin_1**: `adm1_code`, `iso_3166_2`, `name`, `name_local`, `type_en` (Province, State, District, Region, County, …), `adm0_a3`, `admin` (country name), `gn_id` (GeoNames id), `wikipedia`.

**GeoNames cities** (`cities.parquet`):
* `geonameid`, `name` (local, UTF-8), `asciiname`, `alternatenames` (comma-separated).
* `latitude`, `longitude`, `feature_class` (all `P`).
* `feature_code`: PPL 140,909, PPLA3 30,525, PPLA4 27,380, PPLA2 23,381, PPLX 10,960 (sections of a city), PPLA 3,476, PPLC 241, …
* `country_code`, `admin1_code`, `admin1_name` (458 null), `admin2_code`, `population`, `elevation`, `dem`, `timezone`, `modification_date`, `country_name`.

**Wikidata** (`ne_wikidata.parquet`): see 1.3. Join on `wikidataid`.

**geoBoundaries CGAZ** (GeoPackage, one layer per file): layer `globalADM0`: `shapeGroup` (ISO3, or a numeric code 111–129 for disputed areas), `shapeType` (`ADM0` or `DISP`), `shapeName`, `id` (empty). Layer `globalADM1`: `shapeName`, `shapeID` (gB id), `shapeGroup` (ISO3 of the country), `shapeType` (`ADM1`; also 20 `DISP` and 2 `ADM0` rows for units with no ADM1). The GeoParquet adds `iso3` (= shapeGroup) and `valid_repaired`.

## 4. Other name sources researched

### 4.1 Wikidata (CC0; public SPARQL endpoint, no login)

Counts from `https://query.wikidata.org/sparql` on 2026-12-07:

| what | items |
|---|---:|
| instance of river (`P31 = Q4022`, direct only) | 429,931 |
| … with coordinates (P625) | 409,927 |
| … with an English label | 339,943 |
| … with a coordinate qualified as *mouth* (P625 + P518 = Q1233637) | 58,486 |
| … with a coordinate qualified as *source* (P518 = Q7376362) | 40,030 |
| … with length (P2043) | 62,089 |
| … with an OSM relation id (P402) | 23,714 |
| … with a geoshape (P3896, Commons map data) | 4,796 |
| any item with *mouth of the watercourse* (P403) | 161,522 |
| any item with *drainage basin* (P4614) | 115,188 |
| distinct values of P4614 | 2,395 (1,715 of them typed *drainage basin*, Q166620) |
| instance of drainage basin (Q166620) | 2,237 (718 with coordinates, 116 with a geoshape) |
| any item with *watershed area* (P2053) | 38,508 (2,141 ≥ 10,000 km²) |
| any item with *origin of the watercourse* (P885) | 21,624 |
| items with both P403 and P2053 | 25,851 |

Findings:
* **Wikidata has no polygons for basins.** Only 116 drainage-basin items have a geoshape. P4614 points at about 2,400 named basin items ("Red River drainage basin", "Lake Winnipeg basin") with no geometry. These are useful as names, but cannot be joined spatially on their own.
* **No property links to HydroSHEDS.** No HydroRIVERS, HydroBASINS or HydroLAKES id property exists. There are national ids: P4528 NVE REGINE (Norway), P7401 SMHI basin (Sweden), P1717 Sandre (France), P3866 LAWA (Germany), P2965 EU River Basin District code, P4279 Czech hydrological order number. The joins have to be spatial or topological.
* **The practical bridge is Natural Earth's `wikidataid`.** About 4,700 NE river lines carry one. Through it, Wikidata supplies proper English labels ("Assiniboine River", "Red River of the North") plus P403 (mouth) and P2053 (area). The area gives a sanity check against HydroRIVERS `UPLAND_SKM` at the matched outlet.
* **A second, larger bridge** exists for later: the 58k rivers with mouth coordinates, combined with P2053 area. Snap each mouth point to the HydroRIVERS confluence where the tributary's `UPLAND_SKM` is closest to P2053 (or where `ORD_STRA` is plausible). That yields names for rivers too small for NE. For a few thousand rivers, P402 OSM relation ids give full geometry.
* Etiquette: run batched `VALUES` queries (≤100 QIDs per POST, 1 s apart) with a descriptive User-Agent. One gotcha: SPARQL aliases must not reuse a variable name (`(SAMPLE(?x) AS ?x)` triggers a server-side StackOverflowError, HTTP 500). For whole-planet extraction of 430k rivers, use the weekly JSON dump (`https://dumps.wikimedia.org/wikidatawiki/entities/`, `latest-all.json.bz2`, about 100+ GB) or QLever (`https://qlever.cs.uni-freiburg.de/wikidata`), not WDQS. WDQS has a 60 s query timeout.

### 4.2 OpenStreetMap waterway names (ODbL)

Counts from taginfo (data until 2026-12-06):

| tag | ways | relations | with `name` | with `wikidata` |
|---|---:|---:|---:|---:|
| `waterway=river` | 2,028,764 | 48,412 | 59% | 5.7% (118,762) |
| `waterway=stream` | 29,811,225 | 82,581 | 14% (4.05 M) | – |
| `waterway=canal` | 813,922 | 3,724 | | |
| `type=waterway` relations | – | 150,656 | 93% | 42% (64,246) |
| `waterway=*` (all) | 40,246,513 | 150,011 | | |

Getting the data:
* **Overpass is not an option for global extraction.** On 2026-12-07 the main instance (`overpass-api.de`) answered `/api/status` with HTTP 502. Its message says it is "at capacity" and that the public endpoint is intended for browser-based and human-operated tools. Automated or high-volume users are told to run their own instance. The standard limits apply anyway: 180 s default timeout, 512 MiB default memory, a couple of slots per IP, and about 10,000 queries/day guidance. A worldwide `waterway=river` query exceeds all of these. Regional queries (one level-4 basin at a time) are feasible but fragile and impolite at scale.
* **The reproducible route is the planet file.** `planet-latest.osm.pbf` (planet-261130) is 96.2 GB. Geofabrik continent extracts are smaller. Filter with osmium (`osmium tags-filter planet.osm.pbf nwr/waterway=river,canal r/type=waterway`), giving a few GB. Neither tool is installed here; `uv run --with osmium` (pyosmium) would work. Then conflate the named river ways onto HydroRIVERS with the same snapping as below.
* **License.** A table of names derived from OSM, joined to our basins, is a "derivative database" under ODbL. It must be offered under ODbL, with "© OpenStreetMap contributors" attribution. Rendered maps and labels are "produced works" that need attribution only. That is workable, but it makes the names layer share-alike. Natural Earth (PD) and Wikidata (CC0) have no such strings attached.
* Verdict: OSM is the most complete named-river source (1.2 M named river ways plus 4 M named streams). Use it only if NE + Wikidata leave too many fine-level districts unnamed.

### 4.3 GeoNames hydrographic features

`allCountries.zip` (422.6 MB, CC BY 4.0, modified 2026-12-07) includes feature class `H`: streams (STM), lakes (LK), bays, etc. Stream points are usually at the mouth (inherited from GNS/GNIS). That makes them a possible third name source for small tributaries. Snapping a mouth point is ambiguous, though: it sits on the receiving river. Not downloaded.

### 4.4 GADM — do not use

GADM (gadm.org) is "freely available for academic use and other non-commercial use. Redistribution or commercial use is not allowed without prior permission" (https://gadm.org/license.html). A public website that serves derived tiles is redistribution. Use geoBoundaries (CC BY / ODbL-compatible) or Natural Earth (PD) instead.

### 4.5 HydroLAKES `Lake_name`

HydroLAKES polygons (another agent, `data/raw/hydrolakes/`) have a `Lake_name` field for the larger lakes. It is a good drop-in replacement for NE lakes in the lake rules below, and is more consistent with HydroSHEDS geometry.

## 5. Recommended naming algorithm

The design goals are reproducible (open inputs, deterministic, no hand edits needed for a first pass), cheap (it runs per level-2 basin in minutes), and honest (every name records its source and evidence, so a later override table can fix the worst cases). It is implemented in `pipeline/scripts/name_basins_prototype.py`.

### 5.0 Key joins (exact)

* **HydroRIVERS reach → basin at any level.** Each reach has `HYBAS_L12`, the level-12 `HYBAS_ID`. Look up that basin's 12-digit `PFAF_ID` (p12) in the level-12 layer. The containing basin at level k is the one whose `PFAF_ID == p12 // 10**(12-k)`. PFAF_ID is unique per level worldwide, because the first digit is the region. No spatial join is needed, and nesting is guaranteed. This is cleaner than `MAIN_RIV`, which only identifies the whole river system (its most downstream reach).
* **Basin → children.** `child.PFAF_ID // 10 == parent.PFAF_ID`. A trailing `0` digit means "not subdivided at this level" (HydroBASINS tech doc §2.2), so the child equals the parent.
* **NE river → HydroRIVERS reach.** Spatial snapping (5.1). This is the only fuzzy join.
* **NE river → Wikidata.** On `wikidataid` (exact; can be wrong, see gotchas).
* **City / lake / country → basin.** Point-in-polygon or area-weighted polygon overlay in an equal-area projection.

### 5.1 Name the river network (conflation)

1. Work per root basin, in a Lambert azimuthal equal-area (LAEA) projection centred on it. In production, one root per level-2 or level-3 basin.
2. Candidates: HydroRIVERS reaches with `UPLAND_SKM ≥ 50 km²`.
3. Sample every named NE line (global + supplements) every 1 km. For each sample point:
   * take the reaches within 3 km;
   * drop those whose `UPLAND_SKM` is < 0.5 × the largest candidate's, so a point on a big river never votes for a small tributary beside it;
   * vote for the nearest remaining reach.
4. A reach's name is the name with the most votes. The reach also keeps the QID and the NE `scalerank` (cartographic importance) of that name.
5. **Display name.** Use the Wikidata English label when it is consistent with NE `name`: the first word is contained in the label, or the two are spelled alike (difflib ratio ≥ 0.75, accents folded: "Schelde"/"Scheldt", "Rhein"/"Rhine"). One consistent feature vouches for every NE feature with the same QID. Otherwise use NE `name` + " River", unless the name already has a generic term.
6. **Wikidata size check.** Reject a (name, QID) pair if:
   * the 75th-percentile `UPLAND_SKM` of its matched reaches is > 4 × the Wikidata P2053 area + 100 km², or
   * its matched length is > 5 × the Wikidata P2043 length + 30 km.

   This catches NE features that carry a small tributary's name on a big river. The prototype rejected five, all from the NE Europe supplement: "Conie" on the Loir, "Úhlava" on the Berounka, "Aire" on the Aisne, "Grote Gete" and "Ohm".
7. **In-lake reaches.** A reach whose midpoint lies inside a named lake keeps its vote, but is ignored for river naming and river extents. NE `Lake Centerline` features run river names through lakes ("Red" through all of Lake Winnipeg).

### 5.2 Find each basin's trunk

At each level, a basin's *trunk* is its Pfafstetter main stem. Start at the reach with the largest `UPLAND_SKM` inside the basin (the outlet). Walk upstream, at each confluence taking the child with the largest `UPLAND_SKM`, while staying inside the basin. This is exactly how Pfafstetter (and HydroBASINS) choose the main stem, so the trunk of interbasins 1/3/5/7/9 is the parent's main stem, and the trunk of tributary basins 2/4/6/8 is that tributary.

Let *need* = min(20 km, 15% of trunk length).

### 5.3 Pick the base name (first rule that fires)

1. **Lake.** Name the basin after a named lake when either:
   * ≥ 50% of the trunk length lies inside that one lake, or
   * the basin drains *out of* the lake: the outlet reach is in lake L, the reach below the outlet is not in L, and the in-lake run from the outlet is ≥ *need*.

   If the basin is more than 3 × the lake's area, the name is "<lake> Basin". The "out of" test matters: in HydroSHEDS, tributary trunks continue inside lake polygons. Without it, the Saskatchewan and Winnipeg River basins both became "Lake Winnipeg Basin". Use NE lakes, or better, HydroLAKES `Lake_name`.
2. **River.** Consider the river names whose length on the trunk is ≥ *need*. The one with the lowest NE `scalerank` (most important) wins; ties go to the longest on the trunk.
   * This keeps "Red River" (rank 7) for the Red + Assiniboine basin, although the Hack/Pfafstetter main stem follows the longer Assiniboine (rank 8) above Winnipeg.
   * It also keeps "Rhine" over the delta outlet branch "Lek": both are rank 4, and the Rhine is longer.

   Lumped coastal groups (`COAST = 1`) qualify only if one river drains ≥ 50% of the group's area.
3. **Coast.** `COAST = 1` and no dominant river → the NE marine polygon with the largest overlap with a 20 km buffer of the basin, plus " Coast" ("Bay of Biscay Coast", "North Sea Coast").
4. **Lake basin.** A named lake lying ≥ 50% inside the basin → "<lake> Basin".
5. **Closed basin.** `ENDO > 0` and no name yet → the NE geography region containing the basin ("Great Plains closed basin").
6. **Tributaries.** Climb to the nearest named ancestor → "<ancestor> tributaries".
7. **Place.** "<largest place> area", or failing that "<admin1> (unnamed)".

### 5.4 Qualifiers and disambiguation

* **Upper / Middle / Lower.** These are given to basins at one level that are named after the same river (same name, same `MAIN_RIV`), skipping a basin whose trunk covers ≥ 80% of the river's named extent.
  * Position along the river: p = (mid `DIST_DN_KM` of the basin's named trunk reaches − river min) / (river max − river min). River min and max come from all non-lake reaches with that name in the same `MAIN_RIV` system.
  * Rank the basins by p and label them 2: Lower/Upper; 3: Lower/Middle/Upper; 4: Lower/Lower Middle/Upper Middle/Upper; 5: those plus Middle. With more than 5, bin p into those 5 labels.
  * This uses true distance along the named river rather than raw Pfafstetter digits, which mislead once nested: interbasin 1 → sub-interbasin 9 is the *upper part of the lowest stretch*. If no distance exists, fall back to digits: last odd digit 1 → Lower, 9 → Upper, 3/5/7 → Middle.
* **City.** The largest GeoNames place inside the basin, unless a place within 5 km of the basin is ≥ 3 × bigger (a city centre just across the divide: "Lower Red River (Winnipeg)"). Exclude PPLX/PPLH/PPLQ/PPLW. The city goes in parentheses at levels ≥ 6, and at any level where names collide. Skip it when the name already contains it ("Lake Winnipeg (Winnipeg)").
* **Remaining duplicates**, in order:
  1. "(near <nearest place>)", within 100 km of the basin's representative point;
  2. a compass word relative to the duplicate group's centroid: "Lower Red River (Winnipeg, north)";
  3. the PFAF_ID in brackets. These go into the override table.
* At coarse levels (< 6), river names get " Basin": "Rhine Basin", "Nelson River Basin".

### 5.5 Context attributes stored per basin

* `countries`: area shares from overlaying the basin with admin-0 in LAEA. Shares < 0.5% are dropped as boundary slivers.
* `n_countries`, `admin1_main`, `n_admin1`, `city`, `city_pop`.
* `kind` (lake / river / coast / lake_basin / closed / tributary / place), `name_qid`, `position`, `trunk_km`.

For "spans N countries" the site should report population shares, not area shares, once the population raster is in. The overlay that does it is the same.

### 5.6 Levels 1–3: hand-curated

HydroBASINS levels 1–3 were coded by hand (tech doc §2.2). Level 1 is the 9 regions (Africa, Europe, Siberia, Asia, Australia, South America, North America, Arctic North America, Greenland; 10 polygons). Most level-2 and level-3 units are mixed groups: COAST=1 for 56 of 62 and 217 of 292. The algorithm gives them passable names ("English Channel Coast" for level-3 `232`, which also holds the Rhine, Elbe and Meuse). Better: run the algorithm, then hand-review a 9 + 62 + 292 row table, e.g. "Western Europe: Atlantic & North Sea". That is an afternoon's work, and those names are the ones most people see.

### 5.7 Override table

Keep `pipeline/data/basin_name_overrides.csv` (PFAF_ID → name, reason) under version control, applied last. Candidates: level 1–3 names, PFAF-suffixed leftovers, and NE QID/name errors.

## 6. Prototype results

Two roots were run with the merged HydroBASINS GeoParquet (`data/interim/hydrobasins/hybas_levNN.parquet`) and HydroRIVERS (`data/interim/hydrorivers/rivers_full.parquet`). The script also reads the HydroRIVERS gdb.zip directly. Each run takes about 15 s on this laptop. Outputs: `data/interim/basin_names/proto_712.parquet` and `proto_232.parquet`, one row per basin per level. Columns: `HYBAS_ID, PFAF_ID, level, kind, base_name, qualifier, short_name, display_name, name_qid, position, river_span, main_riv, city, city_pop, near_place, admin1_main, n_admin1, countries, n_countries, trunk_km, outlet_upland_skm, coast, endo, area_km2`.

**Root 712: Nelson / Lake Winnipeg basin** (1.11 M km², levels 3–8, 2,349 basins).
* 668 named NE lines named 4,632 of 53,971 reaches (23,709 km).
* The chain at Winnipeg (−97.14, 49.90) is:

  | level | PFAF | name | km² | countries |
  |---|---|---|---:|---|
  | 3 | 712 | Nelson River Basin | 1,110,603 | Canada 86%, USA 14% |
  | 4 | 7122 | Red River Basin | 588,378 | Canada 74%, USA 26% |
  | 5 | 71225 | Lake Winnipeg (near Selkirk) | 12,831 | Canada |
  | 6 | 712250 | (same basin, digit 0) | | |
  | 7 | 7122509 | Lower Red River (Winnipeg, north) | 555 | Canada |
  | 8 | 71225090 | (same basin, digit 0) | | |

* Other examples:
  * Saskatchewan River Basin; North Saskatchewan River Basin; Upper South Saskatchewan River Basin (Calgary's).
  * Winnipeg River Basin (Canada 79%, USA 21%); Souris River Basin (Canada 64%, USA 36%).
  * Middle Red River (Grand Forks); Lower Middle Assiniboine River (Brandon); Middle Red Deer River (Brooks).
  * Great Plains closed basin (Swift Current), for the prairie endorheic patches.

**Root 232: Western Europe Atlantic / North Sea group** (836k km², levels 3–7, 495 basins).
* 186 named NE lines named 4,419 of 49,465 reaches; 5 names were rejected by the Wikidata size check.
* The chain at Köln: English Channel Coast (L3, 6 countries) → Rhine Basin (L4; Germany 63%, Switzerland 17%, France 14%, Netherlands, Luxembourg, Austria) → Lower Rhine Basin (L5) → Lower Rhine (Köln) (L6) → Lower Middle Rhine (Köln) (L7).
* Other examples: Loire Basin, Elbe Basin (Germany 63%, Czechia 36%), Moselle Basin (4 countries), Upper Rhine (Zürich) (4 countries), Scheldt (Brussels), Bay of Biscay Coast (La Rochelle), North Sea Coast (Bremerhaven), IJsselmeer (Elburg), Ieper area.

Share of basins by name kind:

| root | level | n | river | lake | lake basin | coast | closed | tributary | place | needed a near/compass/PFAF suffix |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 712 | 4 | 10 | 90% | – | – | – | 10% | – | – | 0% |
| 712 | 6 | 113 | 66% | 13% | 6% | – | 4% | 10% | – | 5% |
| 712 | 7 | 537 | 45% | 12% | 4% | – | 7% | 29% | 4% | 25% |
| 712 | 8 | 1,652 | 33% | 10% | 2% | – | 7% | 45% | 4% | 56% |
| 232 | 5 | 41 | 73% | – | – | 22% | – | 5% | – | 0% |
| 232 | 6 | 82 | 61% | 1% | – | 24% | 1% | 6% | 6% | 0% |
| 232 | 7 | 362 | 56% | 1% | 1% | 8% | – | 31% | 4% | 4% |

Reading:
* **Down to level 6** (about 1,000–25,000 km² basins) names are good, and recognisable to residents.
* **At levels 7–8**, NE only knows the larger rivers. 30–45% of basins fall back to "<parent river> tributaries (<place>)". In sparsely settled country (northern Manitoba), more than half need a "near X" or compass suffix to be unique.
* **GeoNames `cities500` is too sparse** for rural basins of a few hundred km²: only 513 of 1,652 L8 basins in root 712 contain a place.

Two improvements, in order of value, if districts end up at level 8 or finer:
1. **More river names.** Run the same conflation with Wikidata rivers (mouth-coordinate + P2053 matching, CC0), then OSM `waterway=river` names (ODbL) if needed.
2. **A denser locality layer.** All GeoNames `P` features from `allCountries.zip`, or NE populated places for big-city preference.

**Countries per basin, global** (`pipeline/scripts/basin_country_overlay.py`, NE admin-0, shares ≥ 0.5%; outputs `data/interim/basin_names/basin_countries_lev{04,06,08}.parquet`):

| level | basins | 1 country | 2 | 3 | 4+ | none (sea/ice slivers) |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | 1,342 | 886 | 307 | 93 | 50 | 6 |
| 6 | 16,397 | 14,195 | 1,953 | 199 | 27 | 23 |
| 8 | 190,675 | 181,348 | 8,915 | 279 | 8 | 125 |

* So "your district spans N countries" is non-trivial for 34% of level-4, 13% of level-6 and 5% of level-8 basins.
* The extremes are lumped island groups (level-6 `614000`, Lesser Antilles: 10 units) and the Balkans and Levant (5 countries).
* With CGAZ ADM0 instead of NE (`basin_countries_cgaz_lev06.parquet`, 229 s vs 17 s), the country count agrees for 97.9% of level-6 basins. Most of the difference is 195 basins NE puts in 2 countries where CGAZ's simplified, gap-filled boundaries give 1.

## 7. Gotchas

* **NE `wikidataid` and `name_en` can be wrong.** The Red River of the North (`rivernum` 409, Manitoba / North Dakota) carries `wikidataid = Q156032` and `name_en = "Red of the South"`. Those belong to the Red River of the South (Texas / Oklahoma); the correct QID is Q156006. So anchor on NE `name` and accept a Wikidata label only if it contains that name, as the prototype does. Expect a few dozen such errors worldwide, and keep an override table (`qid_fix.csv`).
* **NE river names omit the generic term** ("Red", "Mississippi", "Rhine"), and `label` equals `name`. The Wikidata label fixes most of these. Rivers in non-English regions often have no "River" in their English label ("Rhine", "Danube"), which is fine.
* **NE `Lake Centerline` features carry the river's name through lakes.** "Red" runs through all of Lake Winnipeg to 53.5°N. Without the lake rule (5.3.1), every Lake Winnipeg interbasin would be called "Red River".
* **The NE supplements overlap the global file.** 74 names (Ottawa, Snake, Peace, …) appear in both, as different scalerank pieces. Votes on the same reach simply agree, so no dedupe is needed for conflation. For display tiles, use one or the other per zoom.
* **The NE Europe supplement is sparse on names.** Only 549 of 1,325 lines are named, versus 75% in North America. European fine-level names need Wikidata mouth matching or OSM.
* **Lumped coastal groups.** HydroBASINS `COAST = 1` covers 56 of 62 level-2 and 217 of 292 level-3 basins. These are groups of several river basins (e.g. level-3 `232`, Western Europe, which includes the Rhine), not only small coastal strips. Don't name every COAST=1 basin "X Coast": the prototype first checks whether one river drains ≥ 50% of the group.
* **Pfafstetter main stem ≠ named main stem.** The Hack/Pfafstetter main stem follows the largest upstream area. At Winnipeg that is the Assiniboine (about 160k km², much of it non-contributing), not the Red. The same happens at Missouri/Mississippi, and at the Rhine delta, where HydroRIVERS (a tree, with no bifurcations) exits through the Lek. A plain majority vote, or even "first name from the outlet", picks the wrong name. The prototype uses NE `scalerank` first, then length on the trunk.
* **The NE Europe supplement mislabels some dissolved rivers with a tributary's name.** "Conie" (Q1126058, 27 km long) is drawn along the whole Loir, and "Uhlava" (Q45248, 513 km²) along the Berounka to Prague. Also "Aire" (on the Aisne), "Grote Gete" and "Ohm". The Wikidata size check (5.1.6) rejects these.
* **CGAZ quirks.**
  * The GeoPackages declare an "Undefined geographic SRS" (WGS84 ellipsoid, lon/lat): assign EPSG:4326.
  * 87 of 218 ADM0 and 346 of 3,224 ADM1 geometries are invalid as shipped (repaired with `make_valid`); one ADM1 geometry is empty after repair.
  * The 20 `shapeType = DISP` disputed areas (Aksai Chin, Abyei, West Bank, Gaza Strip, Kalapani, Siachen-Saltoro, …) carry numeric `shapeGroup` codes 111–129 instead of ISO3, except Western Sahara (`ESH`).
  * CGAZ is "simplified and gap filled", so boundaries are coarser than the per-country gbOpen files. Treat DISP polygons separately when counting countries.
* **Pfafstetter digit 0** means "no subdivision at this level": the child equals the parent. Don't add a qualifier for it. Digits 1–9 at levels 1–3 were assigned by hand, so their odd/even meaning only holds from about level 4 on.
* **HydroBASINS shapefiles ship a `.sbn` index that GDAL 3.12 rejects with a bbox filter** ("Invalid node descriptor size in .sbn"). Filter on attributes (`PFAF_ID` range) or use the merged GeoParquet.
* **GeoNames `cities500` includes PPLX** (10,960 sections of cities, e.g. boroughs), plus historical and abandoned places. Drop PPLX/PPLH/PPLQ/PPLW before taking "the largest city in the basin". `population = 0` is common for small admin seats.
* **NE `iso_a3` is `-99` for 22 units**, including France and Norway (overseas territories make them non-ISO units). Join on `adm0_a3`, or use `iso_a3_eh`.
* **NE admin-0 boundaries are de facto (NE point of view); CGAZ follows US Department of State definitions** for disputed areas. Either way, "spans N countries" in disputed regions (Kashmir, Western Sahara, Crimea, …) is political. Show it with a disputed-area caveat, and don't count "Siachen Glacier", "Bir Tawil" or the "Cyprus U.N. Buffer Zone" as countries. Filter NE `type` / `fclass_*` or use CGAZ.
* **Projection.** Compute snapping distances and areas in a local equal-area projection (LAEA per root basin), not in degrees. Clip global layers (marine polygons) to the root's window before projecting, or far-away polygons get distorted or fail.
* **Wikidata Query Service** returns HTTP 500 with a Java StackOverflowError if an aggregate alias reuses a variable name. It has a 60 s timeout, and the public Overpass instance is overloaded. Use dumps or QLever for bulk extraction.

## 8. Recommendation for the pipeline

1. **Boundary layers for the site.**
   * Use **Natural Earth admin-0 and admin-1 (PD)** for the comparison overlays and for "spans N countries / provinces". They are small (6 + 17 MB GeoParquet), need no attribution, have consistent names in about 30 languages, and the overlay runs in seconds globally.
   * Exclude NE units that aren't countries (Siachen Glacier, Bir Tawil, the U.N. buffer zone, Baikonur, …) from counts.
   * Add a disputed-boundary caveat in the UI.
   * Keep CGAZ ADM0/ADM1 (downloaded) as a cross-check, or for an ADM2 layer if one is wanted (ADM2 gpkg 241 MB, not downloaded). Cite it if used.
   * Do not use GADM.
2. **Naming.** Adopt the algorithm in §5 as the `name_basins` pipeline step. Promote `name_basins_prototype.py` to a whole-world run, looping over level-3 roots in parallel (about 300 roots × ~15 s). Output `basin_names_levNN.parquet` with structured fields (kind, base_name, qualifier, city, countries) rather than only a display string, so the site can format names per zoom level and language. Apply a hand-curated override CSV last, with names for levels 1–3 and the fixes the run logs.
3. **Inputs to pin.**
   * NE 10m 5.x rivers, lakes and marine polygons (§2 hashes).
   * `ne_wikidata.parquet`: re-run `wikidata_labels.py` and keep the raw JSON, because Wikidata changes.
   * GeoNames `cities500` (dated dump).
   * HydroRIVERS, plus HydroBASINS levels 1–12.
   * Switch the lake rules to HydroLAKES `Lake_name` once that agent's output is in; it aligns better with HydroSHEDS.
4. **If districts are at level ≥ 8**, budget the two improvements in §6: Wikidata mouth matching for river names, then an allCountries locality layer. Treat OSM as a last resort because of ODbL share-alike on the derived name table.
5. **Attribution line for the site footer:** "Basin names derived from Natural Earth (public domain), Wikidata (CC0) and GeoNames (CC BY 4.0); boundaries from Natural Earth" (+ "geoBoundaries, www.geoboundaries.org" if CGAZ is shown). Combine it with the HydroSHEDS attribution handled by the hydro agents.
