"""Step 1 — pull every live input and freeze it under data/.
Run: PYTHONPATH=src python3 build/01_ingest.py"""
import json, sys, pathlib, datetime as dt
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
for key, st in STATIONS.items():
    if key in prev and "cell_lat" in prev[key]:
        m, clat, clon = prev[key]["cell_mean_q"], prev[key]["cell_lat"], prev[key]["cell_lon"]   # river cell cached
    else:
        m, clat, clon = snap_to_river(st["lat"], st["lon"])
    hist = ingest.fetch_glofas_history(clat, clon, START)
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

rain = {"generated": out["generated"], "rivers": {}}
for river, pts in UPSTREAM.items():
    rain["rivers"][river] = ingest.fetch_rain_points(pts, START)
    for p in rain["rivers"][river]:
        print(f"{river} {p['label']:40s} era5..{p['era5']['time'][-1]} recent..{p['recent']['time'][-1]} ens EC={len(p['ens_ecmwf']['members'])} GFS={len(p['ens_gfs']['members'])}")
(DATA / "rain.json").write_text(json.dumps(rain))
print("sizes", (DATA / "glofas.json").stat().st_size, (DATA / "rain.json").stat().st_size)
