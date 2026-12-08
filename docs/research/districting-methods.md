# Districting methods: from nested watersheds to a planetary legislature

Research note and algorithm spec for watershed-voting. Written 2026-12-07.

**Scope.** This note covers four things:

1. the core districting rule on the HydroBASINS Pfafstetter tree;
2. what to do where the rule breaks: megacities, empty basins, coding quirks;
3. how to turn districts into seats and fairness numbers;
4. what the pipeline must precompute so the browser can redistrict live from tile attributes alone.

**Sources.** Statements about a dataset cite that dataset's own documentation. Numbers are tagged:

* *(measured)*: from `pipeline/scripts/explore_districting.py` or the probes listed in §9.
* *(derived)*: back-of-envelope, such as land area divided by unit count.

---

## 0. Summary of recommendations

| # | Problem | Recommendation |
|---|---|---|
| 1 | Level-12 basins above T (megacities) | **Now:** treat them as multi-member units, `seats = ceil(pop/T)`. Up to N ≈ 10,000 this affects about 5% of people or fewer, with at most 7 seats per unit *(measured)*. **Phase 2,** needed before the slider goes past N ≈ 30,000: cut our own Pfafstetter sub-catchments (levels 13–15) from HydroSHEDS v1 3″ flow directions (v2 1″ in the Americas), only inside leaves that need ≥ 3 seats. These include multi-outlet coastal lumps such as Mumbai's two 7.6 M and 6.6 M units. MERIT-Basins, Hydrography90m, TDX-Hydro and HydroSHEDS v2 all lack Pfafstetter codes that extend HydroBASINS, and none of them nests inside HydroBASINS polygons. |
| 2 | Tiny and empty districts | **Merge runs of touching consecutive Pfafstetter siblings,** built by "adjmin" agglomeration and encoded as extra "virtual" tree nodes so the live rule stays the same. At N = 10,000 this cuts malapportionment (MAL) from 0.43 to 0.16 and the Gini from 0.56 to 0.23, and raises the Dauer–Kelsay minimum majority from 11% to 34%. It costs purity: the share of people living in a district that is a complete watershed falls from 71% to 40% *(measured)*. Keep the pure cut one click away. Give empty units 0 seats. Offer linear or √ vote weighting as a toggle, not the default: weighting fixes floor-vote arithmetic, not representation. |
| 3 | HydroBASINS quirks | Collapse each pass-through chain into one node with a level range `l0..l1`; this turns 3.3 M rows into ~1.4 M nodes. Detect pass-throughs by "only child", not by a trailing 0, because 0 is sometimes a tenth coastal child. Merge the antimeridian pieces that share a Pfafstetter code. Flag levels 1–3 as manual groupings. Keep coastal lumps, endorheic groups and island groups as ordinary nodes, but label them. Reassign population that falls outside every polygon to the nearest leaf. Show Antarctica as unrepresented. |
| 4 | Planetary legislature (N seats) | Put the slider on T, on a log grid. The seat total `S(T) = Σ ceil(pop_u/T)` never increases with T, so converting N to T is a table lookup. Show: share of people whose seat is within ±10% of ideal (the Venice Commission norm), max/min deviation, Loosemore–Hanby (MAL), Gini of seats per person, and the Dauer–Kelsay minimum majority. |
| 5 | Penrose weighting and tiers | Define tiers as cuts at T₀ < T₁ < T₂, which always nest. An upper-tier delegate's weight is √(population of the unit it speaks for), with the Słomczyński–Życzkowski quota. Default to 3 tiers (district, river council, continental basin) plus the planetary assembly; users can pick 1–4. |
| 6 | UI knobs | T/N slider; balance mode (pure / merged runs / presets); over-T handling (multi-member / split); apportionment (Adams = ceil / Webster); vote weights (equal / linear / Penrose); tier count; colour by deviation, purity or level. |

The spec in §8 implements all of this with:

* five numbers per feature for the live rule (`pop`, `pp`, `pm`, `l0`, `l1`) plus flags;
* zoom bands z0–z6 that each map to a deepest Pfafstetter level (4, 5, 6, 7, 8, 10, all);
* a JSON side-car of about 100 KB with seat totals and metrics at each grid value of T.

---

## 1. Background and the base rule

### Pfafstetter coding

Verdin & Verdin (1999) define the scheme:

* A basin splits into its 4 largest tributary basins (even digits 2, 4, 6, 8, numbered from the
  mouth upstream) and the 5 inter-basins between them (odd digits 1, 3, 5, 7, 9; 1 at the mouth, 9
  at the headwater).
* Appending a digit gives the next level.

Two properties matter here:

* **Consecutive digits usually touch.** Digits k and k+1 meet at a confluence on the main stem, so a
  run of consecutive siblings `j..k` is normally contiguous. *(Measured:)*
  - Greenland, levels 5–9: 98–100% of consecutive sibling pairs touch.
  - Africa, levels 4–8: 96–98.5% touch.
  - In Africa, 153 of the 163 non-touching level-7 pairs involve endorheic basins. HydroBASINS
    groups scattered inland sinks into one family by hand, and those groups are not contiguous.
  - So the pipeline must test touching geometrically before merging.
* **Suffixes are complete watersheds.** A run `j..9` is everything upstream of a point on the main
  stem. A middle run `j..k` with k < 9 is the land draining to one stretch of main stem, which is
  what an odd Pfafstetter inter-basin already is. Even digits, digit 9 and suffix runs are complete
  watersheds. Inter-basins 1, 3, 5 and 7 receive inflow from upstream.

### HydroBASINS v1c

Source: Lehner & Grill (2013) and the v1c TechDoc (2014).

* **Coverage:** levels 1–12, every continent except Antarctica.
* **Grid:** derived from the 15″ (~500 m) HydroSHEDS grid.
* **Delineation:** a sub-basin breaks out wherever two branches that each drain ≥ 100 km² meet, and
  any unit over 250 km² is force-split along its main stem.
* **Basin counts per level:** 9, 61, 291, 1,341, 4,732, 16,396, 57,645, 190,675, 508,190, 941,012,
  1,031,785 and 1,034,083 for levels 1–12 *(measured, BasinATLAS)*. At levels 1–7 these count unique
  Pfafstetter codes. The file rows number 1–2 more per level, because a Chukotka basin (Pfafstetter
  3 → 35 → 353 …) is cut by the antimeridian and stored as two features, one in the `si` file and one
  in the `ar` file.
* **Finest level:** level 12, mean 130 km². *(Measured from the regional zips, all regions except
  South America:)*
  - 99.6% of level-12 polygons are identical copies of a level-11 polygon.
  - Only 3,258 polygons are new at level 12.
  - The tree effectively bottoms out at level 11.
* **Nesting:** every level is a complete partition. Children's areas sum to the parent's area
  within 0.1%.
* **Fields used:** `HYBAS_ID`, `PFAF_ID`, `SUB_AREA`, `UP_AREA`, `COAST`, `ENDO`, `ORDER`, `NEXT_DOWN`.

### Notation

For a node v:

* `pop(v)`: population, the sum over its level-12 leaves.
* `pp(v)`: population of its parent. Level-1 nodes use world population P.
* `l0(v)..l1(v)`: the levels at which the identical polygon appears.
* `leaf(v)`: v has no children.
* **T**: the maximum population per seat.

### The base rule

At threshold T, a node v is a *unit* if either of these holds:

```
D(v,T):  pop(v) <= T  and  pp(v) > T          -- single-member district
U(v,T):  leaf(v) and pop(v) > T               -- multi-member unit, seats = ceil(pop/T)
```

**Why this is a partition.** Population never decreases going up the tree. So every leaf has
exactly one unit on its path to the root:

* the highest ancestor with `pop ≤ T`, if there is one;
* otherwise the leaf itself (as a multi-member unit).

Hence `{D} ∪ {U}` partitions the land for every T, with no other bookkeeping.

**Requirement.** The rule needs `pop(parent) = Σ pop(children)` exactly. Compute population once,
at the leaves, and sum upward. Never take separate zonal sums per level: BasinATLAS's per-level sums
already disagree with each other slightly.

**Consequences used throughout:**

* **Nesting across T.** If T₁ < T₂, every unit at T₁ lies inside exactly one unit at T₂. Multi-tier
  councils (§6) come for free.
* **Seat count never increases with T.** With `seats(u) = ceil(pop(u)/T)`, raising T can only merge
  units (because `Σ ceil ≥ ceil Σ`) and shrink each ceil. Converting N to T is therefore a bisection
  or a table lookup (§5).

---

## 2. Problem 1: level-12 basins above T

A level-12 basin covers ~130 km², and city cores reach 20,000–40,000 people/km². So one leaf can hold
millions of people, more than one seat's worth at small T.

*(Measured, GPW 2010 via BasinATLAS:)*

* Leaves with more than 1 M people: 253, holding 6% of humanity.
* Leaves with more than 100 k people: 12,322, holding 41% of humanity.
* The largest are two coastal lumps in Mumbai: 7.6 M people in 337 km² and 6.6 M in 321 km².
* Five of the eight most populous leaves are coastal lumps, which have no main stem to split along.

§9.3 shows how many people end up in multi-member units at each N.

### (a) Multi-member units

Give each such leaf `seats = ceil(pop/T)`.

* **What it is.** Adams' divisor method with divisor T. Every seat's constituency is ≤ T people, the
  same promise D makes for single-member districts.
* **Alternative.** `round(pop/T)` (Webster) is less biased toward small units (Balinski & Young 2001),
  but it breaks the "≤ T per seat" reading. Offer it as a toggle (§7).
* **For:**
  - no new data;
  - exact;
  - the client predicate is a single comparison;
  - multi-member districts are normal in practice: Ireland's 3–5-seat STV constituencies, and the
    list-PR systems of most of Europe and Latin America.
* **Against:**
  - a city shows up as one blob labelled "×37 seats";
  - a fair multi-member unit needs a proportional method inside it, which is out of scope here.

### (b) Ready-made finer catchments

**None of these datasets carries Pfafstetter codes that extend HydroBASINS below level 12, and none
nests inside HydroBASINS polygons.** Each was built from a different DEM or grid, so its divides cross
HydroBASINS boundaries. Using any of them means intersecting with the level-12 polygons and assigning
our own codes, which is the same work as option (c).

| Dataset | Built from | Units | Mean unit *(derived)* | Pfafstetter? | License | Where |
|---|---|---|---|---|---|---|
| **MERIT-Basins** v1.0 (+bugfix1) (Lin et al. 2019) | MERIT Hydro 3″ (~90 m), TauDEM, 25 km² channel threshold | ~2.94 M unit catchments, plus "coastal hillslopes" below the threshold | ≈ 45 km² | **No.** Only the *file split* follows HydroBASINS Pfafstetter level 1/2 (61 level-2 units, "with corrections"); reaches carry `COMID`/`NextDownID` | reachhydro.org: CC BY-NC-SA 4.0; Purdue RCAC mirror: CC BY-NC 4.0 / ODbL dual | <https://www.reachhydro.org/home/params/merit-basins> (Google Drive, Globus) |
| **Hydrography90m** (Amatulli et al. 2022) | MERIT Hydro 3″, GRASS `r.stream.*`, 0.05 km² threshold | 726 M sub-catchments; 1.56 M drainage basins | ≈ 0.2 km² | **No.** Sequential IDs; 116 tiles, mostly 20°×20° | CC BY-NC 4.0 | <https://hydrography.org/hydrography90m/hydrography90m_layers>; doi:10.18728/igb-fred-762.1 |
| **TDX-Hydro** (NGA with USACE ERDC and NASA, public release summer 2023; Carlson et al. 2024 preprint) | TanDEM-X 12 m DEM | ~16 M stream reaches, one catchment each | ≈ 8 km² | **None documented.** TauDEM-style `LINKNO`/`DSLINKNO`; processed and shipped in 62 pieces following HydroBASINS level 2 | US Government (NGA) release; distribution statement not verified (portal timed out) | <https://earth-info.nga.mil/> → Geosciences. A simplified copy is in GEOGLOWS v2, which drops 12 of the 62 regions. |
| **HydroSHEDS v2.0** (Lehner et al. 2022; TechDoc 2.0.0, July 2026) | TanDEM-X conditioned at 1″ (~30 m) | `BAS` beta: one sub-basin per river reach (1 km² initiation threshold) plus lumped ~1 km² coastal units | order of 1 km² | **Not yet.** `BAS` has only `HYBAS_ID`, `STRM_ID`, `UPLAND_SKM`, `UPSTREAM_ACC`; the docs call it the "predecessor (beta version) of HydroBASINS" | CC BY 4.0, with a request not to re-host whole datasets | <https://www.hydrosheds.org/hydrosheds-v2>. **As of Dec 2026 only North, Central and South America are released** (Esri press release, 9 Jul 2026; hydrosheds.org: "currently limited to the Americas"). DLR (5 Aug 2026) says the rest of the world "will be rolled out progressively", with no dates. |

A HydroBASINS v2 with levels 1–12 would *replace* v1, not extend it: new DEM, new divides, new codes.
When it ships globally, re-run this whole pipeline on it rather than grafting it below v1's level 12.

### (c) Compute our own sub-catchments, only inside over-T leaves

This is feasible and cheap.

**Flow directions.**

* HydroSHEDS v1 `DIR` at 3″ (ESRI D8 codes 1…128) covers 56°S–60°N (TechDoc v1.4 §5).
* Its license allows free commercial and non-commercial use and integration into derivative works,
  with attribution. Stand-alone redistribution is not allowed.
* In the Americas, prefer HydroSHEDS v2 `DIR` at 1″ (CC BY 4.0). It is corrected for vegetation and
  urban DEM artefacts and nudged toward OpenStreetMap waterways.

**Size of the job.**

* A 130 km² leaf is ~16,000 cells at 3″; a 500 km² coastal lump is ~60,000.
* A few thousand leaves take minutes of CPU.
* Only the 3″ tiles that contain over-T leaves are needed.

**Method, per leaf ℓ:**

1. Rasterize ℓ, plus a small buffer, onto the DIR grid.
2. Accumulate flow inside the mask. Any cell whose downstream neighbour leaves the mask becomes an
   outlet.
3. From the largest outlet, trace the main stem upstream by maximum accumulation.
4. Assign digits as in Verdin & Verdin (1999): the 4 largest tributaries joining the main stem become
   2, 4, 6, 8 (numbered from the outlet up); the stretches between them become 1, 3, 5, 7, 9.
5. Label cells, polygonize (`rasterio.features.shapes`), and clip to ℓ so nesting is exact.
6. Recurse on any child with pop > T_floor and area > ~2 km², down to level 15 at most.
7. Population: zonal sums of GHS-POP at 3″, rescaled so the children add up exactly to the leaf's
   total.

pysheds can do steps 2–5 (its default `dirmap` already matches the ESRI D8 encoding), and so can
WhiteboxTools (`D8FlowAccumulation`, `Subbasins`). A ~150-line numpy labeller (topological sort plus
label propagation) is simpler to ship than either.

**Caveats.**

* **Boundary leaks.** 15″ and 3″ divides disagree. Assign each leaked fragment to the child it shares
  the longest edge with.
* **Cities are hydrologically nominal.** SRTM radar sees rooftops, storm drains override topography,
  and v1 has no urban correction. Flat deltas (Dhaka, Kolkata, Shanghai, Bangkok) produce arbitrary
  flow paths.
* **No 3″ data north of 60°N** (Helsinki, Reykjavík, Anchorage). Stay multi-member there.
* **Coastal lumps have no main stem.** Split one into its individual coastal catchments (one per
  outlet), then group them along the coast by running population.
* **No tributaries at all.** Split the main stem into equal-population stretches. HydroBASINS does
  the same for oversized units: "introducing break points along their main stem rivers" (TechDoc
  §2.1).

**How it plugs in.** New nodes take levels 13, 14, 15 and append Pfafstetter digits to the parent's
code. They fit the same `pop`/`pp` scheme unchanged: the old leaf simply becomes an internal node.

### Recommendation

* Ship (a) first, with the slider capped near N ≈ 10,000–30,000. The share of people in
  multi-member units is 6–15% at N = 30,000 and 23–40% at N = 100,000, with units of up to 74 seats
  (§9.3).
* Add (c) as phase 2, run only on leaves with `ceil(pop/T_min) ≥ 3`, where T_min is the slider's
  smallest T. Treat multi-outlet coastal lumps as a first-class case, not an edge case. Fall back to
  (a) wherever (c) cannot run.
* Do not adopt (b) as a base layer.
* If ready-made polygons are ever preferred, TDX-Hydro is the strongest candidate: 12 m source,
  US-government release, ~8 km² units. MERIT-Basins is only ~3× finer than level 12 and
  non-commercial.

---

## 3. Problem 2: tiny and empty districts

Under the base rule a district can be arbitrarily small. Examples:

* a 2,000-person inter-basin whose sibling tributary just crossed T;
* a parent slightly above T that splits into nine children averaging T/9;
* a desert or ice basin with nobody in it.

*(Measured, §9.3)* At every N from 435 to 100,000, the pure cut leaves:

* 14–19% of units with less than a tenth of the ideal population per seat;
* only ~6% of people in a seat within ±10% of the ideal;
* a minimum majority of ~11% of humanity.

To reach N seats, T has to sit at 3–5× the ideal.

### A. Merge runs of consecutive siblings

Within a family whose parent is above T, join adjacent small siblings into runs `j..k`, each run
`≤ T`.

* **Hydrologically legitimate.** A run of touching siblings is contiguous, and it drains to one
  stretch of main stem: the same kind of object as a Pfafstetter inter-basin. Suffix runs are
  complete watersheds.
* **Precedent.** The EU Water Framework Directive 2000/60/EC, Art. 3(1): "small river basins may be
  combined with larger river basins or joined with neighbouring small basins to form individual
  river basin districts".

**Making merges live without new client logic.**

1. Re-nest each sibling family as a binary tree whose internal nodes are runs.
2. Add each run as a virtual node with its own `pop`.
3. Point each child's merged-mode parent population `pm` at its new parent.

The unchanged `pop ≤ T < parent` predicate then merges siblings automatically whenever their run fits
under T.

Two ways to build the binary tree:

* **suffix:** `{1, {2, {3, … {8, 9}}}}`. Every virtual node is a complete watershed, so purity is
  kept. But it can only merge from the headwater down, so small units near the mouth stay small.
  *(Measured:)* MAL improves only from 0.43 to 0.39–0.41 at N = 1,000–10,000.
* **adjmin:** repeatedly join the *touching* adjacent pair with the smallest combined population.
  This is agglomerative clustering under a contiguity constraint (Murtagh 1985), and middle runs are
  inter-basins rather than complete watersheds. *(Measured:)* MAL drops to 0.16–0.17, Gini to
  ~0.23, and tiny units from ~17% to ~4%. T falls to ~1.7× the ideal, and 78–81% of people sit within
  ±50%. Yet still only ~20% sit within ±10%: watershed units are too lumpy for the Venice norm
  without weighting or optimized presets.

**Cost.** At most m − 2 virtual polygons per family of m children, each a dissolve of its members,
shipped at the children's zoom band.

**Exact optimum.** A DP over the 9 digits that minimises squared deviation gives better runs still.
But its runs depend on T, so they cannot be encoded as one `pm` per node. Use it only for the
precomputed presets (§8.6).

### B. Keep them and weight votes

Each representative's floor vote counts `w ∝ pop` (linear) or `w ∝ √pop` (Penrose, §6).

**What weighting fixes:** floor-vote arithmetic. In a large assembly with no dominant member,
Banzhaf power converges to weight share (the Penrose limit theorem; Lindner & Machover 2004).

**What it does not fix:**

* **Small bodies.** In a council of 2–10 members (a typical Pfafstetter family), weight is not power.
  Banzhaf's (1965) analysis of Nassau County found three of six supervisors with zero power despite
  non-zero weight.
* **Representation.** A member for 2,000 people and a member for 2,000,000 get the same casework,
  floor time and committee seats.
* **Legitimacy.** New York courts accepted weighted county boards only when weights were set from
  Banzhaf power (Iannucci v. Board of Supervisors, N.Y. 1967). The US Supreme Court struck down New
  York City's Board of Estimate, where borough members cast equal votes for unequal populations, and
  judged it by population deviation rather than power indices (Board of Estimate v. Morris, 1989).

### C. Keep them, over-represented on purpose

This is defensible for remote or island communities, as long as the exceptions stay bounded:

* The Venice Commission's 10% deviation norm stretches to 15% for "sparsely populated administrative
  entities" and concentrated minorities.
* UK law exempts Orkney & Shetland and Na h-Eileanan an Iar from its ±5% rule as "protected
  constituencies" (Parliamentary Constituencies Act 1986, Sch. 2, as amended in 2011 and 2020).
* Nunavut has a riding of roughly a third of the Canadian average.

The raw cut's over-representation is unbounded. Greenland is its own level-1 unit (56 k people). Its
parent is the whole world, so it is a one-seat district at every T above 56 k. At N = 1,000 that seat
represents about 1/120 of the ideal population. Siberia (38 M) is likewise a single seat at N = 435,
and Arctic North America (1.0 M) stays a single seat up to N ≈ 30,000 *(measured)*.

### Empty units

Units with pop = 0 get 0 seats under `ceil`. Draw them as unrepresented "commons" rather than merging
them: merging an empty unit changes nobody's representation.

### Recommendation

* **Default view:** merged runs (adjmin). At N = 10,000 it cuts MAL from 0.43 to 0.16 and the Gini
  from 0.56 to 0.23, at the cost of the complete-watershed share falling from 71% to 40% of people.
* **One click away:** the pure cut, labelled as the "hydrologically pure" view.
* **Not worth shipping as a third mode:** suffix. It keeps purity but recovers only a sliver of the
  balance.
* **Toggles:** vote weighting, and a "protect islands / sparse units" exemption.
* **Always visible:** the metrics, so the trade-off can be seen.

---

## 4. Problem 3: HydroBASINS quirks

### Levels 1–3 are manual groupings (TechDoc §2.2)

* Level 1 has 9 "continents": 1 Africa, 2 Europe, 3 Siberia, 4 Asia, 5 Australia, 6 South America,
  7 North America, 8 Arctic North America, 9 Greenland.
* Levels 2–3 group islands (New Zealand is part of Australia at level 1 and breaks out at level 2) and
  lump endorheic basins.
* Standard Pfafstetter coding starts at level 4.

**Consequences.** At levels 1–3, consecutive digits need not touch, the units are not watersheds,
and populations are wildly uneven (§9).

**Handling.**

* Flag `manual = (l0 ≤ 3)`.
* Never build virtual runs inside families at levels ≤ 3.
* Use level 1–2 units as "continental" tiers only together with √ weights.

### Pass-through basins

**What they are.** When a small basin skips a subdivision, the identical polygon reappears at the
next level. Its area and the 6-digit core of `HYBAS_ID` are unchanged, and from level 4 on the code
gains a trailing 0.

**How common.** *(Measured, all regions except South America:)*

* 3.29 M level×basin rows hold only 1.20 M distinct polygons.
* The pass-through share rises from ~12% at level 4 to ~33% at level 10, 86% at level 11 and 99.6% at
  level 12.
* In Greenland, 94–100% of pass-throughs keep area and ID exactly (100% from level 7 down).

**The trailing 0 is overloaded.** Some coastal families have a tenth child `0` alongside 1–9, for
example Greenland 9115 → 91150…91159 *(measured)*. Detect pass-throughs as "the parent's only child",
as `hydrobasins_tree.py` already does, not by the digit.

**Handling.**

* Collapse each chain into one node with level range `l0..l1`.
* Its `pp` is the population of the real parent at level `l0 − 1`.
* Without collapsing, the rule still works: a copy's `pp` equals its own `pop`, so the copy is never
  selected. But tiles would carry up to 12 copies of a polygon, and the zoom-frontier rule (§8.4)
  would become ambiguous.

### Coastal lumps (`COAST = 1`, `ORDER = 0`)

* They group small coastal catchments that lie between larger rivers. Each is capped at 500 km²
  (700 km² north of 60°N), includes near-shore islets, and has many outlets (TechDoc §2.2).
* They work as districts (coastal strip communities), but they are neither single watersheds nor
  splittable along a main stem.
* Label them, and split them as in §2(c).

### Endorheic basins (`ENDO = 1` part, `ENDO = 2` sink)

* They are seeded and grouped by hand.
* Small sinks get "virtual" `NEXT_DOWN` links to the enclosing river (`ENDO = 2` with
  `NEXT_DOWN > 0`). This affects routing, not nesting.
* The one real effect is that endorheic sibling groups are often non-contiguous (see §1). The
  touching test before merging handles that.
* Count sinks as complete watersheds in the purity flag.

### Islands

* Island groups at levels 1–3, and coastal lumps that include islets, produce multipart units. This
  is acceptable, since real constituencies do the same; flag them.
* Islands too small for the 15″ land mask are missing, and coastlines differ between HydroSHEDS and
  GHS-POP. Population in those places falls outside every polygon.
* **Reassign each unmatched population pixel to the nearest leaf** so the world total is conserved.
  Report the reassigned amount by country.

### Antimeridian pieces

At levels 1–7, a Chukotka basin (Pfafstetter 3, 35, 353, …, 3530200) is stored twice: one feature in
the `si` file and one in the `ar` file, with different `HYBAS_ID`s and the same `PFAF_ID`. Merge
the two pieces into one multipart node. That is why §8.2 keys nodes on `(l0, PFAF_ID)` rather than on
`HYBAS_ID`. `hydrobasins_tree.py` already flags them (`pfaf_n_pieces = 2`).

### Antarctica

Not covered by HydroBASINS. GHS-POP has essentially no resident population there. Show it as
unrepresented, with a note.

### North of 60°N

HydroSHEDS uses HYDRO1k there (TechDoc §2), so boundaries are coarser. Few people are affected, but
Helsinki and Reykjavík are above the line, and §2(c) refinement is not available there.

---

## 5. Problem 4: a planetary legislature with N seats

### From N to T

* `S(T) = Σ_units ceil(pop_u/T)` is a non-increasing step function (§1).
* The pipeline evaluates it on a log grid of T for each balance mode, for example 10 steps per decade
  from 10³ to 10⁹ (61 values), and ships the table.
* The slider moves over T but is labelled with N.
* Exact N is not always reachable, because S can jump by several seats when a family splits. Choose
  the grid value whose S is closest to N.

Reference values, with P = 8.23 × 10⁹ (UN WPP 2024 for mid-2025):

| N | Ideal population per seat (P/N) |
|---|---|
| 435 | 18.9 M |
| 1,000 | 8.2 M |
| 10,000 | 823 k |
| 100,000 | 82 k |

T itself is larger than P/N, because most units sit well below T. *(Measured, §9.3:)* T ≈ 3–5 × P/N
for the pure cut and ≈ 1.5–1.7 × P/N with adjmin runs. The UI should show T and P/N side by side.

When an exact N matters (presets), keep the units from the cut at T and re-apportion seats with a
divisor D ≠ T. Use Webster, the unbiased divisor method (Balinski & Young 2001), with a minimum of one
seat per non-empty unit.

### Metrics to show

Notation: `p_u` is a unit's population, `s_u` its seats, P and S the totals, and `q = P/S` the ideal
population per seat.

| Metric | Formula | Why show it |
|---|---|---|
| **Share within ±10%** (and ±5%) | Σ p_u over units with \|p_u/s_u − q\| ≤ 0.1q, divided by P | The most legible number. The Venice Commission *Code of Good Practice in Electoral Matters* (CDL-AD(2002)023rev, I.2.2) says the deviation should not exceed 10%, and never 15% outside special circumstances. The UK uses ±5% (Parliamentary Constituencies Act 1986, Sch. 2, as amended). |
| **Max/min deviation; overall range** | extremes of `(p_u/s_u)/q − 1` | The US yardstick: about 10% overall range for state legislatures (Brown v. Thomson 1983), near zero for Congress (Karcher v. Daggett 1983). |
| **Loosemore–Hanby / MAL** | `½ Σ \|s_u/S − p_u/P\|` | Loosemore & Hanby (1971) applied to seats vs population is Samuels & Snyder's (2001) malapportionment index. It reads as "share of seats in the wrong place" and is comparable across N. |
| **Gini of representation** | Gini of seats per person across people: Lorenz curve of seat share against population share, sorted by `s_u/p_u` | A familiar 0–1 inequality scale. |
| **Dauer–Kelsay minimum majority** | Smallest population share whose units hold more than S/2 seats | Dauer & Kelsay (1955). Reads as "x% of humanity could elect a majority"; 50% is ideal. |

When vote weighting is on, compute the metrics on weights instead of seats. Under linear weighting MAL
is zero by construction, which is exactly why §3's representation caveats matter.

---

## 6. Problem 5: Penrose √-weighting and how many tiers

### The square-root law

Penrose (1946): in a constituency of n independent voters, the chance that one voter decides the
outcome is about √(2/(πn)). For every citizen's indirect influence to be equal, a delegate's power
in the upper council must therefore grow like √n.

Banzhaf power tracks weight only approximately. The "Jagiellonian compromise" (Słomczyński &
Życzkowski 2006) closes the gap: it takes weights `w_i = √n_i` and quota
`q* = ½(1 + √(Σ n_i) / Σ √n_i)`, which makes power nearly proportional to weight.

### Multi-tier councils

Because cuts at increasing T nest (§1), tiers can be defined as cuts at `T₀ < T₁ < T₂ …`. Each tier-k
council consists of the tier-(k−1) units inside it.

* **Weights.** Each member weighs √pop of the unit it speaks for. For multi-member units, each seat
  weighs √(pop/seats).
* **Quota.** Use q* for every council.
* **Fairness composes.** Equalization holds tier by tier, so the number of tiers does not change
  fairness under the model.
* **Upper tiers need not be equal-population.** √ weights absorb imbalance, so upper tiers can be
  *fixed hydrological levels*. District d's tier-k unit is then its ancestor at level L_k, or d itself
  if d is no deeper than L_k. This gives recognisable "river councils" (level 3–5 basins are named
  rivers) and "continental basins" (levels 1–2) with no balancing at all.

### Caveats for the UI

* **Voters are not coin flips.** Real votes are correlated, so decisiveness falls off closer to 1/n,
  which argues for linear weights (Gelman, Katz & Bafumi 2004). Partial correlation puts the right
  weights between √ and linear (Kirsch 2007).
* **Small councils.** A council of 2–10 members, typical for Pfafstetter families, is far from the
  large-council limit.
  - Compute exact Banzhaf power; generating functions make this trivial at this size.
  - If needed, solve the inverse power-index problem for the weights (Kurz 2012).

### How many tiers

**Default:** 3 tiers plus the planet: district (T₀ from the slider) → river council → continental
basin → planetary assembly.

Two ways to place the upper tiers:

* **Population rule:** `T_k = T₀·b^k`, with `b = (P/T₀)^(1/(k_max+1))`, which gives every tier a
  similar branching factor. For example, b ≈ 10 at N = 1,000 and b ≈ 22 at N = 10,000.
* **Hydrological rule:** levels 4 and 2.

Advanced users can choose 1–4 tiers and either rule. Going beyond 4 mostly adds councils of one,
because the tree is only ~11 effective levels deep and full of pass-throughs.

---

## 7. Problem 6: knobs between equal population and hydrological purity

| Knob | Values | Effect |
|---|---|---|
| Seats / T | log slider over 61 grid steps; shows both N and T | everything |
| Balance mode | **pure cut** · **merged runs** (default) · **balanced presets** | Pure: every district is a HydroBASINS polygon. Runs: adds main-stem-stretch merges. Presets: offline optimum for N ∈ {435, 1000, 3000, 10000, 30000}. |
| Over-T handling | multi-member · split (phase 2, where sub-catchments exist) | how megacities are drawn and seated |
| Apportionment in multi-member units | Adams `ceil` (default; "≤ T per seat") · Webster `round` | small-unit bias |
| Vote weights | equal · linear · Penrose √ | floor arithmetic only (see §3 caveats) |
| Protected units | none · islands · islands + density < x/km² | allows bounded over-representation |
| Tiers | 1–4, population or hydrological rule | council outlines and the weights panel |
| Colour by | district (categorical) · deviation from ideal (diverging) · purity (complete / inter-basin / coastal lump / merged run / multi-member) · level | makes the trade-off visible |

Always on screen: N, T, the five metrics of §5, and the purity score (share of people living in a
district that is a complete watershed).

---

## 8. Algorithm spec

### 8.1 Inputs

* `data/interim/hydrobasins/hybas_lev01..12.parquet` (geometry and attributes) and `tree.parquet`
  (columns `level, HYBAS_ID, PFAF_ID, parent_HYBAS_ID, n_children, is_passthrough, first_level,
  first_HYBAS_ID, SUB_AREA, UP_AREA, COAST, ENDO`), produced by `merge_hydrobasins.py` and
  `hydrobasins_tree.py`.
* GHS-POP 2025 at 30″, plus 3″ for phase-2 splits.
* Phase 2 only: HydroSHEDS 3″ `DIR` tiles covering over-T leaves (1″ v2 in the Americas).

### 8.2 Pipeline

```text
# ---- Stage 1: collapsed tree -----------------------------------------------------------------
node := group tree.parquet rows by (first_level, PFAF_ID at first_level)
                                                          # one node per pass-through chain; also merges the
                                                          # two antimeridian pieces (pfaf_n_pieces = 2)
  l0 := min(level); l1 := max(level)
  pf := PFAF_ID at l0; digit := pf mod 10
  parent := node containing the level-(l0-1) basin with PFAF_ID = pf div 10          (none if l0 = 1)
  leaf := (l1 = 12)                                       # every chain reaches 12; Stage 3 may extend
  manual := (l0 <= 3); coast := COAST; endo := ENDO
  complete := (UP_AREA <= 1.001 * SUB_AREA) or ENDO = 2 or COAST = 1      (attributes at l0)
assert every non-leaf node has >= 2 children
nid := depth-first order by pf (children by digit 0..9); ne := nid + subtree size
                                                          # nested set: u contains v <=> nid_u <= nid_v < ne_u
# ---- Stage 2: population, exactly additive ---------------------------------------------------
pop(leaf) := round(exactextract weighted sum of GHS-POP over the leaf polygon)
for each GHS-POP pixel with pop > 0 outside every leaf:
    add it to the nearest leaf; log the amount by country
pop(v) := sum of pop(children)                            # post-order; never per-level zonal sums
P := sum of pop over level-1 nodes
pp(v) := pop(parent(v)), or P when l0 = 1
assert pop(parent) >= pop(child) on every edge
# ---- Stage 3 (phase 2): refinement below level 12 -------------------------------------------
for each leaf v with ceil(pop(v)/T_min) >= 3 and DIR coverage:
    kids := pfafstetter_split(v, DIR, ghs_pop_3s)        # §2(c); digits appended; level l1 + 1
    if kids is empty: continue                           # v stays multi-member
    leaf(v) := false; add kids (l0 = l1 = 13, leaf = true); recurse while pop > T_floor and depth < 15
recompute nid/ne, pop, pp on the touched subtrees
# ---- Stage 4: merge augmentation (virtual run nodes) -----------------------------------------
pm(v) := pp(v) for every real node v
for each family (parent p with not manual(p); children c_1..c_m by digit, digit 0 excluded) with m >= 3:
    touch(i, i+1) := geometry(c_i) intersects geometry(c_{i+1})    # false for scattered endorheic groups
    for each maximal segment of touching consecutive children:
        B := run_tree(segment, mode = adjmin | suffix)  # binary; internal nodes are runs
        for each internal run r of B, excluding a run that equals the whole family:
            add virtual node r:
                pop = sum pop(members); pm = pop(parent of r in B) or pop(p); pp = 0
                geometry = union(members); l0 = l1 = level of members; virtual = true
                complete = complete(p) and r ends at the family's highest digit
        for each child c in the segment: pm(c) := pop(parent of c in B) or pop(p)
# pp = 0 means a virtual node is never selected in pure mode; merged mode uses pm (falling back to pp).
# ---- Stage 5: grid seat counts for low-zoom features -----------------------------------------
grid T_k := 10^(3 + k/10), k = 0..60
for nodes with l0 <= 7 (z0–z3 features), for each mode:
    seats_k(v) := ceil(pop(v)/T_k) if pop(v) <= T_k or leaf(v), else sum over children (in that mode's tree) of seats_k
    store s00..s60 (pure) and m00..m60 (merged), only where they differ from ceil(pop(v)/T_k)
# ---- Stage 6: global side-car ----------------------------------------------------------------
for mode in {pure, merged}, for k in grid:
    units := {v : D(v,T_k) or U(v,T_k)}; seats(u) := ceil(pop(u)/T_k)
    record S, #units, #multi-member, #empty, max seats, share within ±5% / ±10%, min/max deviation,
           MAL, Gini, Dauer–Kelsay, purity share
write site/data/districting.json                         # ~100 KB
# ---- Stage 7: geometry and tiles -------------------------------------------------------------
geometry(v) := HydroBASINS polygon at level l0 (real) | union of members (virtual) | split polygon (Stage 3)
minzoom(v)  := ZBAND[l0]                                  # §8.4
write GeoJSONSeq with per-feature "tippecanoe": {"minzoom": minzoom(v)}
tippecanoe -o basins.pmtiles -l basins -Z0 -z7 --no-simplification-of-shared-nodes --no-tiny-polygon-reduction \
           --no-feature-limit --no-tile-size-limit          # never drop features from this layer
```

### 8.3 Feature properties (layer `basins`)

| Property | Type | Meaning |
|---|---|---|
| `nid`, `ne` | int | Nested-set range. Used for containment tests, chain highlighting on click, and council membership. |
| `pop` | int | Population. |
| `pp` | int | Parent population in the pure tree; 0 on virtual nodes. |
| `pm` | int | Parent population in the merged tree. Omitted when equal to `pp`. |
| `l0`, `l1` | uint8 | Level range. Leaves have `l1 = 12` (13–15 after refinement). |
| `f` | uint8 bit flags | 1 leaf · 2 virtual · 4 manual (levels 1–3) · 8 coastal lump · 16 endorheic · 32 complete watershed · 64 multipart/island |
| `pf` | string | Pfafstetter code at `l0`, for labels and URLs. |
| `s00…`, `m00…` | uint16 | Grid seat counts. Only on z0–z3 features, and only where they differ from `ceil(pop/T)`. |

### 8.4 Zoom bands and the frontier rule

A tile at zoom z contains every node with `l0 ≤ Lz(z)`.

Bands are sized so polygons are at least ~4 px wide. Measured mean areas give widths of about 313,
166, 90, 48, 26, 16, 12 and 11 km for levels 4–10 and 12.

| z | 0 | 1 | 2 | 3 | 4 | 5 | 6+ |
|---|---|---|---|---|---|---|---|
| Lz, deepest level in the tile | 4 | 5 | 6 | 7 | 8 | 10 | all (12; 13–15 after refinement) |

Each position draws exactly one feature:

```
P(v)       := (mode = merged and has(pm)) ? pm : pp
D(v,T)     := pop <= T and P(v) > T                                   # district
U(v,T)     := leaf and pop > T                                        # multi-member unit, ceil(pop/T) seats
F(v,T,Lz)  := not leaf and not virtual and pop > T and l0 <= Lz <= l1 # frontier: "subdivided, zoom in"
```

**Proof sketch.**

1. On a leaf's root path, the unit node u is unique (§1).
2. If `l0(u) ≤ Lz`, u is in the tile, so D or U fires.
3. Otherwise, let f be the deepest real node in the tile on that path. Then f is a proper ancestor of
   u with `l0(f) ≤ Lz ≤ l1(f)`.
4. Every ancestor of u has `pop > T`, including the virtual run nodes in merged mode, so F fires for f.
5. Nothing else fires: ancestors of f have `l1 < Lz`, and descendants of u are not units.

**What an F feature shows:** `≥ ceil(pop/T)` seats in general, or exactly `s_k`/`m_k` on z0–z3. At
z ≥ 6 every node is present, so F never fires.

### 8.5 Client (MapLibre GL JS ≥ 5.6)

* **State.** Keep `T`, `mode`, `T1`, `T2` and the grid index `k` in the style's global state:
  read with `["global-state", "T"]`, update with `map.setGlobalStateProperty`.
* **Predicates in paint properties.** Put D, U and F in `fill-opacity`, `fill-color` and
  `line-opacity`, not in `filter`. GL JS reloads the source when a global-state key used in a filter
  or layout property changes; a key used only in paint properties just triggers a repaint. That keeps
  slider drags cheap.
* **Layers.**
  - One fill layer per zoom band (set with minzoom/maxzoom), with `Lz` written in as a literal.
  - Tier boundaries: extra line layers on the same source evaluating `D(v, T1)` and `D(v, T2)`,
    drawn thicker. Nesting guarantees they coincide with district edges.
* **Labels.** `text-field` is a layout property, so update labels on slider release, not on every
  move.
* **Side-car.** `districting.json` drives the metrics panel, the N↔T label and the presets.
* **Click.** Use `nid`/`ne` to highlight the chain district ⊂ river council ⊂ continental basin, and
  to show √ or linear weights.

### 8.6 Balanced presets (offline only)

For N ∈ {435, 1000, 3000, 10000, 30000}, solve each family by dynamic programming.

* **Per child, choose one of:** recurse into it; make it a district; or merge it into a run of
  touching consecutive siblings.
* **Objective:** minimise `Σ (p/q − 1)²`, subject to every district ≤ (1+ε)·q.
* **Hitting N:** add a per-district penalty and bisect it until the total is N.

This is the hierarchical analogue of Kundu & Misra's (1977) linear-time tree partitioning.

**Storage:**

* a district id per node (`d435`, …) for colour;
* a boundary bitmask on a shared-edge line layer (bit i set means the edge separates two districts in
  preset i).

Presets show how close watershed-respecting districts can get to equal population. They are not live.

---

## 9. Quantitative checks

### Probes

* **Greenland** (throwaway scripts, not kept):
  - pass-through identity;
  - sibling digit sets;
  - area nesting;
  - consecutive-sibling touching.
* **Africa:** consecutive-sibling touching, and why pairs fail to touch.
* **All regions except South America:** basin and pass-through counts per level, read straight from
  the zips.
* **Population:** `pipeline/scripts/explore_districting.py` on BasinATLAS v1.0. Its population field
  `pop_ct_ssu` is GPW v4 for 2010, in thousands (Catalog: "count (thousands)"); the script multiplies
  by 1,000 and rounds leaves to whole people. That is not GHS-POP 2025, but the *shape* of the
  distributions should carry over.
  - Reproduce with: `uv run --project pipeline python -I pipeline/scripts/explore_districting.py
    data/raw/basinatlas/BasinATLAS_Data_v10.gdb.zip` (~100 s).

### 9.1 Tree structure

| Level | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Basins (unique codes) | 9 | 61 | 291 | 1,341 | 4,732 | 16,396 | 57,645 | 190,675 | 508,190 | 941,012 | 1,031,785 | 1,034,083 |
| Pass-through share (excl. South America) | – | 4% | 1% | 12% | 19% | 20% | 19% | 21% | 26% | 33% | 86% | 99.6% |
| Median population | 400 M | 39 M | 3.2 M | 461 k | 82 k | 20 k | 4.3 k | 1.0 k | 378 | 243 | 224 | 224 |
| Empty basins | 0% | 0% | 4.5% | 4.8% | 6.3% | 7.8% | 11% | 13% | 14% | 14% | 14% | 14% |

* **Distinct polygons after collapsing pass-throughs:** 1.20 M out of 3.29 M level×basin rows,
  excluding South America. Globally, expect ~1.4 M.
* **Level-1 populations:** Asia 3.50 bn, Africa 1.04 bn, Europe (with the Middle East) 1.03 bn,
  North America 541 M, South America 400 M, Australia/Oceania 378 M, Siberia 38 M, Arctic North
  America 1.0 M, Greenland 57 k. That is a 62,000:1 spread among nine "continents".
* **Consecutive Pfafstetter siblings touch** in 98–100% of pairs (Greenland, levels 5–9) and 96–98.5%
  (Africa, levels 4–8). In Africa at level 7, 153 of the 163 failures involve endorheic basins.
* **The digit 0 is not always a pass-through:** in some coastal families it is a tenth child
  (Greenland 9115 → 91150…91159).

### 9.2 Level-12 leaves above T

| T | Leaves above T | Share of people in them | Seats if multi-member | Coastal lumps among them |
|---|---|---|---|---|
| 100 k | 12,322 | 41% | 35,986 | 9% (12% of their people) |
| 250 k | 2,597 | 20% | 7,254 | 14% (17%) |
| 1 M | 253 | 6.2% | 584 | 19% (24%) |
| 2.5 M | 34 | 1.6% | 71 | – |
| 10 M | 0 | 0 | 0 | – |

Most populous leaves (GPW 2010):

| Place | People | Area | Coastal lump? |
|---|---|---|---|
| Mumbai | 7.57 M | 337 km² | yes |
| Mumbai | 6.61 M | 321 km² | yes |
| Lima | 3.97 M | 430 km² | yes |
| Delhi | 3.91 M | 241 km² | |
| Guangzhou | 3.79 M | 151 km² | |
| Cairo | 3.64 M | 110 km² | |
| Istanbul | 3.48 M | 184 km² | yes |
| Hong Kong / Shenzhen | 3.43 M | 345 km² | yes |

Coastal lumps are 2.6% of leaves but hold 7.6% of all people.

### 9.3 The cut, three ways

Settings: seats = `ceil(pop/T)`. T is bisected to give ≈ N seats. "±10%" and "±50%" are shares of
people whose population per seat is within that band of q = P/N. "Tiny" is the share of units below
0.1q. "Complete" is the share of people living in a district that is a complete watershed. "Multi" is
the share of people in multi-member units, with the largest unit's seat count in brackets.

| N | Mode | T | T/q | ±10% | ±50% | MAL | Gini | Dauer–Kelsay | Tiny | Complete | Multi (max seats) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 435 | pure | 76.3 M | 4.8 | 5.5% | 28% | 0.44 | 0.58 | 10% | 19% | 89% | 0 |
| | suffix | 45.7 M | 2.9 | 5.7% | 26% | 0.39 | 0.50 | 12% | 16% | 88% | 0 |
| | adjmin | 27.1 M | 1.7 | 18% | 78% | 0.18 | 0.24 | 33% | 5% | 54% | 0 |
| 1,000 | pure | 34.6 M | 5.0 | 6.1% | 28% | 0.43 | 0.56 | 11% | 17% | 84% | 0 |
| | suffix | 20.8 M | 3.0 | 5.8% | 25% | 0.41 | 0.53 | 11% | 18% | 84% | 0 |
| | adjmin | 11.8 M | 1.7 | 20% | 78% | 0.17 | 0.24 | 33% | 4% | 47% | 0 |
| 10,000 | pure | 3.32 M | 4.8 | 5.3% | 27% | 0.43 | 0.56 | 11% | 16% | 71% | 0.6% (3) |
| | suffix | 2.00 M | 2.9 | 5.2% | 27% | 0.39 | 0.50 | 12% | 17% | 70% | 2.4% (4) |
| | adjmin | 1.15 M | 1.7 | 19% | 81% | 0.16 | 0.23 | 34% | 3% | 40% | 5.3% (7) |
| 30,000 | pure | 1.01 M | 4.4 | 6.2% | 29% | 0.41 | 0.54 | 12% | 15% | 65% | 6.1% (8) |
| | suffix | 607 k | 2.6 | 6.1% | 30% | 0.36 | 0.47 | 15% | 14% | 62% | 9.9% (13) |
| | adjmin | 371 k | 1.6 | 20% | 85% | 0.16 | 0.22 | 35% | 3% | 38% | 14.5% (21) |
| 100,000 | pure | 215 k | 3.1 | 5.9% | 29% | 0.37 | 0.49 | 14% | 14% | 54% | 23% (36) |
| | suffix | 144 k | 2.1 | 7.7% | 41% | 0.29 | 0.38 | 21% | 12% | 52% | 32% (53) |
| | adjmin | 104 k | 1.5 | 21% | 98% | 0.14 | 0.20 | 36% | 3% | 38% | 40% (74) |

**Reading the table.**

1. **The pure cut is badly malapportioned at every scale.**
   - Only ~6% of people sit in a seat within ±10% of the ideal.
   - ~40% of seats are "in the wrong place" (MAL ≈ 0.4).
   - Districts holding ~11% of humanity could command a majority.
   - The pattern barely changes with N: it is structural, coming from 9-way Pfafstetter splits.
2. **suffix runs keep purity but buy little balance.**
3. **adjmin runs** cut MAL by about 60%, halve the Gini, triple the Dauer–Kelsay minimum majority,
   and nearly eliminate tiny units. In exchange, about half of the people who lived in complete
   watersheds now live in main-stem stretches.
   - ±10% stays near 20%, so the Venice norm is out of reach for watershed units alone.
   - ±50% at N = 100,000 is inflated by multi-member units: `ceil` keeps their per-seat population in
     (T/2, T].
4. **Multi-member units** are negligible up to N ≈ 10,000, noticeable at 30,000, and dominant at
   100,000. That is the case for capping the v1 slider and for phase-2 refinement.

**Caveats.**

* The exploration let adjmin merge across non-touching endorheic pairs (~2–4% of pairs) and inside
  manual families at levels 2–3, so its numbers are slightly optimistic.
* GPW 2010 is not GHS-POP 2025.

---

## 10. Blockers and open questions

1. **Population inputs.** Every §9 population number comes from BasinATLAS (GPW v4, 2010). Re-run on
   GHS-POP 2025 once zonal statistics exist, and measure the orphan population (outside all polygons)
   by country.
2. **HydroSHEDS 3″ DIR is not downloaded.** Phase 2 needs the 3″ DIR tiles around over-T leaves.
   HydroSHEDS v2 covers only the Americas as of Dec 2026; revisit when Eurasia and Africa ship.
3. **TDX-Hydro's license wording is unverified** because the NGA portal timed out. It is presumed to
   be a US-government public release.
4. **Tile budget.** Virtual nodes and z0–z3 grid attributes need a tippecanoe dry run. Expect about
   1.4 M collapsed polygons plus up to ~1 virtual per real node in multi-child families.
5. **Decisions still open:**
   - whether the DP presets (§8.6) are worth an extra layer (the expected gain over adjmin is
     unmeasured);
   - the slider's upper N, about 30,000 until phase 2 exists.

   The merge flavour is settled by §9.3: adjmin, with the pure cut as the alternative.

---

## References

* Amatulli, G. et al. (2022). Hydrography90m: a new high-resolution global hydrographic dataset. *Earth Syst. Sci. Data* 14, 4525–4550. doi:10.5194/essd-14-4525-2022
* Balinski, M. L., Young, H. P. (2001). *Fair Representation: Meeting the Ideal of One Man, One Vote*, 2nd ed. Brookings.
* Banzhaf, J. F. (1965). Weighted voting doesn't work: a mathematical analysis. *Rutgers Law Review* 19, 317–343.
* Board of Estimate of City of New York v. Morris, 489 U.S. 688 (1989). Brown v. Thomson, 462 U.S. 835 (1983). Karcher v. Daggett, 462 U.S. 725 (1983). Iannucci v. Board of Supervisors of Washington County, 20 N.Y.2d 244 (1967).
* Carlson, K. et al. (2024). TDX-Hydro: global high-resolution hydrography derived from TanDEM-X. ESS Open Archive, doi:10.22541/essoar.171629686.65893579/v1 (preprint).
* Dauer, M. J., Kelsay, R. G. (1955). Unrepresentative states. *National Municipal Review* 44(11), 571–575.
* Directive 2000/60/EC of the European Parliament and of the Council (Water Framework Directive), Art. 3.
* Gelman, A., Katz, J. N., Bafumi, J. (2004). Standard voting power indexes do not work: an empirical analysis. *British Journal of Political Science* 34(4), 657–674.
* Kirsch, W. (2007). On Penrose's square-root law and beyond. *Homo Oeconomicus* 24(3/4), 357–380.
* Kundu, S., Misra, J. (1977). A linear tree partitioning algorithm. *SIAM Journal on Computing* 6(1), 151–154.
* Kurz, S. (2012). On the inverse power index problem. *Optimization* 61(8), 989–1011.
* Lehner, B., Grill, G. (2013). Global river hydrography and network routing. *Hydrological Processes* 27(15), 2171–2186. HydroBASINS Technical Documentation v1c (2014).
* Lehner, B., Verdin, K., Jarvis, A. (2008). New global hydrography derived from spaceborne elevation data. *Eos* 89(10), 93–94. HydroSHEDS Technical Documentation v1.4.
* Lehner, B., Roth, A., Huber, M., Anand, M., Thieme, M. (2022). A sharper look at the world's rivers and catchments. *Eos* 103, doi:10.1029/2022EO220167. HydroSHEDS v2 Technical Documentation 2.0.0 (July 2026). DLR EOC news, 5 Aug 2026.
* Lin, P. et al. (2019). Global reconstruction of naturalized river flows at 2.94 million reaches. *Water Resources Research* 55, 6499–6516. doi:10.1029/2019WR025287
* Lindner, I., Machover, M. (2004). L. S. Penrose's limit theorem: proof of some special cases. *Mathematical Social Sciences* 47(1), 37–49.
* Linke, S. et al. (2019). Global hydro-environmental sub-basin and river reach characteristics at high spatial resolution. *Scientific Data* 6, 283 (BasinATLAS).
* Loosemore, J., Hanby, V. J. (1971). The theoretical limits of maximum distortion: some analytic expressions for electoral systems. *British Journal of Political Science* 1(4), 467–477.
* Murtagh, F. (1985). A survey of algorithms for contiguity-constrained clustering and related problems. *The Computer Journal* 28(1), 82–88.
* Penrose, L. S. (1946). The elementary statistics of majority voting. *Journal of the Royal Statistical Society* 109(1), 53–57.
* Samuels, D., Snyder, R. (2001). The value of a vote: malapportionment in comparative perspective. *British Journal of Political Science* 31(4), 651–671.
* Słomczyński, W., Życzkowski, K. (2006). Penrose voting system and optimal quota. *Acta Physica Polonica B* 37(11), 3133–3143.
* UN DESA (2024). *World Population Prospects 2024*.
* Venice Commission (2002). *Code of Good Practice in Electoral Matters*, CDL-AD(2002)023rev, guideline I.2.2.
* Verdin, K. L., Verdin, J. P. (1999). A topological system for delineation and codification of the Earth's river basins. *Journal of Hydrology* 218(1–2), 1–12.
