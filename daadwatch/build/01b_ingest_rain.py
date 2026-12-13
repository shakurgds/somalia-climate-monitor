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


rain = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(), "rivers": {}}
for river, pts in UPSTREAM.items():
    rain["rivers"][river] = []
    for lat, lon, label in pts:
        era = ingest.fetch_era5_rain(lat, lon, START)
        rec = ingest.fetch_recent_rain(lat, lon, past_days=14)
        ens_ec = ingest.fetch_ensemble_rain(lat, lon, "ecmwf_ifs025", 15)
        ens_gfs = ingest.fetch_ensemble_rain(lat, lon, "gfs025", 15)
        rain["rivers"][river].append(dict(lat=lat, lon=lon, label=label, era5=era, recent=rec,
                                          ens_ecmwf=ens_ec, ens_gfs=ens_gfs))
        print(f"{river} {label:40s} era5..{era['time'][-1]} recent..{rec['time'][-1]} "
              f"ens EC={len(ens_ec['members'])} GFS={len(ens_gfs['members'])}")
(DATA / "rain.json").write_text(json.dumps(rain))
print("sizes", (DATA / "glofas.json").stat().st_size, (DATA / "rain.json").stat().st_size)
