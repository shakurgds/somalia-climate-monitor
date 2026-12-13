"""Step 11 — the seasonal layer: ENSO (NOAA ONI) and Indian Ocean Dipole (NOAA PSL
DMI) state, analogue Deyr seasons from the GloFAS reanalysis and SWALIM peaks,
and links to the ICPAC/GHACOF and IRI outlooks. No modelling: a published state,
analogue years, and the exposure engine."""
import json, pathlib, datetime as dt, re, sys
import numpy as np, requests
ROOT = pathlib.Path(__file__).resolve().parents[1]
UA = {"User-Agent": "daadwatch/0.2"}
G = json.load(open(ROOT / "data/glofas.json"))["stations"]; A = json.load(open(ROOT / "data/swalim_archive.json"))["stations"]

# ---- ONI (3-month running Niño-3.4 anomaly)
txt = requests.get("https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt", headers=UA, timeout=60).text
oni = []
for line in txt.splitlines()[1:]:
    p = line.split()
    if len(p) == 4: oni.append(dict(season=p[0], year=int(p[1]), oni=float(p[3])))
latest = oni[-1]
state = "strong El Niño" if latest["oni"] >= 1.5 else "El Niño" if latest["oni"] >= 0.5 else "La Niña" if latest["oni"] <= -0.5 else "neutral"
# ---- IOD (DMI, HadISST), monthly
dmi_txt = requests.get("https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data", headers=UA, timeout=60).text
dmi = {}
for line in dmi_txt.splitlines():
    p = line.split()
    if len(p) == 13 and p[0].isdigit():
        for m, v in enumerate(p[1:], 1):
            if float(v) > -90: dmi[(int(p[0]), m)] = float(v)
dmi_latest = max(dmi.items(), key=lambda kv: kv[0]) if dmi else None
iod_state = None if not dmi_latest else ("positive IOD" if dmi_latest[1] >= 0.4 else "negative IOD" if dmi_latest[1] <= -0.4 else "neutral IOD")

# ---- analogue Deyr seasons: years whose SON/OND ONI is within ±0.5 of this year's latest value
by_year = {}
for r in oni:
    if r["season"] in ("SON", "OND"): by_year.setdefault(r["year"], []).append(r["oni"])
this_year = latest["year"]
cands = [(y, float(np.mean(v))) for y, v in by_year.items() if y != this_year and y >= 1997]
analogues = sorted([(y, o) for y, o in cands if abs(o - latest["oni"]) <= 0.5], key=lambda t: -t[1])

def deyr_index(key, year):
    h = G[key]["history"]; t = np.array(h["time"]); q = np.array([np.nan if v is None else v for v in h["q"]], float)
    m = np.array([x.startswith(f"{year}-10") or x.startswith(f"{year}-11") or x.startswith(f"{year}-12") for x in t])
    allm = np.array([x[5:7] in ("10", "11", "12") for x in t]); base = np.nanmean(q[allm])
    return None if not m.any() else round(float(np.nanmean(q[m]) / base), 2)
def swalim_peak(key, year):
    d = A[key]["stage"]; v = [val for k, val in d.items() if k.startswith(f"{year}-1")]
    return max(v) if v else None
KNOWN = {1997: "El Niño Deyr 1997: the reference flood on both rivers (Juba record at Bardheere)", 2006: "Deyr 2006 floods on both rivers", 2015: "El Niño Deyr 2015: moderate floods", 2019: "positive-IOD Deyr 2019: major floods, Belet Weyne evacuated", 2023: "El Niño + positive IOD Deyr 2023: record flood, >1 million displaced"}
rows = []
for y, o in analogues:
    rows.append(dict(year=y, oni=round(o, 2), juba_index=deyr_index("dollow", y),
                     belet_weyne_peak_m=swalim_peak("belet_weyne", y), note=KNOWN.get(y, "")))
# reference climatology: how often a Deyr with ONI ≥ +1.0 produced an above-normal Shabelle season
elnino_years = [y for y, o in cands if o >= 1.0]
hits = sum(1 for y in elnino_years if (deyr_index("dollow", y) or 0) >= 1.2)
season = dict(generated=dt.datetime.now(dt.timezone.utc).isoformat(), oni_latest=latest, enso_state=state,
              iod=dict(year=dmi_latest[0][0], month=dmi_latest[0][1], dmi=round(dmi_latest[1], 2), state=iod_state) if dmi_latest else None,
              analogues=rows, elnino_deyr_above_normal=f"{hits} of {len(elnino_years)}" if elnino_years else None, index_note="Juba OND flow relative to the 1997–2026 OND mean (GloFAS reanalysis at Dollow; GloFAS does not represent Shabelle floods, so Shabelle analogues rest on SWALIM peaks and the event record).", elnino_years=elnino_years,
              outlook_links=dict(icpac="https://www.icpac.net/seasonal-forecast/", iri_enso="https://iri.columbia.edu/our-expertise/climate/forecasts/enso/current/", noaa_oni="https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/ensostuff/ONI_v5.php"),
              reading=f"{latest['season']} {latest['year']} ONI {latest['oni']:+.2f}: {state}" + (f"; DMI {dmi_latest[1]:+.2f} ({iod_state})" if dmi_latest else ""))
json.dump(season, open(ROOT / "out/season.json", "w"), indent=1)
print(season["reading"]); print("analogue Deyr seasons:", [(r["year"], r["oni"], r["juba_index"], r["belet_weyne_peak_m"]) for r in rows]); print("El Niño Deyr above-normal Shabelle:", season["elnino_deyr_above_normal"], elnino_years)
