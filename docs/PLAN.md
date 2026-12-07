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

## Data (research in progress)

| Need | Primary source | Cross-check / extra |
|---|---|---|
| Nested basins, L1–12 | HydroBASINS v1c | BasinATLAS (same polygons + 281 attributes) |
| Population | GHS-POP R2023A, 2025 epoch, 30″ (maybe 3″) | BasinATLAS (GPW v4), WorldPop, UN WPP 2024 country totals |
| River network + flow | HydroRIVERS (DIS_AV_CMS), HydroLAKES | BasinATLAS discharge, gauges (GRDC, GSIM, USGS, HYDAT) |
| Names | Natural Earth rivers/lakes/places, GeoNames | Wikidata drainage-basin items |
| Political context | Natural Earth admin 0/1 | geoBoundaries CGAZ |
| Location search | free geocoder (TBD; Photon likely) | static GeoNames index, browser geolocation |

Each source gets a note in `docs/research/<topic>.md` with provenance, license
and attribution.

## Architecture

```
pipeline/ (Python, uv)                          site/ (static, no build step)
  download → data/raw/<source>/                   index.html, js/, css/
  merge/convert → data/interim/<source>/          tiles/*.pmtiles   ← tippecanoe
  basin tree + zonal population (level 12)        data/*.json|bin   ← lookups, stats
  roll up by Pfafstetter prefix (sum children)
  district attributes, names, stats → data/out/   deploy.sh: rsync → dreamhost:~/northinglab.com/watershed-voting/
```

- **Population is computed once, at level 12, then summed up the tree.** Totals
  stay exactly consistent across levels, and we validate them against
  BasinATLAS and UN WPP country totals.
- **Tiles:** basins L1–12 (with `pop`, `parent_pop`, level, names, flow),
  rivers styled by discharge, plus coastline/countries/labels. These go in
  PMTiles files served by plain Apache over HTTP range requests (DreamHost
  supports them; to be confirmed).
- **Front end:** MapLibre GL JS + pmtiles, vendored, plain ES modules, relative
  paths only (it's served from a subdirectory), same as the other northinglab
  sites.

## Phases

0. **Kickoff (now):** repo, research, data acquisition by parallel agents.
1. **Basin tree + population:** zonal stats of GHS-POP over level 12, roll up,
   validate.
2. **Districting:** algorithm + stats. Handle level-12 basins over *T*
   (multi-member seats, or finer catchments later) and near-empty districts.
3. **Tiles:** basins, rivers, context layers; size and performance tuning.
4. **Site v1:** map, slider, find-my-district search, district card (chain,
   population, upstream/downstream, flow).
5. **Names, essay, polish, deploy** to northinglab.com/watershed-voting.
6. **Later:** sub-level-12 catchments for megacities, gauge layer, time slider,
   Penrose square-root vote weighting for upper tiers, shareable district URLs.

## Decisions

- **GitHub home:** <https://github.com/rec3141/watershed-voting>, public.
- **Hosting:** northinglab.com only, with no mirrors.

## Open decisions

- **Geocoder:** waiting on research. Google is a poor fit: its terms tie
  geocoding results to display on a Google map.
- **Headline number:** lead with "target people per district" or "seats in a
  planetary assembly"?
