"""Step 12 — flash-flood watch for towns without a river gauge.

For each town: the catchment it sits in (SWALIM BasinATLAS level 8), rainfall
over that catchment — ERA5 1997→ for the climatology, the last 72 h of hourly
observations (IFS analysis), and 16-day ECMWF + GFS ensembles — and the
chance that 1-day and 3-day totals exceed the catchment's own 95th / 99th
percentile wet-day values. Hazard footprint: SWALIM's HEC-RAS flash-flood
extent where they published one (Garowe, Bossaso), and an indicative wadi zone
elsewhere (FABDEM height ≤ 2 m above SWALIM's Strahler ≥ 4 stream lines).
Exposure uses the same engine as the riverine towns. Thresholds are
climatological until a dated list of past flash floods (SODMA/OCHA) lets them
be set against events; the page says so."""
import json, pathlib, datetime as dt, sys, time
import numpy as np, requests, rasterio
from rasterio import features
from rasterio.transform import rowcol, from_bounds
from rasterio.warp import reproject, Resampling
from shapely.geometry import shape, mapping, Point, box
from scipy import ndimage as ndi
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from daadwatch.towns import FLASH_TOWNS
from daadwatch import ingest, sar, exposure as E
ROOT = pathlib.Path(__file__).resolve().parents[1]; D = ROOT / "data/flash"; D.mkdir(exist_ok=True)
OWS = "https://spatial.faoswalim.org/geoserver/ows"; UA = {"User-Agent": "daadwatch/0.2"}
RES = 0.0003  # ~33 m grid for the wadi zone


def wfs(layer, bbox, cql=None):
    p = dict(service="WFS", version="1.0.0", request="GetFeature", typename=layer, outputFormat="application/json", srsName="EPSG:4326", bbox=",".join(map(str, bbox)) + ",EPSG:4326")
    r = requests.get(OWS, params=p, headers=UA, timeout=300); r.raise_for_status(); return r.json()


def cached(name, fn):
    p = D / name
    if p.exists() and (time.time() - p.stat().st_mtime) < 60 * 86400: return json.load(open(p))
    j = fn(); json.dump(j, open(p, "w"), separators=(",", ":")); return j


sites_all = E.idp_sites()["sites"]; facs_all = E.health_facilities()["facilities"]
out = {}
for key, t in FLASH_TOWNS.items():
    lat, lon = t["lat"], t["lon"]; frame = [lon - 0.13, lat - 0.13, lon + 0.13, lat + 0.13]
    # catchment: BasinATLAS level 8 polygon containing the town
    basins = cached(f"basin8_{key}.json", lambda: wfs("geonode:som_basinatlas_v10_lev08", [lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01]))
    basin = next((f for f in basins["features"] if f["geometry"] and shape(f["geometry"]).contains(Point(lon, lat))), basins["features"][0] if basins["features"] else None)
    bg = shape(basin["geometry"]) if basin else box(*frame); area_km2 = round(bg.area * 111 * 111 * np.cos(np.radians(lat)), 0)
    c = bg.centroid; pts = [(round(c.y, 3), round(c.x, 3), "catchment centroid")]
    # rainfall: climatology (ERA5 1997→, cached 30 d — it is the heavy request), last 72 h hourly, ensembles
    ep = D / f"era5_{key}.json"
    today = dt.date.today().isoformat(); rp = D / f"rain_{key}_{today}.json"
    prev_all = json.load(open(ROOT / "out/flash.json")) if (ROOT / "out/flash.json").exists() else {}
    prev = prev_all.get("towns", {}).get(key); prev_gen = prev_all.get("generated", "")[:10]
    try:
        # climatology: the shipped cache is always good enough (percentiles of 29 years move
        # negligibly in a season); refresh it when older than 30 d only if Open-Meteo answers,
        # otherwise keep the cached series rather than failing the step
        if ep.exists() and (time.time() - ep.stat().st_mtime) < 30 * 86400: era_p = json.load(open(ep))
        elif ep.exists():
            try:
                era_p = ingest.fetch_era5_points(pts, "1997-01-01")[0]["p"]; json.dump(era_p, open(ep, "w"))
            except Exception as ex:
                print(f"{key}: climatology refresh failed ({ex.__class__.__name__}); using the cached series", flush=True); era_p = json.load(open(ep))
        else:
            era_p = ingest.fetch_era5_points(pts, "1997-01-01")[0]["p"]; json.dump(era_p, open(ep, "w"))
        era = np.nan_to_num(np.array([np.nan if v is None else v for v in era_p], float))
        r3 = np.convolve(era, np.ones(3), "valid")
        wet1 = era[era >= 1]; p95_1, p99_1 = np.percentile(wet1, [95, 99]); p95_3, p99_3 = np.percentile(r3[r3 >= 1], [95, 99])
    except Exception as ex:
        if not prev: raise
        print(f"{key}: climatology fetch failed ({ex.__class__.__name__}); reusing previous thresholds", flush=True)
        pr = prev["rain"]; p95_1, p99_1, p95_3, p99_3 = pr["p95_1"], pr["p99_1"], pr["p95_3"], pr["p99_3"]
    rain_stale = False
    try:
        if rp.exists(): R_ = json.load(open(rp))
        else:
            rain = ingest.fetch_rain_points(pts, None, past_days=3, ens_days=16)
            hr = ingest._get("https://api.open-meteo.com/v1/forecast", dict(latitude=lat, longitude=lon, hourly="precipitation", past_days=3, forecast_days=1, models="ecmwf_ifs025")).json()["hourly"]
            now_i = next((i for i, x in enumerate(hr["time"]) if x[:13] >= dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")), len(hr["time"]))
            hp = np.nan_to_num(np.array(hr["precipitation"][:now_i], float))
            members = []
            for src in ("ens_ecmwf", "ens_gfs"):
                for mem in rain[0][src]["members"]:
                    members.append(np.nan_to_num(np.array(mem[1:8], float)).tolist())   # days 1–7 (index 0 is today)
            R_ = dict(last24=float(hp[-24:].sum()), last72=float(hp[-72:].sum()), members=members); json.dump(R_, open(rp, "w"))
        last24, last72 = R_["last24"], R_["last72"]; M = np.array(R_["members"])
        d1 = M.max(1); d3 = np.array([np.convolve(m, np.ones(3), "valid").max() for m in M])
        probs = dict(p1_gt_p95=round(float((d1 >= p95_1).mean()), 2), p1_gt_p99=round(float((d1 >= p99_1).mean()), 2), p3_gt_p95=round(float((d3 >= p95_3).mean()), 2), p3_gt_p99=round(float((d3 >= p99_3).mean()), 2))
        daily_mean = M.mean(0).round(1).tolist(); daily_p90 = np.percentile(M, 90, axis=0).round(1).tolist(); nmem = len(M)
    except Exception as ex:   # Open-Meteo quota exhausted: keep the previous run's rain block, flagged stale
        if not prev: raise
        print(f"{key}: rain fetch failed ({ex.__class__.__name__}); reusing rain from {prev.get('rain_as_of') or prev_gen}", flush=True)
        pr = prev["rain"]; last24, last72, probs, daily_mean, daily_p90, nmem = pr["last24"], pr["last72"], pr["probs"], pr["daily_mean"], pr["daily_p90"], pr["members"]; rain_stale = True
    level = "alert" if last24 >= p99_1 or last72 >= p99_3 or probs["p3_gt_p99"] >= 0.3 else "watch" if last24 >= p95_1 or last72 >= p95_3 or probs["p3_gt_p95"] >= 0.3 else "quiet"
    # hazard footprint
    hec = cached(f"hecras_{key}.json", lambda: wfs("geonode:som_flashflood_model", frame))
    hec_geoms = [shape(f["geometry"]) for f in hec["features"] if f["geometry"]]
    # channels: SWALIM wadi polygons (river-channel coverage) + OSM drainage lines as fallback
    wadis = cached(f"wadi_{key}.json", lambda: wfs("geonode:wadi_somalia_geo_vs1", frame))
    streams = cached(f"streams_{key}.json", lambda: wfs("geonode:som_drainage_network_extracted_from_osm", frame))
    W, S, Ee, N = frame; width = int(round((Ee - W) / RES)); height = int(round((N - S) / RES)); tr = from_bounds(W, S, Ee, N, width, height); shp = (height, width)
    dem = sar.dem_window(frame, tr, shp)
    big = [shape(f["geometry"]) for f in wadis["features"] if f["geometry"]] or [shape(f["geometry"]).buffer(0.0003) for f in streams["features"] if f["geometry"] and f["properties"].get("waterway") in ("river", "stream", "wadi", "canal")]
    chan = features.rasterize([(mapping(g), 1) for g in big], out_shape=shp, transform=tr, fill=0).astype(bool) if big else np.zeros(shp, bool)
    hand = sar.hand_nearest_channel(dem, chan, RES * 111000) if chan.any() else None
    px_m = RES * 111000
    near = ndi.binary_dilation(chan, iterations=int(1000 / px_m)) if chan.any() else np.zeros(shp, bool)
    land = ~np.isnan(dem) & (dem > 0)                                   # FABDEM is exactly 0 over the sea
    land = ndi.binary_opening(land, iterations=2) | (dem > 0.5)
    wadi = (hand <= 2.0) & near & ~np.isnan(hand) & land if hand is not None else np.zeros(shp, bool)
    chan &= land
    hecm = features.rasterize([(mapping(g), 1) for g in hec_geoms], out_shape=shp, transform=tr, fill=0).astype(bool) if hec_geoms else None
    pop, total = E.pop_window(frame, tr, shp); px_km2 = (px_m / 1000) ** 2
    sites = [dict(x) for x in sites_all if W <= x["lon"] <= Ee and S <= x["lat"] <= N]; facs = [dict(x) for x in facs_all if W <= x["lon"] <= Ee and S <= x["lat"] <= N]
    def test(x, m):
        r_, c_ = rowcol(tr, x["lon"], x["lat"]); return bool(0 <= r_ < shp[0] and 0 <= c_ < shp[1] and m[max(0, r_ - 3):r_ + 4, max(0, c_ - 3):c_ + 4].any())
    classes = {"wadi": wadi}
    if hecm is not None: classes["hecras"] = hecm
    summ = {k: dict(km2=round(float(m.sum()) * px_km2, 1), pop=round(float(pop[m].sum())), sites=sum(1 for x in sites if test(x, m)), ind=sum((x["ind"] or 0) for x in sites if test(x, m)), hf=sum(1 for x in facs if test(x, m))) for k, m in classes.items()}
    for x in sites + facs:
        for k, m in classes.items(): x[k] = test(x, m)
    # overlay png
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    s4 = 2; H4, W4 = shp[0] // s4, shp[1] // s4; img = np.zeros((H4, W4, 4), np.float32)
    sub = lambda m: m[::s4, ::s4][:H4, :W4]
    img[sub(wadi)] = [0.45, 0.65, 0.92, 0.55]
    if hecm is not None: img[sub(hecm)] = [0.85, 0.45, 0.10, 0.6]
    img[sub(chan)] = [0.12, 0.33, 0.72, 0.9]
    fig = plt.figure(figsize=(img.shape[1] / 100, img.shape[0] / 100), dpi=100); ax = fig.add_axes([0, 0, 1, 1]); ax.imshow(img); ax.axis("off")
    (ROOT / "app/data").mkdir(parents=True, exist_ok=True); fig.savefig(ROOT / f"app/data/flash_{key}.png", dpi=100, transparent=True); plt.close(fig)
    out[key] = dict(name=t["name"], region=t["region"], lat=lat, lon=lon, frame=frame, catchment_km2=area_km2, level=level,
                    rain=dict(last24=round(last24, 1), last72=round(last72, 1), p95_1=round(float(p95_1), 1), p99_1=round(float(p99_1), 1), p95_3=round(float(p95_3), 1), p99_3=round(float(p99_3), 1), probs=probs,
                              forecast_days=[(dt.date.today() + dt.timedelta(d + 1)).isoformat() for d in range(7)], daily_mean=daily_mean, daily_p90=daily_p90, members=nmem),
                    rain_stale=rain_stale, rain_as_of=(prev.get("rain_as_of") or prev_gen) if rain_stale and prev else today,
                    classes=summ, has_hecras=hecm is not None, pop_frame=round(total),
                    sites=[dict(n=x["name"], ind=x["ind"], lat=x["lat"], lon=x["lon"], wadi=x["wadi"], hecras=x.get("hecras", False)) for x in sites],
                    facs=[dict(n=x["name"], t=x["type"], lat=x["lat"], lon=x["lon"], wadi=x["wadi"], hecras=x.get("hecras", False)) for x in facs])
    print(f"{key:10s} {level:6s} catchment {area_km2:.0f} km² | last24 {last24:.1f} mm (p95 {p95_1:.0f}, p99 {p99_1:.0f}) last72 {last72:.1f} | P(3d>p95) {probs['p3_gt_p95']} P(3d>p99) {probs['p3_gt_p99']} | wadi {summ['wadi']} | hecras {summ.get('hecras')}", flush=True)
json.dump(dict(generated=dt.datetime.now(dt.timezone.utc).isoformat(), towns=out), open(ROOT / "out/flash.json", "w"))
