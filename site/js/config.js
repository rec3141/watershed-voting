// Site configuration. All paths are relative: the site is served from /watershed-voting/.

// 'geojson' = dev stand-in built by pipeline/scripts/build_dev_data.py (levels 1-6, one file).
// 'pmtiles' = the real build (tiles/basins-YYYYMMDD.pmtiles, layer "basins", same properties).
export const DATA = {
  mode: 'geojson',
  basins: 'data/dev/basins.geojson',
  rivers: 'data/dev/rivers.geojson',
  borders: 'data/dev/borders.geojson',
  meta: 'data/dev/meta.json',
  places: 'data/places.tsv',
  admin1: 'data/admin1.tsv',
  pmtiles: 'tiles/basins.pmtiles',
};

// Zoom bands: [minzoom, deepest Pfafstetter level present in tiles at that zoom]
// (docs/research/districting-methods.md §8.4). A GeoJSON source carries every level at every
// zoom, so dev mode uses a single band.
export const BANDS = {
  geojson: [[0, 99]],
  pmtiles: [[0, 4], [1, 5], [2, 6], [3, 7], [4, 8], [5, 10], [6, 99]],
};

// Target people per district (log slider).
export const T_MIN = 1e4;
export const T_MAX = 1e9;
export const T_DEFAULT = 761169;

// People per representative in some real lower houses (docs/research/prior-art.md §5.7).
export const PRESETS = [
  { label: 'Ireland', T: 30000, title: 'Irish Dáil: about one TD per 30,000 people' },
  { label: 'UK', T: 107000, title: 'UK Commons: about 107,000 people per MP' },
  { label: 'US House', T: 761169, title: 'US House, 2020 apportionment: 761,169 per seat' },
  { label: 'India', T: 2700000, title: 'Lok Sabha: about 2.7 million people per MP' },
];

// Level-1 HydroBASINS regions by first Pfafstetter digit.
export const REGIONS = {
  1: 'Africa', 2: 'Europe', 3: 'Siberia', 4: 'Asia', 5: 'Australia & Oceania',
  6: 'South America', 7: 'North America', 8: 'Arctic North America', 9: 'Greenland',
};

export const PALETTE = {
  light: {
    ocean: '#d7e3e8', districts: ['#cfe1c4', '#e7dcb5', '#c7dae6', '#e9cdbd', '#d7cfe7', '#bddfd5', '#e8d2dc', '#dbe3b6'],
    line: '#55635f', multi: '#9a4a2f', frontier: '#e4e0d6', empty: '#efede6', river: '#3f7fa3',
    border: '#6d5a7a', sel: '#111a1d', ramp: ['#f4efdf', '#9cc3c9', '#2f6f86'],
  },
  dark: {
    ocean: '#0e171b', districts: ['#2f4a3a', '#4a4630', '#2e4656', '#4f3a31', '#3f3a55', '#28493f', '#4d3644', '#434b2c'],
    line: '#8fa19c', multi: '#e08a6a', frontier: '#2a3230', empty: '#1d2422', river: '#6fb3cc',
    border: '#b9a2c9', sel: '#ffffff', ramp: ['#1f2a28', '#3e7480', '#8fd0e3'],
  },
};
