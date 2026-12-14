"""Step 9 — the single data bundle both the app and the briefing page read
(app/data/latest.json). One run_id, one forecast object, one exposure object."""
import json, pathlib, datetime as dt, sys
import numpy as np, rasterio
from rasterio import features
from rasterio.transform import rowcol
from shapely.geometry import shape, mapping
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from daadwatch import exposure as E
ROOT = pathlib.Path(__file__).resolve().parents[1]; APP = ROOT / "app" / "data"; APP.mkdir(parents=True, exist_ok=True)
G = json.load(open(ROOT / "data/glofas.json"))["stations"]; SM = json.load(open(ROOT / "out/stage_model.json")); X = json.load(open(ROOT / "out/exposure_all.json"))
AR = json.load(open(ROOT / "data/swalim_archive.json"))["stations"]; VAL = json.load(open(ROOT / "out/validation_deyr2023.json"))
SW = json.load(open(ROOT / "data/swalim_levels.json")); ADM = json.load(open(ROOT / "data/som_adm2.json"))
RAIN_SRC = sorted({pt.get("history_source", "ERA5 (Open-Meteo archive)") for pts in json.load(open(ROOT / "data/rain.json"))["rivers"].values() for pt in pts})
RATIO = dict(wra=0.24, pregnant=0.04, births_30d=0.04 / 12, complications=0.15, adolescent_girls=0.11,
             source="MISP calculator planning ratios applied to WorldPop 2020; to be replaced by SDS 2025 district values")
ORDER = ["dollow", "luuq", "bardheere", "bualle", "belet_weyne", "deefow", "bulo_burti", "jowhar"]
from daadwatch.towns import TOWNS, TRAVEL_DAYS, FLASH_TOWNS
NAMES = {k: t["name"] for k, t in TOWNS.items()}

stations = []
for k in ORDER:
    s = G[k]; sw = s["swalim"] or {}; o = sw.get("observed")
    lvl = "nodata" if o is None else "bankfull" if o >= sw["bankfull"] else "high" if o >= sw["high"] else "moderate" if o >= sw["moderate"] else "normal"
    sm = SM["stations"].get(k); obs = AR[k]["stage"]
    ok = sorted(obs); recent = [(d, obs[d]) for d in ok if d >= (dt.date.today() - dt.timedelta(days=75)).isoformat()]
    model = None
    if sm:
        sk = sm["skill"]["climatology_rain"]; beats = sum(1 for r in sk if r["lead"] in (5, 7, 10) and r["nse"] > r["nse_persist"]) >= 2
        model = dict(fc=sm["fc"], exceed=sm["exceed"], skill=sk, recent_check=sm.get("recent_check"), skill_perfect=sm["skill"]["perfect"], skill_zero=sm["skill"]["zero_rain"], n_test=sm["n_test"], beats_persistence=beats)
    stations.append(dict(key=k, name=s["frrims"], river="Juba" if s["river"] == "Jubba" else s["river"], lat=s["lat"], lon=s["lon"], level=lvl, stage=o, stage_date=sw.get("date"),
                         thr=dict(moderate=sw.get("moderate"), high=sw.get("high"), bankfull=sw.get("bankfull")), obs=recent,
                         change5=round(obs[ok[-1]] - obs[ok[-6]], 2) if (len(ok) > 6 and o is not None) else None,
                         deyr2023=max(((d, v) for d, v in obs.items() if "2023-10-01" <= d <= "2023-12-31"), key=lambda t: t[1], default=None), model=model))

adm_geoms = [(f["properties"], shape(f["geometry"])) for f in ADM["features"]]
towns = {}; district_rows = []
for tag, e in X.items():
    if not (ROOT / f"out/flood_{tag}.npz").exists():
        print(tag, "no radar flood map yet; town left out of the app", flush=True); continue
    bbox = e["bbox"]; z = np.load(ROOT / f"out/flood_{tag}.npz"); a, b, c, d, ee, f = z["transform"]; tr = rasterio.Affine(a, b, c, d, ee, f); shp = z["flood"].shape
    pop, _ = E.pop_window(bbox, tr, shp); hand = z["hand"].astype(np.float32)
    from shapely.geometry import box
    masks = {}
    for name in ("gu2024", "deyr2023", "prone"):
        g = e["geoms"].get(name); masks[name] = features.rasterize([(g, 1)], out_shape=shp, transform=tr, fill=0).astype(bool) if g else np.zeros(shp, bool)
    h = e["hand"]
    masks["floodplain"] = (((hand <= h["floodplain_m"]) & ~np.isnan(hand)) if h["applicable"] and h.get("floodplain_m") is not None else np.zeros(shp, bool)) | masks["prone"] | masks["deyr2023"] | masks["gu2024"]
    masks["first"] = ((hand <= h["first_m"]) & ~np.isnan(hand)) if h["applicable"] and h.get("first_m") is not None else np.zeros(shp, bool)
    for props, g in adm_geoms:
        if not g.intersects(box(*bbox)): continue
        dm = features.rasterize([(mapping(g), 1)], out_shape=shp, transform=tr, fill=0).astype(bool)
        if dm.sum() == 0 or pop[dm].sum() < 50: continue
        row = dict(town=tag, district=props["district"], region=props["region"], pop_frame=round(float(pop[dm].sum())))
        for name, m in masks.items():
            row[f"pop_{name}"] = round(float(pop[dm & m].sum()))
            row[f"sites_{name}"] = sum(1 for x in e["sites"] if x.get(name) and g.contains(__import__("shapely.geometry", fromlist=["Point"]).Point(x["lon"], x["lat"])))
        district_rows.append(row)
    tw = TOWNS[tag]
    towns[tag] = dict(name=NAMES[tag], bbox=bbox, river=tw["river"], region=tw["region"], gauge=tw["gauge"], own_gauge=tw["own_gauge"], order=tw["order"], travel_days=TRAVEL_DAYS.get(tag), scene=e["scene"], pop_frame=e["pop_frame"], classes=e["classes"], hand=e["hand"], dem=e["dem"],
                      sites=[dict(n=x["name"], ind=x["ind"], hh=x["hh"], h=x["hand_m"], lat=x["lat"], lon=x["lon"], district=x.get("district"),
                                  radar=x["radar"], first=x["first"], gu2024=x["gu2024"], deyr2023=x["deyr2023"], prone=x["prone"], floodplain=x["floodplain"]) for x in e["sites"]],
                      facs=[dict(n=x["name"], t=x["type"], h=x["hand_m"], lat=x["lat"], lon=x["lon"], gu2024=x["gu2024"], deyr2023=x["deyr2023"], floodplain=x["floodplain"]) for x in e["facilities"]],
                      breakages=e["breakages"]["points"], breakages_by_status=e["breakages"]["by_status"], geoms=e["geoms"], higher_grounds=e["higher_grounds"],
                      flood=json.load(open(ROOT / f"out/flood_{tag}.geojson")))

season = json.load(open(ROOT / "out/season.json")) if (ROOT / "out/season.json").exists() else None
flash = json.load(open(ROOT / "out/flash.json")) if (ROOT / "out/flash.json").exists() else None
bundle = dict(generated=dt.datetime.now(dt.timezone.utc).isoformat(), run_id=SM["run_id"], season=season, flash=flash, swalim_fetched=SW["fetched"], swalim_notes=SW["notes"], ratio=RATIO,
              model_design=SM["design"], conformal_scales=SM["conformal_scales"], stations=stations, towns=towns, districts=district_rows, validation=VAL,
              vintages=dict(gauges=SW["fetched"][:10], rainfall_history="; ".join(RAIN_SRC), idp_sites="CCCM IDP site master list, Q4 2024", population="WorldPop 2020 (UN-adjusted)", breakages="SWALIM, August 2026",
                            footprints="SWALIM Gu 2024 and Deyr 2023 extents; 2013–2023 merge", dem=(towns.get("belet_weyne") or next(iter(towns.values()), {})).get("dem")),
              adm2={"type": "FeatureCollection", "features": [f for f in ADM["features"] if f["properties"]["region"] in ("Hiraan", "Middle Shabelle", "Lower Shabelle", "Gedo", "Middle Juba", "Lower Juba", "Banadir", "Bakool", "Bay")]})
json.dump(bundle, open(APP / "latest.json", "w"), separators=(",", ":"))
import os; print("latest.json KB", os.path.getsize(APP / "latest.json") // 1024, "run", bundle["run_id"], [(r["district"], r["pop_floodplain"], r["sites_deyr2023"]) for r in district_rows])
