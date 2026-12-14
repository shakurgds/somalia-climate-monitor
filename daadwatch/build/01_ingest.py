"""Step 1 — pull every live input and freeze it under data/.
Run: PYTHONPATH=src python3 build/01_ingest.py"""
import json, sys, time, pathlib, datetime as dt
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from daadwatch import ingest
from daadwatch.stations import STATIONS, UPSTREAM

DATA = ingest.DATA
START = "1997-01-01"   # GloFAS v4 reanalysis via Open-Meteo starts here


def snap_to_river(lat, lon, half=3):
    """GloFAS is a 0.05° grid; the gauge town is rarely in the channel cell.
    Scan a (2h+1)^2 block for the cell with the largest long-run mean flow."""
    lats, lons = [], []
    for i in range(-half, half + 1):
        for j in range(-half, half + 1):
            lats.append(round(lat + 0.05 * i, 3)); lons.append(round(lon + 0.05 * j, 3))
    r = ingest._get("https://flood-api.open-meteo.com/v1/flood",
                    dict(latitude=",".join(map(str, lats)), longitude=",".join(map(str, lons)),
                         daily="river_discharge", start_date="2018-01-01", end_date="2024-12-31",
                         models="seamless_v4")).json()
    best = None
    for c in r:
        q = np.array([x for x in c["daily"]["river_discharge"] if x is not None], float)
        m = q.mean() if len(q) else -1
        if best is None or m > best[0]:
            best = (m, c["latitude"], c["longitude"])
    return best


snap = ingest.fetch_swalim()
print("SWALIM", {k: v["observed"] for k, v in snap["stations"].items()})

out = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(), "stations": {}}
prev = json.load(open(DATA / "glofas.json"))["stations"] if (DATA / "glofas.json").exists() else {}
HIST = DATA / "history"; HIST.mkdir(exist_ok=True)
SEED = DATA.parent / "seed" / "history"   # committed once from a laptop by build/seed_history.py
OVERLAP = 120   # days re-fetched each run: GloFAS consolidated lags, and the newest days are filled from seamless


def merge(old_t, old_v, new_t, new_v):
    """Join two daily series; the newer fetch wins where they overlap."""
    m = dict(zip(old_t, old_v)); m.update(zip(new_t, new_v))
    t = sorted(m); return t, [m[k] for k in t]


def glofas_history(key, clat, clon):
    """30-year GloFAS history, kept between runs (data/history/glofas_<key>.json) so a daily run only
    fetches the last OVERLAP days. A first fetch goes in 5-year pieces, saved as they arrive, so that a
    run stopped by Open-Meteo's shared per-IP quota keeps what it got and the next run continues."""
    f, fs = HIST / f"glofas_{key}.json", SEED / f"glofas_{key}.json"
    h = json.loads(f.read_text()) if f.exists() else None
    s = json.loads(fs.read_text()) if fs.exists() else None
    full = lambda x: x and x.get("time") and x["time"][0] == START and (x.get("lat"), x.get("lon")) == (clat, clon)
    if full(s) and not (full(h) and (h.get("done_to") or "") >= s["done_to"]):
        h = s   # the seed covers more than the cache
    if h is None and key in prev and prev[key].get("history", {}).get("time", [None])[0] == START:
        h = dict(lat=clat, lon=clon, time=prev[key]["history"]["time"], q=prev[key]["history"]["q"], done_to=prev[key]["history"]["time"][-1])
    today = dt.date.today()
    if h is None or (h.get("lat"), h.get("lon")) != (clat, clon):
        h = dict(lat=clat, lon=clon, time=[], q=[], done_to=None)
    start = dt.date.fromisoformat(START)
    if h.get("done_to"):
        start = max(start, dt.date.fromisoformat(h["done_to"]) - dt.timedelta(days=OVERLAP))
    while start <= today:
        end = min(dt.date(start.year + 5, 1, 1) - dt.timedelta(days=1), today)
        piece = ingest.fetch_glofas_history(clat, clon, start.isoformat(), end.isoformat())
        h["time"], h["q"] = merge(h["time"], h["q"], piece["time"], piece["q"])
        h["done_to"] = end.isoformat()
        f.write_text(json.dumps(h))
        start = end + dt.timedelta(days=1)
        if start <= today: time.sleep(40)   # a 5-year piece weighs ~260 calls; stay under the 600-a-minute limit
    return h


for key, st in STATIONS.items():
    if key in prev and "cell_lat" in prev[key]:
        m, clat, clon = prev[key]["cell_mean_q"], prev[key]["cell_lat"], prev[key]["cell_lon"]   # river cell cached
    elif (HIST / f"cell_{key}.json").exists():
        m, clat, clon = json.loads((HIST / f"cell_{key}.json").read_text())
    elif (SEED / f"cell_{key}.json").exists():
        m, clat, clon = json.loads((SEED / f"cell_{key}.json").read_text())
    else:
        m, clat, clon = snap_to_river(st["lat"], st["lon"])
        (HIST / f"cell_{key}.json").write_text(json.dumps([m, clat, clon]))
    hist = glofas_history(key, clat, clon)
    fc = ingest.fetch_glofas_forecast(clat, clon)
    d = fc["daily"]
    members = [d[k] for k in d if k.startswith("river_discharge_member")]
    out["stations"][key] = dict(
        **st, cell_lat=clat, cell_lon=clon, cell_mean_q=round(float(m), 1),
        history=dict(time=hist["time"], q=hist["q"]),
        forecast=dict(time=d["time"], control=d["river_discharge"], median=d["river_discharge_median"],
                      mean=d["river_discharge_mean"], p25=d["river_discharge_p25"], p75=d["river_discharge_p75"],
                      min=d["river_discharge_min"], max=d["river_discharge_max"], members=members),
        swalim=snap["stations"].get(key))
    print(f"{key:12s} cell=({clat},{clon}) meanQ={m:.0f}  hist {hist['time'][0]}..{hist['time'][-1]}  fc members={len(members)}")
(DATA / "glofas.json").write_text(json.dumps(out))

# Upstream rainfall: the 30-year history is kept between runs too; each run fetches only the last OVERLAP days.
prev_rain = json.load(open(DATA / "rain.json"))["rivers"] if (DATA / "rain.json").exists() else {}
rain = {"generated": out["generated"], "rivers": {}}
for river, pts in UPSTREAM.items():
    old = {p["label"]: p for p in prev_rain.get(river, [])}
    have = all(lbl in old and old[lbl]["era5"]["time"] and old[lbl]["era5"]["time"][0] == START for *_, lbl in pts)
    fs = SEED / f"rain_{river}.json"
    if not have and fs.exists():   # no full history in the cache: start from the committed seed
        s = json.loads(fs.read_text())
        if all(lbl in s and s[lbl]["time"] and s[lbl]["time"][0] == START for *_, lbl in pts):
            old = {lbl: dict(era5=s[lbl], history_source=s.get("_source")) for *_, lbl in pts}; have = True
    start = START
    if have:
        last = min(old[lbl]["era5"]["time"][-1] for *_, lbl in pts)
        start = (dt.date.fromisoformat(last) - dt.timedelta(days=OVERLAP)).isoformat()
    new = ingest.fetch_rain_points(pts, start)
    if have:
        for p in new:
            o = old[p["label"]]
            p["era5"]["time"], p["era5"]["p"] = merge(o["era5"]["time"], o["era5"]["p"], p["era5"]["time"], p["era5"]["p"])
            if o.get("history_source") and o["history_source"] != p["history_source"]:
                p["history_source"] = f'{o["history_source"].split(";")[0]}; last {OVERLAP} days: {p["history_source"]}'
    rain["rivers"][river] = new
    for p in rain["rivers"][river]:
        print(f"{river} {p['label']:40s} era5..{p['era5']['time'][-1]} recent..{p['recent']['time'][-1]} ens EC={len(p['ens_ecmwf']['members'])} GFS={len(p['ens_gfs']['members'])}")
(DATA / "rain.json").write_text(json.dumps(rain))
print("sizes", (DATA / "glofas.json").stat().st_size, (DATA / "rain.json").stat().st_size)
