# Location search (geocoding) for a static watershed-district site

Research date: 2026-12-07. All policies and prices below were read on that date, and every test request was a live call made that day with generic queries ("Winnipeg", "Kathmandu", "10 Downing Street London", "Springfield", "Paris").

## TL;DR recommendation

1. **Primary online geocoder: the public Photon API (`https://photon.komoot.io/api/`)** for type-ahead search of places and addresses. It is free, needs no key, sends `Access-Control-Allow-Origin: *`, lists "search-as-you-type" as a feature, and uses OpenStreetMap data, so it matches the OSM basemap. The proof of concept is at `site/proto/geocode-test.html`. Caveat: the README says the public server is okay for projects with "very occasional searches", with no availability guarantee. So use it politely: at least 3 characters, a 350 ms debounce, at most 1 request per second per tab, cancel stale requests, cache results for the session, and keep the endpoint switchable.
2. **Built-in index, used first: a static GeoNames place index** served from our own host and loaded the first time someone focuses the search box. For the 69 672 places with population ≥ 5 000 it is about 1.0 MB gzipped in a compact delta-encoded TSV. That size includes alternate names such as "Bombay" and "Peking" for large cities. For comparison, ≥ 1 000 is about 1.75 MB and ≥ 15 000 about 0.65 MB (see the size table). It gives instant, offline, third-party-free matches for place names. It is also what we show when Photon is slow (0.9–2.5 s observed), rate-limited, or down. Answering place-name queries locally first, and calling Photon only for address-like queries, when local matches are few, or on Enter, keeps our Photon traffic in the "occasional" range.
3. **"Use my location"** through the browser Geolocation API. It needs no third party: the district lookup runs locally against our own tiles.
4. **Escalation if Photon throttles us:** Stadia Maps' free non-commercial plan with domain-based auth, so no key sits in the page. The owner needs a free account, and the plan includes 200 000 credits a month at 1 credit per Autocomplete v2 request. Geoapify's free plan (3 000 requests/day, commercial use allowed, key in the page) is the next option, then a self-hosted Photon on a VPS.
5. **Do not use** Nominatim for autocomplete (its policy forbids it), Mapbox (results may only be used with a Mapbox map), or Google's Geocoding/Places APIs (their terms forbid use with a non-Google map). Google's only compliant route is its Places UI Kit widgets, which add a billing account, Google's external JavaScript and Google-styled UI to the page. That is a poor fit; details below.

Attribution and privacy text to ship: see "Recommended design" at the end.

## What the site needs

- The user types a place or an address and gets a point plus, ideally, an extent. The map flies there, and the district under that point is found **client-side** from our own PMTiles (for example `queryRenderedFeatures` after the move, or a point-in-polygon test on the loaded tile). Only the search text has to leave the browser.
- Hosting is static (DreamHost shared Apache), so there is no server-side proxy or secret. A geocoder must therefore either (a) be callable straight from the browser (CORS) without a secret, or with a key that is safe to expose because it is restricted by origin, or (b) be a file we ship ourselves.
- Coverage must be global and cope with many languages and scripts.

## Live test results (2026-12-07)

All requests came from a Mac using curl with `User-Agent: watershed-voting-research/0.1` and `Origin: https://northinglab.com`. The Photon tests were then repeated in a real browser page served from `http://localhost` (the proof of concept).

| Service | Request | Result | `Access-Control-Allow-Origin` |
|---|---|---|---|
| Photon | `/api/?q=Winnipeg&limit=3` | 200. First hit is the city relation at 49.8955, -97.1385, with an `extent`. Second hit is "Winnipeg" railway station. | `*` (preflight `OPTIONS` also 200, `*`) |
| Photon | `/api/?q=Kathmandu` | 200, but the name comes back as **काठमाडौं** (the local name). With `lang=en` it is "Kathmandu, Bagmati Province, Nepal". | `*` |
| Photon | `/api/?q=10 Downing Street London` | 200. The exact building (OSM relation 1879842), postcode SW1A 2AA, at 51.50349, -0.12770. | `*` |
| Photon | `/api/?q=Winn` (partial) | Winn (Louisiana), Winn (Maine), then Winnipeg: prefix matching works. | `*` |
| Photon | `lang=es`, `lang=it`, `lang=ne` | **HTTP 400**: the public instance accepts only `default, de, en, fr`. | — |
| Photon | `Accept-Language: es-ES` (no `lang`) | 200 with the local-script name. There is no error, it just falls back silently. | — |
| Photon | `/reverse?lat=49.8951&lon=-97.1384` | 200 (Main Street, Winnipeg). | `*` |
| Photon | Response headers | `Cache-Control: max-age=3600`, nginx, no rate-limit headers. Latency was 0.85–2.5 s per query from here. | — |
| Nominatim | `/search?q=Winnipeg&format=jsonv2` and the Downing St query | 200, correct results. | `*` (preflight 204) |
| OpenFreeMap | `/styles/liberty` | 200 style JSON. **There is no geocoding endpoint.** | `*` |
| MapTiler | `/geocoding/Winnipeg.json` (no key) | 403 "Missing key" | `*` |
| LocationIQ | `/v1/search`, `/v1/autocomplete` (no key) | 401 "Invalid key" | `*` |
| OpenCage | `/geocode/v1/json` (no key) | 401 "missing API key" | `*` |
| Geoapify | `/v1/geocode/autocomplete` (no key) | 401 "Invalid apiKey" | `*` |
| Stadia Maps | `/geocoding/v1/autocomplete`, `/v2/autocomplete` (no key, non-localhost Origin) | 401 "No valid authentication provided" | `*` |
| Mapbox | `/search/geocode/v6/forward` (no token) | 401 NO_TOKEN | `*` |
| Google | Geocoding `/maps/api/geocode/json` (no key) | 200 with `REQUEST_DENIED` | `*` |
| Google | Places (New) `places:autocomplete` (no key) | 403 PERMISSION_DENIED | echoes the Origin |

Every service sends CORS headers, so any of them can be called from a static page. What separates them is whether a key or account is needed, the quotas, and the terms.

## Service-by-service evaluation

| Service | Free tier | Key / account | Browser CORS | Autocomplete allowed? | Attribution | Key constraints for this site |
|---|---|---|---|---|---|---|
| **Photon** (public, komoot) | Free. No published quota: "extensive usage will be throttled". | None | Yes (`*`) | **Yes.** The README lists "search-as-you-type" as a feature, and prefix matching works. | OSM data is ODbL, so credit "© OpenStreetMap contributors". Crediting Photon/komoot is courtesy, not a stated requirement. | No SLA ("no guarantees for availability"). The README says the public server is fine "in projects where you have very occasional searches"; heavy users should self-host. Languages are limited to `default/de/en/fr`. |
| **Nominatim** (OSMF public server) | Free, but an absolute **maximum of 1 request/s for the whole application** (all visitors combined). | None. Requests must carry an identifying Referer or User-Agent (browsers send a Referer). | Yes (`*`) | **No.** The policy lists client-side autocomplete as unacceptable use and violations can lead to a ban. | ODbL attribution required | Results must be cached. Apps must be able to switch the service off without a software update. The policy may change without notice. At most, this would be a search-on-Enter option, and the shared 1 request/s cap makes even that risky if the site becomes popular. Policy: https://operations.osmfoundation.org/policies/nominatim/ |
| **OpenFreeMap** | Tiles only, unlimited | None | Yes | n/a | OpenFreeMap / OpenMapTiles / OSM (for tiles) | **Does not geocode.** Its README lists "search or geocoding" among the things it does not provide. |
| **MapTiler Cloud** Free | 100k API requests/month, but **only 1k search sessions/month**. Service pauses at the limit. | API key in the page (origin-restrictable) | Yes | Yes (`autocomplete=true`) | MapTiler logo on the map, plus OSM | The Free plan is described as for "testing, PoC, prototyping, personal, or non-commercial use". 1k searches/month is far too few. Flex costs $30/month. |
| **LocationIQ** Free | 5 000 requests/day, 2 requests/s, 60/min | Access token in the page. The free plan has no HTTP-referrer restriction, so the token is effectively public. | Yes | An `/v1/autocomplete` endpoint exists. The pricing page lists only Geocoding/Routing/Maps for Free, so it is unclear whether autocomplete is included. | A "Search by LocationIQ.com" backlink is required on Free | "Limited commercial use" is allowed with the backlink. Maps Lite costs $45/month. |
| **OpenCage** free trial | 2 500 requests/day, 1 request/s | API key | Yes (the trial has no CORS restriction, so the key cannot be locked to our domain) | **No** for the Geocoding API. Autosuggest is a separate paid product ("Geosearch") with no free tier. | No OpenCage credit needed. OSM attribution goes on an about page. | The trial is "testing only" and its FAQ says not to run production services on it. The FAQ also recommends calling it from your own server, not browser JavaScript. X-Small costs CA$67/month. |
| **Geoapify** Free | 3 000 credits/day (1 credit per simple geocoding request), 5 requests/s. Limits are "soft". | API key in the page | Yes | Yes (`/v1/geocode/autocomplete`) | **Mandatory on Free**: Geoapify credit ("Powered by Geoapify" link) plus OSM | Commercial use is allowed on Free. With 3–5 requests per search after debouncing, that is roughly 600–1 000 searches/day. API 10 costs $59/month. |
| **Stadia Maps** Free | 200 000 credits/month. **Autocomplete v2 costs 1 credit**; forward geocoding and Autocomplete v1 cost 20. | A free account is needed for production. **Domain-based auth** checks Origin/Referer, so no key goes in the code. localhost works with no auth, under strict rate limits. | Yes | Yes (v2 recommended). The docs advise debouncing and waiting for 2–3 characters. | Credit Stadia Maps plus the data sources (https://stadiamaps.com/attribution/) | "Commercial use not allowed" on Free; an academic, non-commercial site should qualify. Temporary storage is fine; permanent storage needs Standard or higher. Starter costs $20/month (commercial allowed). |
| **Mapbox** | Geocoding v6 (temporary): 100 000/month free, then $0.75 per 1 000. Search Box: 500 sessions free (the page also mentions 2 500). | Account plus a public token (URL-restrictable) | Yes | Yes (on by default, and every keystroke is billed) | Mapbox wordmark plus OSM | **Ruled out.** The Geocoding API docs say responses may only be used in conjunction with a Mapbox map. Our basemap is OpenFreeMap or our own PMTiles. |
| **Google Maps Platform** | Geocoding: 10 000/month free, then $5 per 1 000. Places Autocomplete Requests (New): 10 000 free, then $2.83 per 1 000. | Billing account (card) plus an API key in the page (HTTP-referrer restricted) | Yes | Yes | Google logo and attribution as provided | **Geocoding and Places results may not be used with a non-Google map.** The only exception is the Places UI Kit; see the next section. |

### Google and a MapLibre map: what the terms actually say

- Google Maps Platform Terms of Service §3.2.3(e), "No Use With Non-Google Maps" (page last modified August 26, 2026): the customer will not use the Core Services "with or near a non-Google Map". The example given is displaying Places content on a non-Google map.
- Service Specific Terms (last modified November 24, 2026): **§6.2 Geocoding API** and **§15.2 Places API (Legacy and New)** each say the content must not be used "in conjunction with a non-Google map". You may use it *without* a map (§6.1, §15.1), but showing the result on our MapLibre map is "in conjunction with" one. **So plain Google geocoding or autocomplete is not allowed on this site.**
- **The exception is §16.1 Places UI Kit**, which may be used "with or without any map, including a non-Google Map", and this explicitly overrides §3.2.3(e). In practice:
  - The *Basic Place Autocomplete Element* (a Google web component) returns only a place ID.
  - To get coordinates you must also instantiate a *Place Details* UI Kit element (a visible Google-styled card) and read `place.location` from it.
  - Billing: "Places UI Kit – Autocomplete Per Session" is 10 000 free per month, then $10 per 1 000. "Places UI Kit Query" (the Details element) is 10 000 free, then $1 per 1 000.
  - Requirements: a Cloud billing account, the Maps JavaScript API loader (an external Google script that sees every keystroke), Google's UI and attribution, and latitude/longitude caching limited to 30 days (§16.2).
  - It is workable, but it costs money above the free caps, is not a plain JSON API, contradicts the "no external scripts" approach, and is worse for privacy than Photon. **Not recommended** unless OSM-based search proves inadequate for addresses in some region that matters.

## Offline fallback: a static GeoNames place index

**Source and build.** GeoNames `cities500.zip` (https://download.geonames.org/export/dump/, CC BY 4.0, attribution "GeoNames"; 237 728 rows on 2026-12-07), filtered by population, built with `pipeline/scripts/geonames_search_index.py`. Run it with `uv run --project pipeline --with brotli python -I pipeline/scripts/geonames_search_index.py --cities data/raw/geonames/cities500.zip --out-dir <dir> --admin1 <admin1CodesASCII.txt>`. The build takes about 30 s without brotli. The measurement outputs went to the session scratchpad, not `data/`; rerun to regenerate.

**Formats measured.**
- *Simple*: one UTF-8 TSV line per place, sorted by population: `name`, `asciiname` (only if it differs once accents are stripped), `country code`, `admin1 code`, `lat`, `lon` (2 decimals, about 1 km), `population`.
- *Compact* (recommended):
  - A `#CC` line starts each country. Places within a country are sorted by admin1, then latitude.
  - Each place line holds `name`, `asciiname-if-different`, `admin1`, `Δlat`, `Δlon` and `pop`. The deltas are integer hundredths of a degree relative to the previous line. `pop` has 2 significant figures, for example `14e5`, which `Number("14e5")` parses.
  - Lines may end with an optional `alts` field: Latin-script alternate names joined by `|`, only for places with population ≥ 100 000. IATA-style all-caps codes and apostrophe transliterations are dropped. These make "Bombay", "Peking" and "Wien" findable.
  - Decoding is a running sum per country; in Python it takes 0.05 s for 70k places. I checked the round trip for Kathmandu, Winnipeg, London ×3, Mumbai, Beijing and Springfield ×3.
- Country names are not stored, because browsers have them built in: `Intl.DisplayNames(['en'], {type: 'region'}).of('NP')` → "Nepal". Region names come from a shared `admin1.tsv` lookup.

**Sizes** (gzip -9 is what DreamHost's Apache `mod_deflate` would serve; brotli is shown for reference. Brotli measurements used `uv run --with brotli`.)

| Min population | Places | Format | Raw | gzip -9 | brotli 11 |
|---|---|---|---|---|---|
| 1 000 | 149 592 | simple, no alt names | 5 292 KB | 2 432 KB | 1 737 KB |
| 1 000 | 149 592 | compact, no alt names | 3 822 KB | 1 465 KB | 1 266 KB |
| 1 000 | 149 592 | compact + alt names (pop ≥ 100k) | 4 390 KB | **1 733 KB** | 1 494 KB |
| 5 000 | 69 672 | simple, no alt names | 2 469 KB | 1 163 KB | 851 KB |
| 5 000 | 69 672 | compact, no alt names | 1 761 KB | 719 KB | 622 KB |
| 5 000 | 69 672 | compact + alt names (pop ≥ 100k) | 2 329 KB | **979 KB** | 847 KB |
| 15 000 | 34 287 | simple, no alt names | 1 218 KB | 582 KB | 438 KB |
| 15 000 | 34 287 | compact, no alt names | 860 KB | 365 KB | 315 KB |
| 15 000 | 34 287 | compact + alt names (pop ≥ 100k) | 1 428 KB | **617 KB** | 536 KB |
| admin1 lookup | 3 865 | shared | 71 KB | 32 KB | 26 KB |

**Recommendation:** ship **population ≥ 5 000, compact with alt names: about 1.0 MB gzipped** including `admin1.tsv`, lazy-loaded on first focus of the search box. If that feels heavy for mobile, ≥ 15 000 is about 0.65 MB. Users in smaller places still have Photon and "Use my location". ≥ 1 000, at about 1.75 MB, is affordable as a background load but buys little over ≥ 5 000 when Photon covers villages and addresses.

Notes:
- GeoNames' own `cities1000`/`cities5000`/`cities15000` files also include admin seats or capitals below the population cutoff. Filtering `cities500` by population drops those. Either way, sizes are similar.
- Populations are sometimes 0 or out of date. Use them only for ranking.
- Client-side search: normalize the input (NFD, strip combining marks, casefold) and prefix-match against the name, the ASCII name and the alternate names. Rank by population and return the top 7. A linear scan of 50k–150k rows takes a few milliseconds, so no index structure is needed. If this ever gets slow, build a sorted array of normalized keys once and binary-search it.
- Serve it compressed. DreamHost's Apache `mod_deflate` may not compress `.tsv` (`text/tab-separated-values`) by default. Either add `AddOutputFilterByType DEFLATE text/tab-separated-values` in `.htaccess`, or name the file `.txt`, or ship a pre-compressed `.tsv.gz` with `Content-Encoding: gzip`. Verify on the host with `curl -I -H 'Accept-Encoding: gzip'`.
- Load it lazily, on the first focus of the search box, so the first map paint is not delayed. HTTP-cache it with a content hash in the filename.
- It finds places, not addresses. Addresses need Photon (or another online geocoder).

## "Use my location" (browser Geolocation API)

- `navigator.geolocation.getCurrentPosition()` works only in a **secure context** (HTTPS, or `http://localhost` during development). northinglab.com is HTTPS, so this is fine. The proof of concept checks `window.isSecureContext`.
- The browser always asks the user for permission. Call it only from a button click, never on page load. Handle denial and timeouts gracefully. Suggested options: `{enableHighAccuracy: false, timeout: 10000, maximumAge: 600000}`. Desktop positions often come from Wi-Fi or IP and can be off by several kilometres, so show the `accuracy` radius and add a "you may be near a district boundary" note when the accuracy circle crosses a boundary.
- If the site is ever embedded in an `<iframe>`, the embed needs `allow="geolocation"`. The default Permissions-Policy allows same-origin use.
- Privacy win: the coordinates never leave the browser, because the district lookup is local. Do not put precise geolocated coordinates in shareable URLs. Use the district ID, or round the coordinates.

## Recommended design

**Flow.** One search box with a "Use my location" button next to it.
1. On focus, lazy-load `places-p5000.tsv` (compact format, from our host, about 1 MB gzipped) and `admin1.tsv`.
2. On each keystroke, show local GeoNames prefix matches instantly. After the debounce, query Photon **only if** the query looks like an address (contains a digit, or a comma after a street-like word), or local matches are fewer than 3, or the user presses Enter or clicks "Search addresses". Merge its results under the local ones, deduplicating where a Photon city lies within about 5 km of a GeoNames place with the same name. This local-first gating is what keeps us within the public Photon server's "occasional searches" expectation.
3. On selection, call `fitBounds` if Photon gave an `extent`, otherwise `flyTo` at about zoom 11. Then look up the district at that point locally and show its nested chain of watershed districts.

**Photon request etiquette** (implemented in the proof of concept):
- Start querying at 3 characters (normalized). Debounce 350 ms. Hard limit of 1 request per second per tab. Cancel the in-flight request with `AbortController` when the query changes.
- Use an in-memory cache keyed on the normalized query. Also let the browser HTTP cache work, since Photon sends `max-age=3600`.
- Set `limit=7`. Set `lang` to the first browser language in {en, de, fr}, else `default` (local names). **Never send any other `lang` value: it returns HTTP 400.**
- Don't send `lat`/`lon` location bias by default. The map centre can equal the user's geolocated position, so sending it would leak location. Leave it off, or send it only after the user has manually panned.
- On HTTP 429, 5xx or a 4 s timeout, pause Photon for 30–60 s, keep serving local GeoNames matches, and show "Address search is temporarily unavailable; showing places only."
- Keep the geocoder endpoint in a small `config.json` fetched at load (`{"geocoder": "photon" | "stadia" | "off"}`). That way the provider can be switched or turned off without redeploying code, which Nominatim requires and which is good practice for any free service.
- Set `credentials: 'omit'`. The CSP should limit `connect-src` to our own host, the tile hosts and `https://photon.komoot.io`. The default referrer policy `strict-origin-when-cross-origin` sends Photon only our origin.

**Attribution text.**
- Under the search results: `Search by Photon (komoot) · © OpenStreetMap contributors` (with links to https://photon.komoot.io/ and https://www.openstreetmap.org/copyright).
- In the map attribution control or on the About page: `Place names: GeoNames (CC BY 4.0)` alongside the basemap's `© OpenFreeMap © OpenMapTiles © OpenStreetMap contributors`.
- If switching to Stadia or Geoapify, add `Search by Stadia Maps` or `Powered by Geoapify` respectively.

**Privacy text (in the UI, next to the search box, plus a longer version on the About page).**
- Short: "Searches are sent to Photon, a free service run by komoot (Germany), to find places. *Use my location* never leaves your browser."
- Long: "When you type 3 or more characters, the text is sent to photon.komoot.io, which, like any website, also sees your IP address. We do not log or store searches. Place-name suggestions from our built-in list, and the district lookup itself, happen entirely in your browser."
- Do not put the search text in the URL. Shareable links should carry the district ID and map view only.

**Escalation path if the site gets real traffic.**
1. The owner creates a free Stadia Maps account and registers `northinglab.com` for domain auth. Switch `config.json` to Stadia Autocomplete v2: about 200k requests/month free, non-commercial.
2. If that is outgrown, use Stadia Starter ($20/month) or Geoapify API 10 ($59/month).
3. Alternatively, self-host Photon. It needs Java 21+, and the README gives about 95 GB of disk for a planet database and recommends at least 64 GB RAM. That means a sizeable VPS or dedicated server; it cannot run on DreamHost shared hosting.
4. Google only via the Places UI Kit, and only if OSM address coverage turns out to be inadequate.

## Proof of concept: `site/proto/geocode-test.html`

The page is a single file with vanilla JS, no build step and no external scripts, styles or fonts. A CSP `<meta>` restricts `connect-src` to `https://photon.komoot.io`. It has:
- Photon type-ahead with a 350 ms debounce, a 3-character minimum, at most 1 request/s, an `AbortController`, a session cache, and a pause after 429.
- `lang` chosen from en/de/fr, else `default`.
- Keyboard navigation (↑/↓/Enter/Esc) with ARIA combobox roles. Results are rendered with `textContent`, never `innerHTML`, because results are untrusted.
- Each result shows its name, context, type and lat/lon (5 decimals). The selected result also shows its extent and OSM ID.
- A "Use my location" button.
- Attribution and a privacy notice.
- A counter showing keystrokes, requests sent and cache hits, so the effect of the debounce is visible.

Verified in a browser from `http://localhost:8765/geocode-test.html`:
- "Kathmandu" returned Kathmandu, Bagmati Province, Nepal at 27.70832, 85.32058.
- "10 Downing Street London", typed in 5 bursts, triggered only **1** request and returned 51.50349, -0.12770. Selecting it showed the extent.
- Arrow-key selection of the 2nd "Winnipeg" result worked.
- I did not click the geolocation button during testing, to avoid a permission prompt. Its code path is the standard `getCurrentPosition` call.

To try it: `python3 -m http.server 8765 --bind 127.0.0.1 --directory site/proto`, then open http://localhost:8765/geocode-test.html. Opening it as `file://` gives a `null` origin and, in some preview panes, blocked network.

## Gotchas

- **Photon `lang`:** only `default`, `de`, `en`, `fr` are accepted on the public instance. Anything else is HTTP 400. Without `lang`, it falls back to the local name (Devanagari for Kathmandu).
- **Photon `extent` order is `[minLon, maxLat, maxLon, minLat]`** (west, north, east, south), not the usual bbox order. Winnipeg returned `[-97.349, 49.994, -96.957, 49.714]`. Reorder before `fitBounds`.
- **Photon mixes feature types.** "Winnipeg" also matches a railway station. Show `type` (city, district, street, house, other) in the result row, or restrict with `layer=city&layer=locality` for a "places only" mode.
- **Photon latency** was 0.85–2.5 s per query from here, so local results must cover the wait.
- **The public Photon demo has no SLA or published quota.** Throttling is undisclosed, and the README says the public server is okay for projects with "very occasional searches"; anything heavier should self-host. Komoot also reserves the right to change it without notice. Treat it as best-effort, gate calls behind local-first matching, and keep the fallback working.
- **Nominatim forbids autocomplete.** Its 1 request/s limit is per application, not per user. The current policy also says LLM-generated code using it must follow the policy (this doc links it).
- **Keys in a static site are public.** Only some free tiers let you lock a key to our origin: Stadia (domain auth, no key at all), MapTiler (allowed origins), Mapbox (URL restriction) and Google (referrer restriction) can. LocationIQ Free and the OpenCage trial cannot.
- **"Free" plans with non-commercial clauses** (MapTiler, Stadia) are fine for an academic project, but would need revisiting if the site were ever monetized.
- **The Mapbox and Google display restrictions** are the deciding factor, not price. Their results cannot go on our OSM/MapLibre map (apart from Google's UI Kit exception).
- **Geolocation** fails silently on HTTP pages and in iframes without `allow="geolocation"`, and can be several kilometres off on desktops.
- **GeoNames `alternatenames` are sorted alphabetically, not by importance.** Keeping the "first N" alternates picks arbitrary forms (IATA codes, rare transliterations) and drops well-known ones like "Peking". The script therefore keeps all Latin-script alternates, but only for places ≥ 100k. A better ranking would need `alternateNamesV2` with language tags, which is a much larger download.
- **The browser preview of `file://` pages blocks network requests.** Test the proof of concept over `http://localhost` (for example `python3 -m http.server --directory site/proto`).

## Provenance and pricing

| Service | URL(s) consulted | Retrieved | License / terms | Required attribution |
|---|---|---|---|---|
| Photon (public API) | https://photon.komoot.io/ ; https://github.com/komoot/photon ; https://github.com/komoot/photon/blob/master/docs/api-v1.md | 2026-12-07 | Software Apache-2.0. Free fair use, throttled when heavy, no availability guarantee. Data from OSM (ODbL). | © OpenStreetMap contributors (ODbL). Courtesy: "Search by Photon (komoot)". |
| Nominatim (OSMF) | https://operations.osmfoundation.org/policies/nominatim/ | 2026-12-07 | OSMF usage policy: ≤1 request/s per app, no autocomplete, caching required, may change without notice | © OpenStreetMap contributors (ODbL) |
| OpenFreeMap | https://openfreemap.org/ ; https://github.com/hyperknot/openfreemap (README) | 2026-12-07 | Free tiles, no key, no geocoding | OpenFreeMap / OpenMapTiles / OpenStreetMap (for tiles) |
| MapTiler Cloud | https://www.maptiler.com/cloud/pricing/ ; https://docs.maptiler.com/cloud/api/geocoding/ | 2026-12-07 | Free: 1k search sessions/month, non-commercial. Flex $30/month. | MapTiler logo plus © OpenStreetMap |
| LocationIQ | https://locationiq.com/pricing ; https://docs.locationiq.com/docs/autocomplete | 2026-12-07 | Free: 5k/day, 2 requests/s, limited commercial use with backlink. Maps Lite $45/month. | "Search by LocationIQ.com" link (Free) plus OSM |
| OpenCage | https://opencagedata.com/pricing ; https://opencagedata.com/faq | 2026-12-07 | Trial 2.5k/day, 1 request/s, testing only. X-Small CA$67/month. | OSM attribution (about page). No OpenCage credit needed. |
| Geoapify | https://www.geoapify.com/pricing/ ; https://www.geoapify.com/terms-and-conditions/ | 2026-12-07 | Free 3k credits/day, 5 requests/s, commercial allowed. API 10 $59/month. | Geoapify attribution mandatory on Free ("Powered by Geoapify") plus OSM |
| Stadia Maps | https://stadiamaps.com/pricing/ ; https://docs.stadiamaps.com/authentication/ ; https://docs.stadiamaps.com/geocoding-search-autocomplete/autocomplete/ ; https://docs.stadiamaps.com/attribution/ | 2026-12-07 | Free 200k credits/month, non-commercial, account needed. Autocomplete v2 1 credit. Starter $20/month. | Stadia Maps plus data sources (https://stadiamaps.com/attribution/) |
| Mapbox | https://www.mapbox.com/pricing ; https://docs.mapbox.com/api/search/geocoding/ | 2026-12-07 | Temporary geocoding 100k/month free. Results only with a Mapbox map. | Mapbox wordmark plus © OpenStreetMap |
| Google Maps Platform | https://developers.google.com/maps/billing-and-pricing/pricing ; https://cloud.google.com/maps-platform/terms (mod. 2026-08-26) ; https://cloud.google.com/maps-platform/terms/maps-service-terms (mod. 2026-11-24) ; https://developers.google.com/maps/documentation/javascript/places-ui-kit/basic-autocomplete | 2026-12-07 | Geocoding 10k/month free, then $5 per 1k. Autocomplete (New) 10k free, then $2.83 per 1k. UI Kit Autocomplete 10k sessions free, then $10 per 1k. No use with non-Google maps except the Places UI Kit (SST §16.1). | Google logo and attribution as served |
| GeoNames | https://download.geonames.org/export/dump/ (readme.txt; cities500.zip, Last-Modified 2026-12-07 02:46 GMT, downloaded by the GeoNames agent, which I only read; admin1CodesASCII.txt, fetched to the scratchpad for measurement) | 2026-12-07 | CC BY 4.0 | "GeoNames" (https://www.geonames.org/), CC BY 4.0 |
| Geolocation API | W3C Geolocation (browser built-in) | 2026-12-07 | n/a, built into the browser. Secure context and user permission required. | none |

No service required an account, key or terms acceptance for the tests above. Testing the keyed services' actual results (MapTiler, LocationIQ, OpenCage, Geoapify, Stadia in production, Mapbox, Google) would need accounts. Per the project rules these were **not** created, so those services were checked only with unauthenticated requests (for CORS and auth behaviour) and their published documentation.
