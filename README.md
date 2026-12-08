# watershed-voting

What if the whole planet were redistricted by watersheds, fractally?

Every place on land sits inside a nested chain of drainage basins (Pfafstetter
coding, via HydroBASINS levels 1–12). This project gives each basin a
population and redraws representation along those lines: you descend the basin
tree until each district is under a target population. The result is published
as an explorable map at **<https://northinglab.com/watershed-voting/>**, where
you can search for your location and find your new district.

- **Plan & architecture:** [`docs/PLAN.md`](docs/PLAN.md)
- **Data-source research:** [`docs/research/`](docs/research/)
- **Pipeline** (Python, `uv`): [`pipeline/`](pipeline/), writes to `data/` (gitignored; fully reproducible)
- **Site** (static HTML/JS, MapLibre + PMTiles, no build step): [`site/`](site/)

## Quick start

```sh
cd pipeline && uv sync && cd ..   # Python env (geopandas, rasterio, exactextract, …)
./deploy.sh --dry-run             # preview the rsync to northinglab.com
```

### Dev data for the site

The site needs generated data under `site/data/` (gitignored). The raw inputs
come from the download scripts in `pipeline/scripts/`; see the matching note in
`docs/research/` for each source.

```sh
# 1. Basins (levels 1–6, simplified GeoJSON) with GHS-POP 2025 population,
#    plus rivers and borders → site/data/dev/
uv run --project pipeline python -I pipeline/scripts/build_dev_data.py \
    --ghs data/raw/ghs_pop/GHS_POP_E2025_GLOBE_R2023A_4326_30ss_V1_0.tif

# 2. Place-name search index (GeoNames, places ≥ 5,000 people)
uv run --project pipeline python -I pipeline/scripts/geonames_search_index.py \
    --cities data/raw/geonames/cities500.zip --out-dir data/interim/places \
    --admin1 data/raw/geonames/admin1CodesASCII.txt --thresholds 5000
cp data/interim/places/places-p5000.simple.tsv site/data/places.tsv
cp data/interim/places/admin1.tsv site/data/admin1.tsv

# 3. Serve locally and open http://localhost:8765
python3 -m http.server 8765 --bind 127.0.0.1 --directory site
```

The dev GeoJSON is a stand-in for the PMTiles build (phase 3). Switch with
`DATA.mode` in `site/js/config.js`.

## Deploy

The site is static and served from a subdirectory, so every path in `site/`
must be relative (`tiles/basins.pmtiles`, not `/tiles/...`).

| Site | Docroot |
|---|---|
| <https://northinglab.com/watershed-voting/> | `dreamhost:~/northinglab.com/watershed-voting/` |

## Data credits

Full provenance and license terms are in `docs/research/`. Credits are also on the site's
about page.

- **HydroSHEDS** (HydroBASINS, HydroRIVERS, HydroLAKES, BasinATLAS), © World Wildlife
  Fund, Inc. (2006–2022), used under the HydroSHEDS v1 license. This is not an open
  license: derived maps are allowed, but the raw layers are not redistributed. Lehner &
  Grill (2013), <https://www.hydrosheds.org>.
- **GHS-POP R2023A**: European Commission JRC, CC BY 4.0.
- **Natural Earth**: public domain. **GeoNames**: CC BY 4.0. **Wikidata**: CC0.
- **geoBoundaries CGAZ**: CC BY 4.0. **UN WPP 2024**: CC BY 3.0 IGO.
- Address search: **Photon** by komoot, built on © OpenStreetMap contributors (ODbL).
