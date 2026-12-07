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
cd pipeline && uv sync          # Python env (geopandas, rasterio, exactextract, …)
# pipeline steps: TBD as phase 1 lands
./deploy.sh --dry-run           # preview the rsync to northinglab.com
```

## Deploy

The site is static and served from a subdirectory, so every path in `site/`
must be relative (`tiles/basins.pmtiles`, not `/tiles/...`).

| Site | Docroot |
|---|---|
| <https://northinglab.com/watershed-voting/> | `dreamhost:~/northinglab.com/watershed-voting/` |

## Data credits

Credits are filled in as sources are adopted; see `docs/research/` for full
provenance. Expected: HydroSHEDS (HydroBASINS, HydroRIVERS, HydroLAKES,
HydroATLAS), the GHSL population grid (European Commission JRC), Natural Earth,
GeoNames.
