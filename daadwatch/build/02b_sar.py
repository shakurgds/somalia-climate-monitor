"""Sentinel-1 flood maps for the three towns (latest pass vs same-orbit March reference)."""
import sys, pathlib, time, json, datetime as dt
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from daadwatch import sar
from daadwatch.towns import TOWNS
AOIS = {k: t["bbox"] for k, t in TOWNS.items()}
today = dt.date.today(); start = (today - dt.timedelta(days=40)).isoformat()
for tag, b in AOIS.items():
    t0 = time.time()
    try:
        st = sar.map_flood(b, f"{start}/{today.isoformat()}", f"{today.year}-02-01/{today.year}-03-31", tag=tag)
        print(tag, st["scene_time"][:10], "flood km2", st["flood_km2"], "water", st["water_now_km2"], round(time.time() - t0), "s", flush=True)
    except Exception as e:
        print(tag, "FAILED", str(e)[:200], flush=True)
        if not (sar.ROOT / f"out/flood_{tag}.npz").exists():   # never had a radar map: keep the town in the app on terrain alone
            try:
                sar.terrain_only(b, tag=tag, reason=str(e)); print(tag, "terrain-only frame written", flush=True)
            except Exception as e2:
                print(tag, "terrain-only FAILED", str(e2)[:200], flush=True)
