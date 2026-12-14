"""Sentinel-1 flood-extent mapping from Microsoft Planetary Computer RTC
(radiometrically terrain-corrected gamma0, 10 m). Method:

  1. latest scene over the AOI and a dry-season reference on the SAME
     relative orbit (same geometry, so change is hydrological, not viewing);
  2. dB, 3x3 median speckle filter on VV;
  3. water = VV_dB < Otsu split of the bimodal histogram, tightened with VH;
  4. flood = water(now) AND NOT water(reference)  -> excludes the river channel
     and permanent water;
  5. terrain gating with Copernicus DEM GLO-30: HAND proxy (height above the
     local 5 km minimum) <= hand_max and slope < 6°, removing radar-shadow and
     dry-sand false positives on the plateau;
  6. small-object removal, vectorise at 30 m.

This is the classical operational method (same family as the Copernicus GFM
'TU Wien' algorithm). The deep-learning upgrade (TerraMind / Prithvi-EO
fine-tuned on Sen1Floods11 + FloodsNet + these Somali scenes) slots into
step 3 with the same inputs and outputs; see roadmap.
"""
import json, io, os, pathlib
import numpy as np
import time
import requests, rasterio
from rasterio.windows import from_bounds
from rasterio import features
from rasterio.warp import reproject, Resampling, calculate_default_transform
from scipy import ndimage as ndi
from skimage.filters import threshold_otsu

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-rtc"
ROOT = pathlib.Path(__file__).resolve().parents[2]


_TOK = None


def _token(href=None):
    """SAS token for reading the RTC tiles. Fetched once per run and reused for every town; the token
    endpoint throttles shared runner addresses, so retry with pauses and say what it answered."""
    global _TOK
    if isinstance(_TOK, Exception): raise _TOK   # failed once this run: do not wait again for every town
    if _TOK: return _TOK
    last = None
    for i in range(6):
        url = SAS
        if i % 2 and href:   # every other try: the storage-account form of the same token service
            acct, cont = href.split("//")[1].split(".")[0], href.split("//")[1].split("/")[1]
            url = f"https://planetarycomputer.microsoft.com/api/sas/v1/token/{acct}/{cont}"
        r = requests.get(url, timeout=60)
        try: j = r.json()
        except ValueError: j = {}
        if r.status_code == 200 and j.get("token"):
            _TOK = j["token"]; return _TOK
        last = f"HTTP {r.status_code}: {r.text[:160]}"
        time.sleep((10, 30, 60, 90, 120, 120)[i])
    _TOK = RuntimeError(f"no SAS token ({last})")
    raise _TOK


def search(bbox, rng, orbit=None, min_cover=0.95):
    """Scenes covering (almost) the whole AOI, newest first."""
    from shapely.geometry import shape, box
    q = {"collections": ["sentinel-1-rtc"], "bbox": bbox, "datetime": rng, "limit": 50}
    if orbit is not None:
        q["query"] = {"sat:relative_orbit": {"eq": orbit}}
    fs = requests.post(STAC, json=q, timeout=90).json()["features"]
    b = box(*bbox)
    fs = [f for f in fs if shape(f["geometry"]).intersection(b).area / b.area >= min_cover]
    fs.sort(key=lambda f: f["properties"]["datetime"], reverse=True)
    return fs


def read_band(href, bbox, token, dst_res=0.0001):
    """Read an RTC band (UTM COG) reprojected onto a WGS84 grid of dst_res°."""
    url = href + "?" + token
    net = {}   # proxy and CA bundle only where the machine sets them (a GitHub runner sets neither)
    if os.environ.get("HTTPS_PROXY"): net["GDAL_HTTP_PROXY"] = os.environ["HTTPS_PROXY"]
    if os.environ.get("CURL_CA_BUNDLE") and os.path.exists(os.environ["CURL_CA_BUNDLE"]): net["GDAL_CURL_CA_BUNDLE"] = os.environ["CURL_CA_BUNDLE"]
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.tiff", GDAL_HTTP_UNSAFESSL="NO",
                      GDAL_HTTP_MAX_RETRY=5, GDAL_HTTP_RETRY_DELAY=3, **net):
        with rasterio.open(url) as src:
            dst_crs = "EPSG:4326"
            w, s, e, n = bbox
            width = int(round((e - w) / dst_res)); height = int(round((n - s) / dst_res))
            dst_transform = rasterio.transform.from_bounds(w, s, e, n, width, height)
            # source window: transform bbox to src crs
            from rasterio.warp import transform_bounds
            sb = transform_bounds(dst_crs, src.crs, w, s, e, n)
            win = from_bounds(*sb, transform=src.transform).round_offsets().round_lengths()
            win = win.intersection(rasterio.windows.Window(0, 0, src.width, src.height))
            arr = src.read(1, window=win)
            src_tr = src.window_transform(win)
            dst = np.full((height, width), np.nan, np.float32)
            reproject(arr, dst, src_transform=src_tr, src_crs=src.crs, dst_transform=dst_transform,
                      dst_crs=dst_crs, resampling=Resampling.bilinear, src_nodata=src.nodata, dst_nodata=np.nan)
    return dst, dst_transform


def to_db(a):
    a = np.where(a > 0, a, np.nan)
    return 10 * np.log10(a)


def _read_tile(url, bbox):
    w, s, e, n = bbox
    with rasterio.open(url) as src:
        win = from_bounds(w, s, e, n, transform=src.transform).round_offsets().round_lengths()
        win = win.intersection(rasterio.windows.Window(0, 0, src.width, src.height))
        if win.width <= 0 or win.height <= 0:
            return None, None, None
        return src.read(1, window=win), src.window_transform(win), src.crs


def dem_window(bbox, dst_transform, shape):
    """Bare-earth FABDEM v1.2 tiles (data/fabdem, fetched by build/10_fabdem.py) when
    present, else Copernicus DEM GLO-30 (a surface model: buildings and trees
    inflate it in towns). Resampled onto the grid."""
    w, s, e, n = bbox
    tiles = set()
    for la in (s, n):
        for lo in (w, e):
            tiles.add((int(np.floor(la)), int(np.floor(lo))))
    out = np.full(shape, np.nan, np.float32)
    for la, lo in tiles:
        fab = ROOT / "data/fabdem" / f"{'N' if la>=0 else 'S'}{abs(la):02d}{'E' if lo>=0 else 'W'}{abs(lo):03d}_FABDEM_V1-2.tif"
        name = f"Copernicus_DSM_COG_10_{'N' if la>=0 else 'S'}{abs(la):02d}_00_{'E' if lo>=0 else 'W'}{abs(lo):03d}_00_DEM"
        cop = f"https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
            try:
                arr, src_tr, src_crs = _read_tile(str(fab) if fab.exists() else cop, bbox)
            except Exception as ex:
                if not fab.exists(): raise
                # a damaged FABDEM tile (cut-off download): drop it so build/10_fabdem.py fetches it again,
                # and use Copernicus DEM for this tile today
                print(f"{fab.name} unreadable ({str(ex)[:80]}); removed, using Copernicus DEM", flush=True)
                fab.unlink()
                arr, src_tr, src_crs = _read_tile(cop, bbox)
            if arr is None:
                continue
            tmp = np.full(shape, np.nan, np.float32)
            reproject(arr, tmp, src_transform=src_tr, src_crs=src_crs,
                      dst_transform=dst_transform, dst_crs="EPSG:4326", resampling=Resampling.bilinear,
                      dst_nodata=np.nan)
            out = np.where(np.isnan(out), tmp, out)
    return out


def river_channel_mask(bbox, tr, out_shape, fallback):
    """Channel pixels from SWALIM's Juba/Shabelle river polygon (GeoNode layer
    som_river_shabelle_juba_poly); falls back to dark reference-scene pixels."""
    p = ROOT / "data/swalim_geonode/river_poly.json"
    if not p.exists():
        return fallback
    from shapely.geometry import shape as shp_, box, mapping
    b = box(*bbox); geoms = [shp_(f["geometry"]).intersection(b) for f in json.load(open(p))["features"] if f["geometry"]]
    geoms = [g for g in geoms if not g.is_empty]
    if not geoms:
        return fallback
    return features.rasterize([(mapping(g), 1) for g in geoms], out_shape=out_shape, transform=tr, fill=0).astype(bool)


def hand_nearest_channel(dem, channel_mask, px_m):
    """Height above nearest drainage: elevation minus the elevation of the nearest
    channel pixel. The channel is the dry-season open water (same-orbit reference
    scene) restricted to its lower elevations, so sand bars and misclassified
    bright soil do not count as drainage. Falls back to a 5 km local minimum if
    the reference scene shows almost no water."""
    d = np.nan_to_num(dem, nan=np.nanmedian(dem))
    ch = channel_mask.copy()
    if ch.sum() > 0:
        ch &= d <= np.percentile(d[ch], 90)
        ch = ndi.binary_opening(ch, iterations=1)
    if ch.sum() < 0.0005 * ch.size:
        k = int(5000 / px_m) | 1
        return d - ndi.minimum_filter(d, size=k)
    _, idx = ndi.distance_transform_edt(~ch, return_indices=True)
    ch_elev = ndi.uniform_filter(d, 9)[idx[0], idx[1]]   # smooth channel surface along the river
    return d - ch_elev


def map_flood(bbox, now_rng, ref_rng, hand_max=12.0, slope_max=6.0, min_px=30, res=0.0001, tag="aoi", water_db=-15.0):
    now = search(bbox, now_rng) or search(bbox, now_rng, min_cover=0.6)
    if not now:
        raise RuntimeError("no recent Sentinel-1 scene")
    scene = now[0]
    orbit = scene["properties"]["sat:relative_orbit"]
    ref = search(bbox, ref_rng, orbit) or search(bbox, ref_rng) or search(bbox, ref_rng, min_cover=0.6)
    if not ref:
        raise RuntimeError("no dry-season reference scene")
    refscene = ref[0]
    tok = _token(scene["assets"]["vv"]["href"])
    vv_n, tr = read_band(scene["assets"]["vv"]["href"], bbox, tok, res)
    vh_n, _ = read_band(scene["assets"]["vh"]["href"], bbox, tok, res)
    vv_r, _ = read_band(refscene["assets"]["vv"]["href"], bbox, tok, res)
    db_n = ndi.median_filter(to_db(vv_n), 3); dbh_n = ndi.median_filter(to_db(vh_n), 3)
    db_r = ndi.median_filter(to_db(vv_r), 3)
    valid = ~np.isnan(db_n) & ~np.isnan(db_r)
    both = np.concatenate([db_n[valid], db_r[valid]])
    both = both[(both > -30) & (both < 5)]
    thr = float(threshold_otsu(both))
    # Dry Somali soils are dark in C-band (−14…−17 dB), so the Otsu split alone
    # over-detects in the dry-season reference. Water is darker still and,
    # critically, DARKER THAN IT WAS: require a drop of ≥3 dB against the
    # same-orbit reference (bi-temporal change detection, as in GFM).
    thr = min(thr, water_db)
    water_n = (db_n < thr) & (dbh_n < thr - 5) & valid
    water_r = (db_r < thr) & valid
    change = (db_n - db_r) < -3.0
    # terrain gating
    dem = dem_window(bbox, tr, db_n.shape)
    px_m = res * 111_000
    hand = hand_nearest_channel(dem, river_channel_mask(bbox, tr, db_n.shape, (db_r < -17.0) & valid), px_m)
    gy, gx = np.gradient(np.nan_to_num(dem, nan=np.nanmean(dem)), px_m)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    slope = ndi.uniform_filter(slope, 5)
    ok = (hand <= hand_max) & (slope < slope_max)
    flood = water_n & change & ~water_r & ok
    flood = ndi.binary_opening(flood, iterations=1)
    lab, n = ndi.label(flood)
    sizes = ndi.sum(flood, lab, range(1, n + 1))
    keep = np.isin(lab, np.where(sizes >= min_px)[0] + 1)
    flood = keep
    # also report open water now (channel + flood) with terrain gate
    water_now = water_n & ok
    px_km2 = (px_m / 1000) ** 2
    stats = dict(scene=scene["id"], scene_time=scene["properties"]["datetime"], orbit=orbit,
                 ref_scene=refscene["id"], ref_time=refscene["properties"]["datetime"],
                 otsu_db=round(thr, 2), flood_km2=round(float(flood.sum() * px_km2), 2),
                 water_now_km2=round(float(water_now.sum() * px_km2), 2),
                 water_ref_km2=round(float((water_r & ok).sum() * px_km2), 2),
                 bbox=bbox, res_deg=res)
    # vectorise at 3x coarser
    f3 = flood.reshape(flood.shape[0] // 3, 3, flood.shape[1] // 3, 3).mean(axis=(1, 3)) >= 0.5 \
        if flood.shape[0] % 3 == 0 and flood.shape[1] % 3 == 0 else flood[::3, ::3]
    tr3 = rasterio.Affine(tr.a * 3, tr.b, tr.c, tr.d, tr.e * 3, tr.f)
    polys = []
    for geom, val in features.shapes(f3.astype(np.uint8), mask=f3, transform=tr3):
        polys.append(geom)
    gj = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": g} for g in polys]}
    outdir = ROOT / "out"; outdir.mkdir(exist_ok=True)
    (outdir / f"flood_{tag}.geojson").write_text(json.dumps(gj, separators=(",", ":")))
    # save rasters for exposure step
    np.savez_compressed(outdir / f"flood_{tag}.npz", flood=flood, water_now=water_now, water_ref=water_r & ok,
                        transform=np.array([tr.a, tr.b, tr.c, tr.d, tr.e, tr.f]), db_now=db_n.astype(np.float16),
                        db_ref=db_r.astype(np.float16), hand=hand.astype(np.float16))
    stats["n_polygons"] = len(polys)
    (outdir / f"flood_{tag}.json").write_text(json.dumps(stats, indent=1))
    return stats


def terrain_only(bbox, tag="aoi", res=0.0001, reason=""):
    """Town frame without a radar pass: bare-earth DEM, height above SWALIM's river channel, empty radar
    layers. Keeps the town in the app (floodplain tiers, past footprints, sites, what-if) when the
    Sentinel-1 tiles cannot be read. Overwritten by map_flood as soon as radar works again."""
    from rasterio.transform import from_origin
    w, s, e, n = bbox
    shape = (int(round((n - s) / res)), int(round((e - w) / res)))
    tr = from_origin(w, n, res, res)
    dem = dem_window(bbox, tr, shape)
    px_m = res * 111_000
    ch = river_channel_mask(bbox, tr, shape, np.zeros(shape, bool))
    hand = hand_nearest_channel(dem, ch, px_m)
    z = np.zeros(shape, bool)
    outdir = ROOT / "out"; outdir.mkdir(exist_ok=True)
    (outdir / f"flood_{tag}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": []}))
    np.savez_compressed(outdir / f"flood_{tag}.npz", flood=z, water_now=z, water_ref=z,
                        transform=np.array([tr.a, tr.b, tr.c, tr.d, tr.e, tr.f]), hand=hand.astype(np.float16))
    stats = dict(scene=None, scene_time=None, orbit=None, ref_scene=None, ref_time=None, otsu_db=None, flood_km2=None,
                 water_now_km2=None, water_ref_km2=None, bbox=bbox, res_deg=res, n_polygons=0,
                 radar="not available" + (f" ({reason[:120]})" if reason else ""))
    (outdir / f"flood_{tag}.json").write_text(json.dumps(stats, indent=1))
    return stats
