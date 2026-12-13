"""Fetch only the FABDEM v1.2 1x1-degree tiles that cover the AOIs, straight out of
the Bristol zip via HTTP range requests (no full 1.35 GB download).
FABDEM: Hawker et al. 2022, CC BY-NC-SA 4.0 (non-commercial use, UNFPA)."""
import io, zipfile, pathlib, requests
ROOT = pathlib.Path(__file__).resolve().parents[1]; D = ROOT / "data/fabdem"; D.mkdir(parents=True, exist_ok=True)
import sys; sys.path.insert(0, str(ROOT / "src"))
from daadwatch.towns import TOWNS, FLASH_TOWNS
import math
def tile(la, lo): return f"{'N' if la>=0 else 'S'}{abs(la):02d}{'E' if lo>=0 else 'W'}{abs(lo):03d}_FABDEM_V1-2.tif"
TILES = set()
for t in TOWNS.values():
    w, s, e, n = t["bbox"]
    for la in (s, n):
        for lo in (w, e): TILES.add(tile(math.floor(la), math.floor(lo)))
for t in FLASH_TOWNS.values():
    for dla in (-0.15, 0.15):
        for dlo in (-0.15, 0.15): TILES.add(tile(math.floor(t["lat"] + dla), math.floor(t["lon"] + dlo)))
TILES = sorted(TILES)
# the Bristol archive is split in 10x10 degree zips
def archive(name):
    la = int(name[1:3]) * (1 if name[0] == "N" else -1); lo = int(name[4:7]) * (1 if name[3] == "E" else -1)
    la0 = (la // 10) * 10; lo0 = (lo // 10) * 10
    return f"https://data.bris.ac.uk/datasets/s5hqmjcdj8yo2ibzi9b4ew3sn/{'N' if la0>=0 else 'S'}{abs(la0):02d}{'E' if lo0>=0 else 'W'}{abs(lo0):03d}-{'N' if la0+10>=0 else 'S'}{abs(la0+10):02d}{'E' if lo0+10>=0 else 'W'}{abs(lo0+10):03d}_FABDEM_V1-2.zip"

class RangeFile(io.RawIOBase):
    def __init__(self, url):
        self.url = url; self.pos = 0; self.s = requests.Session()
        self.size = int(self.s.head(url, timeout=60, allow_redirects=True).headers["Content-Length"])
    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off; return self.pos
    def tell(self): return self.pos
    def readable(self): return True
    def seekable(self): return True
    def readinto(self, b):
        data = self.read(len(b)); b[:len(data)] = data; return len(data)
    def read(self, n=-1):
        if n == -1: n = self.size - self.pos
        if n <= 0: return b""
        r = self.s.get(self.url, headers={"Range": f"bytes={self.pos}-{self.pos+n-1}"}, timeout=600); r.raise_for_status()
        self.pos += len(r.content); return r.content

zips = {}
for t in TILES:
    out = D / t
    if out.exists() and out.stat().st_size > 1e6: print("have", t); continue
    url = archive(t)
    if url not in zips:
        try: zips[url] = zipfile.ZipFile(RangeFile(url))
        except Exception as e: print("archive unavailable", url, e); zips[url] = None
    zf = zips[url]
    if zf is None: continue
    m = [n for n in zf.namelist() if n.endswith(t)]
    if not m: print("missing in archive", t); continue
    info = zf.getinfo(m[0])
    with zf.open(info) as src, open(out, "wb") as dst:
        while True:
            b = src.read(1 << 22)
            if not b: break
            dst.write(b)
    print("got", t, out.stat().st_size // 1e6, "MB")
