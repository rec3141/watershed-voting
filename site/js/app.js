// watershed-voting map. Districting rule and data contract: docs/research/districting-methods.md.
//
// Every feature is a (collapsed) basin node with pop, pp (parent pop), l0..l1 (level range),
// f (flags; 1 = leaf), pf (Pfafstetter code), nid/ne (nested-set range). At threshold T:
//   D: pop <= T < pp            single-member district
//   U: leaf and pop > T         multi-member unit, ceil(pop/T) seats
//   F: frontier (tiles only)    deepest node present at this zoom whose district is deeper
// The predicates live in paint properties driven by MapLibre global state, so dragging the
// slider only repaints.

import * as maplibregl from '../vendor/maplibre-gl-6.21.0/maplibre-gl.mjs';
import { DATA, BANDS, T_MIN, T_MAX, T_DEFAULT, PRESETS, REGIONS, PALETTE } from './config.js';
import { initSearch } from './search.js';

const $ = (s) => document.querySelector(s);
const prefersDark = matchMedia('(prefers-color-scheme: dark)').matches && document.documentElement.dataset.theme !== 'light';
const C = PALETTE[prefersDark ? 'dark' : 'light'];
const nf = new Intl.NumberFormat('en');
const compact = new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 });
const pct = (x) => `${(100 * x).toFixed(x < 0.1 ? 1 : 0)}%`;

// ---------------------------------------------------------------- state & URL
const state = { mode: 'adaptive', T: T_DEFAULT, lvl: 4, colorBy: 'district', at: null, label: '' };
(function readHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.has('T')) state.T = Math.min(T_MAX, Math.max(T_MIN, +h.get('T') || T_DEFAULT));
  if (h.has('lvl')) state.lvl = Math.min(12, Math.max(1, +h.get('lvl') || 4));
  if (h.get('mode') === 'fixed') state.mode = 'fixed';
  if (h.get('color') === 'size') state.colorBy = 'size';
  const at = h.get('at')?.split(',').map(Number);
  if (at?.length === 2 && at.every(Number.isFinite)) state.at = [at[1], at[0]];
})();
function writeHash() {
  const h = new URLSearchParams();
  if (state.mode === 'fixed') { h.set('mode', 'fixed'); h.set('lvl', state.lvl); } else h.set('T', state.T);
  if (state.colorBy === 'size') h.set('color', 'size');
  if (state.at) h.set('at', `${state.at[1].toFixed(4)},${state.at[0].toFixed(4)}`);
  history.replaceState(null, '', `#${h}`);
}

// ---------------------------------------------------------------- slider scale (log)
const SL = 1000;
const t2s = (T) => Math.round((Math.log(T / T_MIN) / Math.log(T_MAX / T_MIN)) * SL);
const s2t = (s) => nice(T_MIN * (T_MAX / T_MIN) ** (s / SL));
function nice(x) { const p = 10 ** (Math.floor(Math.log10(x)) - 1); return Math.round(x / p) * p; }

// ---------------------------------------------------------------- expressions
const G = (k) => ['global-state', k];
const POP = ['get', 'pop'], PP = ['get', 'pp'];
const LEAF = ['==', ['%', ['get', 'f'], 2], 1];
const ADAPT = ['==', G('mode'), 'adaptive'];
const D = ['all', ['<=', POP, G('T')], ['>', PP, G('T')]];
const U = ['all', LEAF, ['>', POP, G('T')]];
const F = (Lz) => ['all', ['!', LEAF], ['>', POP, G('T')], ['<=', ['get', 'l0'], Lz], ['>=', ['get', 'l1'], Lz]];
const FIX = (Lz) => ['all', ['<=', ['get', 'l0'], ['min', G('lvl'), Lz]], ['>=', ['get', 'l1'], ['min', G('lvl'), Lz]]];
const SHOWN = (Lz) => ['case', ADAPT, ['any', D, U, F(Lz)], FIX(Lz)];
const IN_CHAIN = ['all', ['<=', ['get', 'nid'], G('sel')], ['>', ['get', 'ne'], G('sel')], ['!=', ['get', 'nid'], G('sel')]];
const RATIO = ['case', U, ['/', POP, ['*', ['ceil', ['/', POP, G('T')]], G('T')]], ['/', POP, G('T')]];
const PAL = ['match', ['%', ['get', 'nid'], C.districts.length], ...C.districts.slice(0, -1).flatMap((c, i) => [i, c]), C.districts.at(-1)];

function bandLayers(bands, sourceLayer) {
  const src = sourceLayer ? { source: 'basins', 'source-layer': sourceLayer } : { source: 'basins' };
  const layers = [];
  bands.forEach(([minzoom, Lz], i) => {
    const maxzoom = bands[i + 1]?.[0] ?? 24;
    const z = { minzoom, maxzoom };
    layers.push({
      id: `fill-${i}`, type: 'fill', ...src, ...z,
      paint: {
        'fill-color': ['case',
          ['all', ADAPT, F(Lz)], C.frontier,
          ['all', ADAPT, ['==', POP, 0]], C.empty,
          ['all', ADAPT, ['==', G('colorBy'), 'size']], ['interpolate', ['linear'], RATIO, 0, C.ramp[0], 0.5, C.ramp[1], 1, C.ramp[2]],
          PAL],
        'fill-opacity': ['case', SHOWN(Lz), 0.9, 0],
      },
    });
    layers.push({
      id: `line-${i}`, type: 'line', ...src, ...z,
      paint: {
        'line-color': ['case', ['all', ADAPT, U], C.multi, C.line],
        'line-width': ['interpolate', ['linear'], ['zoom'], 1, ['case', ['all', ADAPT, U], 1, 0.3], 8, ['case', ['all', ADAPT, U], 2.2, 1]],
        'line-opacity': ['case', SHOWN(Lz), 0.7, 0],
      },
    });
  });
  const all = { ...src };
  layers.push(
    { id: 'chain', type: 'line', ...all, paint: { 'line-color': C.sel, 'line-width': 1.2, 'line-dasharray': [2, 2], 'line-opacity': ['case', IN_CHAIN, 0.75, 0] } },
    { id: 'sel-casing', type: 'line', ...all, paint: { 'line-color': prefersDark ? '#000' : '#fff', 'line-width': 5, 'line-opacity': ['case', ['==', ['get', 'nid'], G('sel')], 0.9, 0] } },
    { id: 'sel', type: 'line', ...all, paint: { 'line-color': C.sel, 'line-width': 2.4, 'line-opacity': ['case', ['==', ['get', 'nid'], G('sel')], 1, 0] } },
  );
  return layers;
}

// ---------------------------------------------------------------- client-side stats (dev mode)
// In tile mode these come from the districting.json side-car instead (spec §8.2 stage 6).
let NODES = null; // { pop, pp, leaf, l0, l1, nid } typed arrays + total P
function indexNodes(features) {
  const n = features.length;
  const N = { n, pop: new Float64Array(n), pp: new Float64Array(n), leaf: new Uint8Array(n),
    l0: new Uint8Array(n), l1: new Uint8Array(n), P: 0, byNid: new Map() };
  features.forEach((f, i) => {
    const p = f.properties;
    N.pop[i] = p.pop ?? 0; N.pp[i] = p.pp ?? 0; N.leaf[i] = p.f & 1; N.l0[i] = p.l0; N.l1[i] = p.l1;
    if (p.l0 === 1) N.P += N.pop[i];
    N.byNid.set(p.nid, f);
  });
  return N;
}
function seatsAt(T) {
  let S = 0;
  for (let i = 0; i < NODES.n; i++) {
    const pop = NODES.pop[i];
    if (pop <= T && NODES.pp[i] > T) S += pop > 0 ? 1 : 0;
    else if (NODES.leaf[i] && pop > T) S += Math.ceil(pop / T);
  }
  return S;
}
function adaptiveStats(T) {
  const units = [];
  for (let i = 0; i < NODES.n; i++) {
    const pop = NODES.pop[i];
    if (pop <= T && NODES.pp[i] > T) units.push([pop, pop > 0 ? 1 : 0]);
    else if (NODES.leaf[i] && pop > T) units.push([pop, Math.ceil(pop / T)]);
  }
  return summarize(units);
}
function fixedStats(L) {
  const units = [];
  for (let i = 0; i < NODES.n; i++) if (NODES.l0[i] <= L && NODES.l1[i] >= L) units.push([NODES.pop[i], NODES.pop[i] > 0 ? 1 : 0]);
  return summarize(units);
}
function summarize(units) {
  const P = NODES.P;
  let S = 0, empty = 0, multi = 0, multiSeats = 0, within = 0, mal = 0;
  for (const [, s] of units) { S += s; if (!s) empty++; if (s > 1) { multi++; multiSeats += s; } }
  const q = P / S;
  const per = [];
  for (const [pop, s] of units) {
    mal += Math.abs(s / S - pop / P);
    if (!s) continue;
    per.push(pop / s);
    if (Math.abs(pop / s - q) <= 0.1 * q) within += pop;
  }
  per.sort((a, b) => a - b);
  // Median seat's population, weighting each unit by its seat count, approximated by units.
  const median = per.length ? per[per.length >> 1] : 0;
  return { units: units.length, S, empty, multi, multiSeats, q, median, within: within / P, mal: mal / 2 };
}
function solveT(N) {
  let lo = Math.log(T_MIN), hi = Math.log(T_MAX);
  for (let k = 0; k < 40; k++) { const mid = (lo + hi) / 2; if (seatsAt(Math.exp(mid)) > N) lo = mid; else hi = mid; }
  return nice(Math.exp(hi));
}

// ---------------------------------------------------------------- map
const map = new maplibregl.Map({
  container: 'map',
  style: { version: 8, sources: {}, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': C.ocean } }] },
  center: [15, 22], zoom: 1.3, minZoom: 0.5, maxZoom: 13,
  attributionControl: false, dragRotate: false, pitchWithRotate: false,
});
map.touchZoomRotate.disableRotation();
if (DATA.mode === 'geojson') window.wsvMap = map; // dev-only debugging handle
map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
map.addControl(new maplibregl.ScaleControl({ maxWidth: 110 }), 'bottom-right');
map.addControl(new maplibregl.AttributionControl({
  compact: true,
  customAttribution: 'Basins &amp; rivers: <a href="https://www.hydrosheds.org/">HydroSHEDS</a> · Population: <a href="https://human-settlement.emergency.copernicus.eu/">GHSL</a>, EC JRC · <a href="https://www.naturalearthdata.com/">Natural Earth</a>',
}), 'bottom-right');
const marker = new maplibregl.Marker({ color: C.multi });

let BAND_IDS = [];
let hasPop = false;

map.on('load', async () => {
  for (const [k, v] of Object.entries({ mode: state.mode, T: state.T, lvl: state.lvl, colorBy: state.colorBy, sel: -1 })) map.setGlobalStateProperty(k, v);

  const [meta, basins] = await Promise.all([
    fetch(DATA.meta).then((r) => r.json()).catch(() => ({})),
    fetch(DATA.basins).then((r) => r.json()),
  ]);
  hasPop = meta.population != null;
  NODES = indexNodes(basins.features);
  if (!hasPop) setMode('fixed', { silent: true });
  showDevBanner(meta);

  map.addSource('basins', { type: 'geojson', data: basins });
  map.addSource('rivers', { type: 'geojson', data: DATA.rivers });
  map.addSource('borders', { type: 'geojson', data: DATA.borders });
  const layers = bandLayers(BANDS[DATA.mode]);
  BAND_IDS = layers.filter((l) => l.id.startsWith('fill-')).map((l) => l.id);
  const [chain, ...sel] = layers.splice(-3);
  layers.forEach((l) => map.addLayer(l));
  map.addLayer({
    id: 'rivers', type: 'line', source: 'rivers', layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: {
      'line-color': C.river,
      'line-width': ['interpolate', ['linear'], ['zoom'], 1, ['max', 0.4, ['-', 1.6, ['*', ['get', 'sr'], 0.13]]], 8, ['max', 0.8, ['-', 4, ['*', ['get', 'sr'], 0.3]]]],
      'line-opacity': ['interpolate', ['linear'], ['zoom'], 0, ['case', ['<=', ['get', 'sr'], 4], 0.85, 0], 3, ['case', ['<=', ['get', 'sr'], 7], 0.85, 0], 5, 0.85],
    },
  });
  map.addLayer({
    id: 'borders', type: 'line', source: 'borders', layout: { visibility: $('#borders').checked ? 'visible' : 'none' },
    paint: { 'line-color': C.border, 'line-width': ['interpolate', ['linear'], ['zoom'], 1, 0.6, 8, 1.4], 'line-dasharray': [3, 2], 'line-opacity': 0.8 },
  });
  [chain, ...sel].forEach((l) => map.addLayer(l));

  map.on('click', (e) => select(e.lngLat.toArray(), { label: '' }));
  map.on('mousemove', BAND_IDS, () => { map.getCanvas().style.cursor = 'pointer'; });
  map.on('mouseleave', BAND_IDS, () => { map.getCanvas().style.cursor = ''; });

  render();
  if (state.at) select(state.at, { label: '', fly: true, zoom: 6 });
});

// ---------------------------------------------------------------- selection & card
let CHAIN = null; // [{nid, ne, l0, l1, pf, pop, pp, f, a}] sorted by l0

function select(lngLat, { label = '', fly = false, zoom, bbox } = {}) {
  state.at = lngLat; state.label = label;
  marker.setLngLat(lngLat).addTo(map);
  const done = () => { CHAIN = chainAt(lngLat); renderCard(); writeHash(); };
  if (fly) {
    const padding = panelPadding();
    const z = Math.min(zoom ?? 8, MAX_FLY_ZOOM);
    if (bbox && bbox[0] !== bbox[2]) map.fitBounds([[bbox[0], bbox[1]], [bbox[2], bbox[3]]], { padding: { ...padding, top: padding.top + 40, right: padding.right + 40 }, maxZoom: z, duration: 1200 });
    else map.flyTo({ center: lngLat, zoom: z, padding, duration: 1200 });
    map.once('idle', done);
  } else done();
}

// Dev data stops at level 6 (basins ~100 km across), so zooming closer only shows coarse edges.
const MAX_FLY_ZOOM = DATA.mode === 'geojson' ? 7.5 : 11;

/** Keep the side panel (desktop) or bottom sheet (phone) from covering the focus point. */
function panelPadding() {
  const r = $('#panel').getBoundingClientRect();
  const phone = r.width >= innerWidth - 2;
  return phone ? { top: 20, right: 20, left: 20, bottom: r.height + 20 } : { top: 20, right: 20, bottom: 20, left: r.right + 20 };
}

function chainAt(lngLat) {
  const seen = new Map();
  for (const f of map.queryRenderedFeatures(map.project(lngLat), { layers: BAND_IDS })) {
    if (!seen.has(f.properties.nid)) seen.set(f.properties.nid, f.properties);
  }
  return [...seen.values()].sort((a, b) => a.l0 - b.l0);
}

function unitOf(chain) {
  if (!chain?.length) return null;
  if (state.mode === 'fixed') return chain.find((n) => n.l0 <= state.lvl && n.l1 >= state.lvl) ?? chain.at(-1);
  return chain.find((n) => n.pop <= state.T && n.pp > state.T) ?? chain.find((n) => n.f & 1 && n.pop > state.T) ?? null;
}

const dots = (pf) => [...String(pf)].join('·');
function kindOf(n) {
  if (n.l0 === 1) return `Continental region: ${REGIONS[String(n.pf)[0]] ?? ''}`;
  if (n.l0 <= 3) return `Level-${n.l0} grouping of whole river systems (${REGIONS[String(n.pf)[0]] ?? ''})`;
  const d = +String(n.pf).at(-1);
  const what = d === 0 ? 'closed (endorheic) basin' : d % 2 ? 'interbasin: a stretch of main stem and its small side streams' : 'tributary basin';
  return `Level-${n.l0}${n.l1 > n.l0 ? `–${n.l1}` : ''} ${what}`;
}

function renderCard() {
  const card = $('#card');
  const unit = unitOf(CHAIN);
  if (!unit) { card.hidden = true; map.setGlobalStateProperty('sel', -1); return; }
  map.setGlobalStateProperty('sel', unit.nid);
  card.hidden = false;
  const deepest = CHAIN.at(-1);
  const full = String(deepest.pf), head = String(unit.pf);
  $('#card-label').textContent = state.label || 'Selected point';
  $('#card-address').innerHTML = `<b>${dots(head)}</b>${full.length > head.length ? `<span class="muted">·${dots(full.slice(head.length))}</span>` : ''}`;
  $('#card-kind').textContent = kindOf(unit);

  const seats = state.mode === 'adaptive' ? (unit.pop > state.T ? Math.ceil(unit.pop / state.T) : unit.pop > 0 ? 1 : 0) : 1;
  const rows = [
    ['Population', hasPop ? nf.format(unit.pop) : '—'],
    ['Area', `${nf.format(unit.a)} km²`],
  ];
  if (state.mode === 'adaptive') {
    rows.push(['Seats', seats > 1 ? `${seats} <span class="seat-badge">multi-member</span>` : String(seats)]);
    rows.push(['People per seat', seats ? `${nf.format(Math.round(unit.pop / seats))} <span class="muted">(${pct(unit.pop / seats / state.T)} of target)</span>` : 'unpopulated']);
  }
  $('#card-stats').innerHTML = rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('');

  const ul = $('#card-chain');
  ul.textContent = '';
  let below = false;
  for (const n of CHAIN) {
    const li = document.createElement('li');
    if (n.nid === unit.nid) li.className = 'is-unit';
    else if (below) li.className = 'is-below';
    if (n.nid === unit.nid) below = true;
    const lv = n.l1 > n.l0 ? `L${n.l0}–${n.l1}` : `L${n.l0}`;
    const name = n.l0 === 1 ? ` ${REGIONS[String(n.pf)[0]] ?? ''}` : '';
    li.innerHTML = `<span class="lvl">${lv}</span><span><span class="pf">${dots(n.pf)}</span><span class="muted">${name}</span></span><span class="pop">${hasPop ? compact.format(n.pop) : ''}</span>`;
    li.title = `${kindOf(n)} · ${nf.format(n.a)} km²`;
    li.addEventListener('click', () => zoomToNid(n.nid));
    ul.append(li);
  }
  $('#card-note').textContent = below && CHAIN.at(-1).nid !== unit.nid
    ? 'Greyed rows are smaller basins inside your district.'
    : unit.f & 1 && seats > 1 ? 'This is the finest basin in the data, so it elects several members.' : '';
}

function zoomToNid(nid) {
  const f = NODES?.byNid.get(nid);
  if (!f) return;
  let w = 180, s = 90, e = -180, n = -90;
  const walk = (c) => { if (typeof c[0] === 'number') { w = Math.min(w, c[0]); e = Math.max(e, c[0]); s = Math.min(s, c[1]); n = Math.max(n, c[1]); } else c.forEach(walk); };
  walk(f.geometry.coordinates);
  if (e - w > 300) return map.flyTo({ center: state.at, zoom: 2 });
  map.fitBounds([[w, s], [e, n]], { padding: 60, duration: 900, maxZoom: 10 });
}

// ---------------------------------------------------------------- controls
function setMode(mode, { silent = false } = {}) {
  state.mode = mode;
  document.querySelectorAll('button[data-mode]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === mode)));
  $('#adaptive-controls').hidden = mode !== 'adaptive';
  $('#fixed-controls').hidden = mode !== 'fixed';
  if (map.loaded()) map.setGlobalStateProperty('mode', mode);
  if (!silent) render();
}

function render() {
  if (!NODES) return;
  map.setGlobalStateProperty('T', state.T);
  map.setGlobalStateProperty('lvl', state.lvl);
  map.setGlobalStateProperty('colorBy', state.colorBy);
  $('#t-out').textContent = compact.format(state.T);
  $('#t').value = t2s(state.T);
  $('#lvl-out').textContent = state.lvl;
  $('#lvl').value = state.lvl;
  document.querySelectorAll('.presets button').forEach((b) => b.setAttribute('aria-pressed', String(+b.dataset.t === state.T)));
  document.querySelectorAll('[data-color]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.color === state.colorBy)));
  $('#legend-district').hidden = state.colorBy !== 'district' || state.mode !== 'adaptive';
  $('#legend-size').hidden = state.colorBy !== 'size' || state.mode !== 'adaptive';

  if (hasPop) {
    const s = state.mode === 'adaptive' ? adaptiveStats(state.T) : fixedStats(state.lvl);
    if (document.activeElement !== $('#n')) $('#n').value = s.S;
    const rows = state.mode === 'adaptive'
      ? [['Districts', nf.format(s.units)], ['Seats', nf.format(s.S)],
         ['Multi-member units', `${nf.format(s.multi)} <span class="muted">(${nf.format(s.multiSeats)} seats)</span>`],
         ['Unpopulated', nf.format(s.empty)], ['People per seat', `${compact.format(s.q)} <span class="muted">avg</span>`],
         ['Median district', compact.format(s.median)], ['Within ±10% of avg', pct(s.within)],
         ['Malapportionment', `${pct(s.mal)} <span class="muted">MAL</span>`]]
      : [['Basins at this level', nf.format(s.units)], ['Unpopulated', nf.format(s.empty)],
         ['People per basin', `${compact.format(s.q)} <span class="muted">avg</span>`], ['Median basin', compact.format(s.median)],
         ['Within ±10% of avg', pct(s.within)], ['Malapportionment', `${pct(s.mal)} <span class="muted">MAL</span>`]];
    $('#stats-grid').innerHTML = rows.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('');
  }
  if (CHAIN) renderCard();
  writeHash();
}

function showDevBanner(meta) {
  if (DATA.mode !== 'geojson') return;
  const b = $('#dev-banner');
  b.hidden = false;
  b.textContent = `Preview data: basin levels 1–${meta.maxLevel ?? '?'} only, simplified shapes. ` +
    (meta.population != null ? `Population: ${meta.popSource}.` : 'Population not computed yet, so only fixed levels are shown.');
}

$('#t').min = 0; $('#t').max = SL;
$('#t').addEventListener('input', (e) => { state.T = s2t(+e.target.value); render(); });
$('#lvl').addEventListener('input', (e) => { state.lvl = +e.target.value; render(); });
document.querySelectorAll('button[data-mode]').forEach((b) => b.addEventListener('click', () => {
  if (b.dataset.mode === 'adaptive' && !hasPop) return;
  setMode(b.dataset.mode);
}));
document.querySelectorAll('[data-color]').forEach((b) => b.addEventListener('click', () => { state.colorBy = b.dataset.color; render(); }));
$('.presets').append(...PRESETS.map((p) => {
  const b = document.createElement('button');
  b.textContent = p.label; b.title = p.title; b.dataset.t = p.T;
  b.addEventListener('click', () => { state.T = p.T; render(); });
  return b;
}));
$('#n').addEventListener('change', (e) => { const N = Math.max(1, +e.target.value || 1); state.T = solveT(N); render(); });
$('#borders').addEventListener('change', (e) => { if (map.getLayer('borders')) map.setLayoutProperty('borders', 'visibility', e.target.checked ? 'visible' : 'none'); });
$('#legend-district').innerHTML = `<span><i style="background:${C.districts[0]}"></i><i style="background:${C.districts[2]}"></i> one colour per district</span>
  <span><i style="background:transparent;border:2px solid ${C.multi}"></i> multi-member</span>
  <span><i style="background:${C.empty}"></i> unpopulated</span>`;
$('#legend-size').innerHTML = `<div style="flex:1">People per seat, as a share of the target
  <div class="ramp" style="background:linear-gradient(90deg,${C.ramp.join(',')})"></div>
  <div style="display:flex;justify-content:space-between"><span>0%</span><span>50%</span><span>100%</span></div></div>`;
setMode(state.mode, { silent: true });

initSearch({
  input: $('#q'), list: $('#results'), status: $('#search-status'), locate: $('#locate'),
  places: DATA.places, admin1: DATA.admin1,
  onPick: ({ lngLat, label, zoom, bbox }) => select(lngLat, { label, fly: true, zoom, bbox }),
});
