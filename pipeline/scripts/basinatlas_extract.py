"""Extract BasinATLAS v1.0 attribute tables (no geometry) to Parquet.

Reads the 12 global layers BasinATLAS_v10_lev01..lev12 from the ESRI File
Geodatabase shipped in BasinATLAS_Data_v10.gdb.zip (GDAL OpenFileGDB driver,
no ArcGIS needed) and writes, per level:

  <out>/basinatlas_levNN.parquet   all official columns, keyed by HYBAS_ID
                                   (ArcGIS-only OBJECTID / Shape_Length /
                                   Shape_Area are dropped)

plus <out>/basinatlas_codebook.csv: one row per attribute column, parsed with
the HydroATLAS column syntax <var>_<unit>_<spatial><dimension> and joined to
the variable metadata (source, data year, stored-unit scale factor) taken
from the BasinATLAS Catalog v1.0 / HydroATLAS TechDoc.

Values are written exactly as stored (no rescaling); divide by `scale` from
the codebook to get physical units.

Usage:
  python -I basinatlas_extract.py <BasinATLAS_v10.gdb dir or .gdb.zip> <outdir>
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pyogrio

# ID, variable, source dataset, data year/period represented, stored unit, scale divisor
# (value_in_unit = stored / scale). From BasinATLAS_Catalog_v10.pdf sheets.
VARS = {
    "dis": ("H01", "Natural discharge", "WaterGAP v2.2 (2014), downscaled to 15 arc-sec", "1971-2000 long-term mean, naturalized", "m3/s", 1),
    "run": ("H02", "Land surface runoff", "WaterGAP v2.2 (2014)", "1971-2000 long-term mean", "mm/yr", 1),
    "inu": ("H03", "Inundation extent", "GIEMS-D15", "1993-2004", "% cover", 1),
    "lka": ("H04", "Limnicity (percent lake area)", "HydroLAKES v1.0", "most recent (2016)", "% cover", 10),
    "lkv": ("H05", "Lake volume", "HydroLAKES v1.0", "most recent (2016)", "million m3", 1),
    "rev": ("H06", "Reservoir volume", "GRanD v1.1", "most recent (dams to c. 2010)", "million m3", 1),
    "dor": ("H07", "Degree of regulation", "HydroSHEDS + GRanD v1.1", "dams to c. 2010; flow 1971-2000", "%", 10),
    "ria": ("H08", "River area", "HydroSHEDS + WaterGAP", "1971-2000 flow", "ha", 1),
    "riv": ("H09", "River volume", "HydroSHEDS + WaterGAP", "1971-2000 flow", "thousand m3", 1),
    "gwt": ("H10", "Groundwater table depth", "Fan et al. 2013", "obs. 1927-2009", "cm", 1),
    "ele": ("P01", "Elevation", "EarthEnv-DEM90", "2000-2010 (SRTM/ASTER)", "m a.s.l.", 1),
    "slp": ("P02", "Terrain slope", "EarthEnv-DEM90", "2000-2010", "degrees", 10),
    "sgr": ("P03", "Stream gradient", "EarthEnv-DEM90", "2000-2010", "dm/km", 1),
    "clz": ("C01", "Climate zones (18 classes)", "GEnS (Metzger et al. 2013)", "c. 2000 climate", "class", 1),
    "cls": ("C02", "Climate strata (125 classes)", "GEnS (Metzger et al. 2013)", "c. 2000 climate", "class", 1),
    "tmp": ("C03", "Air temperature", "WorldClim v1.4", "1950-2000 normals", "deg C", 10),
    "pre": ("C04", "Precipitation", "WorldClim v1.4", "1950-2000 normals", "mm", 1),
    "pet": ("C05", "Potential evapotranspiration", "Global-PET v1", "1950-2000", "mm", 1),
    "aet": ("C06", "Actual evapotranspiration", "Global Soil-Water Balance (2010)", "1950-2000", "mm", 1),
    "ari": ("C07", "Global aridity index (P/PET)", "Global Aridity Index v1", "1950-2000", "index", 100),
    "cmi": ("C08", "Climate moisture index", "WorldClim v1.4 + Global-PET v1", "1950-2000", "index", 100),
    "snw": ("C09", "Snow cover extent", "MODIS/Aqua MYD10CM v6", "2002-2015", "% cover", 1),
    "glc": ("L01/L02", "Land cover (GLC2000 classes / extent)", "GLC2000", "2000", "class or % cover", 1),
    "pnv": ("L03/L04", "Potential natural vegetation", "EarthStat (Ramankutty & Foley 1999)", "potential, c. 1700 baseline", "class or % cover", 1),
    "wet": ("L05/L06", "Wetland classes / extent", "GLWD (2004)", "historic (compiled 2004)", "class or % cover", 1),
    "for": ("L07", "Forest cover extent", "GLC2000", "2000", "% cover", 1),
    "crp": ("L08", "Cropland extent", "EarthStat", "c. 2000", "% cover", 1),
    "pst": ("L09", "Pasture extent", "EarthStat", "c. 2000", "% cover", 1),
    "ire": ("L10", "Irrigated area extent (equipped)", "HID v1.0", "2005", "% cover", 1),
    "gla": ("L11", "Glacier extent", "GLIMS (2012)", "1950-2015", "% cover", 1),
    "prm": ("L12", "Permafrost extent", "PZI (Gruber 2012)", "1961-1990 climate", "% cover", 1),
    "pac": ("L13", "Protected area extent", "WDPA Oct 2014", "2014", "% cover", 1),
    "tbi": ("L14", "Terrestrial biomes", "TEOW (Dinerstein et al. 2017)", "most recent (2017)", "class", 1),
    "tec": ("L15", "Terrestrial ecoregions", "TEOW (Dinerstein et al. 2017)", "most recent (2017)", "class", 1),
    "fmh": ("L16", "Freshwater major habitat types", "FEOW (Abell et al. 2008)", "most recent (2008)", "class", 1),
    "fec": ("L17", "Freshwater ecoregions", "FEOW (Abell et al. 2008)", "most recent (2008)", "class", 1),
    "cly": ("S01", "Clay fraction in soil", "SoilGrids1km (2014)", "most recent", "%", 1),
    "slt": ("S02", "Silt fraction in soil", "SoilGrids1km (2014)", "most recent", "%", 1),
    "snd": ("S03", "Sand fraction in soil", "SoilGrids1km (2014)", "most recent", "%", 1),
    "soc": ("S04", "Organic carbon content in soil", "SoilGrids1km (2014)", "most recent", "t/ha", 1),
    "swc": ("S05", "Soil water content", "Global Soil-Water Balance (2010)", "1950-2000", "%", 1),
    "lit": ("S06", "Lithological classes", "GLiM (2012)", "1965-2012", "class", 1),
    "kar": ("S07", "Karst area extent", "Rock Outcrops v3.0 (2006)", "most recent (2006)", "% cover", 1),
    "ero": ("S08", "Soil erosion", "GloSEM v1.2", "2012", "kg/ha/yr", 1),
    "pop": ("A01", "Population count", "GPW v4 (CIESIN 2016)", "2010", "people (stored as thousands, float32)", 0.001),
    "ppd": ("A02", "Population density", "GPW v4 (CIESIN 2016)", "2010", "people/km2", 1),
    "urb": ("A03", "Urban extent (GHS-SMOD classes 2-3)", "GHS-SMOD R2016A", "2015", "% cover", 1),
    "nli": ("A04", "Nighttime lights", "DMSP-OLS v4", "2008", "DN index 0-63", 100),
    "rdd": ("A05", "Road density", "GRIP v4 (2018)", ">1997 (compiled 2018)", "m/km2", 1),
    "hft": ("A06", "Human footprint", "Human Footprint v2 (Venter et al. 2016)", "1993 (x93) / 2009 (x09)", "index 0-50", 10),
    "gad": ("A07", "Country (GADM majority)", "GADM v2.0", "2012", "id (see Legends xlsx)", 1),
    "gdp": ("A08", "GDP PPP (sav = per capita; ssu/usu = total)", "Kummu et al. 2018 v2", "2015 (2011 intl. USD)", "USD", 1),
    "hdi": ("A09", "Human development index", "Kummu et al. 2018 v2", "2015", "index 0-1", 1000),
}
SPATIAL = {"c": "reach catchment", "l": "lake", "p": "pour point", "r": "reach", "s": "sub-basin",
           "u": "upstream watershed", "v": "lake vicinity"}
DIM = {"av": "average", "yr": "annual average", "mn": "minimum", "mx": "maximum", "lt": "long-term maximum",
       "mj": "spatial majority", "se": "spatial extent %", "su": "sum", "va": "value"}
DROP = {"OBJECTID", "Shape_Length", "Shape_Area", "SHAPE_Length", "SHAPE_Area"}
# The GDB stores these integer IDs as float64; HydroBASINS shapefiles use int64.
INT_IDS = ["HYBAS_ID", "NEXT_DOWN", "NEXT_SINK", "MAIN_BAS", "SORT", "PFAF_ID"]  # PFAF_ID is float64 at levels 10-12
RENAME = {"ORDER_": "ORDER"}  # ArcGIS renamed the reserved word; match HydroBASINS
COL_RE = re.compile(r"^([a-z]{3})_([a-z0-9]{2})_([a-z])([a-z0-9]{2})$")
MONTHLY = {"tmp", "pre", "pet", "aet", "cmi", "snw", "swc"}


def resolve(src: Path) -> str:
    if src.suffix == ".zip":
        # GDAL can read a .gdb inside a zip through /vsizip/
        import zipfile
        with zipfile.ZipFile(src) as z:
            gdbs = sorted({n.split(".gdb/")[0] + ".gdb" for n in z.namelist() if ".gdb/" in n})
        if len(gdbs) != 1:
            raise SystemExit(f"expected one .gdb in zip, found {gdbs}")
        return f"/vsizip/{src.resolve()}/{gdbs[0]}"
    return str(src)


def describe(col: str) -> dict:
    m = COL_RE.match(col)
    if not m:
        return {"column": col, "var": "", "id": "", "variable": "HydroBASINS core field"}
    var, unit, sp, dim = m.groups()
    v = VARS.get(var, ("?", "?", "?", "?", "?", 1))
    if dim.isdigit():
        if var == "hft":
            dim_desc = {"93": "year 1993", "09": "year 2009"}[dim]
        elif var in MONTHLY:
            dim_desc = f"month {dim}"
        else:
            dim_desc = f"class {dim} (see legend {var}_cl)"
    elif dim[0] == "g":
        dim_desc = f"class group {dim[1]}"
    else:
        dim_desc = DIM.get(dim, dim)
    scale = v[5]
    unit_desc = v[4]
    if unit == "cl":
        unit_desc = "class id (see legends)"
    elif unit == "pc" and var in ("glc", "pnv", "wet"):
        unit_desc = "% cover"
    return {"column": col, "var": var, "id": v[0], "variable": v[1], "spatial": SPATIAL.get(sp, sp),
            "dimension": dim_desc, "unit_key": unit, "stored_unit": unit_desc, "scale": scale,
            "source": v[2], "data_year": v[3]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--legends", type=Path, default=None,
                    help="HydroATLAS_v10_Legends.xlsx (inside the zip); exported as basinatlas_legends.csv")
    a = ap.parse_args()
    a.outdir.mkdir(parents=True, exist_ok=True)
    path = resolve(a.src)
    layers = [name for name, _ in pyogrio.list_layers(path)]
    print("layers:", layers, flush=True)

    allcols: dict[str, set[int]] = {}
    sentinel: dict[str, int] = {}  # column -> count of -9999 (no-data) values, summed over levels
    for lev in range(1, 13):
        layer = f"BasinATLAS_v10_lev{lev:02d}"
        if layer not in layers:
            print(f"missing {layer}", file=sys.stderr)
            continue
        df = pyogrio.read_dataframe(path, layer=layer, read_geometry=False, use_arrow=True)
        df = pd.DataFrame(df)  # plain pandas
        df = df.drop(columns=[c for c in df.columns if c in DROP]).rename(columns=RENAME)
        for c in INT_IDS:
            if c in df:
                assert (df[c] % 1 == 0).all(), f"{layer}.{c} has non-integers"
                df[c] = df[c].astype("int64")
        assert df["HYBAS_ID"].is_unique, f"{layer}: HYBAS_ID not unique"
        df = df.sort_values("HYBAS_ID").reset_index(drop=True)
        tbl = pa.Table.from_pandas(df, preserve_index=False)
        tbl = tbl.replace_schema_metadata({
            b"source": b"BasinATLAS v1.0 (Linke et al. 2019, doi:10.1038/s41597-019-0300-6), figshare 10.6084/m9.figshare.9890531",
            b"license": b"CC-BY 4.0 (collective database; some columns ODbL 1.0, see catalog)",
            b"layer": layer.encode(),
        })
        out = a.outdir / f"basinatlas_lev{lev:02d}.parquet"
        pq.write_table(tbl, out, compression="zstd")
        for c in df.columns:
            allcols.setdefault(c, set()).add(lev)
            if pd.api.types.is_numeric_dtype(df[c]):
                k = int((df[c] == -9999).sum())
                if k:
                    sentinel[c] = sentinel.get(c, 0) + k
        print(f"{layer}: {len(df):>8} rows x {df.shape[1]} cols -> {out.name} ({out.stat().st_size / 1e6:.1f} MB)", flush=True)

    rows = []
    for c, levs in allcols.items():
        d = describe(c)
        d["levels"] = "all" if len(levs) == 12 else ",".join(map(str, sorted(levs)))
        d["n_nodata_-9999_all_levels"] = sentinel.get(c, 0)
        rows.append(d)
    cb = pd.DataFrame(rows)
    cb.to_csv(a.outdir / "basinatlas_codebook.csv", index=False)
    print(f"codebook: {len(cb)} columns ({(cb['var'] != '').sum()} attribute columns)", flush=True)

    if a.legends:
        # one long table: legend (sheet = column prefix, e.g. gad_id, glc_cl), id, name, extra columns
        frames = []
        for sheet in pd.ExcelFile(a.legends).sheet_names:
            if "_" not in sheet:
                continue  # cover sheet
            d = pd.read_excel(a.legends, sheet_name=sheet)
            d = d.rename(columns={d.columns[0]: "id", d.columns[1]: "name"})
            d.insert(0, "legend", sheet)
            extra = [c for c in d.columns if c not in ("legend", "id", "name")]
            d["extra"] = (d[extra].apply(lambda r: "; ".join(f"{k}={v}" for k, v in r.items() if pd.notna(v)), axis=1)
                          if extra else "")
            frames.append(d[["legend", "id", "name", "extra"]])
        lg = pd.concat(frames, ignore_index=True)
        lg.to_csv(a.outdir / "basinatlas_legends.csv", index=False)
        print(f"legends: {len(lg)} rows from {lg['legend'].nunique()} sheets", flush=True)


if __name__ == "__main__":
    main()
