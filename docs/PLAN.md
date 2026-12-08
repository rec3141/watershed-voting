# watershed-voting — project plan

*Started 2026-12-07. Living document; the research notes behind it are in
[`docs/research/`](research/).*

## The idea

Everyone on Earth lives in a drainage basin. Every basin sits inside a larger
one, all the way up to the river mouths and continental divides. Political maps
mostly ignore this. Here's the thought experiment: **redraw representation for
the whole planet along watershed lines, at every scale.**

The tool for this is the **Pfafstetter system**. Each basin splits into nine
parts: its four largest tributary basins (even digits 2, 4, 6, 8) and the five
"interbasins" along the main stem between them (odd digits 1, 3, 5, 7, 9).
Each part splits again the same way. That gives every place on land a nested
hydrological address (e.g. `7·4·2·6·…`), from a continent down to a creek.
HydroBASINS provides this globally for 12 levels, about 1 million basins at
level 12 (~130 km² on average).

**Fractal districting.** Pick a target population *T*, or equivalently a number
of seats *N* for a planetary assembly. Walk down the basin tree from each
continent. Stop at the first basin with ≤ *T* people; that basin is a district.
Empty land stays coarse and dense valleys subdivide deeply. Every district
nests inside every ancestor basin, so you get a multi-tier government (local →
regional → continental basin councils) whose boundaries never cross a
watershed divide.

The client can do this live. If each basin carries its own population and its
parent's population, the districts for any *T* are exactly the basins where
`pop ≤ T < parent_pop`. That's a plain attribute filter on the vector tiles,
so a slider can redistrict the planet in the browser with no server.

## What the site lets people explore

1. **Where's my district?** Search an address or place, or use your location,
   to see your nested chain of basins from planetary to local: names,
   population, area, and the river that drains it.
2. **Redistrict the planet.** A slider for *T* or *N* redraws districts live,
   with fairness stats (deviation from ideal size, Gini, how many seats need
   multi-member treatment).
3. **Watersheds vs. nations.** How many districts cross current borders? Which
   countries get split, and which get merged with their neighbours?
4. **Upstream / downstream.** For your district: how many people live upstream
   (whose water you drink), how many downstream (who drinks yours), and how much
   water flows out (modeled discharge, plus observed gauges where available).
5. **Through time.** Population epochs 2020 / 2025 / 2030.
6. **The essay.** Powell's 1890 watershed commonwealths, France's basin "water
   parliaments", bioregionalism, and why river basins both unite and divide
   people.

## Data (research done 2026-12-07)

Each source has a note in [`docs/research/`](research/) covering provenance,
license, attribution and pitfalls. Raw files are in `data/raw/<source>/` with
checksums; converted Parquet is in `data/interim/`.

| Need | Source (status) | Key facts |
|---|---|---|
| Nested basins, L1–12 | **HydroBASINS v1c** (downloaded, merged, tree built) | 1,034,083 level-12 leaves. Collapsing pass-through chains gives **1.38 M distinct polygons**. Prefix nesting is exact; two tiny spatial exceptions are documented. |
| Population | **GHS-POP R2023A, 30″**: 2020, 2025 and 2030 (downloaded) | 2025 world total 8.192 B, against UN WPP 8.232 B. About **13 M people fall outside every basin**: 6.6 M on islands HydroBASINS leaves out, 6.4 M on coastal fringes. About 250 rural cells hold >50 k people each (17.7 M in all) and can make a small catchment look like a city. |
| Population cross-check | **UN WPP 2024** and **WorldPop Global2** (downloaded; WorldPop mosaicked from per-country 1 km files) | GHS-POP 2025 comes in 0.48% below WPP worldwide. 10 of 161 countries with over 1 M people differ by more than 10% (Gulf states, Yemen, Lebanon, Namibia, CAR), probably because WPP revised its figures. Per-country rescaling to WPP would use factors of 0.87–1.19. WorldPop is forced to match WPP national totals, so it is only a second opinion *within* countries: flag districts where it and GHS-POP differ by more than 25%. |
| Basin attributes | **BasinATLAS v1.0** (downloaded, extracted) | Joins 1:1 on `HYBAS_ID` at every level. Includes GPW 2010 population, WaterGAP discharge (`dis_m3_pyr`) and 279 other attributes. Mumbai is still 7.57 M at level 12; 253 level-12 basins exceed 1 M. |
| Rivers and flow | **HydroRIVERS** and **HydroLAKES** (downloaded, processed) | `ORD_FLOW` classes map exactly to discharge thresholds, so they drive river minzoom. Outflow per basin per level is in `basin_outflow_by_level.parquet`. |
| Observed flow | **65,330 gauges** from GRDC, GSIM, GSHA, EStreams, USGS, HYDAT and NRFA (downloaded, merged, snapped to HydroRIVERS) | 56 k gauges have a mean annual flow; 46.7 k of those can be republished. Measured ÷ modelled flow has a median of 0.90, and 73% are within 2×. Only 35% of level-4 district outlets have a usable gauge, falling to ~8% at levels 10–12, so modelled flow stays the default and measured flow appears only when a gauge sits on the outlet main stem. |
| Names | Natural Earth, GeoNames cities500, Wikidata (downloaded) | Prototype namer: Natural Earth river names snapped to HydroRIVERS and checked against Wikidata. Good through level 6. At levels 7–8, 30–45% of basins fall back to "X tributaries (place)". Levels 1–3 (~360 rows) get hand-written names. |
| Political context | Natural Earth admin 0/1; geoBoundaries CGAZ ADM0/1 (downloaded) | 34% of level-4 basins span more than one country, 13% at level 6 and 5% at level 8. |
| Location search | **Photon** (komoot) plus a local **GeoNames** index | Free and needs no key. Google is out: its terms only allow results on a Google map. |

## Architecture

```
pipeline/ (Python, uv)                          site/ (static, no build step)
  download → data/raw/<source>/                   index.html, about.html, js/, css/
  merge/convert → data/interim/<source>/          tiles/basins-YYYYMMDD.pmtiles   ← tippecanoe
  collapse tree (l0..l1), nested-set nid/ne       data/places.tsv, admin1.tsv     ← search index
  zonal population at leaves → sum upward         data/seats.json                 ← metrics per T
  districts, names, stats → data/out/             deploy.sh: rsync → dreamhost:~/northinglab.com/watershed-voting/
```

- **Population is computed once, at the leaves, then summed up the tree**, so
  every level is exactly consistent. We validate against BasinATLAS (2010) and
  UN WPP country totals.
- **One feature per distinct polygon.** Each feature carries `nid`, `ne`
  (nested-set range), `l0`, `l1` (level range), `f` (flags: leaf, manual
  grouping, coastal, endorheic), `pf` (Pfafstetter code), `pop`, `pp` (parent
  pop) and `a` (area). Phase 2 adds `pm` (merged-run pop) and seat counts per
  grid value of T.
- **Live redistricting in the browser.** The district rule lives in MapLibre
  paint expressions driven by `global-state`, so moving the slider repaints
  without fetching anything.
  - **D:** `pop ≤ T < pp` is a single-member district.
  - **U:** a leaf with `pop > T` is a multi-member unit with `ceil(pop/T)` seats.
  - **F:** a frontier ancestor shown at low zooms ("subdivided into N districts").
  - Clicking a point queries the rendered features to get the full basin chain.
  - Fairness stats are computed client-side from the in-memory features: seats,
    median, share within ±10%, and Loosemore–Hanby MAL.
- **Tiles** (phase 3): one PMTiles archive with one layer, all levels tiled
  together (z0–7). tippecanoe 2.79 with `--no-simplification-of-shared-nodes`
  (`--detect-shared-borders` is deprecated). Never drop or coalesce features, because that breaks
  the district rule. Expect about 0.2–0.45 GB for basins, 0.3–0.8 GB with
  rivers and context.
- **Basemap**: our own HydroRIVERS + HydroLAKES archive as the main visual. For
  labels and borders, a Protomaps planet extract to z8 with landuse removed
  (~0.1 GB), with glyphs and sprites self-hosted.
- **Hosting**: DreamHost, with `.htaccess` turning compression off for
  `.pmtiles` and for any Range request (gzip breaks Range there). App code is
  `no-cache`; versioned vendor and tile files are cached as immutable.

## Phases

0. **Kickoff** ✅: repo, 11 research notes, all primary data downloaded.
1. **Site skeleton** ✅ (dev data): map, T slider with presets and an N box,
   fixed-level mode, colour by district or by size, find-my-district search
   (GeoNames + Photon + geolocation), district card with the basin chain,
   planet stats, shareable URL hash, and the essay (`about.html`). The data is
   still a stand-in: `build_dev_data.py` writes levels 1–6 as simplified
   GeoJSON (37 MB), so multi-member units are far more common than they will be
   with the real data.
2. **Full tree + population:** GHS-POP zonal sums over all 1.03 M level-12
   leaves. Assign coastal-fringe people to the nearest leaf; handle missing
   islands (open decision below). Validate against WPP and BasinATLAS.
3. **Tiles:** basins (z0–7, zoom bands), rivers by `ORD_FLOW`, lakes, Protomaps
   context. Pilot a build and audit tile sizes, then swap the client from
   GeoJSON to PMTiles (`DATA.mode` in `config.js`).
4. **Districting v2:** merged runs of sibling basins (adjmin) as virtual tree
   nodes, a precomputed seats-per-T side-car, and Penrose tiers.
5. **Names, upstream/downstream, polish, deploy.**
6. **Later:** sub-level-12 catchments (levels 13–15, cut from HydroSHEDS flow
   directions) for megacities, needed before the slider goes past N ≈ 30,000;
   a gauge layer; a time slider (2020/2025/2030).

## Decisions

- **GitHub home:** <https://github.com/rec3141/watershed-voting>, public.
- **Hosting:** northinglab.com only, no mirrors.
- **Geocoder:** Photon for addresses, with a local GeoNames index matched first.
  No API key, no account.
- **Over-T leaves:** multi-member units for now. Our own finer catchments come
  later, needed before the slider goes past N ≈ 30,000.
- **Stack:** MapLibre GL JS 6.21.0 (ESM) and pmtiles 4.5.0 (IIFE), both
  vendored; no build step.

## Open decisions

- **HydroSHEDS license.** It is free for any use but **not an open license**
  (a WWF agreement). It requires the Exhibit B attribution text and forbids
  offering the raw basin layers as a download. Derived tiles inside the site
  are fine. Owner to confirm.
- **Missing islands (6.6 M people).** HydroBASINS leaves out Hawaiʻi,
  Mauritius, Réunion, Cape Verde, the Maldives and much of Polynesia. Either add
  synthetic island basins from a land-polygon source, or show them as "outside
  the watershed map".
- **Default balance mode.** The pure watershed cut, or merged sibling runs?
  Research recommends merged runs as the default: at N = 10,000 they cut MAL
  from 0.43 to 0.16, but the share of people in a complete watershed falls from
  71% to 40%. The site currently shows the pure cut.
- **Tile hosting.** DreamHost served 15–25 KB/s in agent tests, which is too
  slow for a few hundred MB of tiles if it holds. Check from a normal browser;
  if it's still slow, put the `.pmtiles` on a CDN or bucket (the CORS block is
  ready in `.htaccess`).
- **Gauge licenses.** GSIM is share-alike (CC BY-SA 3.0), which would carry over to any tiles
  that include it. EStreams is non-commercial, and NRFA forbids republishing. The simplest
  course is to publish only the 38.5 k openly licensed gauges that snap well.
- **Tools:** `brew install tippecanoe pmtiles` before phase 3.
- **Calibrate population to UN WPP?** Rescaling each country fixes national totals (factors
  0.87–1.19) but leaves the sources mixed. The alternative is to use raw GHS-POP and show its
  difference from WPP as a caveat.
- **Headline number:** lead with "people per district" (current) or "seats in a
  planetary assembly"?
