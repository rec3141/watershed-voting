# Front end, tiling and hosting stack

Research note for watershed-voting. All versions were retrieved and all tests run on **2026-12-07**.
Draft config: [`site/.htaccess`](../../site/.htaccess), tested on a local Apache 2.4.62 set up to behave like DreamHost (§3.3).
Related notes: [districting-methods.md](districting-methods.md) (selection rule, zoom bands, feature properties) and [geocoding.md](geocoding.md) (location search).

---

## 0. Recommendation in one screen

| Piece | Choice | Why |
|---|---|---|
| Map library | **MapLibre GL JS 6.21.0**, vendored as `vendor/maplibre-gl-6.21.0/` | Current stable release. v6 is **ESM-only**, so use `<script type="module">` plus an import map. No build step is needed. |
| Tile reader | **pmtiles 4.5.0** (`dist/pmtiles.js`, IIFE, 20 KB), vendored | It runs as a classic script and creates a global `pmtiles`. Its ESM build imports the bare name `fflate`, so it would need an import map; the IIFE does not. |
| Basin tiles | **One archive, one layer**: `tiles/basins-YYYYMMDD.pmtiles` | Each tree node appears once, with a per-feature `minzoom` set by its level band. Max zoom 7 (8 if a pilot says so). Built with tippecanoe 2.79.0: shared nodes kept, **no dropping or coalescing**, no size limit, then audit tile sizes. |
| Slider | One global state value (`k`, the index on the T grid) read by the layer filters | A change re-parses the basins source's loaded tiles in the workers but fetches nothing. Use log-spaced stops and a debounce. Use feature-state only for hover and selection. |
| Low zooms | Draw the **frontier** ancestor ("subdivided into N districts") with precomputed seat counts per stop | As specified in districting-methods.md §8.4. Every point draws exactly one feature at every zoom. |
| Find my district | Fetch the max-zoom tile through the **same PMTiles instance** and run point-in-polygon in JS | Exact, and returns the user's whole chain of candidate districts, from coarsest to finest, in one request of about 30 KB on average. No separate lookup file. |
| Basemap | **Own `rivers` archive** (HydroRIVERS styled by discharge, plus lakes) on top of a **Protomaps planet extract to z8 with `landuse`/`landcover`/`pois` removed**. Glyphs and sprites self-hosted from `protomaps/basemaps-assets`. | Rivers are the main visual. Protomaps provides labels, borders, water and roads cheaply. A full z0–8 extract is **566 MB (measured)**; landuse is about 80% of it, so the trimmed extract should be about 0.1 GB. OpenFreeMap is only an opt-in "street detail" style. |
| Hosting | DreamHost static files plus `site/.htaccess` | **Range requests work for uncompressed types (measured).** Compressed types break Range: either a 200 with the whole file, or a 206 slice of the gzipped bytes (measured, then reproduced on stock Apache). The `.htaccess` stops `.pmtiles` and every Range request from being compressed. It sets `no-cache` on our own code and a year as immutable for versioned files. |

**Expected size on the server:** basins about 0.2–0.45 GB (z0–7, `-S 4`–`6`, duplicates removed; calibrated on the real vertex counts in §5.6), rivers 0.05–0.15 GB, context 0.05–0.15 GB, fonts 10 MB, JS 1.7 MB. **Total ≈ 0.3–0.8 GB.**

**Risks and blockers**
1. **DreamHost was slow from this machine:** 15–25 KB/s per transfer, with 0.4–3 s to first byte, against 0.5 MB/s from jsDelivr and the Protomaps bucket on the same connection (§3.4). This must be checked from a normal browser. If it holds, tiles must stay small, or the `.pmtiles` files should move to a CDN or bucket (CORS block ready in `.htaccess` §5).
2. **Not installed here** (the conventions say report, don't install): `brew install tippecanoe pmtiles`. Optional: `brew install caddy`, a local server that supports Range. The `pipeline/.venv` already has geopandas, shapely and pyogrio, so GDAL from brew is optional.
3. The basin tile size must be confirmed by a pilot build (§5.6). The calibration below uses the real HydroBASINS vertex counts but only approximates tippecanoe.

---

## 1. Versions and installation (checked 2026-12-07)

| Component | Current stable | Released | Source | Notes |
|---|---|---|---|---|
| `maplibre-gl` | **6.21.0** | 2026-12-04 | npm dist-tags; GitHub releases | v5 line still maintained: `latest-5` = 5.24.1 (2026-11-11). `next` = 6.0.0-22 is stale. BSD-3-Clause. |
| `pmtiles` (JS) | **4.5.0** | 2026-08-10 | npm | `beta` tag is an old 3.0.0-alpha. BSD-3-Clause. |
| `@protomaps/basemaps` (style generator) | **5.7.2** | 2026-03-10 | npm | `dist/basemaps.js` is a UMD/IIFE (38 KB) that creates a global `basemaps`. |
| Protomaps planet build | **20261207.pmtiles**, tiles schema **4.15.2** | daily | `build-metadata.protomaps.dev/builds.json` | 140.2 GB, z0–15. 61 dated builds are listed; pin a date. |
| tippecanoe (felt) | **2.79.0** | 2025-07-24 | GitHub releases; Homebrew API | `brew install tippecanoe` (homebrew-core, bottled, no deps). Writes `.pmtiles` directly with `-o x.pmtiles`. |
| go-pmtiles CLI | **v1.31.2** | 2026-07-22 | GitHub releases; Homebrew API | **The formula is `pmtiles`** (`brew install pmtiles`). There is no `go-pmtiles` formula. |
| GDAL (optional) | 3.13.3 | – | Homebrew API | About 40 dependencies. The pipeline venv's pyogrio may be enough. |
| `@mapbox/vector-tile` / `pbf` / `@mapbox/point-geometry` | 3.0.0 / 5.2.1 / 1.1.0 | – | npm | All ESM, about 44 KB unminified in total. Only for the point lookup (§7). |

go-pmtiles subcommands in v1.31.2: `show, tile, cluster, edit, extract, merge, convert, verify, sync, serve, upload, version`. `extract` takes `--maxzoom`, `--minzoom`, `--bbox`, `--region`, `--dry-run`, `--download-threads` and `--overfetch`. `show` and `tile` also read **remote** archives, which makes them useful for checking the deployed file end to end.

Checked on this Mac: neither `tippecanoe` nor `pmtiles` is installed. Homebrew is at `/opt/homebrew`.

---

## 2. Front end with no build step

### 2.1 What MapLibre v6 changed for a vendored, no-build site
- **The UMD bundles are gone.** The 6.0.0 changelog says the UMD bundles `maplibre-gl.js` and `maplibre-gl-csp.js` are no longer published. The npm `dist/` now holds `maplibre-gl.mjs` (1,124,871 B; 303 KB gzipped), `maplibre-gl-worker.mjs` (524,310 B; 151 KB gzipped) and `maplibre-gl.css` (71,596 B). Skip the `-dev` builds and the `.d.ts`.
- **The worker locates itself.** The main module computes `new URL('./maplibre-gl-worker.mjs?v=6.21.0', import.meta.url)`, as read in the shipped code. Keep both `.mjs` files in the same folder. The `?v=` is added automatically, so the worker is cache-busted on every upgrade. Same-origin workers need no `blob:`, which keeps a CSP strict (`worker-src 'self'`).
- **WebGL2 is required** (WebGL1 support was removed). Handle `map.on('error')` to show a friendly message.
- **`global-state` expressions** (since 5.6.0) and the root `"state"` property exist in v6. `map.setGlobalStateProperty(name, value)` updates every layer that reads it in one call (§6).
- `import maplibregl from …` no longer works. Use `import * as maplibregl from …`.
- The default worker count is `max(min(floor(cores/2), 3), 1)`. It can be raised with `maplibregl.setWorkerCount(n)` before the first map is created.

### 2.2 Vendoring (commands to run; not run into `site/`)
```sh
cd site
V=6.21.0; mkdir -p vendor/maplibre-gl-$V
for f in maplibre-gl.mjs maplibre-gl-worker.mjs maplibre-gl.css; do
  curl -fsSL -o vendor/maplibre-gl-$V/$f https://cdn.jsdelivr.net/npm/maplibre-gl@$V/dist/$f; done
curl -fsSL -o vendor/maplibre-gl-$V/LICENSE.txt https://cdn.jsdelivr.net/npm/maplibre-gl@$V/LICENSE.txt
P=4.5.0; mkdir -p vendor/pmtiles-$P && curl -fsSL -o vendor/pmtiles-$P/pmtiles.js https://cdn.jsdelivr.net/npm/pmtiles@$P/dist/pmtiles.js
B=5.7.2; mkdir -p vendor/protomaps-basemaps-$B && curl -fsSL -o vendor/protomaps-basemaps-$B/basemaps.js https://cdn.jsdelivr.net/npm/@protomaps/basemaps@$B/dist/basemaps.js
# point lookup only (§7):
mkdir -p vendor/pbf-5.2.1 vendor/vector-tile-3.0.0 vendor/point-geometry-1.1.0
curl -fsSL -o vendor/pbf-5.2.1/index.js            https://cdn.jsdelivr.net/npm/pbf@5.2.1/index.js
curl -fsSL -o vendor/vector-tile-3.0.0/index.js     https://cdn.jsdelivr.net/npm/@mapbox/vector-tile@3.0.0/index.js
curl -fsSL -o vendor/point-geometry-1.1.0/index.js  https://cdn.jsdelivr.net/npm/@mapbox/point-geometry@1.1.0/index.js
```
As of this writing, `site/vendor/maplibre-gl-6.21.0/` (mjs, worker, css, LICENSE) and `site/vendor/pmtiles-4.5.0/pmtiles.js` are already in the repo, added in parallel by another agent with the same naming convention. Only the basemaps and point-lookup files are still missing. To check integrity, use `npm pack maplibre-gl@6.21.0` and compare with `npm view maplibre-gl@6.21.0 dist.integrity`, or record `shasum -a 256` of each file in `vendor/SHA256SUMS`. **The version-in-folder-name convention matters:** `.htaccess` caches `vendor/<name>-<x.y.z>/` for a year as immutable.

### 2.3 Page skeleton
```html
<link rel="stylesheet" href="vendor/maplibre-gl-6.21.0/maplibre-gl.css">
<script src="vendor/pmtiles-4.5.0/pmtiles.js"></script>                 <!-- global: pmtiles -->
<script src="vendor/protomaps-basemaps-5.7.2/basemaps.js"></script>     <!-- global: basemaps -->
<script type="importmap">
{ "imports": {
    "maplibre-gl":            "./vendor/maplibre-gl-6.21.0/maplibre-gl.mjs",
    "pbf":                    "./vendor/pbf-5.2.1/index.js",
    "@mapbox/vector-tile":    "./vendor/vector-tile-3.0.0/index.js",
    "@mapbox/point-geometry": "./vendor/point-geometry-1.1.0/index.js" } }
</script>
<link rel="modulepreload" href="js/lookup.js">
<script type="module" src="js/main.js"></script>
```
```js
// js/main.js
import * as maplibregl from 'maplibre-gl';
const base = new URL('.', location.href);              // /watershed-voting/ in production, / locally
const abs  = p => new URL(p, base).href;
const protocol = new pmtiles.Protocol({ metadata: true });
maplibregl.addProtocol('pmtiles', protocol.tile);
export const basins = new pmtiles.PMTiles(abs('tiles/basins-20261207.pmtiles'));
protocol.add(basins);                                  // one header/directory cache for map + lookup
const style = {
  version: 8,
  glyphs: abs('fonts/') + '{fontstack}/{range}.pbf',   // see the brace gotcha below
  sprite: abs('sprites/v4/grayscale'),                 // match the Protomaps flavor used (§4.2)
  state:  { k: { default: 20 } },                      // slider grid index; T_20 = 10^5 (§6.2)
  sources: {
    basins:  { type: 'vector', url: 'pmtiles://' + basins.source.getKey() },
    rivers:  { type: 'vector', url: 'pmtiles://' + abs('tiles/rivers-20261207.pmtiles') },
    context: { type: 'vector', url: 'pmtiles://' + abs('tiles/context-20261207.pmtiles'),
               attribution: '© OpenStreetMap contributors, Protomaps' } },
  layers: [ /* §4, §6 */ ] };
const map = new maplibregl.Map({ container: 'map', style, hash: true });
```

### 2.4 Front-end gotchas
- **Relative paths.** Build every URL from `new URL('.', location.href)`. That way the same files work under `/watershed-voting/`, under any other folder, and on `localhost`. Keep a trailing slash on the page URL. `.htaccess` sets `DirectoryIndex`, and Apache's mod_dir (`DirectorySlash On`, the default) redirects `/watershed-voting` to `/watershed-voting/`. Without that slash, `new URL('.', location.href)` would resolve to the site root.
- **Brace encoding.** `new URL('fonts/{fontstack}/{range}.pbf', base)` percent-encodes `{` `}` (they are in the WHATWG path percent-encode set). MapLibre then never substitutes them. Append the template **after** resolving, as above.
- **`.mjs` MIME type.** Browsers refuse an ES module served as `application/octet-stream`. `.htaccess` maps `.js .mjs → text/javascript`.
- **No `file://`.** Modules and workers need http(s).
- **Python's `http.server` does not support Range.** Tested with Python 3.15.2: `curl -r 0-99` returned `200` with the whole 100,000-byte file. pmtiles.js then throws *"Server returned no content-length header or content-length exceeding request"*. For local work, use one of these:
  - macOS's built-in Apache with the real `.htaccess`. This is how I tested; config recipe in §3.3.
  - `caddy file-server --root site --listen :8000`. Go's file server supports Range. Needs `brew install caddy`.
  - `pmtiles serve` serves `/{name}/{z}/{x}/{y}.mvt`, a different URL scheme from production, so avoid it for parity.
- **One import map**, placed before the first module script. Import maps work in Safari 16.4+, Chrome 89+ and Firefox 108+, which is fine because v6 needs WebGL2 anyway.
- **Cache-busting our own modules.** A nested `import './x.js'` cannot carry a `?v=` query, so `.htaccess` serves our own JS/CSS/JSON/HTML with `Cache-Control: no-cache` (revalidate every time, cheap 304s). Keep the app in 2–3 flat modules plus `modulepreload`, so the revalidations run in parallel rather than as a waterfall. If that is ever too slow, a deploy script can write versioned URLs into the import map.

---

## 3. Hosting on DreamHost: what was measured

### 3.1 Range requests on the owner's existing files (read-only requests)

`curl -sI -r 0-99 URL` (HEAD) **and** `curl -s -r 0-99 -H 'Accept-Encoding: gzip, br' -D - -o /dev/null URL` (GET, as a browser sends it):

| File (existing) | Size | Content-Type | Result |
|---|---|---|---|
| `northinglab.com/erowid/concept_bits.bin` | 9,267,000 | `application/octet-stream` | HEAD and GET: **206**, `Accept-Ranges: bytes`, `Content-Length: 100`, `Content-Range: bytes 0-99/9267000`, **no Content-Encoding**, `Cache-Control: max-age=172800` |
| `erowid/search_ptr.bin` | 579,196 | `application/octet-stream` | Same: **206**, correct. |
| `erowid/map.json` | 13,206,412 | `application/json` | GET with Range: **206**, correct. Full GET with `Accept-Encoding: gzip`: **200 with no compression** (13.2 MB on the wire). `Vary: User-Agent` only. |
| `bacteria/game.js` | 530,155 | `text/javascript` | HEAD with Range: 206. **GET with Range and gzip: `200` and the whole file gzipped (179,909 B). The Range was ignored.** `Cache-Control: no-cache, must-revalidate` (the owner's override). |
| `bacteria/icon.svg` | 1,166 | `image/svg+xml` | **GET with Range and gzip: `206` with `Content-Encoding: gzip` and `Content-Range: bytes 0-99/515`, i.e. a slice of the gzipped stream.** |

Other headers seen on every response: HTTP/2, `Server: Apache`, `Vary: User-Agent` (added by the host), and an ETag made of size and mtime, e.g. `"1c6d-65704675ba0db"`. Default cache lifetimes seen: HTML `max-age=600`, `.json`/`.bin` `max-age=172800` (2 days) plus `Expires`, `.svg` `public, max-age=604800`. The owner reports about 30 days for `.js`. I could not observe that directly, because the only `.js` found already overrides it.

**Reading the results**
- DreamHost serves byte ranges correctly **for anything it does not compress**: octet-stream, JSON and other types missing from its DEFLATE list.
- For types it does compress (JS, SVG, HTML, CSS), a Range request is broken in one of two ways, and both would break PMTiles. A small file comes back as a 206 slice of the gzipped bytes. A larger one comes back as a 200 with the whole file (gigabytes, in the PMTiles case).
- **A HEAD-only check (`curl -sI -r`) hides this.** HEAD returned 206 even for `game.js`. Always test with GET plus `Accept-Encoding`, as a browser does.

### 3.2 Reproduction and cause
On stock **Apache 2.4.62** (macOS `/usr/sbin/httpd`), adding the server-level line `AddOutputFilterByType DEFLATE text/html text/css text/javascript application/javascript image/svg+xml` reproduces both failure modes exactly. A 2.8 KB SVG came back as `206`, `Content-Encoding: gzip`, `Content-Range: bytes 0-99/109`. A 1.1 MB `.js` came back as `200` with gzip and the full body.

The cause is that mod_deflate runs before the byte-range filter:
- When the whole compressed body arrives at once, the byte-range filter slices the compressed bytes.
- When the body streams, the filter gives up and sends a 200.

The fix is to make sure `.pmtiles` responses, and any request with a `Range` header, are never compressed.

### 3.3 The draft `site/.htaccess`, and its test
Sections in the file:
1. **MIME types.** `.pmtiles` → `application/vnd.pmtiles`, the type the PMTiles v3 spec recommends. `.js .mjs` → `text/javascript`. Also `.json`, `.geojson`, `.tsv`/`.csv` (the search index), and `.pbf` (glyphs) → `application/x-protobuf`.
2. **No compression for byte ranges.** `SetEnvIfNoCase Request_URI "\.pmtiles$" no-gzip no-brotli dont-vary`, plus `SetEnvIf Range "." no-gzip no-brotli`.
3. **Compression for text.** DEFLATE for HTML, CSS, JS, JSON, GeoJSON, TSV/CSV, SVG and glyph PBF. DreamHost does not gzip JSON by default.
4. **Caching.** `ExpiresActive Off` and `Header unset Expires` remove DreamHost's defaults (the 30-day `.js` included). The default becomes `Cache-Control: no-cache`. Then, chosen with Apache 2.4 `<If>` expressions on the URL path:
   - `vendor/<name>-<x.y.z>/` → `public, max-age=31536000, immutable`
   - `tiles/<name>-<YYYYMMDD>[a-z].pmtiles` → the same plus `no-transform`
   - any other `.pmtiles` → `no-cache, no-transform`
   - `fonts/`, `sprites/` → 30 days
   - also `X-Content-Type-Options: nosniff`
5. **CORS** (commented out). Only needed if the archives move to another origin. Expose `ETag`, `Content-Range` and `Content-Length`, and allow `Range` and `If-Match`.

Also in the file: `Options -Indexes`, `DirectoryIndex index.html`, and `FileETag MTime Size`. pmtiles.js compares ETags across range requests to notice a file replaced mid-session, so the ETag must be stable. Every comment sits on its own line, because Apache has no trailing comments, and an inline `#` after a directive is a 500 error.

**Test.** Local Apache 2.4.62, `AllowOverride All`, with DreamHost-like server defaults: DEFLATE for HTML/CSS/JS/SVG, and `ExpiresByType` JS 30 days, JSON 2 days, HTML 10 minutes. The draft was copied into `www/watershed-voting/`. `httpd -t` reported "Syntax OK".

Recipe, which also serves for local development with no install. Save as `httpd.conf`, then run `/usr/sbin/httpd -f $PWD/httpd.conf -k start` and later `-k stop`:
```apache
ServerRoot "/usr"
ServerName localhost
Listen 127.0.0.1:8080
LoadModule mpm_prefork_module libexec/apache2/mod_mpm_prefork.so
LoadModule authz_core_module  libexec/apache2/mod_authz_core.so
LoadModule unixd_module       libexec/apache2/mod_unixd.so
LoadModule mime_module        libexec/apache2/mod_mime.so
LoadModule dir_module         libexec/apache2/mod_dir.so
LoadModule headers_module     libexec/apache2/mod_headers.so
LoadModule expires_module     libexec/apache2/mod_expires.so
LoadModule deflate_module     libexec/apache2/mod_deflate.so
LoadModule filter_module      libexec/apache2/mod_filter.so
LoadModule setenvif_module    libexec/apache2/mod_setenvif.so
PidFile /tmp/wsv-httpd.pid
ErrorLog /tmp/wsv-httpd-error.log
TypesConfig /private/etc/apache2/mime.types
# DocumentRoot holds a COPY of site/ named watershed-voting (see below)
DocumentRoot "/path/to/www"
<Directory "/path/to/www">
  AllowOverride All
  Require all granted
</Directory>
# DreamHost-like defaults, so that the .htaccess overrides are exercised:
AddOutputFilterByType DEFLATE text/html text/css text/javascript application/javascript image/svg+xml
ExpiresActive On
ExpiresByType text/javascript "access plus 30 days"
ExpiresByType application/json "access plus 2 days"
```
Refresh the copy with `rsync -a --delete site/ /path/to/www/watershed-voting/`. I first tried a symlink into the repo under `~/Desktop`. httpd could not read it ("(1)Operation not permitted … unable to check htaccess file"), probably macOS privacy protection on Desktop, so keep the copy outside `~/Desktop`, `~/Documents` and `~/Downloads`. With the copy, the recipe worked: `/watershed-voting` → 301 to `/watershed-voting/`, and our JS was served gzip with `no-cache` and no `Expires`.

Results:

| Request | Result with the draft |
|---|---|
| `tiles/basins-20261207.pmtiles`, `-r 0-99`, `Accept-Encoding: gzip, br` | **206**, `Content-Type: application/vnd.pmtiles`, `Content-Range: bytes 0-99/300000`, **no Content-Encoding**, `Cache-Control: public, max-age=31536000, immutable, no-transform` |
| same file, full GET | 200, not compressed, same ETag |
| `tiles/dev.pmtiles`, `-r 1000-1099` | 206, `Cache-Control: no-cache, no-transform` |
| `vendor/maplibre-gl-6.21.0/maplibre-gl.mjs`, full GET | `text/javascript; charset=utf-8`, gzip (1,124,871 → 303,948 B), immutable for a year |
| same, `-r 0-99` with gzip | **206 uncompressed** (the Range bypass works) |
| `js/main.js` | gzip, `Cache-Control: no-cache`, **no Expires** (the 30-day default is defeated) |
| `data/config.json` | gzip, `no-cache` |
| `icon.svg`, `-r 0-99` with gzip | **206 uncompressed** (this was broken without the draft) |
| `fonts/Noto%20Sans%20Regular/0-255.pbf` | `application/x-protobuf`, gzip, `max-age=2592000` |
| `data/places.tsv` (geocoding index, 2.53 MB) | `text/tab-separated-values`, gzip to 1.19 MB, `no-cache` |
| `vendor/maplibre-gl-6.21.0/maplibre-gl-worker.mjs?v=6.21.0` | `text/javascript`, gzip, immutable (the query string does not affect the `<If>` match) |

DreamHost's own server config may differ, for example in module list or brotli. **Run these checks after the first deploy:**
```sh
U=https://northinglab.com/watershed-voting
curl -s -r 0-99 -H 'Accept-Encoding: gzip, br' -D - -o /dev/null $U/tiles/basins-YYYYMMDD.pmtiles  # 206, Content-Range, NO Content-Encoding
curl -s -H 'Accept-Encoding: gzip' -D - -o /dev/null $U/vendor/maplibre-gl-6.21.0/maplibre-gl.mjs   # text/javascript, immutable
curl -s -D - -o /dev/null $U/js/main.js                                                              # Cache-Control: no-cache, no Expires
pmtiles show $U/tiles/basins-YYYYMMDD.pmtiles                                                         # end-to-end Range read
```
If the `<If>` blocks or `Options` were ever refused, the site would return a 500. In that case, delete those lines and use per-folder `.htaccess` files in `vendor/` and `tiles/` instead.

### 3.4 Throughput: a risk to verify
From this machine, repeated range requests to `erowid/concept_bits.bin` gave:

| Request | Result |
|---|---|
| 16 KB | 1.0–3.0 s to first byte |
| 128 KB | 5.6–8.2 s |
| 256 KB | 18 s |
| 1 MB | 60 s |

Steady throughput was about **15–25 KB/s**. On a reused connection, each 16 KB request still had 0.4–1.6 s to first byte. The TLS handshake alone was 0.6–7 s.

On the same connection, jsDelivr delivered 1.1 MB at 477 KB/s and `build.protomaps.com` a 1 MB range at 539 KB/s. The result did not depend on User-Agent (three tried).

This may be specific to this sandbox's network path. **Check from a normal browser:** DevTools → Network, open `northinglab.com/erowid/map.json`, and look at the time and throughput.

If it holds, a 50 KB tile takes about 2–3 s. Mitigations:
- Keep basin tiles at or below about 100 KB (§5).
- Use immutable file names, so repeat visits come from cache.
- Use one basins source rather than one per level.
- If still too slow, serve only the `.pmtiles` from object storage or a CDN (DreamObjects, Cloudflare R2, etc.) and keep the site on DreamHost. That needs the CORS block. Cloudflare's free plan does not cache single files above its per-file limit (512 MB when last documented; check). The basins archive could exceed that.

### 3.5 Deploying with rsync
- **`/usr/bin/rsync` on this macOS (15.5) is openrsync**, "rsync version 2.6.9 compatible". Homebrew's rsync 3.4.1 at `/opt/homebrew/bin/rsync` comes first in `PATH`. Have deploy scripts call the Homebrew one explicitly, or check `rsync --version`.
- Suggested command: `rsync -rlptv --partial --delay-updates --delete-after --exclude .DS_Store site/ USER@HOST:northinglab.com/watershed-voting/`. Leave out `-z`, or add `--skip-compress=pmtiles/pbf/png/gz`: tiles inside `.pmtiles` are already gzipped.
- **Never overwrite a `.pmtiles` in place.**
  1. Upload the new archive under a new dated name.
  2. Then upload the HTML/JSON that points at it.
  3. Delete the old archive a day later, once open sessions have finished with it.

  Browsers hold immutable range responses, so a file replaced under the same URL would mix old and new bytes. pmtiles.js does catch an ETag change on fresh responses and reloads the header (`mustReload`), but cached responses are never revalidated.
- The archive is fully rewritten on every rebuild, so rsync's delta transfer does not help. Expect a full upload of the basins file each time.

---

## 4. Basemap

### 4.1 Options measured

| Option | What it is | Size (z0–8 unless noted) | Self-hosted? | Notes |
|---|---|---|---|---|
| **A. Own thematic tiles** | HydroRIVERS (styled by discharge), HydroLAKES or NE lakes, Natural Earth admin 0/1 boundaries and places, GeoNames place labels | rivers about 50–150 MB (estimate, §4.3); NE layers about 15–40 MB (the NE GeoParquets in `data/interim/natural_earth` total about 60 MB) | yes | Coastline matches HydroSHEDS exactly if land comes from the basins themselves. Labels have to be designed by us. |
| **B. Protomaps planet extract** | OSM vector tiles (earth, water, landuse, landcover, roads, transit, boundaries, places, pois, buildings) | **Measured** on build 20261207, cumulative tile data: z0–6 **45 MB**, z0–7 **191 MB**, z0–8 **566 MB**, z0–9 **1.60 GB**, z0–10 **3.84 GB**, z0–11 **8.15 GB**, z0–15 140 GB | yes | `pmtiles extract https://build.protomaps.com/20261207.pmtiles context-raw.pmtiles --maxzoom=8` (try `--dry-run` first). Style comes from `@protomaps/basemaps` 5.x (flavors light, dark, white, grayscale, black; `lang`; `labelsOnly`). |
| B′. B with layers trimmed | `tile-join -L landuse -L landcover -L pois -o context.pmtiles context-raw.pmtiles` | **≈ 0.1 GB** for z0–8, **≈ 40 MB** for z0–7 (estimate from the measured layer shares below) | yes | Keeps earth, water, roads, boundaries and places. `tile-join` reads and writes `.pmtiles`. |
| C. OpenFreeMap | Public OpenMapTiles-schema tiles and styles: `https://tiles.openfreemap.org/styles/liberty`, `…/bright`, `…/positron` | 0 on our server | **no** (third party) | No key, no stated request limit, commercial use allowed, attribution required (OpenFreeMap, OpenMapTiles, OSM). No SLA. Runs on donations. |

**Measured layer shares in Protomaps tiles.** A byte-weighted sample of 30 tiles at each zoom (uncompressed bytes):

| Zoom | Unique tiles | Compressed size | Mean / max tile | landuse | water | places | roads | landcover | boundaries | earth | pois |
|---|---|---|---|---|---|---|---|---|---|---|---|
| z7 | 6,231 | 146 MB | 23.5 KB / 486 KB | **80.4%** | 8.0% | 4.6% | 4.4% | 1.1% | 0.4% | 0.7% | 0.3% |
| z8 | 20,075 | 375 MB | 18.7 KB / 436 KB | **79.7%** | 9.5% | 3.7% | 4.8% | – | 1.4% | 0.7% | 0.3% |

Scripts: `pmtiles_zoom_sizes.py` and `pmtiles_layer_share.py`, both reading the remote archive's header and directories with Range requests (1.5 MB of directories in total). The z8 count of **20,075 non-empty tiles** is also a handy measure of how many z8 tiles cover land, used in §5.6.

### 4.2 Recommendation: B′ under A
- **Bottom: B′ as context.** Earth, water and boundaries come from a trimmed Protomaps z0–8 extract (≈ 0.1 GB), in a muted flavor (`white` or `grayscale`) so the district colours read.
- **Middle: basin fills**, then **HydroRIVERS** (our own archive) as the main visual, then district outlines.
- **Top: Protomaps label layers**, from `basemaps.layers('context', basemaps.namedFlavor('grayscale'), {lang: 'en', labelsOnly: true})`, so place names sit above the districts.

The vendored `basemaps.js` (38 KB) builds the layer list at runtime with no build step. Alternatively, generate a static style JSON once ("Get style JSON" on maps.protomaps.com, per the Protomaps docs) and edit its URLs. Pair style package 5.x with tiles schema 4.x, and check the result visually after any upgrade.

- **Street context when someone finds their district:** beyond z8 MapLibre overzooms the context tiles. Major roads and towns stay visible, and that is about the precision of the 15″ basin data (~460 m) anyway. If street detail is wanted, offer an opt-in toggle to the OpenFreeMap `positron` style, labelled as external.
- **Coastline mismatch.** The OSM coastline (Protomaps) and the HydroSHEDS coastline (basins and rivers) differ by up to about 0.5–1 km. That is 2–3 px at z8. Draw basins with a little transparency over Protomaps `earth`, or use the basins themselves as the land fill.
- **Why not A alone?** A good multilingual label set (places, countries, seas) is the expensive part of a basemap, and Protomaps gives it to us for about 0.1 GB. A alone is a good fallback if the owner wants zero OSM dependence: NE places plus the GeoNames index already built for search (geocoding.md).

### 4.3 HydroRIVERS as the main visual
Field names are from hydrorivers.md: `DIS_AV_CMS` (mean discharge), `UPLAND_SKM`, `ORD_*`.

- **Do not tile all 8.5 M reaches at every zoom.** Give each reach a minzoom by discharge, e.g. Q ≥ 1000 m³/s → z0; ≥ 300 → z2; ≥ 100 → z3; ≥ 30 → z4; ≥ 10 → z5; ≥ 3 → z6; ≥ 1 → z7; ≥ 0.3 → z8. Drop smaller reaches, or keep them at z8 only.
- Replace `DIS_AV_CMS` by a **discharge class** (for example quarter-decades as a uint8). Then `--coalesce --reorder` (`-ac -ao`) can merge consecutive reaches of the same class, which cuts features and bytes a lot. `line-width` interpolates on the class; `line-color` can ramp on it too.
- Suggested command: `tippecanoe -o rivers-YYYYMMDD.pmtiles -l rivers -Z0 -z8 -ac -ao --hilbert -y q --drop-densest-as-needed rivers.geojsonseq`. Dropping is acceptable for rivers, which are decoration and not data.
- **Size:** 35.9 M km of reaches with vertices about every 0.5 km is about 70 M vertices at full resolution. Keeping Q ≥ 0.3 m³/s at z8 (my rough guess: about half the length) and thinning lower zooms, expect **about 50–150 MB**. A pilot build will tell.
- HydroLAKES (1.43 M polygons, from hydrorivers.md): keep lakes ≥ 1 km² at z6–8 and larger ones at lower zooms, either as a layer in the same archive or as NE 10 m lakes.

### 4.4 Glyphs and sprites (self-hosted)
- **`protomaps/basemaps-assets`** (GitHub; `git clone --depth 1` or the ZIP). Measured from the repo tree:

  | Asset | Files | Size on disk |
  |---|---|---|
  | `fonts/Noto Sans Regular/` | 256 | 6.24 MB |
  | `fonts/Noto Sans Medium/` | 256 | 3.61 MB |
  | `fonts/Noto Sans Italic/` | 256 | 1.22 MB |
  | `fonts/Noto Sans Devanagari Regular v1/` | 256 | 0.40 MB |
  | `sprites/v4/` (light, dark, white, grayscale, black at @1x and @2x) | 20 | 0.15 MB |

  Licences: fonts under SIL OFL (`fonts/OFL.txt`); sprites derived from MIT-licensed tangrams/icons. A browser downloads only the 256-codepoint ranges it needs, typically 50–300 KB.
- Copy `fonts/` and `sprites/v4/` to `site/fonts/` and `site/sprites/v4/`, about 11.5 MB. The folder names contain spaces. MapLibre requests them as `%20`, and Apache serves them unchanged (tested).
- Other glyph sources: the `openmaptiles/fonts` release ZIPs (Noto, Open Sans, etc.), or **maplibre/font-maker**, the tool that built the Protomaps glyphs, for making PBF ranges from any TTF/OTF.

---

## 5. Tiling HydroBASINS levels 1–12

### 5.1 One archive with one layer, rather than per-level files
- **Requests.** Each source in a MapLibre style is fetched separately. Twelve per-level archives mean up to 12 range requests per visible tile, 12 header and directory caches, and 12 worker re-parses on every slider change. One archive means one request per tile, with HTTP/2 fetching tiles in parallel.
- **Shared borders.** tippecanoe's `--no-simplification-of-shared-nodes` (`-pn`) keeps shared nodes and simplifies shared edges identically "if possible". It can only do that for features that are tiled together. Selected districts mix levels side by side (a level-5 district next to a level-9 one), so all levels belong in **one layer of one run**. Otherwise you get slivers and gaps along the borders.
- **Selection.** One layer with level attributes (`l0`, `l1`) lets the filters in districting-methods.md §8.4 address everything as `source-layer: 'basins'`.
- **Cost.** One large file has to be fully re-uploaded on every rebuild. With per-level files it would mostly be re-uploaded anyway, because population changes touch every level.

### 5.2 Remove duplicate geometry first
The HydroBASINS technical documentation (v1c, §2.2) says small sub-basins may "skip a subdivision at the next higher Pfafstetter level", and that skips are coded as **digit 0** in that level's Pfafstetter digit. Such a polygon is a verbatim copy of its parent. Calibration (§5.6) measured the share of copies per level.

Collapse each chain of copies into one node with a level range `l0..l1`, as districting-methods.md does. Measured shares of copies (`PFAF_ID % 10 == 0`) per level, from the merged GeoParquets in `data/interim/hydrobasins/`:

| Level | 4 | 5–8 | 9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|
| Copies | 15.5% | 20–21% | 26% | 32.5% | **85.5%** | **99.6%** |

Collapsing the copies turns 3.79 M polygons (levels 1–12) into **≈ 1.38 M unique nodes**. That removes almost all of levels 11–12 (1,031,785 and 1,034,083 basins against 941,012 at level 10). Before relying on this, spot-check that a digit-0 child's `SUB_AREA` equals its parent's. The Pfafstetter code is a prefix code, which gives two useful properties:
- `PFAF_ID` has no leading zero and one digit per level, so it is **unique across all levels** and below 2^53. It makes a good MVT feature id.
- A parent's id is `floor(id/10)`.

### 5.3 Zoom bands
Use the bands from districting-methods.md §8.4:

| z | 0 | 1 | 2 | 3 | 4 | 5 | 6+ |
|---|---|---|---|---|---|---|---|
| deepest level in the tile | 4 | 5 | 6 | 7 | 8 | 10 | 12 |

Set them per feature as `"tippecanoe": {"minzoom": ZBAND[l0]}` in GeoJSONSeq input. Use per-feature **maxzoom** too:
- A node that can never be a district or a multi-member unit for any slider value, i.e. it is only ever a "frontier" node, is not needed after its children appear. Set its `maxzoom` to the last zoom of its band.
- A node that is never anything for the slider range (`pp ≤ T_min`, so it is always merged into an ancestor) can be **left out of the tiles entirely**. It is never drawn and is never anyone's district. Its area is always covered by an ancestor that is in the tiles.

In sparsely populated regions this pruning removes most of the deep levels.

**Max zoom.** The source grid is 15″ (about 460 m at the equator). A z7 tile at 4096 units has 76 m per unit, and z8 has 38 m, so **z7 already stores the data at full precision**, and MapLibre overzooms from there to street level. In v6 the default `zoomLevelsToOverscale` is 4, so above z11 existing tiles are scaled rather than re-parsed. Adding z8 would grow the archive by about 75% (§5.6). In exchange each tile would cover a quarter of the area, but z7 tiles already average only about 30 KB. **Use max zoom 7** unless the pilot's `--stats` show many z7 tiles above about 150 KB.

### 5.4 Attributes must survive tiling
tippecanoe keeps attributes exactly. Only features that are **dropped or merged** lose or change them. So for this layer:
- **Never use `--drop-densest-as-needed`, `--drop-smallest-as-needed`, `--coalesce-densest-as-needed`, `--coalesce-smallest-as-needed` or `--coalesce`.** Dropping leaves holes in the coverage. Merging gives a merged polygon one feature's attributes, as the tippecanoe README says: "The attributes of the small polygons are *not* preserved". Either one breaks `pop`/`pp`/`pm` logic and the "every point draws exactly one feature" proof.
- **Turn off the implicit limits:** `--no-feature-limit` (`-pf`; the default is 200,000 features per tile) and `--no-tile-size-limit` (`-pk`; the default is 500 KB). Without `-pk`, an oversized tile is re-encoded at lower detail, down to `-m` (7 by default, a 128-unit grid), "before failing if it still doesn't fit" (README). That means coarser geometry, or a failed run.
- **The cost of `-pk`:** no tile is ever cut down, so oversized tiles go out silently. Afterwards run `tippecanoe-decode --stats basins.pmtiles` (it reports each tile's size and feature count). Then:
  - **target:** p95 at or below 150 KB, max at or below 500 KB compressed;
  - **if a band is too heavy:** move its levels one zoom later, or raise `-S`.
- **`--no-tiny-polygon-reduction`** (`-pt`). Otherwise polygons under about 4 square subpixels are replaced by a few squares or dropped, which loses islands and coastal lumps. Density is handled by the zoom bands instead.
- **`--detect-shared-borders` is deprecated** in 2.79.0 ("Use `--no-simplification-of-shared-nodes` instead, which is faster and more correct"). districting-methods.md §8.2 still uses it, so swap it.
- **Types and ids.** `--use-attribute-for-id=id` puts `PFAF_ID` (top of the chain) into the MVT feature id. That is compact, and it lets feature-state and `["id"]` work. tippecanoe moves that attribute out of the properties, so if `tile-join -c` updates (below) are wanted, keep a copy as a normal attribute too. Write counts as integers. `-T name:int` coerces types if the input has floats. Leave out every attribute the client does not read (with `-y` or `-x`). MVT stores each tile layer's values in a deduplicated table, so repeated small integers are almost free. Unique large integers cost roughly 6–10 bytes each (a table entry plus the tag), once per tile in which the feature appears.
- **`-S` (simplification scale) is the main size control:** "You can probably go up to about 10 without too much visible difference." The boundaries are *not* pixel staircases: only 2–3% of segments are axis-aligned (§5.6). But they are dense: about 76 vertices per level-12 polygon, and 98% of vertices survive Douglas-Peucker at 38 m. Going from `-S 1` to `-S 4` cuts the archive to about 45% (§5.6). At z7, `-S 4` means a tolerance of 306 m, still under one source pixel (about 460 m). Douglas-Peucker is the default; `-av` (Visvalingam) is worth one A/B comparison.

**Updating population without re-tiling the geometry.** `tile-join -c pop.csv -o basins-new.pmtiles basins-geom.pmtiles` joins CSV columns onto existing features. The CSV's first column is matched against a feature **attribute** of the same name. This lets you change population sources or the T grid in minutes instead of re-running tippecanoe for an hour. Use `-x` to drop stale columns.

### 5.5 Command (initial)
```sh
tippecanoe -o tiles/basins-$(date +%Y%m%d).pmtiles -l basins -n "watershed districts" \
  -Z0 -z7 --hilbert -P \
  --use-attribute-for-id=id \
  --no-simplification-of-shared-nodes --simplification=5 \
  --no-tiny-polygon-reduction --no-feature-limit --no-tile-size-limit \
  --attribution='HydroBASINS (Lehner & Grill 2013, hydrosheds.org); population: GHS-POP (JRC)' \
  -t "$TMPDIR" \
  data/out/basins.geojsonseq        # one Feature per line, each with "tippecanoe":{"minzoom":..,"maxzoom":..}
tippecanoe-decode --stats tiles/basins-*.pmtiles > data/out/basins-tilestats.json
pmtiles verify tiles/basins-*.pmtiles && pmtiles show tiles/basins-*.pmtiles
```
Notes on the command:
- `-P` (parallel read) requires line-delimited GeoJSON. FlatGeobuf input is also accepted and is fast, but the `"tippecanoe": {minzoom}` extension exists only in GeoJSON. Stay with GeoJSONSeq.
- `-t` points temporary files at a big disk. tippecanoe needs several times the input size.

### 5.6 Size estimate, calibrated on the real geometry
**Method.** A read-only script, `basin_vertex_stats.py`, run with `pipeline/.venv`, read `data/interim/hydrobasins/hybas_lev01…12.parquet`. For each level it counted polygons, vertices and digit-0 copies, and checked whether segments are axis-aligned. It then projected the polygons to Web Mercator and ran shapely Douglas-Peucker at tippecanoe-like tolerances (`S × one tile unit`, where a unit is 1/4096 of a tile).

| Level | Polygons | Raw vertices | Vertices per polygon | Copies | Axis-aligned segments | Vertices at 38 m / 153 m / 306 m / 611 m / 1.2 km tolerance |
|---|---|---|---|---|---|---|
| 4 | 1,342 | 4.70 M | 3,501 | 15.5% | 2.5% | 4.61 / 3.68 / 2.60 / 1.58 / 0.85 M |
| 6 | 16,397 | 12.35 M | 753 | 21.1% | 2.2% | 12.09 / 9.52 / 6.49 / 3.80 / 2.03 M |
| 8 | 190,675 | 34.96 M | 183 | 21.4% | 2.4% | 34.22 / 26.84 / 18.07 / 10.43 / 5.60 M |
| 9 | 508,190 | 55.18 M | 109 | 26.0% | 2.8% | 54.01 / 42.33 / 28.47 / 16.44 / 8.98 M |
| 10 | 941,012 | 75.02 M | 80 | 32.5% | 3.1% | 73.45 / 57.59 / 38.73 / 22.44 / 12.49 M |
| 11 | 1,031,785 | 78.64 M | 76 | 85.5% | 3.1% | 77.00 / 60.38 / 40.61 / 23.55 / 13.14 M |
| 12 | 1,034,083 | 78.73 M | 76 | 99.6% | 3.1% | 77.10 / 60.46 / 40.65 / 23.58 / 13.16 M |

Levels 1–3 together have 6.6 M raw vertices in 364 polygons. Their huge coastline rings simplify heavily.

**Estimate.** For each zoom, add up the non-copy vertices of the levels in that zoom's band (§5.3) at that zoom's tolerance. For tolerances coarser than 1.2 km, extrapolate at ×0.55 per doubling, as measured. Then allow 1.5–2.5 bytes per vertex after MVT encoding and gzip, which also covers attributes and duplication at tile edges. Population pruning is **not** included.

| Settings | Vertices stored (all zooms) | Estimated archive |
|---|---|---|
| `-S 1`, z0–7 | 413 M | 0.6–1.0 GB |
| **`-S 4`, z0–7** | **180 M** (z5 27 M, z6 53 M, z7 91 M) | **0.27–0.45 GB** |
| `-S 6`, z0–7 | 129 M | 0.19–0.32 GB |
| `-S 4`, z0–8 | 314 M | 0.47–0.78 GB |

**Per tile.** There are about 6,200 non-empty z7 tiles (Protomaps z7 count, §4.1), about 1,800 at z6 and about 550 at z5. At `-S 4` that gives these averages:
- z7: about 15 k vertices, about 30 KB.
- z6: about 29 k vertices, about 60 KB.
- **z5: about 49 k vertices and about 2.2 k features, about 100 KB.** z5 is the heaviest because the band pulls in levels 9–10.

Basin density per km² is roughly uniform worldwide, since the subdivision thresholds are areal. Tiles therefore vary mainly with Mercator ground area (equatorial tiles hold about 2× the average) and coastline complexity, so expect maximums of about 3–4× the average. If z5 tiles come out above about 300 KB, move levels 9–10 to z6 (band z5 → L≤8 or L≤9).

**Pruning** (districting-methods.md drops nodes whose parent is always below T_min) removes deep levels in the empty quarter of the land: the Sahara, Arctic, Amazon interior, Australian interior and Tibet. With T_min = 1,000 that might save 20–40%, so expect about **0.2–0.35 GB at `-S 4`**.

**Confirm with a pilot.** Tile one region (for example `eu`, 13.3% of level-12 polygons, or `au`, 8.1%), run `tippecanoe-decode --stats`, and scale up by polygon count.

---

## 6. Client: filters, styling and performance

### 6.1 What a slider change costs in MapLibre v6 (read from the 6.21.0 source)
- **Filters, layout properties, and data-driven paint properties** are evaluated in the **worker when a tile is parsed into buckets**. Any of the following marks the layer's source for reload:
  - `setFilter`;
  - `setGlobalStateProperty`, when the state is referenced in a filter or layout property (`Style._applyGlobalStateChanges` → `_reloadSource`);
  - changing a data-driven paint property (`setPaintProperty` returns "relayout" when either the old or the new value is data-driven).

  **Reload means re-parsing every loaded tile of that source from the raw bytes the worker kept.** Nothing is fetched again, but polygons are triangulated again.
- **feature-state** changes only re-upload paint arrays on the main thread. They need no worker re-parse, and v6 made them up to 3.4× faster (#7550). But feature-state is **not allowed in filters**, and setting it for tens of thousands of features on every tile load costs more than a re-parse. Use it for **hover and selection** only.
- **Layers outside their `minzoom`/`maxzoom` are skipped when a tile is parsed** (`layer.isHidden(zoom)` in the worker), so per-band layers cost nothing outside their band. Layers with identical filter and layout on the same source share one bucket.

### 6.2 Design that follows from this
- **Use one global state value for the slider: the grid index `k`.** The grid is T_k = 10^(3+k/10), as in districting-methods.md §4. Derive T inside the expressions from the same literal table the pipeline used, `['at', ['global-state','k'], ['literal', T_GRID]]`. Filters and per-stop seat attributes then agree exactly, and one `map.setGlobalStateProperty('k', k)` triggers one reload of the **basins source only**. Two state properties would mean two calls and possibly two reloads. The basemap and rivers are separate sources and are untouched.
- **Debounce the slider** (about 150–250 ms after the last input, or on `change` on touch) and snap it to the grid. Expect a few hundred ms per change on a laptop with about 15–25 tiles loaded, and more on phones. Keep the slider value in the URL hash.
- **Filters** (pure mode shown; `P` = `coalesce(pm, pp)` for merged mode):
  ```js
  const T_GRID = Array.from({length: 61}, (_, k) => Math.round(10 ** (3 + k / 10)));  // or load the pipeline's exact table
  const T = ['at', ['global-state', 'k'], ['literal', T_GRID]];
  const district = ['all', ['<=', ['get','pop'], T], ['>', ['get','pp'], T]];
  const unit     = ['all', ['==', ['%', ['get','f'], 2], 1], ['>', ['get','pop'], T]];  // leaf bit (f & 1) && pop > T
  // frontier for band b with deepest level Lz: one layer per band, minzoom/maxzoom = the band's zooms
  const frontier = Lz => ['all', ['>', ['get','pop'], T], ['<=', ['get','l0'], Lz], ['>=', ['get','l1'], Lz],
                                 ['==', ['%', ['get','f'], 4], 0]];   // neither leaf (1) nor virtual (2)
  ```
  Layer set:
  - district fill, `unit` fill (hatched, label `ceil(pop/T)` seats), and a shared outline;
  - **7 frontier fill layers, one per band**. Only one is ever parsed;
  - a hover/selection layer that uses feature-state;
  - labels.

  That is about 12 layers on the basins source.
- **Seat counts on frontier features.** Read the precomputed per-stop attribute with `['match', ['global-state','k'], 0, ['get','s00'], 1, ['get','s01'], …, ['ceil', ['/', ['get','pop'], T]]]`. `match` is the safe choice. A computed key such as `['get', ['concat', 's', …]]` should also work, but test it.
- **Labels.** Polygon-placed symbols repeat in every tile a polygon crosses. For "N districts" and "N seats" labels, write a **separate point layer** (`basin_labels`, polylabel anchors, the same attributes as the polygons). It can go in the same archive, or be generated client-side with `queryRenderedFeatures` and dedupe by id.
- **Size and speed budgets.** Basin tiles at or below about 150 KB compressed (p95). At most about 3k features and 100k vertices per tile. Leave `maxTileCacheSize` at its default unless memory is a problem on phones.
- **Later: MapLibre Tiles (MLT).** v6 decodes MLT (`@maplibre/mlt`; PMTiles tile type 6) as well as MVT. tippecanoe cannot write it, so stay with MVT for v1 and revisit MLT if tile size becomes the bottleneck.

---

## 7. "Find my district": point → chain of basins

**Recommended: decode the max-zoom tile in the browser.**
1. Get the point from geocoding (see geocoding.md: GeoNames index first, then Photon) or `navigator.geolocation` (HTTPS; northinglab.com is HTTPS).
2. Compute the tile at `z = maxzoom`: `x = floor((lon+180)/360·2^z)`, and `y` from the Mercator formula. Call `await basins.getZxy(z, x, y)`. Because it is the same PMTiles instance as the map's (`protocol.add`), the header and directories are already cached, and the tile is often already in the HTTP cache. pmtiles.js returns it decompressed.
3. Run `new VectorTile(new Pbf(data))` on it. For each feature in `basins`, test point-in-polygon in tile coordinates: `px = (lon+180)/360·2^z·extent − x·extent`. Use `loadGeometry()` rings with even-odd ray casting over all rings, which handles holes without having to read the winding order. Expect about 30 lines of code.
4. **Every feature containing the point** is the user's chain of nodes, sorted by `l0`. The max-zoom tile holds every node that can be a district or a multi-member unit for some T. Nodes that are only ever frontier (given a maxzoom) or pruned (`pp ≤ T_min`) are not in it, and they are never anyone's district. For the current T, the user's district is the node with `D(v,T) || U(v,T)`, and the rest of the chain gives the "your basin at level n" breadcrumb. If the breadcrumb must list every level, derive the missing ids from the `PFAF_ID` prefix (`floor(id/10)`) and look up names and populations in a small side-car file. `nid/ne` nested-set ranges or `PFAF_ID` prefixes also give containment for council membership.
5. Highlight the district with feature-state (`{source: 'basins', sourceLayer: 'basins', id}`). Fit the map to the bounding box of the decoded geometry.

Cost: one tile request (often cached) and about 1–5 ms of JS. It is exact to the tile precision (38–76 m), and the coordinates never leave the browser. Points in the sea or on Antarctica find nothing; say so.

**Alternatives considered**
- `map.queryRenderedFeatures(point)` after `flyTo` and `idle`: simple, but it returns only what is currently drawn (filtered, at the current zoom, after loading). Good for **click-to-inspect**, not for search.
- `querySourceFeatures`: only covers tiles already loaded, so the same weakness.
- A separate lookup file, such as a raster of leaf ids (43200 × 17280 at 15″ is 746 M cells, far too big) or a JSON R-tree: not needed, because the vector tile already is a spatial index.
- A server-side lookup: not allowed (static site).

---

## 8. Gotchas (collected)
1. `curl -I` (HEAD) does not show DreamHost's broken compressed ranges. Test with GET plus `Accept-Encoding: gzip`.
2. Never let `.pmtiles` match a DEFLATE type, and never wrap it in gzip at the HTTP level. The tiles inside are already gzipped.
3. Never overwrite a `.pmtiles` in place. Use dated names and long immutable caching.
4. MapLibre v6 has no UMD build. It needs `type="module"`, a JavaScript MIME type for `.mjs`, and the worker file next to the main file.
5. Python `http.server` has no Range support (tested 3.15.2). Use Apache, Caddy or another range-capable server locally.
6. `new URL()` percent-encodes `{}` in glyph or tile templates.
7. Apache `.htaccess` has no trailing comments.
8. `/usr/bin/rsync` is openrsync on macOS 15. Use Homebrew rsync.
9. tippecanoe: the drop and coalesce flags corrupt the district logic. `--detect-shared-borders` is deprecated (use `-pn`). Without `-pk`/`-pf`, oversized tiles are coarsened or the run fails. With them, audit sizes using `tippecanoe-decode --stats`.
10. Data-driven paint changes and global-state in filters both re-parse the source's tiles. Debounce. Feature-state does not work in filters.
11. The DreamHost default caching (30 days for `.js` per the owner, 2 days for `.json`) is overridden by `.htaccess`. Verify after deploying.
12. Protomaps style package major 5 goes with tiles schema 4.x. Pin both, and pin the planet build date used for `extract`.
13. Cloudflare's free plan, if added later, has a per-file cache size limit that a large basins archive may exceed.

---

## 9. Sources (all retrieved 2026-12-07)
- npm registry: `registry.npmjs.org/{maplibre-gl,pmtiles,@protomaps/basemaps,@mapbox/vector-tile,pbf,@mapbox/point-geometry}` (dist-tags, publish times, package.json).
- jsDelivr file listings: `data.jsdelivr.com/v1/packages/npm/maplibre-gl@6.21.0`, `…/pmtiles@4.5.0`, `…/@protomaps/basemaps@5.7.2`. Files inspected in scratch: the `maplibre-gl.mjs` worker URL logic, `setGlobalStateProperty`/`_applyGlobalStateChanges`/`setPaintProperty` relayout logic and the default worker count; in `pmtiles.js`, the Range, ETag and `no-store` handling.
- MapLibre GL JS CHANGELOG at tag v6.21.0: `raw.githubusercontent.com/maplibre/maplibre-gl-js/v6.21.0/CHANGELOG.md` (6.0.0 breaking changes; global-state history; #7550 feature-state speed-up).
- GitHub releases API: maplibre/maplibre-gl-js, felt/tippecanoe, protomaps/go-pmtiles. go-pmtiles `main.go` (subcommands and `extract` flags).
- Homebrew formula API: `formulae.brew.sh/api/formula/{tippecanoe,pmtiles,gdal}.json`. `go-pmtiles.json` returns 404.
- tippecanoe README (felt/tippecanoe main): flags quoted in §5.4, `tile-join` options, `tippecanoe-decode --stats`.
- PMTiles v3 spec (protomaps/PMTiles `spec/v3/spec.md`): "The recommended MIME Type for PMTiles is `application/vnd.pmtiles`."
- Protomaps docs: `docs.protomaps.com/basemaps/maplibre` (layers()/namedFlavor/labelsOnly, glyph and sprite URLs, self-hosting assets), `docs.protomaps.com/pmtiles/cloud-storage` (Range and CORS; nothing Apache-specific).
- Protomaps builds: `build-metadata.protomaps.dev/builds.json`. Header, directories and 60 sampled tiles of `build.protomaps.com/20261207.pmtiles`, read with Range requests.
- `github.com/protomaps/basemaps-assets` (README, `fonts.json`, git tree sizes, licences).
- OpenFreeMap: `openfreemap.org`, `openfreemap.org/quick_start/`.
- HydroSHEDS: `hydrosheds.org/products/hydrobasins`, `…/hydrorivers`, and the HydroBASINS Technical Documentation v1c (`data.hydrosheds.org/file/technical-documentation/HydroBASINS_TechDoc_v1c.pdf`), §2.2 for skip digit 0 and §3.2 for HYBAS_ID/PFAF_ID structure.
- Live HTTP tests against existing files on northinglab.com (read-only GET/HEAD with Range), and a local Apache 2.4.62 test of `site/.htaccess`.
