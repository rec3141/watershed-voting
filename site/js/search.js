// Location search: a built-in GeoNames place list answers first (no network, instant), and
// Photon (photon.komoot.io, free, no key) handles addresses. Design and policy notes:
// docs/research/geocoding.md. Browser geolocation never leaves the page.

const PHOTON = 'https://photon.komoot.io/api/';
const DEBOUNCE_MS = 350;
const MIN_CHARS = 3;
const MIN_INTERVAL_MS = 1000;      // at most ~1 Photon request per second per tab
const PHOTON_LANGS = ['en', 'de', 'fr']; // anything else returns HTTP 400

const lang = (navigator.languages || [navigator.language || 'en'])
  .map((l) => String(l).slice(0, 2).toLowerCase()).find((l) => PHOTON_LANGS.includes(l)) || 'default';
const regionName = (() => {
  try { const dn = new Intl.DisplayNames(['en'], { type: 'region' }); return (cc) => dn.of(cc) || cc; }
  catch { return (cc) => cc; }
})();
const fold = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim().replace(/\s+/g, ' ');

/** Places: [{name, key, cc, adm, lat, lon, pop}] sorted by population, loaded on first focus. */
function loadPlaces(placesUrl, admin1Url) {
  let promise = null;
  return () => promise ??= Promise.all([
    fetch(placesUrl).then((r) => (r.ok ? r.text() : '')),
    fetch(admin1Url).then((r) => (r.ok ? r.text() : '')).catch(() => ''),
  ]).then(([txt, a1]) => {
    const admin = new Map(a1.split('\n').filter(Boolean).map((l) => l.split('\t')));
    const out = [];
    for (const line of txt.split('\n')) {
      if (!line) continue;
      const [name, ascii, cc, adm, lat, lon, pop] = line.split('\t');
      out.push({ name, key: fold(ascii || name), cc, adm: admin.get(`${cc}.${adm}`) || '', lat: +lat, lon: +lon, pop: +pop });
    }
    out.sort((a, b) => b.pop - a.pop);
    return out;
  }).catch(() => []);
}

function localMatches(places, q, limit) {
  const k = fold(q);
  if (!k) return [];
  const starts = [], words = [];
  for (const p of places) {
    if (p.key.startsWith(k)) { starts.push(p); if (starts.length >= limit) break; }
    else if (words.length < limit && p.key.includes(' ' + k)) words.push(p);
  }
  return [...starts, ...words].slice(0, limit).map((p) => ({
    src: 'place', name: p.name, ctx: [p.adm, regionName(p.cc)].filter(Boolean).join(', '),
    lngLat: [p.lon, p.lat], zoom: p.pop > 1e6 ? 8 : p.pop > 1e5 ? 9 : 10,
  }));
}

function photonLabel(p) {
  const street = [p.housenumber, p.street].filter(Boolean).join(' ');
  const parts = [street && street !== p.name ? street : '', p.city || p.locality || p.district, p.state, p.country];
  return [...new Set(parts.filter(Boolean))].filter((x) => x !== p.name).join(', ');
}

/**
 * Wire up the search box.
 * onPick({lngLat:[lon,lat], label, zoom?, bbox?:[w,s,e,n]}) is called when a result is chosen.
 */
export function initSearch({ input, list, status, locate, places, admin1, onPick }) {
  const getPlaces = loadPlaces(places, admin1);
  const cache = new Map();
  let timer = 0, inflight = null, lastSent = 0, pausedUntil = 0, results = [], active = -1;

  function render() {
    list.textContent = '';
    results.forEach((r, i) => {
      const li = document.createElement('li');
      li.id = `opt${i}`;
      li.setAttribute('role', 'option');
      li.setAttribute('aria-selected', String(i === active));
      li.innerHTML = '<span class="r-src"></span><div class="r-name"></div><div class="r-ctx"></div>';
      li.querySelector('.r-src').textContent = r.src === 'place' ? 'place' : 'address';
      li.querySelector('.r-name').textContent = r.name;
      li.querySelector('.r-ctx').textContent = r.ctx;
      li.addEventListener('mousedown', (e) => { e.preventDefault(); choose(i); });
      list.append(li);
    });
    input.setAttribute('aria-expanded', String(results.length > 0));
    input.setAttribute('aria-activedescendant', active >= 0 ? `opt${active}` : '');
  }

  function choose(i) {
    const r = results[i];
    if (!r) return;
    input.value = r.name;
    results = []; active = -1; render();
    status.textContent = '';
    onPick({ lngLat: r.lngLat, label: [r.name, r.ctx].filter(Boolean).join(', '), zoom: r.zoom, bbox: r.bbox });
  }

  async function photon(raw) {
    const key = fold(raw);
    if (cache.has(key)) return cache.get(key);
    const now = Date.now();
    if (now < pausedUntil) throw new Error('address search is resting (rate limited)');
    const wait = lastSent + MIN_INTERVAL_MS - now;
    if (wait > 0) await new Promise((r) => setTimeout(r, wait));
    inflight?.abort();
    inflight = new AbortController();
    const url = new URL(PHOTON);
    url.searchParams.set('q', raw.trim());
    url.searchParams.set('limit', '6');
    url.searchParams.set('lang', lang);
    lastSent = Date.now();
    const res = await fetch(url, { signal: inflight.signal, credentials: 'omit' });
    if (res.status === 429) { pausedUntil = Date.now() + 30000; throw new Error('rate limited'); }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    const out = (data.features || []).map((f) => {
      const p = f.properties;
      // Photon's extent is [west, north, east, south].
      const bbox = p.extent ? [p.extent[0], p.extent[3], p.extent[2], p.extent[1]] : undefined;
      return { src: 'photon', name: p.name || [p.housenumber, p.street].filter(Boolean).join(' ') || '(unnamed)',
        ctx: photonLabel(p), lngLat: f.geometry.coordinates, bbox, zoom: 12 };
    });
    cache.set(key, out);
    return out;
  }

  async function search(raw, { force = false } = {}) {
    const q = raw.trim();
    if (q.length < MIN_CHARS && !force) { results = []; active = -1; render(); return; }
    const local = localMatches(await getPlaces(), q, 6);
    results = local; active = -1; render();
    // Addresses (digits, commas) and thin local results go to Photon; so does Enter.
    const addressy = /\d|,/.test(q) || q.split(' ').length > 2;
    if (!(force || addressy || local.length < 3)) return;
    status.textContent = 'Searching addresses…';
    try {
      const remote = await photon(q);
      if (input.value.trim() !== q) return;            // stale
      const seen = new Set(local.map((r) => fold(r.name)));
      results = [...local.slice(0, addressy ? 2 : 4), ...remote.filter((r) => !seen.has(fold(r.name)))].slice(0, 8);
      status.textContent = results.length ? '' : 'No matches.';
      render();
    } catch (err) {
      if (err.name === 'AbortError') return;
      status.textContent = local.length ? '' : `Address search unavailable (${err.message}); try a town name.`;
    }
  }

  input.addEventListener('focus', () => { getPlaces(); });
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => search(input.value), DEBOUNCE_MS); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' && results.length) { active = (active + 1) % results.length; render(); e.preventDefault(); }
    else if (e.key === 'ArrowUp' && results.length) { active = (active - 1 + results.length) % results.length; render(); e.preventDefault(); }
    else if (e.key === 'Enter') {
      e.preventDefault();
      clearTimeout(timer);
      if (active >= 0) choose(active);
      else search(input.value, { force: true }).then(() => { if (results.length) choose(0); });
    } else if (e.key === 'Escape') { results = []; active = -1; render(); }
  });
  input.addEventListener('blur', () => setTimeout(() => { results = []; active = -1; render(); }, 150));

  locate.addEventListener('click', () => {
    if (!('geolocation' in navigator) || !window.isSecureContext) {
      status.textContent = 'Location needs HTTPS and a browser that supports it.';
      return;
    }
    status.textContent = 'Asking your browser for your location…';
    navigator.geolocation.getCurrentPosition((pos) => {
      status.textContent = '';
      onPick({ lngLat: [pos.coords.longitude, pos.coords.latitude], label: 'Your location', zoom: 10 });
    }, (err) => { status.textContent = `Location unavailable: ${err.message}`; },
    { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 });
  });
}
