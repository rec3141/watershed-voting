# Observed streamflow: gauge catalogues and mean annual flow

Research note for watershed-voting. Retrieved 2026-12-07.

Purpose: an explorer layer ("the real measured flow of the river leaving your district") and a
validation set for the modelled HydroRIVERS discharge (`DIS_AV_CMS`, see `hydrorivers.md`).

## Summary

* We built **`data/interim/gauges/stations.parquet`** (GeoParquet, 11 MB). It has 113,417 source
  records, which collapse to **65,330 distinct gauges** in 163 countries. **56,429** distinct gauges
  have a long-term mean flow. **46,662** of those have a mean flow whose licence allows
  republishing (`preferred_open`). Sources: USGS (23,396), GSIM (30,959), GSHA (21,568),
  EStreams (17,130), GRDC catalogue (12,281), HYDAT (6,479) and NRFA (1,604).
* Mean flows agree closely where the same gauge appears in several sources. The median ratio vs
  GRDC is 1.000 for USGS, HYDAT and EStreams, and 98–100 % of matched pairs agree within ±20 %.
  So the per-source computations below are consistent.
* We prototyped snapping to HydroRIVERS (`stations_hydrorivers_snap.parquet`). 76 % of records snap
  with ≤5 % area error, at a median distance of 110 m. 46,876 distinct gauges with a mean flow
  snap with high or medium confidence. Observed/modelled flow (`DIS_AV_CMS`) has a median of 0.90,
  and 73 % of gauges fall within a factor of 2.
* **GRDC**: the station catalogue is public (anonymous FTP), and it includes a long-term mean
  discharge (`lta_discharge`). **Time-series downloads need a request form** (name, e-mail,
  purpose, terms; the link is e-mailed). That counts as registration, so we did not do it. The
  per-country licence table makes **8,253 / 12,281** GRDC stations redistributable. These are
  countries with open national licences plus the CC BY 4.0 GRDC-Caravan subset.
* **Coverage of district outlets is thin.** With the main-stem rule below, a gauge with a mean
  flow lies within −20 %/+25 % of the outlet's drainage area for 35 % of level-4 basins, 25 % at
  level 6, 13 % at level 8 and about 8 % at levels 10–12. The open-licence subset gives
  31 / 20 / 10 / 6 %. For 100–1,000 km² basins the figure is only 2–4 %. Observed flow can
  therefore only be a "where available" overlay. The modelled HydroRIVERS discharge has to remain the default
  value for every district.

## Sources examined

| Source | Coverage | Mean annual flow in bulk? | Licence | Size | Status |
|---|---|---|---|---|---|
| **GRDC station catalogue** | 12,281 stations, 160 countries (daily export 2026-12-07) | yes: `lta_discharge` (m³/s, whole record), area, period | catalogue free; data under GRDC policy (no redistribution) unless the national licence allows it | 2.4 MB xlsx | downloaded |
| GRDC time series (Data Portal) | daily/monthly series | via request form + e-mailed link | GRDC policy | – | **blocker** (form = registration) |
| **GRDC-Caravan** (Färber et al. 2025) | 5,356 GRDC catchments, 25 countries, 1950–2023 | `lta_discharge` in `attributes_additional_grdc.csv`; full series in the 8.8 GB CSV zip | **CC BY 4.0** | 17 MB attributes (via HTTP range) | attributes downloaded |
| **GSIM** v1.0 (Do et al. 2018; Gudmundsson et al. 2018) | 30,959 stations, ~118 countries, mostly to 2010–2016 | yes: yearly `MEAN` per station (m³/s) | **CC BY-SA 3.0** | 84 MB + 931 MB | downloaded |
| **GSHA** v1.3 (Yin et al. 2024) | 21,568 stations from 13 agencies, 1979–~2021 | yes: yearly `mean` (m³/s) + valid days | CC BY 4.0 (but 4,004 are GRDC-derived) | 2.5 MB + 43 MB | downloaded |
| **EStreams** v1.4 (Nascimento et al. 2024) | 17,130 European gauges, 39 countries | yes: `q_mean` signature (mm/d) → ×area/86.4 | **CC BY-NC 4.0**; per-provider redistribution flag | 3.9 MB (gauges + signatures) | downloaded |
| **USGS** Water Data APIs | 23,396 US stream sites with approved daily discharge | yes: statistics API `observationIntervals` (water-year means), one call per state | public domain | 28 MB JSON | downloaded |
| **HYDAT** (WSC, 2026-10-19) | 8,057 stations, 6,479 with discharge | yes: complete-year means from `DLY_FLOWS` (also `ANNUAL_STATISTICS`) | Open Government Licence – Canada | 280 MB zip (1.3 GB SQLite) | downloaded |
| **NRFA** (UK) | 1,604 stations | yes: `gdf-mean-flow` in one CSV call | UKCEH API terms: no re-publication without agreement | 0.6 MB | downloaded (internal use only) |
| Caravan v1.6 core | ~16.3k basins (CAMELS-US/GB/AUS v2/BR/CL, HYSETS, LamaH-CE), mm/d | no streamflow statistic in attributes; would have to be computed from series | CC BY 4.0 | 24.8 GB nc / 29.0 GB csv | not downloaded (overlaps USGS/HYDAT/NRFA/GSIM) |
| Hub'Eau hydrométrie (France) | 6,572 stations, open REST API | stations yes; `obs_elab` monthly means only for recent years | Licence Ouverte 2.0 | – | probed; France covered by EStreams (4,968 FR gauges) |
| BoM Water Data Online / KiWIS (Australia) | national network (thousands of stations) | per-station time series via KiWIS | CC BY 4.0 | – | not pulled; AU covered by GSHA (BOM 2,340), GSIM, GRDC (CC BY in GRDC-Caravan) |
| ANA HidroWebService (Brazil) | national network | new REST API needs **access request by e-mail with CPF/CNPJ**; the legacy SOAP `ServiceANA.asmx` is open per station | ANA open-data policy | – | blocker for the bulk API; BR covered by GSIM/GSHA/GRDC |
| India-WRIS, China, Russia | – | no open bulk service (India: login; RU/CN: none) | – | – | only via GRDC/GSIM/GSHA/ArcticNET |

Other open national services worth noting for later: Japan MLIT Water Information System (in GSIM/GSHA),
Chile DGA / CAMELS-CL, Mexico CONAGUA BANDAS, Spain CEDEX Anuario de Aforos (in EStreams), German
Länder portals (EStreams lists licences per provider), and the CAMELS family (CAMELS-DE/CH/FR/DK/IND/ES …)
and other Caravan extensions. These are all subsets of national networks. EStreams'
`estreams_streamflow_catalogue.csv` is a good index of European providers and their licences.

### Notes per source

**GRDC.** `ftp://ftp.bafg.de/pub/REFERATE/GRDC/catalogue/` (anonymous FTP) holds `grdc_stations.zip`
(GRDC_Stations.xlsx, 2025-07-24, 11,416 stations, with a column-key sheet). It also holds an automatic
export from WISKI, written about three times a day (`YYYY_MM_DD hh-mm-ss_Katalog.xlsx`, 12,281
stations, 36 columns: adds `nat_id`, `ds_stat_no`, `provider_id`, start/end day/month). We used the
newest export. Fields: `grdc_no, wmo_reg, sub_reg, nat_id, river, station, country, lat, long, area
(km², -999 = missing), altitude, ds_stat_no (next downstream GRDC station), d_*/m_* (daily/monthly
availability), t_start, t_end, t_yrs, lta_discharge (m³/s; 'n.a.' for 763), r_volume_yr (km³),
r_height_yr (mm), provider_id`. The Data Portal (`portal.grdc.bafg.de`) needs a request form and
sends the link by e-mail. The FAQ says there is no API. The per-country licence list is
`grdc.bafg.de/downloads/GRDC_Country_Licences_website.xlsx` (54 providers). GRDC watershed polygons
(`grdc.bafg.de/downloads/GRDC_Watersheds_geojson.zip`) are linked publicly too. We did not download
them, but they would help QA the snapping. The required citation is "The Global Runoff Data Centre,
56068 Koblenz, Germany".

**GRDC-Caravan** (Zenodo 10.5281/zenodo.15349031, v0.6). We read only the small members of the
8.8 GB zip, using HTTP range requests (`pipeline/scripts/fetch_zip_members.py`).
`attributes_additional_grdc.csv` carries GRDC's own HydroSHEDS/MERIT pour point (`lat_pp, long_pp`).
It also carries the delineated area (`area_shp`), the distance (`dist_km`) and a quality class.
That class (High ≤5 % area difference, Medium 5–10 %, Low 10–50 %, all within 5 km) is the GRDC
standard we reuse below. Station membership is used to mark GRDC rows as CC BY 4.0.

**GSIM.** `GSIM_metadata.csv` (27 columns: `gsim.no, reference.db, reference.no, grdb.no, river,
station, country, latitude, longitude, altitude, area, …, year.start, year.end`).
`GSIM_catchment_characteristics.csv` adds `long.new/lat.new` (the DEM "best outlet"), `area.meta`,
`area.est` and a boundary `quality` flag. There are also 30,935 catchment shapefiles, plus yearly
index files `TIMESERIES/yearly/<id>.year` (`MEAN, SD, …, n.missing, n.available`). A year counts as
reliable if ≥350 days are available. Reference databases: USGS 9,404; HYDAT 6,325; ANA 3,313;
GRDC 3,272; BoM 2,941; EWA 2,735; AFD (Spain) 1,197; MLIT 1,029; WRIS 318; CHDP 163; ArcticNET 134;
GAME 128.

**GSHA.** `Global_files.zip`: `WatershedsAll.csv` (id `<station>_<AGENCY>`, lat/lon, delineated area,
an area-verification flag); `GSHA_ATLAS.csv` (a **HydroRIVERS `HYRIV_ID` per gauge**; we used it as
a QA reference); `GSHA_MERITinfo.csv` (MERIT-Basins COMID). The yearly CSVs hold `year, …, mean,
…, valid observation days`. Agencies: USGS 9,069; GRDC 4,004; BOM 2,340; HYDAT 2,222; ANA 1,172;
AFD 889; MLIT 751; CCRR 392; China 263; IWRIS 261; ArcticNET 106; RID 73; CHP 26.

**EStreams.** `estreams_gauging_stations.csv` (basin_id, gauge_id, provider, river, lat/lon and
`lat_snap/lon_snap`, `area_official`, `area_estreams`, dates, `duplicated_suspect`, nesting).
`estreams_hydrometeo_signatures.csv` has `q_mean` in **mm/day**; we convert it with
`area_estreams`. Against GRDC the converted values have a median ratio of 1.000 (n = 2,449).
`estreams_streamflow_catalogue.csv` gives each provider's licence. 25 providers are marked
"No-redistribution" (all `*_GRDC`, GB/NI NRFA, BE_SPW, several Italian regions); 19 are "-".

**USGS.** The legacy WaterServices (`waterservices.usgs.gov/nwis/*`) are being shut down. Requests
are throttled now (2 s since 2026-11-16, 10 s from 2027-01-11), and everything redirects on
**2027-02-22**. The statistics service also no longer accepts state or HUC filters (sites only, 10
per call). So we used the new APIs instead. These are `api.waterdata.usgs.gov/ogcapi/v0/collections/monitoring-locations/items?state_code=XX&site_type_code=ST`
(drainage area in mi²) and `api.waterdata.usgs.gov/statistics/v0/observationIntervals?state_code=US:XX&parameter_code=00060&interval_type=WY&computation_type=arithmetic_mean&site_type_code=ST`
(beta; approved data only; GeoJSON, paginated with `next_token`). 56 states and territories took
about 10 min with 3 workers and no API key. `site_type_code=ST` excludes canals, ditches and tidal
streams (ST-CA/ST-DCH/ST-TS).

**HYDAT.** `STATIONS` (8,057; `HYD_STATUS` A = 2,887 active / D = 5,161 discontinued;
`DRAINAGE_AREA_GROSS/EFFECT`, `RHBN`, `REAL_TIME`, `PROV_TERR_STATE_LOC` including some US states).
`DLY_FLOWS` (monthly rows with `FULL_MONTH`, `NO_DAYS`, `MONTHLY_TOTAL`, `FLOW1..31`),
`ANNUAL_STATISTICS`, `STN_DATA_RANGE`, `STN_REGULATION`. It is updated quarterly; the next file
replaces `Hydat_sqlite3_YYYYMMDD.zip` in the same directory. The server limits each connection to
about 18 kB/s, so we downloaded with 8 parallel byte ranges.

**NRFA.** `nrfaapps.ceh.ac.uk/nrfa/ws/station-info?station=*&format=csv&fields=…` returns all 1,604
stations in about 30 s (`fields=all` is very slow and was cut off mid-stream). The licence URL in
the response points to the UKCEH click-through terms. Under them the data may not be made available
for download without prior agreement, and caching is capped at 30 days. So NRFA rows are
`redistribution = no`. The underlying EA/NRW data are OGL open data, but would have to be fetched
from those agencies.

## Provenance

All retrieved 2026-12-07 with a generic User-Agent and no login. Full list:
`data/raw/gauges/SHA256SUMS`.

| Dataset | Version | URL | Licence / attribution | File (bytes) | sha256 |
|---|---|---|---|---|---|
| GRDC catalogue (WISKI export) | 2026-12-07 06:56 | ftp://ftp.bafg.de/pub/REFERATE/GRDC/catalogue/2026_12_07%2006-56-06_Katalog.xlsx | GRDC policy; cite "The Global Runoff Data Centre, 56068 Koblenz, Germany" | GRDC_Katalog_2026_12_07.xlsx (2,393,850) | 930f88bebfdd88c808809bffbac98120735c1c2982b16128635c567a4ea21fd7 |
| GRDC catalogue (published) | 2025-07-24 | ftp://ftp.bafg.de/pub/REFERATE/GRDC/catalogue/grdc_stations.zip | as above | grdc_stations.zip (1,662,961) | 52705e1036c17d765a2704eedaa820001d01c69624a54fe5c31a3d5c60334abe |
| GRDC licence table | 2026 | https://grdc.bafg.de/downloads/GRDC_Country_Licences_website.xlsx | – | 15,322 | ff79c2fe94401a2eef4fdf948855c1d7c44bd3db7074ed4fdc41bc9a2b59fc09 |
| GRDC policy guidelines | – | https://grdc.bafg.de/downloads/policy_guidelines.pdf | – | 73,859 | f6ff35af4a07abb386ca257de5e98a4a31bbd44888632915fc7166642fd6c143 |
| GRDC-Caravan attributes | v0.6 (2025-05-06) | https://doi.org/10.5281/zenodo.15349031 (members of GRDC_Caravan_extension_csv.zip) | CC BY 4.0; cite Färber et al. 2025, ESSD 17:4613 + GRDC | attributes_additional_grdc.csv (1,120,950) | 48d6154f07badab2e3b429fc9c08107e532bc91f2dc37469dd970637bd96b455 |
| GSIM metadata | v1.0 (2018-03-20) | https://doi.org/10.1594/PANGAEA.887477 | CC BY-SA 3.0; cite Do et al. 2018 ESSD 10:765 + dataset | GSIM_metadata.zip (83,976,133) | 4cc63ea0af01586cd8be8adf2992402eaf474cb1d44763b68d11895c5bb723d6 |
| GSIM indices | v1.0 (2018-03-20) | https://doi.org/10.1594/PANGAEA.887470 | CC BY-SA 3.0; cite Gudmundsson et al. 2018 ESSD 10:787 + dataset | GSIM_indices.zip (930,679,373) | 227e48e25cac415146b0d53c6ad8fea799c769f20390c8dcd082b46791f3c06b |
| GSHA global files | v1.3 (2023-12-27) | https://doi.org/10.5281/zenodo.10433905 | CC BY 4.0; cite Yin et al. 2024 ESSD 16:1559 | Global_files.zip (2,469,919) | fbc222b5405283f418ba1fd5afafb70b7297b679a5d1caa2be8e025af1974ef5 |
| GSHA yearly indices | v1.3 | same record | same | StreamflowIndices_yearly.zip (43,211,530) | cb86865f81ecd0c3f8edfea28fc6c82973c7c092ae62f84712cdaf4294b7bfe6 |
| EStreams gauges | v1.4 (2025-11-13) | https://doi.org/10.5281/zenodo.17598150 | CC BY-NC 4.0; cite Nascimento et al. 2024 Sci Data 11:879 + providers | streamflow_gauges.zip (2,845,468) | af24f59ea9c534accf1177af1bc88ecd8e29abd7d969d2582a06aad6a8697fc4 |
| EStreams signatures | v1.4 | same record | same | hydroclimatic_signatures.zip (1,020,124) | 5c0258c17fe85c672c32c020f3a4eb22b0fb45c13c112968a575aed410d058ed |
| USGS monitoring locations + WY statistics | API v0 (stats API beta), pulled 2026-12-07 | https://api.waterdata.usgs.gov/ogcapi/v0/ , https://api.waterdata.usgs.gov/statistics/v0/observationIntervals | public domain; credit "U.S. Geological Survey" | 133 gzip JSON pages (28 MB) | see SHA256SUMS (concatenated hash) |
| HYDAT SQLite | 2026-10-19 | https://collaboration.cmc.ec.gc.ca/cmc/hydrometrics/www/Hydat_sqlite3_20261019.zip | Open Government Licence – Canada; "Contains information licensed under the OGL – Canada" (ECCC, Water Survey of Canada) | 279,999,388 | 644d0b262963a0dd48ac25cd960d3194f02d993eed9aba8cf84f99523c602ed4 |
| NRFA station info | live API | https://nrfaapps.ceh.ac.uk/nrfa/ws/station-info?station=*&format=csv&fields=id,name,river,… | UKCEH NRFA API terms; "Data from the UK National River Flow Archive" | nrfa_station_info.csv (566,456) | db77d2847492b585ed4809307c99c5ab699412fbf904e79105207632ee831aa9 |

Downloads checked: GSHA and EStreams MD5s match Zenodo, HYDAT/GSIM zips pass `unzip -t`, and sizes
match the servers' Content-Length.

## Output: `data/interim/gauges/stations.parquet`

GeoParquet (EPSG:4326 points), one row per **source record**. Columns:

| column | meaning |
|---|---|
| `uid` | `source:source_id`, e.g. `usgs:01646500`, `hydat:08MF005`, `grdc:4207900`, `gsim:CA_0004957` |
| `source`, `source_id` | grdc, hydat, usgs, nrfa, estreams, gsha, gsim |
| `name`, `river`, `country` | ISO-2 country (GSHA borrows it from grouped records; HYDAT has no river field) |
| `lat`, `lon` | reported gauge location |
| `lat_snap`, `lon_snap` | source-provided snapped outlet (GRDC-Caravan pour point, GSIM best outlet, EStreams) |
| `area_km2` | reported drainage area (USGS converted from mi²; HYDAT gross; GSIM `area.meta`, which fixes the USGS mi² bug) |
| `area_est_km2` | alternative area: delineated (GSIM/GSHA/EStreams/GRDC-Caravan), HYDAT effective, USGS contributing |
| `mean_flow_m3s` | long-term mean flow (see below) |
| `mean_flow_n_years`, `mean_flow_first_year`, `mean_flow_last_year` | years behind the mean |
| `record_first_year`, `record_last_year` | period of record |
| `active` | HYDAT status / NRFA not closed / USGS & GRDC data ≥ 2024; NA for frozen compilations |
| `grdc_no`, `national_id`, `hyriv_id_ref` | cross-references (GSHA's own HydroRIVERS match) |
| `license`, `redistribution` | licence text; `yes` / `no` / `check` for public republication |
| `notes` | e.g. `regulated`, `RHBN`, `no_complete_year`, `boundary_quality=…`, `provider=…`, `grdc_caravan_snap_quality=…` |
| `group_id`, `preferred`, `preferred_open`, `n_sources` | duplicate grouping (below) |

How the mean flow is computed:

| source | method |
|---|---|
| USGS | mean of water-year means with `sample_count ≥ 365` (complete WYs, approved data). If a site has several discharge series, the one with the most complete years is used. cfs × 0.0283168 |
| HYDAT | calendar years with 12 `FULL_MONTH` months: Σ`MONTHLY_TOTAL`/Σ`NO_DAYS`, then averaged over years. 2,545 stations have no complete year (mostly seasonal, open-water-only) → no mean, `no_complete_year` |
| GRDC | `lta_discharge` as published (whole available record, GRDC's computation) |
| NRFA | `gdf-mean-flow` (period-of-record gauged daily flow) |
| EStreams | `q_mean` (mm/d) × `area_estreams` / 86.4 |
| GSIM / GSHA | mean of yearly `MEAN` where ≥350 valid days |

Counts:

| source | rows | with mean flow | preferred | preferred_open | redistribution |
|---|---|---|---|---|---|
| usgs | 23,396 | 21,587 | 23,368 | 21,584 | yes |
| gsim | 30,959 | 25,978 | 5,273 | 6,672 | yes (CC BY-SA) |
| gsha | 21,568 | 20,565 | 5,195 | 5,515 | yes / check (GRDC-derived) |
| estreams | 17,130 | 13,569 | 16,074 | 3,865 | per provider: yes / no / check |
| grdc | 12,281 | 11,518 | 7,387 | 5,116 | yes 8,253 / no 4,028 |
| hydat | 6,479 | 3,934 | 6,430 | 3,910 | yes |
| nrfa | 1,604 | 1,574 | 1,603 | 0 | no |
| **total** | 113,417 | | **65,330** | **46,662** | |

**Duplicate grouping** (`group_id` = `uid` of the preferred record). Step 1 uses explicit
cross-references. These are national ids (USGS site number, WSC station number, NRFA id) taken from
GRDC `nat_id`, GSIM `reference.db/no` and GSHA ids, plus GRDC numbers from GSIM `grdb.no`, GSHA and
the catalogue. Step 2 joins records from *different* sources that lie ≤2 km apart with areas within
10 %, or ≤0.3 km apart when an area is missing. Two different records from the *same* source are
never merged. Group sizes: 35,167 gauges have one source, 15,585 two, 11,449 three, 3,129 four or
five. `preferred` = has a mean flow, then source rank (USGS/HYDAT/NRFA > EStreams > GRDC > GSHA >
GSIM), then the longest record. `preferred_open` = the same ranking restricted to
`redistribution == "yes"` rows with a mean flow, i.e. what may go into public tiles. Within groups
the mean flows agree: the median ratio is 1.000 for every pair of sources checked. The 10th–90th
percentile range is ±1–4 % against the national services and about ±10 % for GSIM/GSHA vs GRDC,
whose averaging periods differ.

Reproduce (about 1 min after downloads):

```
P="uv run --project pipeline python -I"
$P pipeline/scripts/fetch_usgs_gauges.py data/raw/gauges/usgs --workers 3          # ~10 min, resumable
$P pipeline/scripts/fetch_zip_members.py "https://zenodo.org/api/records/15349031/files/GRDC_Caravan_extension_csv.zip/content" \
   --out data/raw/gauges/grdc_caravan --grep attributes/grdc/ --grep licenses/grdc/
$P pipeline/scripts/build_gauge_stations.py data/raw/gauges data/interim/gauges/stations.parquet
$P pipeline/scripts/snap_gauges_hydrorivers.py data/interim/gauges/stations.parquet \
   data/raw/hydrorivers/HydroRIVERS_v10.gdb.zip data/interim/gauges/stations_hydrorivers_snap.parquet   # ~20 s
```
(GRDC, GSIM, GSHA, EStreams, HYDAT and NRFA files are plain `curl` downloads of the URLs in the
provenance table.)

## Snapping gauges to HydroRIVERS reaches and HydroBASINS level-12 basins

Gauge coordinates are often rounded (GRDC uses 2 decimals, older records 0.1° ≈ 11 km). They may
sit on a bank, a bridge or a tributary mouth. HydroRIVERS is a 15″ (~500 m) DEM network, so the
nearest line is often the wrong river. The rule used by GRDC, GSIM and Caravan is to **match on
drainage area first and distance second**. Our prototype (`pipeline/scripts/snap_gauges_hydrorivers.py`) works like this:

1. **Start point.** Use the source's own snapped outlet when there is one (GRDC-Caravan pour point
   on HydroSHEDS 15″, same grid as HydroRIVERS; GSIM `lat.new/long.new`; EStreams `lat_snap`).
   Otherwise use the reported coordinates.
2. **Search radius.** R = clip(5 km × √(A / 10,000 km²), 2 km, 15 km). That is 2 km for basins
   under 1,600 km², 5 km at 10,000 km² (GRDC's standard) and 15 km for ≥90,000 km²: big rivers
   are unambiguous, and their coordinates are often coarse.
3. **Area error against the reach's area interval.** `UPLAND_SKM` is the area at the reach's
   *downstream* pixel, so a gauge part-way along a reach has less. Treat the reach as covering
   [`UPLAND_SKM − CATCH_SKM`, `UPLAND_SKM`]. Then e = 0 inside that interval, otherwise
   |ln(A_gauge / nearest end)|.
4. **Cost** = e / ln(1.10) + d / R, so a 10 % area error weighs the same as one search radius of
   distance. Take the minimum among candidates with d ≤ R and area error ≤ 50 %.
5. **Quality classes** (GRDC convention): **high** ≤5 %, **medium** 5–10 %, **low** 10–50 %.
   Anything worse is **none**: keep the point, but do not attach it to a reach. Use high and medium
   for flow comparison and display. Use low for location only.
6. **No reported area** (about 12k GSIM records, some GRDC/USGS). Accept a reach only within
   1 km, and only if the gauge's mean flow is within a factor of 2 of `DIS_AV_CMS`. Mark these
   `flow_only`.
7. **Below network.** Gauges under 10 km² cannot be represented: HydroRIVERS starts at 10 km² or
   0.1 m³/s. Flag them and never force-snap.
8. **Level-12 basin = `HYBAS_L12` of the snapped reach.** Do not use point-in-polygon on the raw
   gauge point. Main-stem gauges sit right on basin boundaries and often fall into the
   neighbouring inter-basin polygon. HydroBASINS levels 1–11 follow from the L12 id through the
   Pfafstetter tree (`hydrobasins.md`).

Results on all 113,417 records: high 86,571 (76 %), medium 6,729, low 8,818, flow-only 639,
none 10,660 (1,979 have neither an area nor a flow; 1,107 are under 10 km²). High snaps are a
median 0.11 km from the start point (p90 0.77 km, p99 1.9 km). Among the 65,330 distinct gauges:
high 49,491, medium 3,740, low 4,791, flow-only 633, none 6,675.

QA against GSHA's own HydroRIVERS link (`GSHA_ATLAS.csv`): we pick the same reach for 80 % of
high-quality snaps. Of the disagreements, 98 % are on the same river system and 74 % are the
adjacent reach. In 99 % of them our reach matches GSHA's *delineated* area better: median area
error 2.8 % vs 46 %. GSHA's link appears to be a nearest-reach match.

Observed vs modelled (high/medium snaps, distinct gauges, n = 46,837). Q_obs / `DIS_AV_CMS`:
median 0.90, IQR 0.60–1.22, 73 % within a factor of 2. Agreement improves with basin size:

| basin area | n | median Q_obs/Q_model | within ×2 |
|---|---|---|---|
| < 100 km² | 11,791 | 0.77 | 59 % |
| 100–1,000 | 19,210 | 0.92 | 76 % |
| 1k–10k | 11,159 | 0.93 | 78 % |
| 10k–100k | 3,921 | 0.92 | 82 % |
| > 100k | 795 | 0.93 | 90 % |

The low median for small basins and for the USGS (0.85) is expected for three reasons. The model is
*natural* 1971–2000 flow, while gauges measure regulated and abstracted flow over their own
periods. And WaterGAP downscaling is weakest in small and arid basins.

### "Measured flow of the river leaving your district"

For a district (one HydroBASINS unit at any level), take its outlet reach: `outlet_l12` →
`outlet_hyriv_id` in `data/interim/hydrorivers/basin_outflow_by_level.parquet` /
`l12_outflow.parquet`. Then:

1. Walk **up the main stem** (at each confluence the upstream reach with the largest `UPLAND_SKM`)
   while upstream area ≥ 0.8 × A_outlet. Walk **down** while area ≤ 1.25 × A_outlet.
2. Collect gauges snapped (high or medium) to reaches on that path. Choose by
   |ln(A_gauge / A_outlet)|, then record length, then most recent data, then an open licence.
3. Show the observed mean flow and the gauge name, years and area ratio. If the area ratio is
   outside 0.95–1.05, also show the drainage-area-ratio estimate Q_g × A_outlet / A_g, labelled
   as an estimate. USGS practice uses that ratio method within roughly 0.5–1.5; we suggest
   0.8–1.25 here.
4. With no gauge, fall back to HydroRIVERS `DIS_AV_CMS`, labelled "modelled". Precompute this once
   per level. The outlet of a coarser basin is always the outlet of one of its L12 children.

Coverage. We applied this rule (−20 %/+25 % area window, high or medium snaps, distinct gauges with a mean flow,
discontinued gauges included) to every HydroBASINS outlet that has a HydroRIVERS outlet reach. Outlets come from the HydroRIVERS agent's `basin_outflow_by_level.parquet`:

| level | basins | outlet gauged | open licence only | basins ≥1,000 km²: gauged (open) | basins 100–1,000 km²: gauged |
|---|---|---|---|---|---|
| 1 | 8 | 75 % | 75 % | 75 % (75 %) | – |
| 2 | 52 | 54 % | 50 % | 57 % (53 %) | – |
| 3 | 243 | 33 % | 28 % | 40 % (35 %) | 0.0 % |
| 4 | 1,173 | 35 % | 31 % | 39 % (34 %) | 2.4 % |
| 5 | 4,314 | 31 % | 26 % | 34 % (29 %) | 2.2 % |
| 6 | 15,475 | 25 % | 20 % | 27 % (23 %) | 3.2 % |
| 7 | 55,788 | 18 % | 15 % | 22 % (18 %) | 4.0 % |
| 8 | 187,299 | 13 % | 10 % | 20 % (16 %) | 3.3 % |
| 9 | 502,132 | 9.2 % | 7.6 % | 21 % (17 %) | 2.6 % |
| 10 | 931,369 | 7.9 % | 6.5 % | 21 % (17 %) | 2.3 % |
| 11 | 1,019,312 | 7.7 % | 6.4 % | 21 % (18 %) | 2.3 % |
| 12 | 1,021,471 | 7.7 % | 6.3 % | 21 % (18 %) | 2.2 % |

Observed flow is therefore a "where available" overlay. It works for big rivers and coarse
districts, and is rare for the small, dense-population districts at levels 9–12. There, the modelled
value (or the nearest gauged main stem downstream, clearly labelled) has to carry the story.

## Gotchas

* **Different averaging periods.** GRDC's `lta_discharge` and NRFA's gdf mean cover each station's
  whole record. GSIM mostly ends 2010–2016. GSHA covers 1979–~2021. HydroRIVERS is 1971–2000.
  Show the years next to every number. Multi-decadal trends (Colorado, Nile, Aral basin, Murray)
  make values from different periods incomparable.
* **Regulation and abstraction.** Observed flows downstream of dams, diversions and irrigation can
  be a fraction of natural flow. HYDAT has `STN_REGULATION` (`notes = regulated`). Other sources
  rarely flag it; GSIM `no.dams` and `sto.volume` hint at it.
* **Area semantics.** HYDAT gross vs effective (prairie non-contributing) area. USGS drainage vs
  contributing area. HydroRIVERS `UPLAND_SKM` excludes nested endorheic areas. Snap on the
  gross/total area but expect mismatches on the prairies, in karst and in deltas.
* **GSIM known issues** (PANGAEA PDFs saved in `data/raw/gauges/gsim/`). The USGS areas in
  `GSIM_metadata.csv` are in mi²; use `area.meta` (done). `IN_0000162` should be 5,050 km² (fixed).
  There are a few negative values in US/CA (dropped). Brazilian clusters have absurd peaks. New
  South Wales (AU) has essentially no reliable years. The share-alike licence (CC BY-SA 3.0)
  propagates to tiles that include GSIM values.
* **GSHA** republishes GRDC-derived indices under CC BY 4.0. Whether that is permitted is unclear,
  so we mark it `check`. Area verification ("unverified", "verified mismatch") is in `notes`.
* **EStreams** is CC BY-NC (fine for a non-commercial site, but say so). `q_mean` is mm/d, and
  `duplicated_suspect` lists cross-provider duplicates. Records mostly stop in 2019–2021.
* **HYDAT seasonal stations.** 2,545 of 6,479 discharge stations have no complete year. Our
  complete-year rule avoids open-water-season bias. GRDC's `lta_discharge` for such stations may be
  biased high. HYDAT also contains some US-located stations (country set to US).
* **"NA" is Namibia.** Default CSV/Excel readers turn GRDC and GSIM `NA` country codes into
  missing values. Handled in the build.
* **USGS.** Units are cfs and mi². Only approved data are included, so the newest year is often
  missing. Some sites are tidal or affected by backwater (negative daily values). The statistics
  API is beta. The legacy WaterServices stop on 2027-02-22. Do not build on `waterservices.usgs.gov`.
* **GRDC catalogue drift.** The daily export has 867 more stations than the July-2025
  `grdc_stations.zip`, and GRDC numbers can change (`grdc.bafg.de/downloads/grdc_id_changed.txt`).
  Pin the snapshot you used.
* **The pandas `DataFrame.flags` attribute** clashes with a column named `flags`; the column is
  named `notes` instead.

## Recommendation for the pipeline

1. Treat `stations.parquet` as the gauge master table. Join `stations_hydrorivers_snap.parquet` on
   `uid` (gives `hyriv_id`, `hybas_l12`, `snap_quality`, `snap_dist_km`, `reach_dis_av_cms`,
   `q_over_dis`).
2. **Public layer:** `preferred_open & snap_quality in {high, medium}`: 38,473 gauges with a mean
   flow. Carry the source, the years and the licence into the tile properties. Attribution line:
   USGS; ECCC/WSC (OGL-Canada); GRDC + Färber et al. 2025 (CC BY 4.0 subset); GSIM (CC BY-SA 3.0);
   GSHA (CC BY 4.0); EStreams (CC BY-NC 4.0) plus its providers. GRDC/NRFA rows with
   `redistribution = no` may appear as locations with a link to the provider, but not with numbers.
3. **District card:** use the outlet main-stem rule above. Always show the modelled value. Add the
   observed value when a gauge qualifies.
4. **Validation:** use high-quality snaps with ≥10 complete years and no `regulated` note.
   Compare against `DIS_AV_CMS`, map log-ratios by HydroBASINS level 4/6, and treat a factor 2 as
   the expected uncertainty band.
5. **Refresh:** HYDAT quarterly, the USGS script annually (it resumes from its cache), and the GRDC
   catalogue on each build. GSIM, GSHA and EStreams are frozen releases.
6. **Possible additions:** GRDC watershed polygons for snap QA; GRDC-Caravan/Caravan series only if
   time-varying flow is wanted; national APIs (BoM KiWIS, Hub'Eau, EA Hydrology API under OGL) to
   update stale GSIM-era values in AU, FR and GB.

## Blockers

* **GRDC time series / Data Portal download:** needs a request form (identity, e-mail, purpose)
  and acceptance of terms, with the link e-mailed. https://portal.grdc.bafg.de/ . Not done. The
  catalogue (with long-term mean) is public via FTP.
* **NRFA API terms** (https://eidc.ceh.ac.uk/licences/nrfa-data-terms-and-conditions-for-api-access-to-time-series-data-and-metadata/plain)
  forbid re-publishing without agreement. Used internally only. Ask UKCEH, or use EA/NRW/SEPA OGL data.
* **ANA HidroWebService** (Brazil) needs an e-mailed access request with CPF/CNPJ:
  https://www.ana.gov.br/hidrowebservice/swagger-ui/index.html . Not attempted.
* **India-WRIS** needs a login. Russia and China have no open services.
* Caravan core (24.8 GB nc / 29 GB csv) and GRDC-Caravan series (8.8 GB) were not downloaded: no
  ready-made mean-flow attribute, and they largely overlap the sources above.
