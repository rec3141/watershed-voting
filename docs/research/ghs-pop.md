# GHS-POP: primary gridded population source

Research for watershed-voting, covering GHS-POP and GHS-SMOD.

- Retrieval date for everything below: **2026-12-07**.
- Raw files are in `data/raw/ghs_pop/` and `data/raw/ghs_smod/`. Each folder has its own `SHA256SUMS` and `SOURCES.txt`.
- Check output is in `data/interim/ghs_pop/check_ghs_pop_output.txt`.
- Scripts:
  - `pipeline/scripts/check_ghs_pop.py` runs the sanity checks.
  - `pipeline/scripts/parallel_download.py` is a resumable parallel Range downloader.

## What I found

- **GHS-POP R2023A is still the newest global GHS-POP release.**
  - The GHSL datasets index lists only R2023A under "Resident population". No R2024/R2025/R2026 GHS-POP exists.
  - The R2025A labels belong to other products:
    - **GHS-WUP-POP R2025A**: 1975–2100, derived from GHS-POP R2023 and projected with the CRISP model to UN WPP 2024 national trends. It is on the same S3 bucket: `ghs-wup-pop/r2025a/4326/30asec/`, about 650–710 MB per epoch.
    - **GHSL-Arctic R2025A**: R2023A reprojected to EPSG:3575.
    - **GHS-AGE R2025A**.
  - WUP-POP is the only candidate if a slider past 2030 is ever wanted. Not downloaded.
- **The JRC FTP was unreachable all session.**
  - `jeodpp.jrc.ec.europa.eu/ftp/...` is the backend for the GHSL portal's download links.
  - More than 10 attempts timed out at 30–60 s with 0 bytes. The caller had seen HTTP 503 earlier.
  - The portal pages (`human-settlement.emergency.copernicus.eu`) load, but they are JavaScript-rendered and their download links point back at the FTP.
- **The JRC also publishes GHSL on the AWS Open Data registry, and that mirror works.**
  - Bucket: `s3://jrc-ghsl`, region `eu-central-1`, managed by JRC, CC BY 4.0.
  - Access is anonymous over plain HTTPS: `https://jrc-ghsl.s3.eu-central-1.amazonaws.com/<key>`. No account and no signing.
  - Objects were uploaded on 2026-10-06. They are **unzipped Cloud-Optimized GeoTIFFs** with the same file names as the FTP, minus `.zip`.
  - Layout: `ghs-pop/r2023a/{4326/{30asec,3asec},54009/{1000m,100m}}/<epoch>/<file>.tif`. SMOD follows the same pattern under `ghs-smod/r2023a/`.
  - All downloads below came from this mirror.
- **Bandwidth.**
  - S3 eu-central-1 gave about **10 KB/s per TCP connection** from this machine. One curl stream would need about 10 h per 426 MB file.
  - `parallel_download.py` fetches 2 MB chunks over 32 connections, resumes at chunk level and uses a lock file.
  - With it, each 30″ file took 6–22 min, depending on how busy the shared link was.
- **Global totals are plausible**, slightly below UN WPP 2024. See [Results](#results).
- **4326 conserves the native total exactly.** The 4326 30″ product has the same 2025 global total as the native Mollweide 1 km product, to the person.
- **The 3″ product is one global 12.3 GB COG per epoch.**
  - That is over the ~10 GB limit, so it was **not downloaded**.
  - The pipeline can read windows of it over HTTP range requests instead. The check script does this for the five cities.
  - Its sums agree with the 30″ grid to within 0.4%.
- **Artefacts.** There are about 250 isolated "spike" cells (>50k people in one ~1 km² cell, in an otherwise rural neighbourhood). Together they hold about 17.7 M people. See [Gotchas](#gotchas).

## Provenance

Retrieved on 2026-12-07 from the AWS Open Data mirror of the JRC GHSL. Base URL `B` = `https://jrc-ghsl.s3.eu-central-1.amazonaws.com`.

**Downloaded**

| Dataset | Version / file | URL (`B` + key) | Bytes | sha256 |
|---|---|---|---|---|
| GHS-POP R2023A, epoch 2020, WGS84 30″ | `GHS_POP_E2020_GLOBE_R2023A_4326_30ss_V1_0.tif` (V1-0) | `/ghs-pop/r2023a/4326/30asec/2020/…` | 424,616,290 | `b6eec24c613d0787c14166214865a3e0578b419ceebbaff00e46904e6a61e708` |
| GHS-POP R2023A, epoch 2025, WGS84 30″ | `GHS_POP_E2025_GLOBE_R2023A_4326_30ss_V1_0.tif` | `/ghs-pop/r2023a/4326/30asec/2025/…` | 425,798,484 | `359478369859170f73d1ab37fbcd646938ad4cf461f5fea126e02832500899ec` |
| GHS-POP R2023A, epoch 2030, WGS84 30″ | `GHS_POP_E2030_GLOBE_R2023A_4326_30ss_V1_0.tif` | `/ghs-pop/r2023a/4326/30asec/2030/…` | 427,057,553 | `d87933d224678ee3673357204b544eef34309a43433f96d9919a171b63ae4aed` |
| GHS-POP R2023A, epoch 2025, Mollweide 1 km (for cross-checking) | `GHS_POP_E2025_GLOBE_R2023A_54009_1000_V1_0.tif` | `/ghs-pop/r2023a/54009/1000m/2025/…` | 284,044,429 | `e1e0503b7df9cc44b3f9e4a7a162ef29b284650e6996e4b9213a75aacd459e3d` |
| GHS-SMOD R2023A, epoch 2025, WGS84 30″ | `GHS_SMOD_E2025_GLOBE_R2023A_4326_30ss_V2_0.tif` (V2-0) | `/ghs-smod/r2023a/4326/30asec/2025/…` | 20,762,546 | `d79244241fa828025eea66884a156d3adaeab1015645ab3168d90d66c07dd384` |
| GHS-SMOD R2023A, epoch 2025, Mollweide 1 km | `GHS_SMOD_E2025_GLOBE_R2023A_54009_1000_V2_0.tif` (V2-0) | `/ghs-smod/r2023a/54009/1000m/2025/…` | 16,907,486 | `b6110ef23000d586c356a14aae0cb0d5a63f4443dd7ffd6e3aa8e4c9fc1ea679` |

**Evaluated, not downloaded**

| Dataset | Version / file | URL (`B` + key) | Bytes |
|---|---|---|---|
| GHS-POP R2023A, epoch 2025, WGS84 3″ | `GHS_POP_E2025_GLOBE_R2023A_4326_3ss_V1_0.tif` | `/ghs-pop/r2023a/4326/3asec/2025/…` | 12,290,758,935 |
| GHS-POP R2023A, epochs 2020 and 2030, WGS84 3″ | same naming | `/3asec/2020/…`, `/3asec/2030/…` | 12,047,498,632 and 12,566,281,349 |
| GHS-POP R2023A, epoch 2025, Mollweide 100 m (native) | `GHS_POP_E2025_GLOBE_R2023A_54009_100_V1_0.tif` | `/ghs-pop/r2023a/54009/100m/2025/…` | 5,676,807,737 |

**Canonical JRC FTP URL** (unreachable today). The pattern given in the brief is correct:

`https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/GHS_POP_GLOBE_R2023A/GHS_POP_E2025_GLOBE_R2023A_4326_30ss/V1-0/GHS_POP_E2025_GLOBE_R2023A_4326_30ss_V1_0.zip`

The FTP serves zips, so their sha256 will not match the S3 .tif files above.

**License: CC BY 4.0.**

- The AWS registry entries for `ghs-pop` and `ghs-smod` state CC BY 4.0.
- The JRC's own wording is "reuse is authorised, provided the source is acknowledged", under the European Commission reuse notice (Decision 2011/833/EU).

**Required citations**

- GHS-POP dataset: Schiavina M., Freire S., Carioli A., MacManus K. (2023). *GHS-POP R2023A – GHS population grid multitemporal (1975–2030).* European Commission, Joint Research Centre (JRC).
  - PID: http://data.europa.eu/89h/2ff68a52-5b5b-4a22-8f40-c41da8332cfe
  - doi:10.2905/2FF68A52-5B5B-4A22-8F40-C41DA8332CFE
- GHS-POP method: Pesaresi M., Schiavina M., Politis P., Freire S., Krasnodębska K., Uhl J. H., Carioli A., et al. (2024). Advances on the Global Human Settlement Layer by joint assessment of Earth Observation and population survey data. *International Journal of Digital Earth* 17(1).
  - doi:10.1080/17538947.2024.2390454
- GHS-SMOD dataset: Schiavina M., Melchiorri M., Pesaresi M. (2023). *GHS-SMOD R2023A – GHS settlement layers, application of the Degree of Urbanisation methodology (stage I) to GHS-POP R2023A and GHS-BUILT-S R2023A, multitemporal (1975–2030).* European Commission, JRC.
  - PID: http://data.europa.eu/89h/a0df7a6f-49de-46ea-9bde-563437a6e2ba
  - I confirmed the PID on the GHSL datasets index. The author list follows the JRC's standard citation, but the datasheet page would not render, so check the authors before publishing.
- AWS registry's suggested access line: "GHSL gridded population estimates (GHS-POP) was accessed on 2026-12-07 from https://registry.opendata.aws/ghs-pop."
- Suggested site footer: *Population: GHS-POP R2023A and urban/rural: GHS-SMOD R2023A, © European Union, JRC (CC BY 4.0).*

## Schema / key facts

**GHS-POP 4326 30″, epochs 2020, 2025 and 2030 (identical grids)**

- Single band of **float64** values: the residential population count per cell, not a density.
- **No nodata is declared.** Ocean and empty cells are 0. There are no negative values or NaNs.
- CRS is EPSG:4326, 43,202 × 21,384 pixels.
- Pixel size is 0.008333333300° (30.000000″, about 3×10⁻¹¹° off 1/120°).
- Origin (top-left) is (−180.0079159313, 89.0995831776). Bounds run lon −180.0079 to 180.0087 and lat −89.1004 to 89.0996.
- Storage: COG, DEFLATE, 512×512 internal tiles, overviews at 2/4/8/16/32. Overviews are averages, so never sum them.

**GHS-POP 54009 1 km (native-family grid)**

- Same float64 values, but with **nodata = −200** (ocean).
- CRS is ESRI:54009 (World Mollweide), 36,082 × 18,000 pixels at 1000 m.
- Origin (−18,041,000, 9,000,000).

**GHS-POP 4326 3″**

- 432,002 × 213,822 pixels, 0.00083333333° per pixel, origin (−180.0004159313, 89.0920831777).
- float64, no nodata declared, COG with 512² tiles, DEFLATE and overviews to 32.
- Uncompressed, one epoch is about 740 GB, so it must be read by window.
- **It nests exactly inside the 30″ grid.** The 3″ origin sits exactly 9 fine pixels east and south of the 30″ origin, so every 30″ cell is a 10×10 block of 3″ cells. That makes 3″ ↔ 30″ aggregation consistent.

**GHS-SMOD 4326 30″ V2-0**

- **int16**, nodata −200.
- **Its grid is identical to GHS-POP 4326 30″.** The script verifies this.
- Level-2 Degree-of-Urbanisation classes:

| Code | Class |
|---|---|
| 30 | urban centre |
| 23 | dense urban cluster |
| 22 | semi-dense urban cluster |
| 21 | suburban / peri-urban |
| 13 | rural cluster |
| 12 | low-density rural |
| 11 | very-low-density rural |
| 10 | water |

- Level 1: urban centre = 30, urban cluster = 21–23, rural = 11–13.
- The 4326 product also contains **10,479 cells of value 0**, which is undocumented and holds zero population. It is a reprojection artefact; the Mollweide version has none.

**GHS-SMOD 54009 1 km V2-0**

- int16, nodata −200, 36,082 × 18,000 pixels, the same grid as POP 54009 1 km.

**Lineage**

- 1975–2020 epochs are estimates. CIESIN GPWv4.11 census and admin-unit counts were disaggregated to cells using GHS-BUILT-S/V R2023A built-up surface and volume.
- **2025 and 2030 are short-term projections**, not observations.
- The 4326 products are derived from the Mollweide ones. The global total is conserved exactly (2025: 8,191,988,536 in both 4326 30″ and 54009 1 km).

## Results

All figures come from `check_ghs_pop.py`. Negative and nodata cells count as 0. Full output: `data/interim/ghs_pop/check_ghs_pop_output.txt`.

**Global totals vs UN WPP 2024 (medium variant, from the `un_wpp` agent's CSV)**

| Epoch | GHS-POP R2023A 4326 30″ | WPP 2024 | Difference |
|---|---|---|---|
| 2020 | 7,840,952,947 | 7,887,001,292 | −0.58% |
| 2025 | **8,191,988,536** (Mollweide 1 km: identical) | 8,231,613,070 | −0.48% |
| 2030 | 8,546,141,407 | 8,569,124,911 | −0.27% |

- The 2025 total lies inside the expected 8.1–8.3 billion range.

**Cell counts and extremes, 2025 30″**

- Populated cells: 42.6 M.
  - 1.56 M cells hold more than 1,000 people.
  - 91,501 hold more than 10,000.
  - 2,128 hold more than 50,000.
- Densest cell: **286,330** at 29.270 N, 53.221 E, in rural Fars, Iran. This is an artefact (see Gotchas).
  - In 2030 the densest cell is 394,367 at Luxor, Egypt, also implausible.
- The 2 columns centred beyond ±180° hold 19–20 people.

**City sums.** "Disc" means cells whose centre lies within 30 km great-circle distance. "Box" is a lat/lon box of ±30 km. Values are in millions.

| City (centre) | 2020 disc | 2025 disc | 2030 disc | 2025 box | 2025 disc, 3″ COG | 2025 box, 3″ COG |
|---|---|---|---|---|---|---|
| Tokyo (Tokyo Stn) | 21.16 | 21.00 | 20.79 | 24.03 | 20.99 | 23.95 |
| Lagos (Lagos Island) | 11.40 | 12.47 | 13.64 | 13.23 | 12.45 | 13.22 |
| Dhaka | 23.94 | 27.61 | 31.09 | 29.37 | 27.64 | 29.27 |
| Mexico City (Zócalo) | 17.19 | 17.20 | 17.59 | 18.16 | 17.22 | 18.11 |
| Winnipeg (The Forks) | 0.83 | 0.86 | 0.90 | 0.89 | 0.86 | 0.89 |

- These are sensible:
  - Winnipeg 2020 (0.83 M) matches the 2021 census CMA population of 0.835 M.
  - Tokyo is flat to slightly declining.
  - Dhaka and Lagos are growing fast. Dhaka's +3.5 M in 2025–30 is aggressive, but it is a projection.
  - The 3″ and 30″ sums agree within 0.4%.
- Reading the five 60 km windows from the remote 3″ COG took 2 min 40 s on the throttled link.

**Population by GHS-SMOD class, 2025**

| Class | Population | Share |
|---|---|---|
| 30 urban centre | 3.661 B | 44.7% |
| 23 dense urban cluster | 0.946 B | 11.6% |
| 22 semi-dense urban cluster | 0.262 B | 3.2% |
| 21 suburban / peri-urban | 1.528 B | 18.7% |
| 13 rural cluster | 0.449 B | 5.5% |
| 12 low-density rural | 0.950 B | 11.6% |
| 11 very-low-density rural | 0.392 B | 4.8% |
| 10 water | 3.1 M | 0.04% |
| 0 and −200 | 0 | 0% |

- Urban (21–30) totals 78.1%.

## 3″ (≈90 m) product evaluation

**Size and layout on S3**

- One global COG per epoch, not tiled zips: 12.05 / 12.29 / 12.57 GB for 2020 / 2025 / 2030. That is 36.9 GB for the three epochs and about 129 GB for all 12.
- Internally it is tiled at 512×512 px (about 0.43° × 0.43°), with overviews.

**Tile layout on the JRC FTP**

- The FTP was down, so I could not check whether it splits the 4326 3″ product into tiles or ships one zip.
- The Mollweide 100 m product uses the GHSL 1000 km tile grid: 10,000 px tiles named `R{row}_C{col}`, 375 land tiles. A community mirror reports this; the GHSL portal offers the schema as `GHSL_data_54009_shapefile.zip`.

**Decision: not downloaded**

- Each epoch is over the ~10 GB limit.
- The project rarely needs the whole globe at 3″, only the windows over dense basins. HTTP range reads of the COG cover that, as the check script demonstrates.

**If a full high-resolution local copy is wanted**

- Prefer the **native Mollweide 100 m** product: 5.7 GB for 2025, under the limit and the source grid.
- The 4326 3″ product is a reprojection and twice the size.

## Gotchas

1. **2025 and 2030 are projections.** They extend GPWv4.11 census trends; the census inputs mostly come from the 2010 round, and some are older. Label the slider "projected" for those years. The values are residential (night-time) population, not ambient or daytime.
2. **Nodata differs between products.**
   - The 4326 files (30″ and 3″) declare **no nodata** and use 0 over ocean.
   - The 54009 files use **−200**.
   - Always clamp negatives to 0 before summing; a raw sum of a Mollweide file is off by billions.
3. **The data is stored as float64.**
   - One full 30″ array is 7.4 GB in RAM, so process in strips or windows. exactextract and rasterio windows are fine.
   - Keep float64 accumulators for global and basin sums.
   - Never sum overviews; they are resampled averages.
4. **The 4326 grid is not on the canonical 30″ lattice.**
   - The origin is offset about 0.95 px from −180 / +90, and the pixel size is 0.0083333333003° rather than exactly 1/120°.
   - It has 43,202 columns, so it overlaps the antimeridian by about 1 px on each side. Only 19–20 people sit in the overlap, so double-counting there is negligible.
   - Do not assume cell-for-cell alignment with WorldPop or GPW 30″ grids.
   - The transforms of different epochs differ in the last float digit (≈1e-18), so compare grids with a tolerance (`Affine.almost_equals`).
5. **There are isolated spike artefacts.**
   - Some census units' totals were piled into a few detected built-up pixels.
   - 250 cells exceed 50k people while their 5×5 neighbourhood median is under 3k. Together they hold 17.7 M people (0.22% of the world). `check_ghs_pop.py --spikes` lists them.
   - Examples:

     | Value | Location |
     |---|---|
     | 286k | rural Fars, Iran (29.27 N 53.22 E) |
     | 250k | Edo/Kogi, Nigeria (7.53 N 6.19 E) |
     | 190k | uninhabited San Lorenzo Island off Callao, Peru (−12.08, −77.21) |
     | 116k | Eritrean desert (17.02 N 36.45 E) |
     | 104k | central Afghanistan (34.16 N 67.89 E) |

   - Luxor (25.69 N 32.65 E) and parts of Surat (21.18 N 72.80 E) also look heavily over-allocated.
   - These matter for **small headwater catchments**: one spike can make a rural sub-basin look like a city district. At continental and regional levels they are noise.
6. **Rural under-allocation.** GHS-POP pulls population toward detected built-up areas, so dispersed rural populations, especially in Africa, are under-represented relative to WorldPop. See `population-sources.md`.
7. **SMOD quirks.**
   - Class 0 appears in the 4326 product (an artefact; treat it as nodata).
   - The water class (10) still carries 3.1 M people in coastal cells.
   - **V2-0** is the current SMOD version. S3 also keeps a legacy V1_0 for the 1975 Mollweide epoch only. Do not mix them.
8. **Cell area varies with latitude in 4326.**
   - Sums of counts are fine.
   - Densities need per-row cell area, or the Mollweide grid, which is equal-area.
9. **Downloading.**
   - The JRC FTP is unreliable, and S3 is throttled per connection. Use `parallel_download.py` against the S3 URLs.
   - Another agent is already using this script for BasinATLAS. It refuses to run twice on the same output.

## Recommendation for the pipeline

1. **Primary weight.** Use `GHS_POP_E2025_GLOBE_R2023A_4326_30ss_V1_0.tif` as the population source for adaptive district selection.
   - Compute per-basin population with **exactextract `sum`**, which weights by coverage fraction, on every HydroBASINS level directly in EPSG:4326.
   - This needs no reprojection, and the global total is conserved.
   - Spot-check a few basins against the 54009 1 km file with polygons reprojected to ESRI:54009. The two should agree closely.
2. **Time slider.** 2020, 2025 and 2030 share one grid, so pass all three rasters to a single exactextract call (multi-band or stack). Coverage fractions are then computed once.
   - Mark 2025 and 2030 as projections.
   - For years past 2030, use GHS-WUP-POP R2025A (same bucket, 30″ 4326).
3. **Dense basins.**
   - When the finest basin still exceeds the target size, read the **3″ COG by window** over that basin's bounds: `/vsicurl/https://jrc-ghsl.s3.eu-central-1.amazonaws.com/ghs-pop/r2023a/4326/3asec/2025/GHS_POP_E2025_GLOBE_R2023A_4326_3ss_V1_0.tif`. Then split by finer catchments, or fall back to multi-member seats.
   - Because 3″ nests exactly in 30″, the fine split sums back to the coarse total.
   - If many basins need this, download the native 100 m Mollweide product once (5.7 GB per epoch) rather than 3″ (12.3 GB).
   - 2,128 cells already exceed 50k people, so in dense cores a single 30″ cell can be a large fraction of a district.
4. **Artefact guard.**
   - Run `--spikes` and store the flagged cells.
   - When a small basin's population is dominated (say >50%) by one flagged cell, mark it for review, or cross-check it against WorldPop. Do not let it alone trigger a "dense district".
   - Do not silently edit the data.
5. **Calibration (optional).** World 2025 is 0.48% below WPP 2024. Apply a per-country WPP 2024 ÷ GHS-POP factor if district totals should match current UN figures. See `population-sources.md`, which covers that validation.
6. **Urban/rural labels.**
   - Use `GHS_SMOD_E2025_GLOBE_R2023A_4326_30ss_V2_0.tif`; its grid is identical to POP.
   - Compute each district's population shares per SMOD class with an exactextract weighted frequency, or by summing POP per SMOD class.
   - Apply the Degree-of-Urbanisation spatial-unit rule:
     - **city** if ≥50% of the population is in urban centres (30);
     - **rural** if ≥50% is in rural cells (11–13);
     - otherwise **town / suburban**.
   - Treat 0 and −200 as nodata.
   - If the slider should relabel districts over time, fetch the SMOD 2020 and 2030 30″ files (about 21 MB each) from the same S3 prefix.
7. **Attribution.** Show the footer line from the Provenance section and keep the two dataset citations in the about page.
