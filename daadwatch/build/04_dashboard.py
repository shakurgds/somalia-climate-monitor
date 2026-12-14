"""Step 4 — the daily briefing page, built from the SAME bundle as the app
(app/data/latest.json) with the same render.js, so page and app cannot disagree."""
import json, pathlib, base64
ROOT = pathlib.Path(__file__).resolve().parents[1]
D = json.load(open(ROOT / "app/data/latest.json"))
render = open(ROOT / "app/render.js").read()
pngs = {k: "data:image/png;base64," + base64.b64encode(open(ROOT / f"app/data/tiers_{k}.png", "rb").read()).decode() for k in D["towns"]}
# the briefing does not need the heavy vector geometries or adm2
slim = dict(D); slim["adm2"] = None
slim["towns"] = {k: {kk: vv for kk, vv in t.items() if kk not in ("flood", "geoms", "higher_grounds")} | {"png": pngs[k], "deyr_outline": t["geoms"].get("deyr2023"), "higher": (t["higher_grounds"] or {}).get("geom"), "flood": t["flood"]} for k, t in D["towns"].items()}
html = open(ROOT / "build/briefing.html").read().replace("/*__RENDER__*/", render).replace("/*__DATA__*/", "const D=" + json.dumps(slim, separators=(",", ":")) + ";")
(ROOT / "out/daadwatch.html").write_text(html)
# the short front page: same data, without the town maps
lean = dict(slim); lean["towns"] = {k: {kk: vv for kk, vv in t.items() if kk not in ("png", "deyr_outline", "higher", "flood", "sites", "facs", "breakages")} for k, t in slim["towns"].items()}
lean["stations"] = [{**s, "deyr2023": None} for s in slim["stations"]]
simple = open(ROOT / "build/simple.html").read()
simple = simple.replace("/*__RENDER__*/", render, 1).replace("/*__DATA__*/", "const D=" + json.dumps(lean, separators=(",", ":")) + ";", 1)
(ROOT / "out/outlook.html").write_text(simple)
print("outlook written", len(simple) // 1024, "KB")
print("briefing written", len(html) // 1024, "KB, run", D["run_id"])
