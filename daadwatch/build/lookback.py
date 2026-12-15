"""Build the look-back page: what the model said on a chosen past day, against what the river did.
Inlines lookback/hindcast.json (made by build/hindcast.py, a one-off re-run of 2025-26) into
build/lookback.html, so the page also works as a single file offline.
Usage: python daadwatch/build/lookback.py OUT.html"""
import sys, json, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
H = json.loads((ROOT / "lookback/hindcast.json").read_text())
page = (ROOT / "build/lookback.html").read_text().replace("/*__DATA__*/", "const H=" + json.dumps(H, separators=(",", ":")) + ";")
out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "out/lookback.html")
out.parent.mkdir(parents=True, exist_ok=True); out.write_text(page)
print("look-back page:", out, round(len(page) / 1e3), "kB,", ", ".join(f"{k} {len(s['days'])} days" for k, s in H["stations"].items()))
