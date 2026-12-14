"""Seed Daad Watch's long history once, from a computer with its own internet address.

GitHub's shared runners hit Open-Meteo's per-address quota on the 30-year GloFAS pull. Run this once on a
laptop; it writes daadwatch/seed/history/ (about 2 MB), which is committed to the repository. The daily
build then reads the seed and fetches only the last 120 days.

Needs only Python 3 and requests:  pip install requests
Run from the daadwatch folder:     python build/seed_history.py
Takes 10-30 minutes. If it stops, run it again: finished stations are kept."""
import json, sys, time, pathlib, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from daadwatch import ingest
from daadwatch.stations import STATIONS, UPSTREAM

START = "1997-01-01"
SEED = pathlib.Path(__file__).resolve().parents[1] / "seed" / "history"
SEED.mkdir(parents=True, exist_ok=True)
today = dt.date.today()


def snap_to_river(lat, lon, half=3):
    """Same rule as 01_ingest.py: the 0.05 degree cell near the gauge with the largest mean flow."""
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
        q = [x for x in c["daily"]["river_discharge"] if x is not None]
        m = sum(q) / len(q) if q else -1
        if best is None or m > best[0]:
            best = (m, c["latitude"], c["longitude"])
    return best


for key, st in STATIONS.items():
    fc, fh = SEED / f"cell_{key}.json", SEED / f"glofas_{key}.json"
    if fc.exists():
        m, clat, clon = json.loads(fc.read_text())
    else:
        m, clat, clon = snap_to_river(st["lat"], st["lon"])
        fc.write_text(json.dumps([m, clat, clon]))
    h = json.loads(fh.read_text()) if fh.exists() else None
    if h and h.get("done_to") and dt.date.fromisoformat(h["done_to"]) >= today - dt.timedelta(days=3):
        print(f"{key:12s} already seeded to {h['done_to']}"); continue
    h = dict(lat=clat, lon=clon, time=[], q=[], done_to=None)
    start = dt.date.fromisoformat(START)
    while start <= today:
        end = min(dt.date(start.year + 10, 1, 1) - dt.timedelta(days=1), today)
        p = ingest.fetch_glofas_history(clat, clon, start.isoformat(), end.isoformat())
        h["time"] += p["time"]; h["q"] += p["q"]; h["done_to"] = end.isoformat()
        start = end + dt.timedelta(days=1)
        time.sleep(15)
    fh.write_text(json.dumps(h))
    print(f"{key:12s} cell=({clat},{clon}) {h['time'][0]}..{h['time'][-1]} ({len(h['time'])} days)", flush=True)

for river, pts in UPSTREAM.items():
    fr = SEED / f"rain_{river}.json"
    if fr.exists():
        print(f"rain {river} already seeded"); continue
    hist, source = ingest.fetch_history_points(pts, START, today.isoformat())
    fr.write_text(json.dumps({lbl: dict(time=x["time"], p=x["p"]) for (*_, lbl), x in zip(pts, hist)} | {"_source": source}))
    print(f"rain {river}: {len(pts)} points, {hist[0]['time'][0]}..{hist[0]['time'][-1]} ({source})", flush=True)
    time.sleep(15)

print("\nDone. Now commit and push daadwatch/seed/ (see the README).")
