"""People and women 15-49 in modelled river flood hazard zones, by district (monitor v9).

Hazard: JRC / Copernicus GloFAS global river flood hazard maps v2.1.2 (LISFLOOD-FP, 3 arc-seconds, ~90 m),
1-in-10 and 1-in-100 year return periods, any water depth above 0. River floods only: no flash floods, no coast.
Population: WorldPop R2025A 2025 constrained 100 m (total and women 15-49), rescaled to 18.6 million as in the
2023 exposure work (climate-poc/scripts/exposure.py). Districts: OCHA COD-AB via climate-poc/district_exposure.gpkg.

Run once per hazard-map release (not every monitor run):  python combined_v9/hazard_exposure.py
Downloads to a scratch folder (default /tmp/dl, about 200 MB) and writes inputs/flood_hazard_exposure.csv.
"""
import sys, json, urllib.request
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd, rasterio
from rasterio.features import rasterize
from rasterio.warp import reproject, Resampling

OUT = Path(__file__).resolve().parent
P = OUT / 'data'
DL = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('/tmp/dl')
JRC = 'https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/CEMS-GLOFAS/flood_hazard/'
TILES = ['ID160_N20_E40', 'ID161_N10_E40', 'ID162_N0_E40', 'ID170_N20_E50', 'ID171_N10_E50']   # the 10-degree tiles over Somalia
RPS = [10, 100]
WP = 'https://data.worldpop.org/GIS/'
WP_FILES = {'pop': 'Population/Global_2015_2030/R2025A/2025/SOM/v1/100m/constrained/som_pop_2025_CN_100m_R2025A_v1.tif',
            **{f'f_{a}': f'AgeSex_structures/Global_2015_2030/R2025A/2025/SOM/v1/100m/constrained/som_f_{a}_2025_CN_100m_R2025A_v1.tif'
               for a in range(15, 50, 5)}}
CPD_TOTAL = 18.6e6

def get(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        tmp = path.with_suffix('.part'); urllib.request.urlretrieve(url, tmp); tmp.replace(path); print('downloaded', path.name)
    return path

for t in TILES:
    for rp in RPS: get(f'{JRC}RP{rp}/{t}_RP{rp}_depth.tif', DL / 'jrc' / f'{t}_RP{rp}_depth.tif')
for k, f in WP_FILES.items(): get(WP + f, DL / 'wp' / f'{k}.tif')

with rasterio.open(DL / 'wp' / 'pop.tif') as r:
    pop = r.read(1); tr, crs, shape = r.transform, r.crs, r.shape
pop = np.where(pop > 0, pop, 0).astype('float32')
SCALE = CPD_TOTAL / float(pop.sum()); pop *= SCALE
wra = np.zeros(shape, 'float32')
for a in range(15, 50, 5):
    with rasterio.open(DL / 'wp' / f'f_{a}.tif') as r:
        x = r.read(1); wra += np.where(x > 0, x, 0) * SCALE

def hazard(rp):
    """Max depth over the tiles, put on the WorldPop grid (nearest cell: both grids are 3 arc-seconds)."""
    out = np.zeros(shape, 'float32')
    for t in TILES:
        with rasterio.open(DL / 'jrc' / f'{t}_RP{rp}_depth.tif') as r:
            dst = np.zeros(shape, 'float32')
            reproject(r.read(1), dst, src_transform=r.transform, src_crs=r.crs, src_nodata=r.nodata,
                      dst_transform=tr, dst_crs=crs, dst_nodata=0, resampling=Resampling.nearest)
            out = np.maximum(out, np.where(dst > 0, dst, 0))
    return out > 0

a = gpd.read_file(P / 'district_exposure.gpkg', layer='district_exposure')
a['PCODE'] = np.where(a.adm1_name == 'Banadir', 'SO2201', a.adm2_pcode)
g = a.dissolve('PCODE')[['geometry']].to_crs(crs)
g['idx'] = range(1, len(g) + 1)
order = g.assign(_a=g.to_crs(32638).area).sort_values('_a', ascending=False)        # largest first, so small districts are not overwritten
dmask = rasterize(((geom, i) for geom, i in zip(order.geometry, order.idx)), out_shape=shape, transform=tr, fill=0, dtype='int32')
zs = lambda arr: np.bincount(dmask.ravel(), weights=arr.ravel(), minlength=len(g) + 1)[1:]
# River corridor: JRC models every drainage line with a large catchment, including the seasonal wadis (togga) of the
# north and centre, which are flash-flood channels, not rivers. The riverine zone keeps only modelled flooding within
# CORRIDOR_KM of the Juba and Shabelle (Natural Earth river lines, as shipped with Daad Watch: daadwatch/data/geo_somalia.json).
CORRIDOR_KM = 25
rv = gpd.GeoDataFrame.from_features(json.loads((OUT.parent / 'daadwatch' / 'data' / 'geo_somalia.json').read_text())['rivers']['features'], crs=4326)
rv = rv[rv['name'].isin(['Jubba', 'Shebele', 'Shabeelle', 'Genale'])]
corr = gpd.GeoSeries([rv.to_crs(32638).unary_union.buffer(CORRIDOR_KM * 1000)], crs=32638).to_crs(crs)
cmask = rasterize([(corr.iloc[0], 1)], out_shape=shape, transform=tr, fill=0, dtype='uint8').astype(bool)
res = pd.DataFrame(index=g.index)
res['pop_wp'] = zs(pop)
res['riverine'] = g.to_crs(32638).intersects(corr.to_crs(32638).iloc[0]).astype(int)   # district touches the corridor
for rp in RPS:
    m = hazard(rp)
    res[f'pop_rp{rp}'] = zs(pop * m); res[f'wra_rp{rp}'] = zs(wra * m)
    res[f'pop_rp{rp}_riv'] = zs(pop * (m & cmask)); res[f'wra_rp{rp}_riv'] = zs(wra * (m & cmask))
    print(f'RP{rp}: {res[f"pop_rp{rp}"].sum():,.0f} people, {res[f"wra_rp{rp}"].sum():,.0f} women 15-49; '
          f'in the Juba-Shabelle corridor {res[f"pop_rp{rp}_riv"].sum():,.0f} people')
res.round(0).astype(int).reset_index().to_csv(OUT / 'inputs' / 'flood_hazard_exposure.csv', index=False)
print('wrote inputs/flood_hazard_exposure.csv', len(res), 'districts')
