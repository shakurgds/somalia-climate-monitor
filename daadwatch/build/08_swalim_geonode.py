"""Pull SWALIM GeoNode layers (spatial.faoswalim.org) clipped to the three AOIs:
breakage points (Aug 2026 Shabelle, Mar 2026 Juba+Shabelle), flood extents for
Deyr 2023 / Gu 2024 / Gu 2025, historical flood-prone merge 2013–2023, evacuation
higher grounds, gauging stations; FABDEM via WCS for the HAND recalculation.

Robustness (9 Dec 2026): GeoNode renames a layer every time SWALIM re-uploads it
(it appends or drops a hash suffix: ..._historical0b4a617fc9d78 became ..._historical0),
so every layer name is resolved against the server's WFS GetCapabilities before use —
an exact match first, else the published name that shares the longest prefix. A layer
that still cannot be fetched keeps whatever cache exists (flagged stale) instead of
aborting the step; the step fails only if a layer has neither a fetch nor a cache."""
import json, pathlib, requests, time, re, sys, datetime as _dt
ROOT = pathlib.Path(__file__).resolve().parents[1]; D = ROOT / "data/swalim_geonode"; D.mkdir(exist_ok=True, parents=True)
OWS = "https://spatial.faoswalim.org/geoserver/ows"
sys.path.insert(0, str(ROOT / "src"))
from daadwatch.towns import TOWNS, HIGHER_GROUNDS
AOIS = {k: t["bbox"] for k, t in TOWNS.items()}
LAYERS = {
    "breakages_aug2026": "geonode:som_river_breakage_shabelle_river_june_2026_frrmsa_short_form",
    "breakages_mar2026": "geonode:river_breakages_juba_shabelle_march2026",
    "flood_deyr2023": "geonode:som_floods_elnino_deyr_2023",
    "flood_gu2024": "geonode:som_juba_shabelle_floods_gu_2024",
    "flood_gu2025_jowhar": "geonode:floods_gu_2025",
    "flood_prone_2013_2023": "geonode:som_flood_prone_areas_merge_of_historical0",  # was ..._historical0b4a617fc9d78 until Dec 2026
    "gauging_stations": "geonode:som_river_gauging_stations_faoswalim3",
}
RIVER_POLY = "geonode:som_river_shabelle_juba_poly_faoswalim"
MIN_PREFIX = 16  # characters two names must share before a rename is accepted


def _get(params, timeout=300):
    err = None
    for i in range(4):
        try:
            r = requests.get(OWS, params=params, timeout=timeout); r.raise_for_status(); return r
        except Exception as e:
            time.sleep(5); err = e
    raise err


_PUBLISHED = None
def published():
    """Layer names the server currently publishes (WFS GetCapabilities), cached per run."""
    global _PUBLISHED
    if _PUBLISHED is None:
        try:
            xml = _get(dict(service="WFS", version="1.0.0", request="GetCapabilities"), timeout=120).text
            _PUBLISHED = sorted(set(re.findall(r"<Name>(geonode:[^<]+)</Name>", xml)))
        except Exception as e:
            print("GetCapabilities unavailable:", e); _PUBLISHED = []
    return _PUBLISHED


def resolve(layer):
    """Return the published name for `layer`: itself if published, else the published
    name sharing the longest common prefix (GeoNode's re-upload suffixes), else `layer`."""
    names = published()
    if not names or layer in names: return layer
    def common(a, b):
        n = 0
        for x, y in zip(a, b):
            if x != y: break
            n += 1
        return n
    best = max(names, key=lambda n: common(n, layer))
    n = common(best, layer)
    # accept only when one name is a prefix of the other (suffix added or dropped), beyond a sane length
    if n >= MIN_PREFIX and (best.startswith(layer) or layer.startswith(best)):
        print(f"layer renamed on GeoNode: {layer} -> {best}"); return best
    return layer


def wfs(layer, bbox=None):
    layer = resolve(layer)
    p = dict(service="WFS", version="1.0.0", request="GetFeature", typename=layer, outputFormat="application/json", srsName="EPSG:4326")
    if bbox: p["bbox"] = ",".join(map(str, bbox)) + ",EPSG:4326"
    r = _get(p)
    try:
        return r.json()
    except ValueError:
        msg = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text[:600])).strip()
        raise RuntimeError(f"{layer}: server did not return JSON ({msg})")


def fresh(key):
    p = D / f"{key}.json"
    if not p.exists(): return False
    if not key.startswith("higher_grounds_") and key != "gauging_stations":
        try:
            if any(t not in json.load(open(p)) for t in AOIS): return False
        except Exception: return False
    age = (_dt.datetime.now().timestamp() - p.stat().st_mtime) / 86400
    return age < (7 if key.startswith("breakages") else 60)


for town, lay in HIGHER_GROUNDS.items():
    LAYERS[f"higher_grounds_{town}"] = lay

out, stale, missing = {}, [], []
for key, lay in LAYERS.items():
    if fresh(key):
        print(key, "cached"); continue  # file on disk is current; nothing to rewrite
    try:
        if key.startswith("higher_grounds_"):
            town = key[len("higher_grounds_"):]
            b = AOIS[town]; j = wfs(lay, [b[0] - 0.05, b[1] - 0.05, b[2] + 0.05, b[3] + 0.05]); out[key] = {town: j}; print(key, len(j["features"]))
        elif key == "gauging_stations":
            j = wfs(lay); out[key] = {"all": j}; print(key, len(j["features"]))
        else:
            got = {}
            for tag, b in AOIS.items():
                j = wfs(lay, [b[0] - 0.05, b[1] - 0.05, b[2] + 0.05, b[3] + 0.05])
                got[tag] = j; print(f"{key:28s} {tag:12s} {len(j['features'])} features")
            out[key] = got
    except Exception as e:
        if (D / f"{key}.json").exists():
            stale.append(key); print(f"{key}: fetch failed ({e}); keeping the stale cache")
        else:
            missing.append(key); print(f"{key}: fetch failed ({e}); no cache to fall back on")
for key, v in out.items():
    json.dump(v, open(D / f"{key}.json", "w"), separators=(",", ":"))

# river channel polygon (for HAND)
if not (D / "river_poly.json").exists():
    try:
        json.dump(wfs(RIVER_POLY), open(D / "river_poly.json", "w"), separators=(",", ":")); print("river polygon fetched")
    except Exception as e:
        print(f"river polygon: fetch failed ({e})")
# FABDEM via WCS (GeoTIFF) per AOI — the server refuses windowed reads; build/10_fabdem.py fetches tiles from Bristol instead

if stale: print("stale cache kept for:", ", ".join(stale))
if missing:
    print("MISSING layers (no fetch, no cache):", ", ".join(missing)); sys.exit(1)
