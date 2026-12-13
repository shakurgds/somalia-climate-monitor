"""Step 3 — exposure classes and the town overlay images.

Classes (per town frame), from least to most severe:
  radar      newly flooded in the last Sentinel-1 pass (observed now)
  gu2024     inside SWALIM's Gu 2024 flood footprint (a moderate riverine flood)
  deyr2023   inside SWALIM's Deyr 2023 footprint (the record flood)
  prone      inside SWALIM's merged 2013–2023 flood footprints
  first      bare-earth FABDEM height above SWALIM's river channel ≤ h/2
  floodplain HAND ≤ h, with h calibrated per town against the 2013–2023 merge
             (smallest h with recall ≥ 0.9; used only where precision ≥ 0.6)
Where the channel is perched above the plain (Jowhar) or incised (Bulo Burti)
HAND cannot rank risk and the classes fall back to SWALIM's footprints.
Points (IDP sites, facilities) are tested on a 100 m neighbourhood.
Requires build/08_swalim_geonode.py to have run (footprints, breakages)."""
import json, sys, pathlib, base64, io, collections
import numpy as np, rasterio
from rasterio import features
from rasterio.transform import rowcol
from shapely.geometry import shape, mapping
from shapely.ops import unary_union
from scipy import ndimage as ndi
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from daadwatch import exposure as E
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
ROOT = pathlib.Path(__file__).resolve().parents[1]; G = ROOT / "data/swalim_geonode"
from daadwatch.towns import TOWNS
AOIS = {k: t["bbox"] for k, t in TOWNS.items() if (ROOT / f"out/flood_{k}.npz").exists()}
PX_KM2 = 0.0111 ** 2
out = {}
sites_all = E.idp_sites()["sites"]; facs_all = E.health_facilities()["facilities"]


def simp(geoms, tol=0.0004):
    return mapping(unary_union(geoms).simplify(tol)) if geoms else None


for tag, bbox in AOIS.items():
    z = np.load(ROOT / f"out/flood_{tag}.npz"); a, b, c, d, e_, f = z["transform"]; tr = rasterio.Affine(a, b, c, d, e_, f); shp = z["flood"].shape
    hand = z["hand"].astype(np.float32); radar = ndi.binary_dilation(z["flood"], iterations=10); water = z["water_now"]
    pop, total = E.pop_window(bbox, tr, shp)
    w, s, e, n = bbox
    def layer(name):
        fs = json.load(open(G / f"{name}.json"))[tag]["features"]; geoms = [shape(g["geometry"]) for g in fs if g["geometry"]]
        m = features.rasterize([(mapping(g), 1) for g in geoms], out_shape=shp, transform=tr, fill=0).astype(bool) if geoms else np.zeros(shp, bool)
        return m, simp(geoms)
    g24, g24_geom = layer("flood_gu2024"); d23, d23_geom = layer("flood_deyr2023"); prone, prone_geom = layer("flood_prone_2013_2023")
    # Calibrate the HAND floodplain against SWALIM's 2013–2023 flood-prone merge:
    # smallest h with recall ≥ 0.9; usable only if precision ≥ 0.6 (incised or
    # perched reaches fail this and fall back to the observed footprints).
    hand_ok = ~np.isnan(hand); cal = []
    for h in np.arange(0.5, 8.01, 0.5):
        m = (hand <= h) & hand_ok; inter = (m & prone).sum()
        cal.append(dict(h=float(h), prec=round(float(inter / max(m.sum(), 1)), 2), rec=round(float(inter / max(prone.sum(), 1)), 2), km2=round(float(m.sum()) * PX_KM2, 1)))
    pick = next((c for c in cal if c["rec"] >= 0.9), cal[-1]); hand_applicable = pick["prec"] >= 0.6 and prone.sum() > 0 and np.nanmedian(hand) > 0 and (pick["km2"] / (shp[0] * shp[1] * PX_KM2)) < 0.8
    HFP = pick["h"] if hand_applicable else None; HFIRST = min(2.0, round(HFP / 2, 1)) if HFP else None
    fp = ((hand <= HFP) & hand_ok) if HFP else np.zeros(shp, bool); first = ((hand <= HFIRST) & hand_ok) if HFIRST else np.zeros(shp, bool)
    floodplain = (fp | prone | d23 | g24)
    if first.sum() > 0.6 * floodplain.sum():     # a "floods first" band that is most of the floodplain says nothing
        first = np.zeros(shp, bool); HFIRST = None
    classes = {"radar": radar, "first": first, "gu2024": g24, "deyr2023": d23, "prone": prone, "floodplain": floodplain}
    sites = [dict(x) for x in sites_all if w <= x["lon"] <= e and s <= x["lat"] <= n]
    facs = [dict(x) for x in facs_all if w <= x["lon"] <= e and s <= x["lat"] <= n]
    # collapse unnamed OSM facility nodes within 150 m of each other (one compound = one facility)
    kept = []
    for fc in facs:
        if any(abs(fc["lat"] - k["lat"]) < 0.0014 and abs(fc["lon"] - k["lon"]) < 0.0014 and (not fc["name"] or not k["name"]) for k in kept):
            continue
        kept.append(fc)
    facs = kept
    hmin = ndi.minimum_filter(np.nan_to_num(hand, nan=99), 9)
    def test(x, m):
        r_, c_ = rowcol(tr, x["lon"], x["lat"])
        if not (0 <= r_ < shp[0] and 0 <= c_ < shp[1]): return False
        return bool(m[max(0, r_ - 4):r_ + 5, max(0, c_ - 4):c_ + 5].any())
    for x in sites + facs:
        r_, c_ = rowcol(tr, x["lon"], x["lat"])
        x["hand_m"] = round(float(hmin[r_, c_]), 2) if 0 <= r_ < shp[0] and 0 <= c_ < shp[1] else None
        for k, m in classes.items(): x[k] = test(x, m)
    summary = {}
    for k, m in classes.items():
        summary[k] = dict(km2=round(float((z["flood"] if k == "radar" else m).sum()) * PX_KM2, 1), pop=round(float(pop[m].sum())),
                          sites=sum(1 for x in sites if x[k]), ind=sum((x["ind"] or 0) for x in sites if x[k]), hf=sum(1 for x in facs if x[k]))
    br = json.load(open(G / "breakages_aug2026.json"))[tag]["features"]
    pts = [dict(lat=p["geometry"]["coordinates"][1], lon=p["geometry"]["coordinates"][0], status=(p["properties"].get("status") or "").strip(), settlement=p["properties"].get("settlement"), width=p["properties"].get("width_m"), comments=(p["properties"].get("comments") or "")[:120]) for p in br if p["geometry"]]
    pts = [p for p in pts if w <= p["lon"] <= e and s <= p["lat"] <= n]
    hg = None
    hgp = G / f"higher_grounds_{tag}.json"
    if hgp.exists():
        fs = json.load(open(hgp)).get(tag, {}).get("features", [])
        geoms = [shape(g["geometry"]) for g in fs if g["geometry"]]
        if geoms: hg = dict(n=len(geoms), ha=round(sum(g["properties"].get("area_ha") or 0 for g in fs)), geom=simp(geoms, 0.0008))
    # overlay image: floodplain (light), Gu 2024 (mid), Deyr 2023 (outline drawn in app), water, radar flood
    s4 = 4; img = np.zeros((shp[0] // s4, shp[1] // s4, 4), np.float32)
    fp4 = fp[::s4, ::s4]; g4 = g24[::s4, ::s4]; w4 = water[::s4, ::s4]; r4 = z["flood"][::s4, ::s4]
    p4 = prone[::s4, ::s4]; f4 = first[::s4, ::s4]
    img[fp4 | p4] = [0.70, 0.82, 0.96, 0.45]; img[g4] = [0.35, 0.58, 0.9, 0.55]; img[f4] = [0.45, 0.62, 0.9, 0.6]; img[w4] = [0.12, 0.33, 0.72, 0.85]; img[r4] = [0.85, 0.25, 0.10, 0.95]
    outdir = ROOT / "app/data"; outdir.mkdir(parents=True, exist_ok=True)
    fig = plt.figure(figsize=(img.shape[1] / 100, img.shape[0] / 100), dpi=100); ax = fig.add_axes([0, 0, 1, 1]); ax.imshow(img); ax.axis("off")
    fig.savefig(outdir / f"tiers_{tag}.png", dpi=100, transparent=True); plt.close(fig)
    out[tag] = dict(bbox=bbox, pop_frame=round(total), classes=summary, sites=sites, facilities=facs, breakages=dict(n=len(pts), by_status=dict(collections.Counter(p["status"] for p in pts)), points=pts),
                    higher_grounds=hg, geoms=dict(gu2024=g24_geom, deyr2023=d23_geom, prone=prone_geom), scene=json.load(open(ROOT / f"out/flood_{tag}.json")),
                    dem="FABDEM v1.2 (bare earth)" if (ROOT / "data/fabdem").exists() else "Copernicus DEM GLO-30 (surface)",
                    hand=dict(applicable=bool(hand_applicable), floodplain_m=HFP, first_m=HFIRST, calibration=cal, median_in_frame=round(float(np.nanmedian(hand)), 2),
                              note=("Height above the river ranks flood risk here." if hand_applicable else
                                    ("The plain lies below the river surface (perched channel between levees): any breach floods it, so SWALIM's breakage points and footprints are the risk map." if np.nanmedian(hand) < 0 else
                                     "The river is incised or embanked here: height above the river over-predicts flooding, so SWALIM's footprints and breakage points are the risk map."))))
    print(tag, {k: (v["km2"], v["pop"], v["sites"], v["hf"]) for k, v in summary.items()}, "facilities kept", len(facs))
json.dump(out, open(ROOT / "out/exposure_all.json", "w"))
