"""Live ingest: SWALIM observed levels, GloFAS discharge (via Open-Meteo),
ERA5 (Open-Meteo best_match reanalysis blend) upstream rainfall archive, ECMWF/GFS ensemble rainfall forecasts.
Everything is cached as JSON under data/ so the modelling steps are
reproducible from a frozen snapshot."""
import json, re, time, pathlib, datetime as dt
import requests

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
UA = {"User-Agent": "daadwatch/0.1 (UNFPA Somalia P&D; flood early warning research)"}


def _get(url, params=None, tries=5, timeout=60):
    r = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=timeout)
        except requests.exceptions.RequestException as ex:
            last = ex; time.sleep(2 + 3 * i)
            continue
        if r.status_code == 200:
            return r
        if r.status_code == 429:
            # Open-Meteo's daily bucket (10k weighted calls, shared per egress IP) refills
            # continuously (~7/min), so a small request passes again after a minute even when
            # Retry-After says "tomorrow"; heavy ones (30-year archive) do not — the caller's
            # fallback handles those. Retry up to five times, ~8 min in all.
            if i >= 4: r.raise_for_status()
            time.sleep((60, 90, 120, 180)[i]); continue
        if r.status_code in (500, 502, 503):
            time.sleep(2 + 3 * i)
            continue
        r.raise_for_status()
    if r is None: raise RuntimeError(f"{url}: no response after {tries} tries ({last})")
    r.raise_for_status()


# ---------------------------------------------------------------- SWALIM --
def fetch_swalim():
    """Scrape the public FRRIMS river-levels table: today's observed stage and
    the official moderate / high / bankfull thresholds for every station."""
    h = _get("https://frrims.faoswalim.org/rivers/levels", timeout=40).text
    txt = re.sub(r"<script.*?</script>", "", h, flags=re.S)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt)
    rows = re.findall(
        r"(Jubba|Shabelle) River ([A-Za-z ]+?) (\d{2}-\d{2}-\d{4}) (---|[\d.]+) ([\d.]+) ([\d.]+) ([\d.]+)",
        txt)
    out = {}
    for river, name, date, obs, mod, high, bank in rows:
        key = name.strip().lower().replace(" ", "_")
        out[key] = dict(river=river, name=name.strip(), date=date,
                        observed=None if obs == "---" else float(obs),
                        moderate=float(mod), high=float(high), bankfull=float(bank))
    notes = re.findall(r"\*\*\*(.+?)\*\*\*", txt)
    snap = dict(fetched=dt.datetime.now(dt.timezone.utc).isoformat(),
                source="https://frrims.faoswalim.org/rivers/levels", stations=out, notes=notes)
    (DATA / "swalim_levels.json").write_text(json.dumps(snap, indent=1))
    # append to a running history so the scheduled job builds the stage archive
    hist_p = DATA / "swalim_history.jsonl"
    with hist_p.open("a") as f:
        for k, v in out.items():
            f.write(json.dumps(dict(station=k, date=v["date"], observed=v["observed"])) + "\n")
    return snap


# ----------------------------------------------------------------- GloFAS --
def fetch_glofas_history(lat, lon, start="1984-01-01", end=None):
    end = end or dt.date.today().isoformat()
    cons = _get("https://flood-api.open-meteo.com/v1/flood",
                dict(latitude=lat, longitude=lon, daily="river_discharge", start_date=start, end_date=end, models="consolidated_v4")).json()
    seam = _get("https://flood-api.open-meteo.com/v1/flood",
                dict(latitude=lat, longitude=lon, daily="river_discharge", start_date=start, end_date=end, models="seamless_v4")).json()
    qc, qs = cons["daily"]["river_discharge"], seam["daily"]["river_discharge"]
    q = [c if c is not None else s_ for c, s_ in zip(qc, qs)]
    n_fill = sum(1 for c in qc if c is None)
    return dict(lat=cons["latitude"], lon=cons["longitude"], time=cons["daily"]["time"], q=q, filled_from_forecast_days=n_fill)


def fetch_glofas_forecast(lat, lon, days=30):
    r = _get("https://flood-api.open-meteo.com/v1/flood",
             dict(latitude=lat, longitude=lon, forecast_days=days, past_days=7,
                  ensemble="true", models="forecast_v4",
                  daily="river_discharge,river_discharge_mean,river_discharge_median,river_discharge_max,river_discharge_min,river_discharge_p25,river_discharge_p75"))
    return r.json()


# ------------------------------------------------------------ rainfall ----
def fetch_era5_rain(lat, lon, start="1984-01-01", end=None):
    end = end or dt.date.today().isoformat()
    r = _get("https://archive-api.open-meteo.com/v1/archive",
             dict(latitude=lat, longitude=lon, start_date=start, end_date=end,
                  daily="precipitation_sum", models="best_match"), timeout=120)
    j = r.json()
    return dict(time=j["daily"]["time"], p=j["daily"]["precipitation_sum"])


def fetch_recent_rain(lat, lon, past_days=14):
    """Fills the ERA5-Land lag with the ECMWF IFS analysis/forecast days."""
    r = _get("https://api.open-meteo.com/v1/forecast",
             dict(latitude=lat, longitude=lon, daily="precipitation_sum",
                  past_days=past_days, forecast_days=1, models="ecmwf_ifs025"))
    j = r.json()
    return dict(time=j["daily"]["time"], p=j["daily"]["precipitation_sum"])


def fetch_ensemble_rain(lat, lon, model="ecmwf_ifs025", days=16):
    r = _get("https://ensemble-api.open-meteo.com/v1/ensemble",
             dict(latitude=lat, longitude=lon, daily="precipitation_sum",
                  models=model, forecast_days=days))
    j = r.json()["daily"]
    members = [v for k, v in j.items() if k.startswith("precipitation_sum")]
    return dict(time=j["time"], members=members)


if __name__ == "__main__":
    s = fetch_swalim()
    for k, v in s["stations"].items():
        print(f"{v['name']:12s} {v['date']}  obs={v['observed']}  mod/high/bank={v['moderate']}/{v['high']}/{v['bankfull']}")
    print(s["notes"])


# ----------------------------------------------------- batched rainfall ----
ERA5_SOURCE = "ERA5 (Open-Meteo archive, best_match)"
POWER_SOURCE = "NASA POWER MERRA-2 corrected precipitation (fallback: Open-Meteo archive quota exhausted)"


def fetch_power_points(points, start="1997-01-01", end=None):
    """Daily precipitation from NASA POWER (PRECTOTCORR, 0.5°, 1981→) — the fallback
    history when the Open-Meteo archive refuses. Same shape as fetch_era5_points; the
    last ~3 days are fill values (-999) and come back as None, which build_station then
    fills from the IFS 'recent' series exactly as it does for the ERA5 lag."""
    end = end or dt.date.today().isoformat()
    out = []
    for lat, lon, *_ in points:
        j = _get("https://power.larc.nasa.gov/api/temporal/daily/point",
                 dict(parameters="PRECTOTCORR", community="AG", latitude=lat, longitude=lon,
                      start=start.replace("-", ""), end=end.replace("-", ""), format="JSON"), timeout=180).json()
        pp = j["properties"]["parameter"]["PRECTOTCORR"]
        days = sorted(pp)
        out.append(dict(time=[f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in days],
                        p=[None if pp[d] is None or pp[d] < 0 else round(float(pp[d]), 2) for d in days]))
    return out


def fetch_era5_points(points, start="1997-01-01", end=None):
    """Daily ERA5 (best_match) precipitation only — the archive endpoint, nothing else."""
    end = end or dt.date.today().isoformat()
    lats = ",".join(str(p[0]) for p in points); lons = ",".join(str(p[1]) for p in points)
    j = _get("https://archive-api.open-meteo.com/v1/archive", dict(latitude=lats, longitude=lons, start_date=start, end_date=end, daily="precipitation_sum", models="best_match"), tries=2, timeout=180).json()   # heavy request: one retry, then the POWER fallback
    j = j if isinstance(j, list) else [j]
    return [dict(time=x["daily"]["time"], p=x["daily"]["precipitation_sum"]) for x in j]


def fetch_history_points(points, start="1997-01-01", end=None):
    """ERA5 via Open-Meteo, falling back to NASA POWER when the archive endpoint is
    rate-limited (its free daily quota is shared per egress IP and has been hit by the
    30-year GloFAS pulls earlier in the same run). Returns (points, source_label)."""
    try:
        return fetch_era5_points(points, start, end), ERA5_SOURCE
    except (requests.exceptions.HTTPError, RuntimeError) as ex:
        print(f"ERA5 archive unavailable ({str(ex)[:80]}); falling back to NASA POWER", flush=True)
        return fetch_power_points(points, start, end), POWER_SOURCE


def fetch_rain_points(points, start="1997-01-01", end=None, past_days=14, ens_days=16):
    """All upstream points of one river in four requests (Open-Meteo accepts
    comma-separated coordinate lists), instead of four requests per point."""
    end = end or dt.date.today().isoformat()
    lats = ",".join(str(p[0]) for p in points); lons = ",".join(str(p[1]) for p in points)
    def multi(url, params):
        j = _get(url, params, timeout=180).json()
        return j if isinstance(j, list) else [j]
    if start:
        hist, source = fetch_history_points(points, start, end)
        era = [dict(daily=dict(time=h["time"], precipitation_sum=h["p"])) for h in hist]
    else:
        era = [dict(daily=dict(time=[], precipitation_sum=[]))] * len(points); source = "none"
    rec = multi("https://api.open-meteo.com/v1/forecast", dict(latitude=lats, longitude=lons, daily="precipitation_sum", past_days=past_days, forecast_days=1, models="ecmwf_ifs025"))
    ec = multi("https://ensemble-api.open-meteo.com/v1/ensemble", dict(latitude=lats, longitude=lons, daily="precipitation_sum", models="ecmwf_ifs025", forecast_days=ens_days))
    gf = multi("https://ensemble-api.open-meteo.com/v1/ensemble", dict(latitude=lats, longitude=lons, daily="precipitation_sum", models="gfs025", forecast_days=ens_days))
    out = []
    for i, (lat, lon, label) in enumerate(points):
        e, r_, c, g = era[i]["daily"], rec[i]["daily"], ec[i]["daily"], gf[i]["daily"]
        out.append(dict(lat=lat, lon=lon, label=label, history_source=source, era5=dict(time=e["time"], p=e["precipitation_sum"]), recent=dict(time=r_["time"], p=r_["precipitation_sum"]),
                        ens_ecmwf=dict(time=c["time"], members=[v for k, v in c.items() if k.startswith("precipitation_sum")]),
                        ens_gfs=dict(time=g["time"], members=[v for k, v in g.items() if k.startswith("precipitation_sum")])))
    return out
