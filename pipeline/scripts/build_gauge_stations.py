"""Build a unified stream-gauge station table (data/interim/gauges/stations.parquet).

Sources (each optional; skipped with a warning if its raw files are missing):
  grdc      GRDC station catalogue (daily export on ftp.bafg.de) + per-country licence
            table + GRDC-Caravan membership (CC BY 4.0 subset)
  hydat     Water Survey of Canada HYDAT SQLite
  usgs      USGS Water Data APIs (monitoring-locations + statistics observationIntervals WY)
  nrfa      UK National River Flow Archive station-info API (CSV)
  estreams  EStreams v1.4 gauge catalogue + hydro-climatic signatures (Europe)
  gsha      GSHA v1.3 (global; yearly streamflow indices + HydroRIVERS match table)
  gsim      GSIM v1.0 (global; metadata + yearly indices)

Every input row is kept. Records describing the same physical gauge are grouped
(`group_id`) using explicit cross-references (national ids, GRDC numbers) first and
then a conservative spatial+area match between different sources; one record per
group is flagged `preferred` (national services > EStreams > GRDC > GSHA > GSIM).

Usage:
  python -I build_gauge_stations.py RAW_GAUGES_DIR OUT_PARQUET
    RAW_GAUGES_DIR = data/raw/gauges (expects subdirs grdc/, hydat/, usgs/, ...)
"""

from __future__ import annotations

import argparse
import glob
import gzip
import io
import json
import re
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

SQMI_TO_KM2 = 2.589988110336
CFS_TO_CMS = 0.028316846592
COLS = [
    "uid", "source", "source_id", "name", "river", "country", "lat", "lon",
    "lat_snap", "lon_snap", "area_km2", "area_est_km2", "mean_flow_m3s",
    "mean_flow_n_years", "mean_flow_first_year", "mean_flow_last_year",
    "record_first_year", "record_last_year", "active", "grdc_no", "national_id",
    "hyriv_id_ref", "license", "redistribution", "notes",
]
SOURCE_RANK = {"usgs": 1, "hydat": 1, "nrfa": 1, "estreams": 2, "grdc": 3, "gsha": 4, "gsim": 5}
ACTIVE_SINCE = 2024  # record_last_year >= this -> considered active (data to ~2025/26)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def finish(df: pd.DataFrame, source: str) -> pd.DataFrame:
    df = df.copy()
    df["source"] = source
    df["source_id"] = df["source_id"].astype(str)
    df["uid"] = source + ":" + df["source_id"]
    for c in COLS:
        if c not in df:
            df[c] = pd.NA
    df = df[COLS]
    for c in ["lat", "lon", "lat_snap", "lon_snap", "area_km2", "area_est_km2", "mean_flow_m3s"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    for c in ["mean_flow_n_years", "mean_flow_first_year", "mean_flow_last_year",
              "record_first_year", "record_last_year"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").round().astype("Int32")
    df.loc[df["area_km2"] <= 0, "area_km2"] = np.nan
    df.loc[df["mean_flow_m3s"] < 0, "mean_flow_m3s"] = np.nan
    # active = recent data; leave NA when unknown
    if source in ("estreams", "gsha", "gsim"):  # frozen compilations: status unknown
        df["active"] = pd.array([pd.NA] * len(df), dtype="boolean")
    elif df["active"].isna().all():
        df["active"] = (df["record_last_year"] >= ACTIVE_SINCE).astype("boolean")
    log(f"  {source}: {len(df)} stations, {df['mean_flow_m3s'].notna().sum()} with mean flow")
    return df


# --------------------------------------------------------------------------- GRDC
def load_grdc(raw: Path) -> pd.DataFrame | None:
    d = raw / "grdc"
    kat = sorted(d.glob("GRDC_Katalog_*.xlsx"))
    if not kat:
        return None
    g = pd.read_excel(kat[-1], keep_default_na=False, na_values=[""])  # "NA" = Namibia
    lic = pd.read_excel(d / "GRDC_Country_Licences_website.xlsx")
    lic["cc"] = lic["Country"].str[:2]
    # a country is "yes" only if every listed provider allows redistribution
    lic_ok = lic.groupby("cc")["Redistribution"].agg(lambda s: (s == "Yes").all())
    lic_name = lic.groupby("cc")["License"].agg(lambda s: " / ".join(sorted(set(map(str, s)))))
    cara = None
    cf = list((raw / "grdc_caravan").rglob("attributes_additional_grdc.csv"))
    if cf:
        cara = pd.read_csv(cf[0])
        cara["grdc_no"] = cara["gauge_id"].str.replace("GRDC_", "").astype(int)
        cara = cara.set_index("grdc_no")
    out = pd.DataFrame({
        "source_id": g["grdc_no"].astype(int),
        "grdc_no": g["grdc_no"].astype(int).astype(str),
        "name": g["station"], "river": g["river"], "country": g["country"],
        "lat": g["lat"], "lon": g["long"],
        "area_km2": g["area"].where(g["area"] > 0),
        "mean_flow_m3s": pd.to_numeric(g["lta_discharge"], errors="coerce"),
        "record_first_year": g["t_start"], "record_last_year": g["t_end"],
        "mean_flow_first_year": g["t_start"], "mean_flow_last_year": g["t_end"],
        "mean_flow_n_years": g["t_yrs"],
        "national_id": g["nat_id"].astype("string").where(~g["nat_id"].astype(str).isin(["-", "n.a.", "nan"])),
    })
    cc = out["country"].astype(str)
    in_cara = out["source_id"].isin(cara.index) if cara is not None else False
    out["license"] = np.where(
        in_cara, "CC BY 4.0 (GRDC-Caravan subset)",
        "GRDC data policy; national licence: " + cc.map(lic_name).fillna("none listed"))
    out["redistribution"] = np.where(in_cara | cc.map(lic_ok).fillna(False).astype(bool), "yes", "no")
    if cara is not None:
        j = out["source_id"].map(cara["lat_pp"]), out["source_id"].map(cara["long_pp"])
        out["lat_snap"], out["lon_snap"] = j
        out["area_est_km2"] = out["source_id"].map(cara["area_shp"])
        out["notes"] = out["source_id"].map("grdc_caravan_snap_quality=" + cara["quality"].astype(str))
    return finish(out, "grdc")


# --------------------------------------------------------------------------- HYDAT
US_STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT "
                "NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())


def load_hydat(raw: Path, tmpdir: Path) -> pd.DataFrame | None:
    d = raw / "hydat"
    dbs = sorted(d.glob("Hydat*.sqlite3")) or sorted(tmpdir.glob("**/Hydat*.sqlite3"))
    if not dbs:
        zips = sorted(d.glob("Hydat_sqlite3_*.zip"))
        if not zips:
            return None
        try:
            with zipfile.ZipFile(zips[-1]) as z:
                member = [m for m in z.namelist() if m.endswith(".sqlite3")][0]
                z.extract(member, tmpdir)
        except (zipfile.BadZipFile, IndexError) as e:
            log(f"  hydat: cannot open {zips[-1]} ({e})")
            return None
        dbs = sorted(tmpdir.glob("**/*.sqlite3"))
    con = sqlite3.connect(f"file:{dbs[-1]}?mode=ro", uri=True)
    st = pd.read_sql("SELECT * FROM STATIONS", con)
    # monthly records -> complete calendar years (12 full months)
    m = pd.read_sql(
        "SELECT STATION_NUMBER, YEAR, MONTH, FULL_MONTH, NO_DAYS, MONTHLY_MEAN, MONTHLY_TOTAL "
        "FROM DLY_FLOWS", con)
    rng = pd.read_sql("SELECT * FROM STN_DATA_RANGE WHERE DATA_TYPE='Q'", con)
    reg = pd.read_sql("SELECT STATION_NUMBER, REGULATED FROM STN_REGULATION", con)
    ver = pd.read_sql("SELECT * FROM VERSION", con)
    con.close()
    log(f"  hydat version: {ver.to_dict('records')}")
    full = m[(m["FULL_MONTH"] == 1) & m["MONTHLY_TOTAL"].notna()]
    yr = full.groupby(["STATION_NUMBER", "YEAR"]).agg(
        n=("MONTH", "size"), tot=("MONTHLY_TOTAL", "sum"), days=("NO_DAYS", "sum"))
    yr = yr[yr["n"] == 12]
    yr["mean"] = yr["tot"] / yr["days"]
    yr = yr.reset_index()
    agg = yr.groupby("STATION_NUMBER").agg(
        mean_flow_m3s=("mean", "mean"), mean_flow_n_years=("mean", "size"),
        mean_flow_first_year=("YEAR", "min"), mean_flow_last_year=("YEAR", "max"))
    rng = rng.groupby("STATION_NUMBER").agg(first=("YEAR_FROM", "min"), last=("YEAR_TO", "max"))
    st = st.join(agg, on="STATION_NUMBER").join(rng, on="STATION_NUMBER")
    st = st[st["first"].notna()]  # keep stations with a discharge record
    regulated = reg.set_index("STATION_NUMBER")["REGULATED"].reindex(st["STATION_NUMBER"]).values
    prov = st["PROV_TERR_STATE_LOC"].astype(str)
    out = pd.DataFrame({
        "source_id": st["STATION_NUMBER"], "national_id": st["STATION_NUMBER"],
        "name": st["STATION_NAME"], "country": np.where(prov.isin(US_STATES), "US", "CA"),
        "lat": st["LATITUDE"], "lon": st["LONGITUDE"],
        "area_km2": st["DRAINAGE_AREA_GROSS"],
        "area_est_km2": st["DRAINAGE_AREA_EFFECT"],
        "mean_flow_m3s": st["mean_flow_m3s"], "mean_flow_n_years": st["mean_flow_n_years"],
        "mean_flow_first_year": st["mean_flow_first_year"],
        "mean_flow_last_year": st["mean_flow_last_year"],
        "record_first_year": st["first"], "record_last_year": st["last"],
        "active": (st["HYD_STATUS"] == "A").astype("boolean"),
        "license": "Open Government Licence - Canada", "redistribution": "yes",
    })
    flags = np.where(pd.Series(regulated).fillna(0).astype(int).values == 1, "regulated", "")
    flags = np.where(st["RHBN"].fillna(0).astype(int).values == 1,
                     np.char.add(flags.astype(str), np.where(flags != "", ";RHBN", "RHBN")), flags)
    flags = np.where(st["mean_flow_m3s"].isna().values,
                     np.char.add(flags.astype(str), np.where(flags != "", ";no_complete_year", "no_complete_year")),
                     flags)  # mostly seasonal (open-water only) stations
    out["notes"] = pd.Series(flags, index=out.index).replace("", pd.NA)
    out["river"] = pd.NA  # HYDAT has no separate river field (embedded in STATION_NAME)
    return finish(out, "hydat")


# --------------------------------------------------------------------------- USGS
TERR = {"72": "PR", "78": "VI", "66": "GU", "60": "AS", "69": "MP"}


def load_usgs(raw: Path) -> pd.DataFrame | None:
    d = raw / "usgs"
    wy_files = sorted(glob.glob(str(d / "wy" / "*.json.gz")))
    if not wy_files:
        return None
    sites = {}
    for fn in glob.glob(str(d / "sites" / "*.json.gz")):
        for f in json.load(gzip.open(fn, "rt")).get("features", []):
            p = f["properties"]
            sites[f["id"]] = (p.get("drainage_area"), p.get("contributing_drainage_area"))
    rows = {}
    for fn in wy_files:
        for f in json.load(gzip.open(fn, "rt")).get("features", []):
            p = f["properties"]
            mid = p["monitoring_location_id"]
            best = None
            for ts in p["data"]:
                if ts["parent_statistic_id"] != "00003" or ts["parameter_code"] != "00060":
                    continue
                vals = [v for v in ts["values"] if v["interval_type"] == "water_year"]
                comp = [float(v["value"]) for v in vals
                        if v["sample_count"] >= 365 and v["value"] not in (None, "")]
                yrs_c = [int(v["end_date"][:4]) for v in vals
                         if v["sample_count"] >= 365 and v["value"] not in (None, "")]
                allyrs = [int(v["end_date"][:4]) for v in vals]
                cand = (len(comp), comp, yrs_c, allyrs, ts["unit_of_measure"])
                if best is None or cand[0] > best[0]:
                    best = cand
            if best is None:
                continue
            n, comp, yrs_c, allyrs, unit = best
            factor = CFS_TO_CMS if unit == "ft^3/s" else 1.0
            lon, lat = (f.get("geometry") or {}).get("coordinates", [None, None])[:2]
            da, cda = sites.get(mid, (None, None))
            prev = rows.get(mid)
            if prev is not None and prev["mean_flow_n_years"] >= n:
                continue
            rows[mid] = {
                "source_id": mid.split("-", 1)[1], "national_id": mid.split("-", 1)[1],
                "name": p.get("monitoring_location_name"),
                "country": TERR.get(p.get("state_code"), "US"),
                "lat": lat, "lon": lon,
                "area_km2": da * SQMI_TO_KM2 if da else np.nan,
                "area_est_km2": cda * SQMI_TO_KM2 if cda else np.nan,
                "mean_flow_m3s": np.mean(comp) * factor if n else np.nan,
                "mean_flow_n_years": n,
                "mean_flow_first_year": min(yrs_c) if n else np.nan,
                "mean_flow_last_year": max(yrs_c) if n else np.nan,
                "record_first_year": min(allyrs) if allyrs else np.nan,
                "record_last_year": max(allyrs) if allyrs else np.nan,
            }
    out = pd.DataFrame(rows.values())
    out["license"] = "Public domain (USGS)"
    out["redistribution"] = "yes"
    out["notes"] = np.where(out["area_est_km2"].notna(), "area_est=contributing_drainage_area", None)
    return finish(out, "usgs")


# --------------------------------------------------------------------------- NRFA
def load_nrfa(raw: Path) -> pd.DataFrame | None:
    f = raw / "nrfa" / "nrfa_station_info.csv"
    if not f.exists():
        return None
    n = pd.read_csv(f, low_memory=False)
    s = pd.to_datetime(n["gdf-start-date"], errors="coerce")
    e = pd.to_datetime(n["gdf-end-date"], errors="coerce")
    out = pd.DataFrame({
        "source_id": n["id"], "national_id": n["id"].astype(str),
        "name": n["name"], "river": n["river"], "country": "GB",
        "lat": n["latitude"], "lon": n["longitude"], "area_km2": n["catchment-area"],
        "mean_flow_m3s": n["gdf-mean-flow"],
        "mean_flow_n_years": (e - s).dt.days / 365.25,
        "mean_flow_first_year": s.dt.year, "mean_flow_last_year": e.dt.year,
        "record_first_year": s.dt.year, "record_last_year": e.dt.year,
        "active": n["closed"].isna().astype("boolean") if "closed" in n else pd.NA,
        # UKCEH click-through terms for API data: no re-publication for download without
        # prior agreement, caching <= 30 days -> treat as not redistributable.
        "license": "NRFA API terms (UKCEH click-through); acknowledge 'Data from the UK National River Flow Archive'",
        "redistribution": "no",
    })
    return finish(out, "nrfa")


# --------------------------------------------------------------------------- EStreams
def _read_zip_csv(zpath: Path, suffix: str, **kw) -> pd.DataFrame:
    with zipfile.ZipFile(zpath) as z:
        name = [m for m in z.namelist() if m.endswith(suffix) and "__MACOSX" not in m][0]
        return pd.read_csv(io.BytesIO(z.read(name)), **kw)


def _estreams_redis(v) -> str:
    """Map EStreams' free-text `license_redistribution` to yes/no/check."""
    v = str(v).strip().lower()
    if v.startswith("no-redistribution"):
        return "no"
    if any(k in v for k in ("cc", "dl-de", "nlod", "allowed", "can be published", "psi")):
        return "yes"
    return "check"  # '-' = unknown


def load_estreams(raw: Path) -> pd.DataFrame | None:
    d = raw / "estreams"
    if not (d / "streamflow_gauges.zip").exists():
        return None
    g = _read_zip_csv(d / "streamflow_gauges.zip", "estreams_gauging_stations.csv")
    cat = _read_zip_csv(d / "streamflow_gauges.zip", "estreams_streamflow_catalogue.csv")
    sig = _read_zip_csv(d / "hydroclimatic_signatures.zip", "estreams_hydrometeo_signatures.csv",
                        index_col=0)
    g = g.join(sig[["q_mean", "num_years_hydro", "start_date_hydro", "end_date_hydro"]], on="basin_id")
    # q_mean is specific discharge (mm/d) normalised by the EStreams-delineated area
    area_norm = g["area_estreams"].fillna(g["area_official"])
    redis = cat.set_index("provider_id")["license_redistribution"].astype(str).str.lower()
    lic = cat.set_index("provider_id")["source_license"].astype(str)
    out = pd.DataFrame({
        "source_id": g["basin_id"], "national_id": g["gauge_id"].astype(str),
        "name": g["gauge_name"], "river": g["river"], "country": g["gauge_country"],
        "lat": g["lat"], "lon": g["lon"], "lat_snap": g["lat_snap"], "lon_snap": g["lon_snap"],
        "area_km2": g["area_official"], "area_est_km2": g["area_estreams"],
        "mean_flow_m3s": g["q_mean"] * area_norm / 86.4,
        "mean_flow_n_years": g["num_years_hydro"],
        "mean_flow_first_year": pd.to_datetime(g["start_date_hydro"], errors="coerce").dt.year,
        "mean_flow_last_year": pd.to_datetime(g["end_date_hydro"], errors="coerce").dt.year,
        "record_first_year": pd.to_datetime(g["start_date"], errors="coerce").dt.year,
        "record_last_year": pd.to_datetime(g["end_date"], errors="coerce").dt.year,
        "license": "CC BY-NC 4.0 (EStreams); provider: " + g["gauge_provider"].map(lic).fillna("?"),
        "redistribution": g["gauge_provider"].map(redis).map(_estreams_redis),
        "notes": "provider=" + g["gauge_provider"].astype(str)
                 + np.where(g["duplicated_suspect"].notna(), ";dup_suspect=" + g["duplicated_suspect"].astype(str), ""),
    })
    return finish(out, "estreams")


# --------------------------------------------------------------------------- GSHA
def load_gsha(raw: Path) -> pd.DataFrame | None:
    d = raw / "gsha"
    if not (d / "Global_files.zip").exists():
        return None
    w = _read_zip_csv(d / "Global_files.zip", "WatershedsAll.csv")
    atlas = _read_zip_csv(d / "Global_files.zip", "GSHA_ATLAS.csv")
    atlas = atlas.drop_duplicates("Sttn_Nm").set_index("Sttn_Nm")["HYRIV_ID"]
    stats = {}
    yz = d / "StreamflowIndices_yearly.zip"
    if yz.exists():
        try:
            with zipfile.ZipFile(yz) as z:
                for m in z.namelist():
                    if not m.endswith(".csv"):
                        continue
                    sid = Path(m).stem
                    t = pd.read_csv(io.BytesIO(z.read(m)))
                    cols = {c.lower().strip(): c for c in t.columns}
                    mc = cols.get("mean")
                    vc = next((cols[c] for c in cols if "valid" in c), None)
                    yc = next((cols[c] for c in cols if c in ("year", "years", "date", "unnamed: 0")), None)
                    if mc is None:
                        continue
                    ok = t[t[vc] >= 350] if vc else t
                    ok = ok[ok[mc].notna()]
                    yrs = pd.to_numeric(ok[yc].astype(str).str[:4], errors="coerce") if yc else pd.Series(dtype=float)
                    ally = pd.to_numeric(t[yc].astype(str).str[:4], errors="coerce") if yc else pd.Series(dtype=float)
                    stats[sid] = (ok[mc].mean() if len(ok) else np.nan, len(ok),
                                  yrs.min(), yrs.max(), ally.min(), ally.max())
        except zipfile.BadZipFile:
            log("  gsha: yearly indices zip unreadable (incomplete download?)")
    st = pd.DataFrame.from_dict(stats, orient="index",
                                columns=["mf", "n", "y0", "y1", "r0", "r1"])
    w = w.join(st, on="Sttn_Nm")
    agency = w["agency"].astype(str)
    natid = w["Sttn_Nm"].str.rsplit("_", n=1).str[0]
    out = pd.DataFrame({
        "source_id": w["Sttn_Nm"], "national_id": natid,
        "grdc_no": np.where(agency == "GRDC", natid, None),
        "country": agency.map({"USGS": "US", "HYDAT": "CA", "BOM": "AU", "ANA": "BR", "AFD": "ES",
                               "MLIT": "JP", "China": "CN", "IWRIS": "IN", "RID": "TH"}),
        "lat": w["latitude"], "lon": w["longitude"], "area_est_km2": w["WatershedArea"],
        "mean_flow_m3s": w["mf"], "mean_flow_n_years": w["n"],
        "mean_flow_first_year": w["y0"], "mean_flow_last_year": w["y1"],
        "record_first_year": w["r0"], "record_last_year": w["r1"],
        "hyriv_id_ref": w["Sttn_Nm"].map(atlas).astype("Int64").astype("string"),
        "license": "CC BY 4.0 (GSHA)" + np.where(agency == "GRDC", "; GRDC-derived", ""),
        "redistribution": np.where(agency == "GRDC", "check", "yes"),
        "notes": "agency=" + agency + ";area_check=" + w["verification"].astype(str),
    })
    out["active"] = pd.NA
    out["active"] = out["active"].astype("boolean")
    return finish(out, "gsha")


# --------------------------------------------------------------------------- GSIM
def load_gsim(raw: Path) -> pd.DataFrame | None:
    d = raw / "gsim"
    if not (d / "GSIM_metadata.zip").exists():
        return None
    with zipfile.ZipFile(d / "GSIM_metadata.zip") as z:
        meta = pd.read_csv(io.BytesIO(z.read("GSIM_metadata/GSIM_catalog/GSIM_metadata.csv")))
        cc = pd.read_csv(io.BytesIO(z.read("GSIM_metadata/GSIM_catalog/GSIM_catchment_characteristics.csv")),
                         usecols=["gsim.no", "long.new", "lat.new", "dist.km", "area.meta", "area.est", "quality"])
        susp = pd.read_csv(io.BytesIO(z.read("GSIM_metadata/GSIM_catalog/GSIM_suspect_coordinates_stations.csv")))
    meta = meta.merge(cc, on="gsim.no", how="left")
    meta["country"] = meta["country"].fillna(meta["gsim.no"].str[:2])  # "NA" (Namibia) read as NaN
    meta.loc[meta["gsim.no"] == "IN_0000162", "area.meta"] = 5050.0  # known issue #1
    stats = {}
    iz = d / "GSIM_indices.zip"
    try:
        with zipfile.ZipFile(iz) as z:
            for m in z.namelist():
                if "/TIMESERIES/yearly/" not in m or not m.endswith(".year"):
                    continue
                txt = z.read(m).decode("latin-1").replace("\t", "")
                t = pd.read_csv(io.StringIO(txt), comment="#", usecols=["date", "MEAN", "n.available"],
                                na_values=["NA"])
                t["MEAN"] = pd.to_numeric(t["MEAN"], errors="coerce")
                t["n.available"] = pd.to_numeric(t["n.available"], errors="coerce")
                t = t[(t["n.available"] >= 350) & t["MEAN"].notna() & (t["MEAN"] >= 0)]
                yrs = t["date"].astype(str).str[:4].astype(int) if len(t) else pd.Series(dtype=int)
                stats[Path(m).stem] = (t["MEAN"].mean() if len(t) else np.nan, len(t),
                                       yrs.min() if len(t) else np.nan, yrs.max() if len(t) else np.nan)
    except (FileNotFoundError, zipfile.BadZipFile) as e:
        log(f"  gsim: indices unavailable ({e}); metadata only")
    st = pd.DataFrame.from_dict(stats, orient="index", columns=["mf", "n", "y0", "y1"])
    meta = meta.join(st, on="gsim.no")
    ref = meta["reference.db"].astype(str)
    refno = meta["reference.no"].astype(str)
    grdc = meta["grdb.no"] if "grdb.no" in meta else meta.get("grdc.no")
    out = pd.DataFrame({
        "source_id": meta["gsim.no"], "national_id": np.where(ref != "grdb", refno, None),
        "grdc_no": pd.to_numeric(grdc, errors="coerce").astype("Int64").astype("string"),
        "name": meta["station"], "river": meta["river"], "country": meta["country"],
        "lat": meta["latitude"], "lon": meta["longitude"],
        "lat_snap": meta["lat.new"], "lon_snap": meta["long.new"],
        "area_km2": meta["area.meta"], "area_est_km2": meta["area.est"],
        "mean_flow_m3s": meta["mf"], "mean_flow_n_years": meta["n"],
        "mean_flow_first_year": meta["y0"], "mean_flow_last_year": meta["y1"],
        "record_first_year": meta["year.start"], "record_last_year": meta["year.end"],
        "license": "CC BY-SA 3.0 (GSIM)", "redistribution": "yes",
        "notes": "ref=" + ref + ";boundary_quality=" + meta["quality"].astype(str)
                 + np.where(meta["gsim.no"].isin(susp.iloc[:, 0]), ";suspect_coordinates", ""),
    })
    out.loc[ref == "grdb", "redistribution"] = "yes"  # indices published CC BY-SA by GSIM
    return finish(out, "gsim")


# --------------------------------------------------------------------------- dedupe
class DSU:
    def __init__(self, n: int, src: np.ndarray):
        self.p = np.arange(n)
        self.srcs = [{s} for s in src]

    def find(self, i: int) -> int:
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def union(self, a: int, b: int, strict: bool = True) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return True
        if strict and self.srcs[ra] & self.srcs[rb]:
            return False  # never merge two different records of the same source
        self.p[rb] = ra
        self.srcs[ra] |= self.srcs[rb]
        return True


def xref_keys(df: pd.DataFrame) -> list[list[str]]:
    keys = []
    for r in df.itertuples(index=False):
        k = []
        nid = None if pd.isna(r.national_id) else str(r.national_id).strip()
        if r.source == "usgs":
            k.append(f"US:{r.source_id}")
        elif r.source == "hydat":
            k.append(f"WSC:{r.source_id}")
        elif r.source == "nrfa":
            k.append(f"NRFA:{r.source_id}")
        elif r.source == "grdc":
            k.append(f"GRDC:{r.source_id}")
            if nid:
                if r.country == "US" and nid.isdigit():
                    k.append(f"US:{nid.zfill(8)}")
                elif r.country == "CA" and re.fullmatch(r"\d\d[A-Z]{2}\d{3}", nid):
                    k.append(f"WSC:{nid}")
                elif r.country == "GB" and nid.isdigit():
                    k.append(f"NRFA:{int(nid)}")
        elif r.source in ("gsim", "gsha"):
            flags = str(r.notes)
            if r.grdc_no is not pd.NA and not pd.isna(r.grdc_no):
                k.append(f"GRDC:{int(float(r.grdc_no))}")
            if nid:
                if "ref=usgs" in flags or "agency=USGS" in flags:
                    k.append(f"US:{nid.zfill(8)}")
                elif "ref=hydat" in flags or "agency=HYDAT" in flags:
                    k.append(f"WSC:{nid}")
                elif ("ref=ana" in flags or "agency=ANA" in flags) and nid.isdigit():
                    k.append(f"ANA:{int(nid)}")
                elif "ref=bom" in flags or "agency=BOM" in flags:
                    k.append(f"BOM:{nid.upper()}")
                elif "ref=mlit" in flags or "agency=MLIT" in flags:
                    k.append(f"MLIT:{nid}")
        keys.append(k)
    return keys


def group_stations(df: pd.DataFrame, max_km: float = 2.0, area_tol: float = 0.10,
                   max_km_noarea: float = 0.3) -> pd.Series:
    df = df.reset_index(drop=True)
    dsu = DSU(len(df), df["source"].values)
    # 1) explicit cross-references
    first = {}
    for i, ks in enumerate(xref_keys(df)):
        for k in ks:
            if k in first:
                dsu.union(first[k], i)
            else:
                first[k] = i
    # 2) spatial + area match between different sources
    g = gpd.GeoDataFrame(df[["source", "area_km2", "area_est_km2"]],
                         geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs=4326)
    g = g[g.geometry.is_valid & ~g.geometry.is_empty & df["lat"].notna()].to_crs(6933)
    pairs = gpd.sjoin(g, g, predicate="dwithin", distance=max_km * 1000)
    pairs = pairs[(pairs.index < pairs["index_right"]) & (pairs["source_left"] != pairs["source_right"])]
    a = df["area_km2"].fillna(df["area_est_km2"])
    ai, bi = pairs.index.values, pairs["index_right"].values
    dist = g.geometry.loc[ai].distance(g.geometry.loc[bi], align=False).values / 1000
    aa, ab = a.values[ai], a.values[bi]
    rel = np.abs(aa - ab) / np.maximum(aa, ab)
    ok = np.where(np.isnan(rel), dist <= max_km_noarea, rel <= area_tol)
    order = np.argsort(dist)
    for j in order:
        if ok[j]:
            dsu.union(int(ai[j]), int(bi[j]))
    return pd.Series([dsu.find(i) for i in range(len(df))])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw_dir", type=Path)
    ap.add_argument("out_parquet", type=Path)
    a = ap.parse_args()
    parts = []
    with tempfile.TemporaryDirectory() as td:
        for name, fn in [("grdc", load_grdc), ("hydat", lambda r: load_hydat(r, Path(td))),
                         ("usgs", load_usgs), ("nrfa", load_nrfa), ("estreams", load_estreams),
                         ("gsha", load_gsha), ("gsim", load_gsim)]:
            log(f"loading {name} ...")
            p = fn(a.raw_dir)
            if p is None:
                log(f"  {name}: raw files missing, skipped")
            else:
                parts.append(p)
    df = pd.concat(parts, ignore_index=True)
    df = df[df["lat"].between(-90, 90) & df["lon"].between(-180, 180)
            & ~((df["lat"] == 0) & (df["lon"] == 0))].reset_index(drop=True)
    log("grouping duplicates ...")
    grp = group_stations(df)
    df["group_id"] = grp.values
    df["rank"] = df["source"].map(SOURCE_RANK)
    df["_hasq"] = df["mean_flow_m3s"].notna()
    df["_n"] = df["mean_flow_n_years"].fillna(0).astype(int)
    pref = df.sort_values(["group_id", "_hasq", "rank", "_n"], ascending=[True, False, True, False])
    first_idx = pref.groupby("group_id").head(1).index
    df["preferred"] = df.index.isin(first_idx)
    # best record per group that may be republished (open licence) and has a mean flow
    openq = pref[(pref["redistribution"] == "yes") & pref["_hasq"]]
    df["preferred_open"] = df.index.isin(openq.groupby("group_id").head(1).index)
    # stable group ids = uid of preferred record
    gid = df.loc[df["preferred"]].set_index("group_id")["uid"]
    df["group_id"] = df["group_id"].map(gid)
    df["n_sources"] = df.groupby("group_id")["source"].transform("nunique").astype("int16")
    # GSHA has no country field: borrow it from a grouped record where possible
    df["country"] = df["country"].fillna(df.groupby("group_id")["country"].transform("first"))
    df = df.drop(columns=["rank", "_hasq", "_n"])
    df["redistribution"] = df["redistribution"].astype("string")
    for c in ["uid", "source", "source_id", "name", "river", "country", "grdc_no", "national_id",
              "hyriv_id_ref", "license", "notes", "group_id"]:
        df[c] = df[c].astype("string")
    gdf = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs=4326)
    a.out_parquet.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(a.out_parquet, index=False)
    log(f"wrote {a.out_parquet}: {len(gdf)} rows, {gdf['preferred'].sum()} unique stations")
    summ = gdf.groupby("source").agg(rows=("uid", "size"), with_q=("mean_flow_m3s", "count"),
                                     preferred=("preferred", "sum"))
    log(summ.to_string())
    log(f"unique stations with mean flow: {(gdf['preferred'] & gdf['mean_flow_m3s'].notna()).sum()}")
    log(f"unique stations with an openly redistributable mean flow: {gdf['preferred_open'].sum()}")


if __name__ == "__main__":
    main()
