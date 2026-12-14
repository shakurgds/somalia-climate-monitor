"""Exposure: people, IDP sites and health facilities inside (a) the observed
Sentinel-1 flood extent and (b) the low-lying floodplain (HAND ≤ 3 m) that a
rising river reaches first.

Population: WorldPop 2020 UN-adjusted 100 m grid (the production system
swaps in the SNBS SDS-anchored grid — same raster interface).
IDP sites: CCCM Somalia IDP Site Master List (HDX). Health facilities: HOT
OSM export (HDX). Percentages for vulnerability come from SDS, never counts.
"""
import io, json, pathlib, zipfile
import numpy as np, requests, rasterio
from rasterio.windows import from_bounds
from rasterio.warp import reproject, Resampling
from rasterio.transform import rowcol

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "data"; OUT = ROOT / "out"
WP_URL = "https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/SOM/som_ppp_2020_UNadj.tif"
WP = str(DATA / "som_ppp_2020_UNadj.tif")   # downloaded once (server has no range support)
UA = {"User-Agent": "daadwatch/0.1"}


def _gdal_env():
    import os
    net = {}
    if os.environ.get("HTTPS_PROXY"): net["GDAL_HTTP_PROXY"] = os.environ["HTTPS_PROXY"]
    if os.environ.get("CURL_CA_BUNDLE") and os.path.exists(os.environ["CURL_CA_BUNDLE"]): net["GDAL_CURL_CA_BUNDLE"] = os.environ["CURL_CA_BUNDLE"]
    return rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY=5, GDAL_HTTP_RETRY_DELAY=3, **net)


def pop_window(bbox, dst_transform, shape):
    """WorldPop people-per-pixel resampled onto the flood grid, conserving totals."""
    w, s, e, n = bbox
    with _gdal_env():
        with rasterio.open(WP) as src:
            win = from_bounds(w, s, e, n, transform=src.transform).round_offsets().round_lengths()
            arr = src.read(1, window=win).astype(np.float64)
            arr[arr == src.nodata] = 0; arr[arr < 0] = 0
            src_tr = src.window_transform(win)
            # density → resample → re-scale so the window total is conserved
            total = arr.sum()
            dst = np.zeros(shape, np.float64)
            reproject(arr, dst, src_transform=src_tr, src_crs=src.crs, dst_transform=dst_transform,
                      dst_crs="EPSG:4326", resampling=Resampling.bilinear)
            dst *= total / max(dst.sum(), 1e-9)
    return dst, float(total)


def hdx_resource(dataset, pick):
    r = requests.get("https://data.humdata.org/api/3/action/package_show", params={"id": dataset}, headers=UA, timeout=60).json()
    for res in r["result"]["resources"]:
        if pick(res):
            return res["url"], res["name"]
    raise RuntimeError("resource not found")


def idp_sites():
    p = DATA / "idp_sites.json"
    if p.exists():
        return json.load(open(p))
    url, name = hdx_resource("cccm-somalia-idp-site-master-list-q2-2024", lambda r: "4th" in r["name"] and r["format"] == "XLSX")
    import openpyxl
    # HDX's file endpoint answers 202/empty to the project UA (Nov 2026) while the CKAN API
    # above accepts it; the download goes out with the library's standard identity instead.
    r = requests.get(url, timeout=120); r.raise_for_status()
    if not r.content or "spreadsheet" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"HDX download for {name!r} returned {r.status_code} {r.headers.get('content-type')} ({len(r.content)} bytes)")
    wb = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
    sites = []
    for ws in wb.worksheets:
        hdr = None
        for row in ws.iter_rows(values_only=True):
            if hdr is None:
                if row and any(isinstance(c, str) and "latitude" in c.lower() for c in row):
                    hdr = [str(c).strip().lower() if c else "" for c in row]
                continue
            d = dict(zip(hdr, row))
            lat = next((d[k] for k in hdr if "latitude" in k), None); lon = next((d[k] for k in hdr if "longitude" in k), None)
            try:
                lat = float(lat); lon = float(lon)
            except (TypeError, ValueError):
                continue
            if not (-2 < lat < 13 and 40 < lon < 52):
                continue
            name_ = next((d[k] for k in hdr if k in ("idp site", "site name", "site_name")), None) or next((d[k] for k in hdr if "site" in k and "code" not in k), "")
            code = next((d[k] for k in hdr if "site code" in k), "")
            dist = next((d[k] for k in hdr if "district" in k), "")
            hh = next((d[k] for k in hdr if "household" in k or k.startswith("hh")), None)
            ind = next((d[k] for k in hdr if "individual" in k), None)
            sites.append(dict(name=str(name_), code=str(code), neighbourhood=str(next((d[k] for k in hdr if k == "neighbourhood"), "")), district=str(dist), lat=lat, lon=lon,
                              hh=int(hh) if isinstance(hh, (int, float)) else None, ind=int(ind) if isinstance(ind, (int, float)) else None))
        if sites:
            break
    json.dump(dict(source=url, resource=name, sites=sites), open(p, "w"))
    return json.load(open(p))


def health_facilities():
    p = DATA / "health_facilities.json"
    if p.exists():
        return json.load(open(p))
    url, name = hdx_resource("hotosm_som_health_facilities", lambda r: r["format"].lower() == "geojson")
    raw = requests.get(url, headers=UA, timeout=180).content
    if raw[:2] == b"PK":
        zf = zipfile.ZipFile(io.BytesIO(raw)); gj = json.loads(zf.read([n for n in zf.namelist() if n.endswith("geojson")][0]))
    else:
        gj = json.loads(raw)
    fac = []
    for f in gj["features"]:
        g = f["geometry"]
        if g["type"] == "Point":
            lon, lat = g["coordinates"]
        else:
            cs = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
            lon = float(np.mean([c[0] for c in cs])); lat = float(np.mean([c[1] for c in cs]))
        pr = f["properties"]
        fac.append(dict(name=pr.get("name") or "", type=pr.get("amenity") or pr.get("healthcare") or "", lat=lat, lon=lon))
    json.dump(dict(source=url, resource=name, facilities=fac), open(p, "w"))
    return json.load(open(p))


def exposure(tag, bbox, hand_floodplain=3.0):
    z = np.load(OUT / f"flood_{tag}.npz")
    flood = z["flood"]; water_now = z["water_now"]; hand = z["hand"].astype(np.float32)
    a, b, c, d, e, f = z["transform"]; tr = rasterio.Affine(a, b, c, d, e, f)
    pop, total = pop_window(bbox, tr, flood.shape)
    plain = (hand <= hand_floodplain) & ~np.isnan(hand)
    # dilate the observed flood by 100 m to catch edge cells (registration + speckle)
    from scipy import ndimage as ndi
    flood_buf = ndi.binary_dilation(flood, iterations=10)
    res = dict(tag=tag, bbox=bbox, pop_in_aoi=round(total),
               pop_in_flood=round(float(pop[flood].sum())), pop_in_flood_100m=round(float(pop[flood_buf].sum())),
               pop_in_floodplain_hand3=round(float(pop[plain].sum())),
               flood_km2=round(float(flood.sum()) * (0.0111) ** 2, 2),
               floodplain_km2=round(float(plain.sum()) * (0.0111) ** 2, 1))
    def inside(lat, lon, mask):
        r_, c_ = rowcol(tr, lon, lat)
        if 0 <= r_ < mask.shape[0] and 0 <= c_ < mask.shape[1]:
            return bool(mask[r_, c_])
        return None
    sites = idp_sites()["sites"]; fac = health_facilities()["facilities"]
    w, s, e, n = bbox
    in_aoi_sites = [x for x in sites if w <= x["lon"] <= e and s <= x["lat"] <= n]
    in_aoi_fac = [x for x in fac if w <= x["lon"] <= e and s <= x["lat"] <= n]
    for x in in_aoi_sites:
        x["flooded"] = inside(x["lat"], x["lon"], flood_buf); x["floodplain"] = inside(x["lat"], x["lon"], plain)
    for x in in_aoi_fac:
        x["flooded"] = inside(x["lat"], x["lon"], flood_buf); x["floodplain"] = inside(x["lat"], x["lon"], plain)
    res["idp_sites"] = dict(in_aoi=len(in_aoi_sites), flooded=sum(1 for x in in_aoi_sites if x["flooded"]),
                            floodplain=sum(1 for x in in_aoi_sites if x["floodplain"]),
                            ind_flooded=sum((x["ind"] or 0) for x in in_aoi_sites if x["flooded"]),
                            ind_floodplain=sum((x["ind"] or 0) for x in in_aoi_sites if x["floodplain"]),
                            sites=in_aoi_sites)
    res["health"] = dict(in_aoi=len(in_aoi_fac), flooded=sum(1 for x in in_aoi_fac if x["flooded"]),
                         floodplain=sum(1 for x in in_aoi_fac if x["floodplain"]), facilities=in_aoi_fac)
    # floodplain polygons for the map (coarse)
    from rasterio import features
    p3 = plain[::3, ::3]; tr3 = rasterio.Affine(tr.a * 3, tr.b, tr.c, tr.d, tr.e * 3, tr.f)
    polys = [g for g, v in features.shapes(p3.astype(np.uint8), mask=p3, transform=tr3)]
    (OUT / f"floodplain_{tag}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": g} for g in polys]}, separators=(",", ":")))
    # population raster thumbnail (people per 300 m cell) for the map
    pop3 = pop.reshape(pop.shape[0] // 3, 3, pop.shape[1] // 3, 3).sum(axis=(1, 3)) if pop.shape[0] % 3 == 0 and pop.shape[1] % 3 == 0 else None
    json.dump(res, open(OUT / f"exposure_{tag}.json", "w"))
    return res
