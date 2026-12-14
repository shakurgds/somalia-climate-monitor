"""Somalia climate risk monitor, v9: people in need instead of kit quantities (no own planning ratios), and drought made visible
(drought signs layer, hazard shown beside each stage, IPC food security phase as context). Rules and thresholds as v8.
v8: v7 streamlined. Same rules; the page leads with the action stage and the package, in the house style.
v7: insecurity (ACLED) and past reported flood impacts (GDACS, from the JRC Global Reporting Tool).
v6: from status to action. Each district gets an anticipatory-action stage
(Readiness, Pre-position, Act now, Follow-up) with a pre-agreed package sized from its population, and the
districts at Pre-position or Act now form one package table ready for a CERF or pooled-fund request.
Built on v5 (rain, vegetation, flood water, displacement, Daad Watch trigger). Ideas taken from anticipatory
action in Bangladesh (2020), Nepal (2022) and the Philippines, and population-on-hazard work in Latin America (2024).
Rerun:  python monitor/daadwatch_bundle.py <Daad Watch page or latest.json>   (optional, refreshes inputs/daadwatch.json)
        python monitor/monitor.py
inputs/gdacs_floods.csv is curated by hand from the GDACS API (www.gdacs.org is not reachable from the cloud container);
the script warns when GDACS lists a Somalia flood that the file does not have.
It downloads the newest open files from HDX into inputs/ (keeps the old copy if a download fails),
then writes climate-risk-monitor.html, map.png, status.csv, status_<last dekad>.csv, changes.csv and aa_package.csv next to this script.
Needs: pandas, geopandas, scipy, matplotlib, openpyxl. Every number and date on the page comes from the data."""
import sys, os, json, html, urllib.request
from pathlib import Path
import numpy as np, pandas as pd, geopandas as gpd
from scipy import stats

OUT = Path(__file__).resolve().parent
P = Path(os.environ.get('MONITOR_DATA', OUT / 'data'))   # holds district_exposure.gpkg (was climate-poc/)
IN = OUT / 'inputs'; IN.mkdir(exist_ok=True)

# ---------------- thresholds ----------------
WET_SPI = 1.0        # SPI-3 at or above: wet enough to flood
DRY_SPI = -1.0       # SPI-6 at or below: rainfall drought
VCI_LOW = 35         # Vegetation Condition Index below: pasture and crops failing
FS_RP = 3            # FloodScan return period (years) at or above, on 2+ days: unusual surface water seen from space
FS_DAYS_MIN = 2
MOVE = 500           # IOM new arrivals in 8 weeks, flood or drought, at or above: displacement signal
PRONE = 5            # % of district population in the flood zone: modelled 1-in-10-year flood (JRC) or 2023 flood water; river zone in the Juba-Shabelle districts, flash-flood zone elsewhere
HNRP_FILE = IN / 'hnrp_priority_2026.csv'   # OCHA Somalia 2026 HNRP: the 21 priority districts (severity 4), PiN and people targeted, p. 'Priority Districts'
PRES_FILE = Path(os.environ.get('PRESENCE_FILE', IN / 'presence.csv'))   # from presence_prep.py (operational presence sheet, counts by district); no file, no layer
PRES_NAME = os.environ.get('PRESENCE_NAME', 'Programme presence')   # layer name, e.g. the agency's name in the internal copy
PRES_ASOF = os.environ.get('PRESENCE_ASOF', 'May 2026')   # date of the presence sheet
HAZ_FILE = IN / 'flood_hazard_exposure.csv'   # from hazard_exposure.py (JRC GloFAS hazard maps x WorldPop); rerun only for a new map release
UP_SPI = 1.0         # upstream Ethiopian rain, last 3 dekads, SPI at or above: river rise likely
BASE = (1991, 2020)  # WMO normal period for SPI
CBR = 42             # crude birth rate per 1,000 (UN WPP 2024, Somalia 2024). Replace with SDS 2026 in the pilot districts.
PILOTS = {'SO2001': 'Belet Weyne', 'SO2401': 'Baidoa', 'SO2801': 'Kismayo'}   # 2027 pilot districts (SDS 2026)
DW_FILE = IN / 'daadwatch.json'   # written by daadwatch_bundle.py; only the trigger level per district crosses over
DW_STALE_DAYS = 3    # older than this, Daad Watch levels are shown but not used to set a status
DW_PAGE = os.environ.get('DW_PAGE', '../daadwatch/')   # link to the Daad Watch page; set DW_PAGE to override
COMPLICATED = 0.15   # share of births needing emergency obstetric care (MISP)
ROUTINE = 'monthly in Gu and Deyr, one bulletin in each dry season'   # update rhythm; see the operating model decision
SRH_TYPES = ['Maternal & Child Health Centre', 'Hospital', 'Regional Hospital', 'District Hospital', 'Health Centre']
SHABELLE = ['SO2001', 'SO2002', 'SO2003', 'SO2101', 'SO2103', 'SO2302', 'SO2301', 'SO2305', 'SO2304', 'SO2306']
JUBA = ['SO2605', 'SO2606', 'SO2601', 'SO2602', 'SO2703', 'SO2701', 'SO2702', 'SO2804', 'SO2801']
STALE_DAYS = 14     # rain data older than this (days, counted when the page is opened): the age line turns orange
INSECURE = 100      # ACLED political violence events in the last 12 months at or above (about two a week): hard to reach
IPC_VALID = ('2026-10-01', '2026-12-31')   # validity of the Nov 2026 IPC projection (ipc_som_national_long_latest.csv on HDX); update with a new analysis
IPC_SHARE = 0.10    # an IPC area counts for a district when it covers at least 10% of the district's area
SURGE_X, SURGE_MIN = 3, 50   # conflict surge: last month's deaths at least 3 times the monthly average of the 11 months before, and at least 50
GDACS_FILE = IN / 'gdacs_floods.csv'
# where an official report gives much larger figures than GDACS, say so beside the GDACS row (event id: text, source)
OTHER = {'1102258': ('OCHA, 3 Dec 2023: 110 deaths, over 1 million displaced and over 2.4 million affected in at least 36 districts. GDACS holds only state-level figures for this flood, so district cards do not list it',
                     'https://reliefweb.int/report/somalia/somalia-2023-deyr-season-floods-situation-report-no-3-3-december-2023')}
UPSTREAM = {'Shabelle': ['ET0408', 'ET0409', 'ET0410', 'ET0411'],   # Arsi, West and East Hararge, Bale highlands
            'Juba': ['ET0411', 'ET0414', 'ET0412']}                  # Bale, Guji, Borena (Genale and Dawa)

# ---------------- 1. fetch newest inputs from HDX ----------------
HDX = 'https://data.humdata.org/api/3/action/package_show?id='
SRC = {'som_rain.csv': ('som-rainfall-subnational', 'full.csv'), 'som_ndvi.csv': ('som-ndvi-subnational', 'full.csv'),
       'eth_rain.csv': ('eth-rainfall-subnational', 'full.csv'), 'floodscan.xlsx': ('floodscan-som', 'zonal_stats.xlsx'),
       'iom_ett.xlsx': ('somalia-displacement-idps-emergency-trends-tracking-ett-since-oct2023-iom-dtm', '.xlsx'),
       'acled_pv.xlsx': ('somalia-acled-conflict-data', 'political_violence_events_and_fatalities_by_month-year'),
       'ipc_som.geojson': ('somalia-acute-food-insecurity-country-data', '.geojson')}
def fetch(name, pkg, suffix):
    try:
        res = json.load(urllib.request.urlopen(HDX + pkg, timeout=60))['result']['resources']
        res = sorted([r for r in res if r['name'].lower().endswith(suffix)], key=lambda r: r.get('last_modified') or '', reverse=True)
        tmp = IN / (name + '.part'); urllib.request.urlretrieve(res[0]['url'], tmp); tmp.replace(IN / name)
        print('downloaded', name, res[0]['name'])
    except Exception as e:
        if not (IN / name).exists(): sys.exit(f'Could not download {name} and no earlier copy exists: {e}')
        print('kept earlier', name, '(', e, ')')
if '--offline' not in sys.argv:
    for k, v in SRC.items(): fetch(k, *v)

# ---------------- 2. rainfall: season, SPI ----------------
def wfp(path):
    x = pd.read_csv(path, skiprows=[1], parse_dates=['date']); return x[x.adm_level == 2]
r = wfp(IN / 'som_rain.csv')
last = r.date.max(); m, y = last.month, last.year
GU, DEYR = (4, 5, 6), (10, 11, 12)
season, months, yr = ('Deyr', DEYR, y) if m >= 10 else ('Gu', GU, y) if m >= 4 else ('Deyr', DEYR, y - 1)
in_season = m in months
win = lambda x, mo, yy: x[(x.date.dt.year == yy) & x.date.dt.month.isin(mo)]
cur = win(r, months, yr); dekads = sorted(cur.date.unique()); recent_d = dekads[-3:]
prelim = sorted(r[(r.version != 'final') & (r.date.isin(dekads))].date.unique())
pct = lambda x: 100 * x.groupby('PCODE').rfh.sum() / x.groupby('PCODE').rfh_avg.sum()

def spi(df, n, at=None):
    """SPI of the n-dekad rainfall total ending at dekad `at`, gamma fitted per district on the same window in BASE years."""
    w = df.pivot_table(index='date', columns='PCODE', values='rfh').sort_index()
    acc = w.rolling(n).sum(); at = at or acc.index[-1]
    same = acc[(acc.index.month == at.month) & (acc.index.day == at.day)]
    out = {}
    for pc in w.columns:
        s = same[pc].dropna(); b = s[(s.index.year >= BASE[0]) & (s.index.year <= BASE[1])]
        q = (b < 0.1).mean(); wet = b[b >= 0.1]; x = acc.loc[at, pc]
        if len(wet) < 10 or np.isnan(x): out[pc] = np.nan; continue
        a, _, sc = stats.gamma.fit(wet, floc=0)
        p = q + (1 - q) * stats.gamma.cdf(x, a, 0, sc) if x >= 0.1 else q / 2
        out[pc] = stats.norm.ppf(np.clip(p, 0.0013, 0.9987))   # caps SPI at +-3
    return pd.Series(out)
SPI3, SPI6, SPI1 = spi(r, 9), spi(r, 18), spi(r, 3)

# upstream Ethiopian highlands: last 3 dekads, area-weighted
e = wfp(IN / 'eth_rain.csv')
up = {}
for river, pcs in UPSTREAM.items():
    sub = e[e.PCODE.isin(pcs)].copy(); sub['rfh'] = sub.rfh * sub.n_pixels
    agg = sub.groupby('date')[['rfh', 'n_pixels']].sum(); agg = pd.DataFrame({'date': agg.index.values, 'PCODE': river, 'rfh': (agg.rfh / agg.n_pixels).values})
    up[river] = float(spi(agg, 3).iloc[0])
print('upstream SPI (last 3 dekads):', {k: round(v, 2) for k, v in up.items()})

# ---------------- 3. vegetation: VCI from MODIS NDVI ----------------
v = wfp(IN / 'som_ndvi.csv').pivot_table(index='date', columns='PCODE', values='vim').sort_index()
def vci(end, k):
    idx = v.index[v.index <= end][-k:]; keys = [(d.month, d.day) for d in idx]
    yrs = {y_: v.loc[[pd.Timestamp(y_, mm, dd) for mm, dd in keys]].mean() for y_ in range(v.index[0].year + 1, end.year + 1)
           if all(pd.Timestamp(y_, mm, dd) in v.index for mm, dd in keys)}
    H = pd.DataFrame(yrs).T
    return (100 * (H.loc[end.year] - H.min()) / (H.max() - H.min())).clip(0, 100)
ndvi_last = v.index[-1]
VCI = vci(ndvi_last, 3)
prev_end = pd.Timestamp(yr, 6, 21) if season == 'Deyr' else pd.Timestamp(yr - 1, 12, 21)
VCI_prev = (vci(prev_end, 9) + vci(prev_end - pd.DateOffset(months=6), 9)) / 2   # the two seasons before this one
prev_label = f'Deyr {yr-1} and Gu {yr}' if season == 'Deyr' else f'Gu {yr-1} and Deyr {yr-1}'

# ---------------- 4. FloodScan: unusual surface water this season ----------------
fs = pd.read_excel(IN / 'floodscan.xlsx', sheet_name='admin2'); fs['valid_date'] = pd.to_datetime(fs.valid_date)
s0 = pd.Timestamp(yr, months[0], 1) if in_season else fs.valid_date.max() - pd.Timedelta(days=89)
fs = fs[fs.valid_date >= s0]
fs['rp'] = fs.RP.astype(str).str.extract(r'([\d.]+)').astype(float).fillna(1)
fs.loc[fs.RP.astype(str).str.startswith('>'), 'rp'] = 10
pk = fs.sort_values('rp').groupby('pcode').tail(1).set_index('pcode')
FS, FS_DATE = pk.rp, pk.valid_date
FS_DAYS = fs[fs.rp >= FS_RP].groupby('pcode').size()   # one-day spikes are often soaked ground, so the signal needs two days
fs_end = fs.valid_date.max()

# ---------------- 5. IOM DTM: new arrivals by cause, last 8 weeks ----------------
t = pd.read_excel(IN / 'iom_ett.xlsx', sheet_name=0).iloc[1:]
t['d'] = pd.to_datetime(t['Date of Assessment'], errors='coerce'); t = t.dropna(subset=['d'])
t['pc'] = t['OCHA District Pcode'].where(~t['OCHA District Pcode'].astype(str).str.startswith('SO22'), 'SO2201')
t['n'] = pd.to_numeric(t['Total new arrivals since last week'], errors='coerce').fillna(0)
hz = t['Main Cause of Displacement (type of Natural hazard)'].astype(str)
t['cause'] = np.where(hz.str.contains('flood', case=False), 'flood', np.where(hz.eq('Drought'), 'drought',
             np.where(t['Main Cause of Displacement'].astype(str).eq('Conflict'), 'conflict', 'other')))
dtm_end = t.d.max(); dtm_start = dtm_end - pd.Timedelta(days=55)
t8 = t[t.d >= dtm_start]
MOV = t8.pivot_table(index='pc', columns='cause', values='n', aggfunc='sum').reindex(columns=['flood', 'drought', 'conflict'], fill_value=0).fillna(0)
COVER = set(t.pc)
ORIG = t8[t8.cause.isin(['flood', 'drought'])].groupby('Somalia District of Origin').n.sum()

# ---------------- 6. population, 2023 footprint, SRH facilities ----------------
gp = P / 'district_exposure.gpkg'
a = gpd.read_file(gp, layer='district_exposure')
a['PCODE'] = np.where(a.adm1_name == 'Banadir', 'SO2201', a.adm2_pcode)
hf = gpd.read_file(gp, layer='health_facilities_who')
hf['srh'] = hf.within_1km & hf.facility_t.isin(SRH_TYPES)
a = a.merge(hf.groupby('adm2_pcode').srh.sum(), on='adm2_pcode', how='left').fillna({'srh': 0})
d = a.groupby('PCODE').agg(district=('adm2_name', 'first'), region=('adm1_name', 'first'), pop=('pop', 'sum'), wra=('wra', 'sum'),
                           fpop=('pop_exp_fw', 'sum'), fwra=('wra_exp_fw', 'sum'), srh_near_flood=('srh', 'sum'))
d.loc['SO2201', 'district'] = 'Banadir'
NAME_FIX = {'Baydhaba': 'Baidoa', 'Kismaayo': 'Kismayo'}   # common English names; the COD spelling stays in the sources section
d['district'] = d.district.replace(NAME_FIX)
d = d.join(pd.DataFrame({'season_pct': pct(cur), 'last3_pct': pct(cur[cur.date.isin(recent_d)]), 'spi3': SPI3, 'spi6': SPI6,
                         'spi_last3': SPI1, 'vci': VCI, 'vci_prev': VCI_prev, 'floodscan_rp': FS, 'floodscan_days': FS_DAYS}), how='inner')
d['floodscan_rp'] = d.floodscan_rp.fillna(1); d['floodscan_days'] = d.floodscan_days.fillna(0).astype(int)
d['footprint_pct'] = 100 * d.fpop / d['pop']
hzx = pd.read_csv(HAZ_FILE).set_index('PCODE')
# Two flood zones from the same JRC model. River: the 25 districts that reach within 25 km of the Juba or Shabelle
# (hazard_exposure.py, `riverine`); all their modelled water counts, since the lower Shabelle and Juba floodplains spread
# well beyond the channel. Flash: every other district, where the modelled water lies in seasonal riverbeds (toggas).
rv = hzx.riverine.reindex(d.index).fillna(0).astype(bool)
d = d.join(hzx[['pop_rp10', 'wra_rp10', 'pop_rp100', 'wra_rp100']].rename(columns=lambda c: c + '_all'))
d['riverine'] = rv
for c in ['pop_rp10', 'wra_rp10', 'pop_rp100', 'wra_rp100']: d[c] = np.where(rv, d[c + '_all'], 0)
d['pop_flash'] = np.where(rv, 0, d.pop_rp10_all); d['wra_flash'] = np.where(rv, 0, d.wra_rp10_all)
d = d.drop(columns=[c + '_all' for c in ['pop_rp10', 'wra_rp10', 'pop_rp100', 'wra_rp100']])
d['rp10_pct'] = 100 * d.pop_rp10 / d['pop']; d['rp100_pct'] = 100 * d.pop_rp100 / d['pop']
d['flash_pct'] = 100 * d.pop_flash / d['pop']
# IPC acute food insecurity (latest analysis): highest phase among rural IPC areas covering at least IPC_SHARE of the district, and among IDP sites in it
ipc = gpd.read_file(IN / 'ipc_som.geojson')
IPC_DATES = IPC_VALID                     # validity period of the IPC analysis used (from the IPC national file)
IPC_PERIOD = {'C': 'current', 'P': 'projection', 'A': 'second projection'}.get(str(ipc.ipc_period.mode()[0]), 'latest')
dg = a.dissolve('PCODE')[['geometry']].to_crs(32638); dg['dar'] = dg.area
lz = ipc[ipc.admin_type.eq('polygon') & ipc.geom_type.isin(['Polygon', 'MultiPolygon'])].to_crs(32638)
ov = gpd.overlay(dg.reset_index(), lz[['overall_phase', 'title', 'geometry']], how='intersection', keep_geom_type=True)
ov['share'] = ov.area / ov.PCODE.map(dg.dar)
d['ipc'] = ov[ov.share >= IPC_SHARE].groupby('PCODE').overall_phase.max().reindex(d.index)
sites = ipc[ipc.admin_type.eq('idp')].copy(); sites['geometry'] = sites.geometry.representative_point()
sj = gpd.sjoin(sites.to_crs(32638), dg.reset_index()[['PCODE', 'geometry']], predicate='within')
d['ipc_idp'] = sj.groupby('PCODE').overall_phase.max().reindex(d.index)
IPC_FROM, IPC_TO = pd.Timestamp(IPC_DATES[0]), pd.Timestamp(IPC_DATES[1])
hn = pd.read_csv(HNRP_FILE).set_index('PCODE')
d['hnrp'] = d.index.isin(hn.index); d['hnrp_pin'] = hn.pin.reindex(d.index)
PRES = PRES_FILE.exists()
pr = pd.read_csv(PRES_FILE).set_index('PCODE') if PRES else pd.DataFrame(columns=['sites', 'srh', 'gbv', 'youth', 'types'])
d['pres_n'] = pr.sites.reindex(d.index).fillna(0).astype(int)
d['pres'] = (pr.srh.reindex(d.index).fillna(0) > 0) * 1 + (pr.gbv.reindex(d.index).fillna(0) > 0) * 2   # 0 none, 1 SRH, 2 GBV, 3 both
d['pres_y'] = pr.youth.reindex(d.index).fillna(0).astype(int)
d['pres_t'] = pr.types.reindex(d.index).fillna('')
IPC_P3 = int(ipc.loc[ipc.geom_type.isin(['Polygon', 'MultiPolygon', 'Point']), ['phase3_population', 'phase4_population', 'phase5_population']].sum().sum())
d['iom_flood'] = MOV['flood'].reindex(d.index); d['iom_drought'] = MOV['drought'].reindex(d.index); d['iom_conflict'] = MOV['conflict'].reindex(d.index)
d['iom_tracked'] = d.index.isin(COVER)
d['river'] = np.where(d.index.isin(SHABELLE), 'Shabelle', np.where(d.index.isin(JUBA), 'Juba', ''))
d['upstream_spi'] = d.river.map(up)

# ---------------- 6b. Daad Watch: one river trigger (or flash-flood level) per covered district ----------------
dw = json.loads(DW_FILE.read_text()) if DW_FILE.exists() else None
dw_age = (pd.Timestamp.now().normalize() - pd.Timestamp(dw['generated'])).days if dw else None
dw_live = bool(dw) and dw_age <= DW_STALE_DAYS
DWD = (dw or {}).get('districts', {})
d['dw_cover'] = [DWD.get(pc, {}).get('kind', '') for pc in d.index]
d['dw_river'] = [DWD.get(pc, {}).get('river') or '' for pc in d.index]
d['dw_flash'] = [DWD.get(pc, {}).get('flash') or '' for pc in d.index]
print('Daad Watch:', (dw or {}).get('run_id', 'missing'), '' if dw_live else '(not used: missing or stale)')

# ---------------- 6c. ACLED: political violence by district, last 12 complete months ----------------
# Aggregated monthly counts that ACLED publishes on HDX. ACLED's terms bar passing on its raw data, so only these
# derived counts appear on the page; the page offers no ACLED download.
ac = pd.read_excel(IN / 'acled_pv.xlsx', sheet_name='Data')
MON = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
ac['date'] = pd.to_datetime(dict(year=ac.Year, month=ac.Month.map(lambda x: MON.index(x) + 1), day=1))
ac_end = ac.date.max() - pd.DateOffset(months=1)          # the newest month is still being filled
ac_start = ac_end - pd.DateOffset(months=11)
w12 = ac[(ac.date >= ac_start) & (ac.date <= ac_end)].groupby('Admin2 Pcode')[['Events', 'Fatalities']].sum()
wp = ac[(ac.date >= ac_start - pd.DateOffset(months=12)) & (ac.date < ac_start)].groupby('Admin2 Pcode').Events.sum()
d['pv_events'] = w12.Events.reindex(d.index).fillna(0).astype(int)
d['pv_fatal'] = w12.Fatalities.reindex(d.index).fillna(0).astype(int)
d['pv_prev'] = wp.reindex(d.index).fillna(0).astype(int)
# conflict surge: the last complete month against the 11 months before it
lastm = ac[ac.date == ac_end].groupby('Admin2 Pcode').Fatalities.sum()
basem = ac[(ac.date >= ac_start) & (ac.date < ac_end)].groupby('Admin2 Pcode').Fatalities.sum() / 11
d['fat_lastm'] = lastm.reindex(d.index).fillna(0).astype(int)
d['fat_usual'] = basem.reindex(d.index).fillna(0).round().astype(int)
d['surge'] = (d.fat_lastm >= SURGE_MIN) & (d.fat_lastm >= SURGE_X * d.fat_usual)
print('conflict surge:', d[d.surge].district.tolist())
print(f'ACLED {ac_start:%b %Y}-{ac_end:%b %Y}:', int(d.pv_events.sum()), 'events')

kfmt = lambda x: f'{x/1e6:.1f} million' if x >= 1e6 else f'{float(f"{x:.2g}"):,.0f}'
# ---------------- 6d. past reported flood impacts (GDACS, fed by the JRC Global Reporting Tool) ----------------
gd = pd.read_csv(GDACS_FILE, dtype={'event_id': str}, parse_dates=['from', 'to']).sort_values('from', ascending=False)
def season_of(t_):
    m_ = t_.month; return (f'Gu {t_.year}' if 3 <= m_ <= 6 else f'Hagaa {t_.year}' if m_ <= 9 else f'Deyr {t_.year}' if m_ >= 10 else f'Jilaal {t_.year}')
gd['season'] = gd['from'].map(season_of)
GD_NEW = []
if '--offline' not in sys.argv:
    try:
        u = ('https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH?eventlist=FL&country=Somalia&alertlevel=Green;Orange;Red'
             f'&fromdate={gd["from"].min():%Y-%m-%d}&todate={pd.Timestamp.now():%Y-%m-%d}')
        fe = json.load(urllib.request.urlopen(u, timeout=30)).get('features', [])
        GD_NEW = sorted({str(f['properties']['eventid']) for f in fe} - set(gd.event_id))
        print('GDACS: new Somalia flood events not in gdacs_floods.csv:', GD_NEW or 'none')
    except Exception as e_:
        print('GDACS not reachable, using gdacs_floods.csv as is (', e_, ')')
PAST = {}
for _, g_ in gd.iterrows():
    for pc in str(g_.pcodes).split():
        bits = [f'{int(g_.deaths)} dead' if g_.deaths == g_.deaths else '', f'{kfmt(g_.displaced)} displaced' if g_.displaced == g_.displaced else '']
        many = len(str(g_.pcodes).split()) > 1
        PAST.setdefault(pc, []).append(g_.season + ((' (event total: ' if many else ' (') + ', '.join(b for b in bits if b) + ')' if any(bits) else ''))

# ---------------- 7. evidence and status ----------------
obs23 = (d.footprint_pct >= PRONE) & d.riverine & (d.index != 'SO2201')   # 2023 water counts only in Juba-Shabelle districts; VIIRS unreliable on the Mogadishu coast
prone = obs23 | (d.rp10_pct >= PRONE)                               # modelled river flood zone, or flooded in 2023
# flash-flood zone, for districts outside the river zone: at least PRONE% of people in modelled togga flooding, or inside 2023 flood water
obs23_flash = (d.footprint_pct >= PRONE) & ~d.riverine & (d.index != 'SO2201')
flash_zone = ~prone & ((d.flash_pct >= PRONE) | obs23_flash)
d['flash_zone'] = flash_zone
sig = pd.DataFrame(index=d.index)
sig['f_rain'] = d.spi3 >= WET_SPI
sig['f_sat'] = d.floodscan_days >= FS_DAYS_MIN
sig['f_move'] = d.iom_flood.fillna(0) >= MOVE
sig['f_up'] = d.upstream_spi.fillna(-9) >= UP_SPI
sig['f_dw'] = dw_live & (d.dw_river != '')                          # Daad Watch river trigger on (Watch or higher)
sig['f_flash'] = dw_live & d.dw_flash.isin(['watch', 'alert'])         # Daad Watch flash-flood watch on the town catchment
sig['d_rain'] = d.spi6 <= DRY_SPI
sig['d_veg'] = d.vci < VCI_LOW
sig['d_move'] = d.iom_drought.fillna(0) >= MOVE
nf = sig[['f_rain', 'f_sat', 'f_move', 'f_up', 'f_dw', 'f_flash']].sum(axis=1); nd = sig[['d_rain', 'd_veg']].sum(axis=1)
FLOOD, FLASH, DRY, WATCH, NONE = 'Flood', 'Flash flood', 'Drought', 'Watch', 'Not flagged'
d['status'] = NONE
# Watch: one drought signal, any displacement, or flood water seen outside the flood zone. Rain alone is not a reason:
# a wet season outside the flood zone is mostly good news for pasture.
d.loc[(nd == 1) | sig.d_move | sig.f_move | sig.f_sat | sig.f_flash, 'status'] = WATCH
d.loc[nd == 2, 'status'] = DRY
# Flood: in the flood zone with any current signal; outside it, people displaced by floods plus one more signal.
# In the modelled zone only (not flooded in 2023), rain alone is not enough: it needs a sign beyond rain, because the model
# also floods seasonal riverbeds that heavy rain fills every wet season.
d.loc[(obs23 & (nf >= 1)) | (prone & ~obs23 & (nf - sig.f_rain >= 1)) | (sig.f_move & (nf >= 2) & ~flash_zone) | (sig.f_dw & d.dw_river.isin(['Prepare', 'Act', 'Record flood'])), 'status'] = FLOOD
# Flash flood: in the flash-flood zone, only when water and displaced people are both there (satellite water and
# MOVE+ flood arrivals), or when Daad Watch's flash-flood alert is on for the town catchment. Otherwise satellite water
# there stays a warning sign (Readiness): wadis fill every wet season.
d.loc[flash_zone & (d.status != FLOOD) & ((sig.f_sat & sig.f_move) | (dw_live & (d.dw_flash == 'alert'))), 'status'] = FLASH
d['after_drought'] = (d.status == FLOOD) & (d.vci_prev < VCI_LOW)
def why(pc):
    x, s = d.loc[pc], sig.loc[pc]
    if x.status == FLOOD:
        ev = [n for n, k in [('heavy rain over 3 months', 'f_rain'), ('flood water seen by satellite', 'f_sat'), ('flood displacement', 'f_move'), (f'rain upstream on the {x.river}', 'f_up'), (f'Daad Watch river trigger: {x.dw_river}', 'f_dw'), ('Daad Watch flash-flood ' + x.dw_flash, 'f_flash')] if s[k]]
        return ('In the flood zone; ' if prone[pc] else '') + ' and '.join(ev) + '.'
    if x.status == FLASH:
        return 'In the flash-flood zone; ' + ('flood water seen by satellite and flood displacement.' if s.f_sat and s.f_move else f'Daad Watch flash-flood alert.')
    if x.status == DRY: return 'Two seasons short of rain and vegetation failing.'
    if x.status == WATCH:
        ws = [t_ for t_, on in [('vegetation failing although rain is near normal', s.d_veg and not s.d_rain),
                                ('six months short of rain' + ('' if s.d_veg else ', vegetation still holding'), s.d_rain),
                                (f'{x.iom_flood:,.0f} people displaced by floods arrived in 8 weeks', s.f_move),
                                (f'Daad Watch flash-flood {x.dw_flash} on the town catchment', s.f_flash),
                                (('satellite saw unusual water in the flash-flood zone' if x.flash_zone else 'satellite saw unusual water outside the flood zone') + (' after heavy rain' if s.f_rain else ''), s.f_sat),
                                (f'{x.iom_drought:,.0f} people displaced by drought arrived in 8 weeks', s.d_move)] if on]
        return ws[0][0].upper() + '; '.join(ws)[1:] + '.'
    if prone[pc]:
        return 'In the flood zone; no current signal' + (f', and rain upstream on the {x.river} is below normal.' if x.river and not s.f_up else '.')
    return ''
d['reason'] = [why(pc) for pc in d.index]
d['dsig'] = sig[['d_rain', 'd_veg', 'd_move']].sum(axis=1)
fsign = sig.f_move | sig.f_sat | sig.f_flash
fsl = np.where(d.flash_zone, 'Flash flood signs', 'Flood signs')
d['hazard'] = np.where(d.status == FLOOD, 'River flood', np.where(d.status == FLASH, 'Flash flood', np.where(d.status == DRY, 'Drought',
              np.where((d.dsig > 0) & fsign, np.char.add('Drought and ', np.char.lower(fsl.astype(str))), np.where(d.dsig > 0, 'Drought signs', np.where(fsign, fsl, ''))))))
fl = d.status == FLOOD; ff = d.status == FLASH
# people in need: flood = people in the modelled 1-in-10-year river flood zone (JRC); drought = whole district.
# Where the district is in the zone only because of 2023 flood water, the 2023 figure is used.
fz_pop = np.where(d.rp10_pct >= PRONE, d.pop_rp10, d.fpop); fz_wra = np.where(d.rp10_pct >= PRONE, d.wra_rp10, d.fwra)
# flash: people in the modelled togga zone, else in 2023 flood water
fx_pop = np.where(d.flash_pct >= PRONE, d.pop_flash, d.fpop); fx_wra = np.where(d.flash_pct >= PRONE, d.wra_flash, d.fwra)
d['wra_at_risk'] = np.where(fl, fz_wra, np.where(ff, fx_wra, np.where(d.status == DRY, d.wra, 0)))
d['plan_pop'] = np.where(fl, fz_pop, np.where(ff, fx_pop, np.where(d.status == DRY, d['pop'], 0)))
d['births_3m'] = d.plan_pop * CBR / 1000 / 4
d['pilot'] = d.index.isin(list(PILOTS))

# ---------------- 7b. anticipatory-action stage and the package ----------------
# Two-stage logic as in anticipatory-action pilots in the Philippines and Nepal: get ready on a forecast, move supplies before the
# peak, act when water or displaced people are there. Follow-up covers flood districts where every signal has passed.
ACT_NOW, PREPOS, READY, FOLLOW, QUIET = 'Act now', 'Pre-position', 'Readiness', 'Follow-up', ''
STAGES = [ACT_NOW, PREPOS, READY, FOLLOW]
present = sig.f_sat | sig.f_move | (dw_live & d.dw_river.isin(['Act', 'Record flood']))
coming = (d.last3_pct >= 100) | sig.f_up | sig.f_dw | sig.f_flash
d['stage'] = QUIET
d.loc[d.status == WATCH, 'stage'] = READY
d.loc[(d.status == FLOOD) & ~present & ~coming, 'stage'] = FOLLOW
d.loc[((d.status == FLOOD) & coming & ~present) | (d.status == DRY) | (dw_live & (d.dw_river == 'Prepare')), 'stage'] = PREPOS
d.loc[(d.status == FLASH) & ~(sig.f_sat & sig.f_move), 'stage'] = PREPOS            # Daad Watch flash-flood alert, no water or arrivals yet
d.loc[((d.status == FLOOD) & present) | ((d.status == FLASH) & sig.f_sat & sig.f_move) | ((d.status == DRY) & sig.d_move), 'stage'] = ACT_NOW
stg = d.stage.isin([ACT_NOW, PREPOS, FOLLOW])
d['plan_pop'] = np.where(stg, d.plan_pop, 0)
d['births_3m'] = d.plan_pop * CBR / 1000 / 4
d['wra_at_risk'] = np.where(stg, d.wra_at_risk, 0)
d['comp_3m'] = d.births_3m * COMPLICATED
# Supply quantities (RH kits, clean delivery kits, dignity kits) are left to the RH and humanitarian teams: they need stock, standards and facility lists.
for pc in d.index[d.stage == FOLLOW]:
    d.loc[pc, 'reason'] = ('In the flood zone; the season was wet (SPI-3 ' + f'{d.loc[pc, "spi3"]:+.1f}), but rain since '
                           + f'{pd.Timestamp(recent_d[0]):%-d %b} is {d.loc[pc, "last3_pct"]:.0f}% of normal and no flood water or flood arrivals are seen now.')
d['insecure'] = d.pv_events >= INSECURE
d['access'] = np.where((d.stage != QUIET) & d.insecure, 'constrained', '')

# ---------------- 8. outputs: status.csv (one row per district), aa_package.csv, changes.csv ----------------
SORDER = STAGES + [QUIET]
d['_o'] = d.stage.map(SORDER.index)
d = d.sort_values(['_o', 'births_3m', 'wra'], ascending=[True, False, False]).drop(columns='_o')
csv = d.drop(columns=['fpop', 'fwra']).copy()
csv['hnrp'] = np.where(csv.hnrp, 'Yes', 'No')
csv['presence'] = np.where(csv.pres_n > 0, csv.pres_t, 'No')
csv = csv.drop(columns=['pres', 'pres_y', 'pres_t'] + ([] if PRES else ['pres_n', 'presence']))
for c in ['season_pct', 'last3_pct', 'footprint_pct', 'rp10_pct', 'rp100_pct', 'vci', 'vci_prev']: csv[c] = csv[c].round(1)
for c in ['spi3', 'spi6', 'spi_last3', 'upstream_spi']: csv[c] = csv[c].round(2)
for c in ['pop', 'wra', 'wra_at_risk', 'srh_near_flood', 'births_3m', 'plan_pop', 'comp_3m']: csv[c] = csv[c].round().astype(int)
csv.reset_index().to_csv(OUT / 'status.csv', index=False)
csv.reset_index().to_csv(OUT / f'status_{last:%Y-%m-%d}.csv', index=False)   # dated copy: the next run compares against it
PK_COLS = dict(district='District', stage='Stage', hnrp='HNRP 2026 priority', access='Access', reason='Why', plan_pop='People in the affected area', pop_rp100='If a 1-in-100-year flood',
               wra_at_risk='Women 15-49', births_3m='Births, next 3 months', comp_3m='Complicated births',
               srh_near_flood='SRH sites in 2023 flood zone')
if PRES: PK_COLS = {**dict(list(PK_COLS.items())[:3]), 'presence': PRES_NAME, **dict(list(PK_COLS.items())[3:])}
pk = csv[csv.stage.isin([ACT_NOW, PREPOS])].reset_index()
pk[['PCODE'] + list(PK_COLS)].rename(columns=PK_COLS).to_csv(OUT / 'aa_package.csv', index=False)
# what changed: stage against the newest earlier dated run here, else the previous version's output
prev_f = sorted(f for f in OUT.glob('status_*.csv') if f.stem[7:] < f'{last:%Y-%m-%d}')
prev_f = prev_f[-1] if prev_f else (P / 'combined_v8' / 'status.csv')
CH, prev_run = [], ''
if prev_f.exists():
    pv = pd.read_csv(prev_f).set_index('PCODE').stage.fillna('')
    prev_run = prev_f.stem[7:] if prev_f.stem.startswith('status_') else 'the v8 run'
    for pc, x in d.iterrows():
        was = pv.get(pc, '')
        if was != x.stage:
            CH.append(dict(n=x.district, was=was or 'no action', now=x.stage or 'no action',
                           up=SORDER.index(x.stage) < SORDER.index(was if was in SORDER else QUIET)))
pd.DataFrame(CH or [{}]).to_csv(OUT / 'changes.csv', index=False)
EVENT = [c for c in CH if c['up'] and c['now'] in (ACT_NOW, PREPOS)]
SC = lambda s_: int((d.stage == s_).sum())
print({s_: SC(s_) for s_ in STAGES})

# ---------------- 9. map geometry ----------------
G = a.dissolve('PCODE')[['geometry']].join(d[['stage']], how='inner')
G['geometry'] = G.geometry.simplify(0.012, preserve_topology=True)
K = np.cos(np.radians(5)); minx, miny, maxx, maxy = G.total_bounds; S = 600 / ((maxx - minx) * K)
VW, VH = 600, round((maxy - miny) * S)
xy = lambda x, y: f'{(x - minx) * K * S:.1f},{(maxy - y) * S:.1f}'
ring = lambda cs: 'M' + 'L'.join(xy(x, y) for x, y in cs) + 'Z'
path = lambda g: ''.join(ring(p_.exterior.coords) for p_ in getattr(g, 'geoms', [g]))
line = lambda g: ''.join('M' + 'L'.join(xy(x, y) for x, y in l_.coords) for l_ in getattr(g, 'geoms', [g]))
paths = ''.join(f'<path id="p-{pc}" d="{path(g.geometry)}"/>' for pc, g in G.iterrows())
hatch = ''.join(f'<path d="{path(G.loc[pc].geometry)}"/>' for pc in d.index[d.access == 'constrained'] if pc in G.index)
reglines = ''.join(f'<path d="{line(g)}"/>' for g in a.dissolve('adm1_name').geometry.simplify(0.012).boundary)
def lab(pc, p_):
    x_, y_ = (float(v_) for v_ in xy(p_.x, p_.y).split(','))
    anc = ' text-anchor="start"' if x_ < 50 else ' text-anchor="end"' if x_ > VW - 50 else ' text-anchor="middle"'
    return f'<text x="{max(x_, 2):.0f}" y="{y_:.0f}"{anc}>{html.escape(d.loc[pc, "district"])}</text>'
labels_svg = ''.join(lab(pc, p_)
                     for pc in d.index[d.stage.isin([ACT_NOW, PREPOS])][:8] if pc in G.index for p_ in [G.loc[pc].geometry.representative_point()])

# ---------------- 10. palettes (house design system: orange ramp, blue the one accent) ----------------
SCOL = {ACT_NOW: '#ae4300', PREPOS: '#f96000', READY: '#fdcfb3', FOLLOW: '#bdd4f9'}
NONE_C, NODATA = 'var(--none)', 'var(--nodata)'
LAYERS = {
  'stage': dict(name='Action', title='What to do now. Hatched: hard to reach. Select a district.', bins=None),
  'spi3': dict(name='Rain', title='Rain, last 3 months, against 1991-2020 (SPI-3)', bins=[-1.5, -1, -0.5, 0.5, 1, 1.5],
               cols=['#ae4300', '#fb904d', '#fdcfb3', NONE_C, '#bdd4f9', '#649bf2', '#184ea5'],
               labels=['very dry', 'dry', '', 'normal', '', 'wet', 'very wet']),
  'vci': dict(name='Vegetation', title=f'Vegetation condition, last 30 days to {ndvi_last + pd.Timedelta(days=9):%-d %b} (VCI)', bins=[20, 35, 50],
              cols=['#ae4300', '#fb904d', '#fdcfb3', NONE_C], labels=['severe stress', 'stress', 'below average', 'normal or better']),
  'hz': dict(name='Flood zone', title='People in the modelled 1-in-10-year Juba and Shabelle flood zone (JRC GloFAS), % of district', bins=[1, 5, 20, 50],
             cols=[NONE_C, '#e3edfc', '#bdd4f9', '#649bf2', '#184ea5'], labels=['under 1%', '1-5%', '5-20%', '20-50%', '50%+']),
  'fz': dict(name='Flash zone', title='People in modelled seasonal riverbed (togga) flooding outside the Juba and Shabelle, 1-in-10-year (JRC GloFAS), % of district', bins=[1, 5, 20, 50],
             cols=[NONE_C, '#e3edfc', '#bdd4f9', '#649bf2', '#184ea5'], labels=['under 1%', '1-5%', '5-20%', '20-50%', '50%+']),
  'floodscan_rp': dict(name='Flood water', title=f'Most unusual flood water seen by satellite since {s0:%-d %b} (return period)', bins=[1.5, 3, 5, 10],
                       cols=[NONE_C, '#bdd4f9', '#649bf2', '#2171ec', '#184ea5'], labels=['normal', '1.5-3 yr', '3-5 yr', '5-10 yr', '10 yr+']),
  'dsig': dict(name='Drought', title=f'Drought signs now: six months short of rain (SPI-6 {DRY_SPI} or less), vegetation failing (VCI under {VCI_LOW}), {MOVE:,}+ drought arrivals', bins=[1, 2, 3],
              cols=[NONE_C, '#fdcfb3', '#fb904d', '#ae4300'], labels=['none', 'one sign', 'two signs', 'all three']),
  'hnrp': dict(name='HNRP priority', title='OCHA 2026 Humanitarian Needs and Response Plan: the 21 priority districts (intersectoral severity 4)', bins=[0.5],
               cols=[NONE_C, '#ae4300'], labels=['not a priority district', 'priority district']),
  **({'pres': dict(name=PRES_NAME, title=f'{PRES_NAME}: districts with SRH or GBV service points, as of {PRES_ASOF}', bins=[0.5, 1.5, 2.5],
                   cols=[NONE_C, '#bdd4f9', '#649bf2', '#184ea5'], labels=['none', 'SRH only', 'GBV only', 'SRH and GBV'])} if PRES else {}),
  'ipc': dict(name='Food security', title=f'IPC acute food insecurity, {IPC_PERIOD} {IPC_FROM:%b} to {IPC_TO:%b %Y}: highest phase in the district', bins=[2, 3, 4, 5],
              cols=['#cdfacd', '#fae61e', '#e67800', '#c80000', '#640000'], labels=['1 Minimal', '2 Stressed', '3 Crisis', '4 Emergency', '5 Famine'], nodata='not analysed'),
  'moved': dict(name='Displaced', title=f'New arrivals after floods, drought or conflict, {dtm_start:%-d %b} to {dtm_end:%-d %b} (IOM)', bins=[1, 500, 2000],
                cols=[NONE_C, '#fdcfb3', '#fb904d', '#ae4300'], labels=['none', 'under 500', '500-2,000', 'over 2,000'], nodata='not tracked by IOM'),
  'insec': dict(name='Insecurity', title=f'Violent incidents, {ac_start:%b %Y} to {ac_end:%b %Y} (ACLED)', bins=[1, 25, INSECURE, 250],
                cols=[NONE_C, '#fdcfb3', '#fb904d', '#f96000', '#ae4300'], labels=['none', '1-24', f'25-{INSECURE-1}', f'{INSECURE}-249', '250+']),
}
def binc(L, x):
    if x is None or (isinstance(x, float) and np.isnan(x)): return NODATA
    return L['cols'][int(np.searchsorted(L['bins'], x, side='right'))]
d['moved'] = np.where(d.iom_tracked, d.iom_flood.fillna(0) + d.iom_drought.fillna(0) + d.iom_conflict.fillna(0), np.nan)
d['insec'] = d.pv_events
d['hz'] = d.rp10_pct
d['fz'] = d.flash_pct

# ---------------- 11. page data ----------------
k = lambda x: f'{x/1e6:.1f} million' if x >= 1e6 else f'{float(f"{x:.2g}"):,.0f}'
dd = lambda t_: pd.Timestamp(t_).strftime('%-d %b')
dek_end = lambda t_: pd.Timestamp(t_) + pd.Timedelta(days=9 if pd.Timestamp(t_).day < 21 else pd.Timestamp(t_).days_in_month - 21)
PKG = {READY: 'Alert RH and GBV focal points; check stock; confirm which facilities deliver and refer.',
       PREPOS: 'Move Block 1 RH kits and clean delivery kits to facilities outside the flood zone; agree referral transport for complicated births; brief IDP sites on GBV safe-space contacts.',
       ACT_NOW: 'Mobile SRH team to sites with new arrivals; dignity kits; a safe space for women and girls; cash for pregnancy-complication and GBV referral.',
       FOLLOW: 'Ask the RH working group which facilities lost access or supplies; restock kits in displacement sites.'}
ACCESS_NOTE = 'Hard to reach: deliver through local partners already there, agree movement with the access working group, and pre-position earlier and closer to people, before roads flood.'
nz = lambda v_: None if v_ is None or (isinstance(v_, float) and np.isnan(v_)) else v_
rows = []
for pc, x in d.iterrows():
    rows.append(dict(pc=pc, n=x.district, r=x.region, stg=x.stage, why=x.reason, pilot=bool(x.pilot), ad=bool(x.after_drought),
                     spi3=nz(round(x.spi3, 1)), spi6=nz(round(x.spi6, 1)), vci=nz(round(x.vci)), vprev=nz(round(x.vci_prev)),
                     fs=float(x.floodscan_rp), fsd=dd(FS_DATE[pc]) if pc in FS_DATE and x.floodscan_rp >= 1.5 else '',
                     mf=int(np.nan_to_num(x.iom_flood)) if x.iom_tracked else None, md=int(np.nan_to_num(x.iom_drought)) if x.iom_tracked else None, mc=int(np.nan_to_num(x.iom_conflict)) if x.iom_tracked else None,
                     surge=bool(x.surge), fl=int(x.fat_lastm), fu=int(x.fat_usual),
                     riv=x.river, up=None if not x.river else round(up[x.river], 1), dwc=x.dw_cover, dwr=x.dw_river, dwf=x.dw_flash,
                     fp=round(x.footprint_pct, 1), h10=round(x.rp10_pct, 1), fzp=round(x.flash_pct, 1), fzn=bool(x.flash_zone), hn=bool(x.hnrp), psn=int(x.pres_n), pst=x.pres_t, psy=int(x.pres_y), hnp=None if x.hnrp_pin != x.hnrp_pin else int(x.hnrp_pin), h100=round(x.rp100_pct, 1), p100=int(x.pop_rp100) if x.status == FLOOD else None, srh=int(x.srh_near_flood), wra=int(round(x.wra)), w=int(round(x.wra_at_risk)),
                     ev=int(x.pv_events), fat=int(x.pv_fatal), evp=int(x.pv_prev), acc=bool(x.access), past=PAST.get(pc, []), l3=nz(round(x.last3_pct)),
                     hz=x.hazard, ds=int(x.dsig), ipc=nz(None if x.ipc != x.ipc else int(x.ipc)), ipci=nz(None if x.ipc_idp != x.ipc_idp else int(x.ipc_idp)), pp=int(round(x.plan_pop)), b3=int(round(x.births_3m)), comp=int(round(x.comp_3m)), wr=int(round(x.wra_at_risk)),
                     col={key: (SCOL.get(x.stage, NONE_C) if key == 'stage' else binc(L, None if key == 'moved' and not x.iom_tracked else x[key])) for key, L in LAYERS.items()}))
DATA = dict(rows=rows, layers={k_: {kk: vv for kk, vv in L.items()} for k_, L in LAYERS.items()},
            stages=SCOL, scounts={s_: SC(s_) for s_ in STAGES}, pkg=PKG, access=ACCESS_NOTE, none=NONE_C, nodata=NODATA,
            pkcols=PK_COLS, pk=json.loads(pk[['PCODE'] + list(PK_COLS)].to_json(orient='records')), l3from=f'{pd.Timestamp(recent_d[0]):%-d %b}', vci_low=VCI_LOW, prev_label=prev_label, acled=f'{ac_start:%b %Y} to {ac_end:%b %Y}',
            pres=dict(on=PRES, name=PRES_NAME, asof=PRES_ASOF),
            ipcl=['', 'Minimal', 'Stressed', 'Crisis', 'Emergency', 'Famine'], ipcp=f'{IPC_PERIOD}, {IPC_FROM:%b} to {IPC_TO:%b %Y}', T=dict(wet=WET_SPI, dry=DRY_SPI, vci=VCI_LOW, fs=FS_RP, move=MOVE, insec=INSECURE),
            dw=dict(live=dw_live, date=(dw or {}).get('generated'), page=DW_PAGE), asof=f'{dek_end(last):%Y-%m-%d}', stale=STALE_DAYS)

# ---------------- 12. text ----------------
def names(sub, n=5):
    l_ = list(sub.district.head(n)); more = len(sub) - len(l_)
    if more: return ', '.join(l_) + f' and {more} more'
    return l_[0] if len(l_) == 1 else ', '.join(l_[:-1]) + ' and ' + l_[-1]
dsx = d[(d.dsig > 0) & (d.status != FLOOD)].sort_values(['dsig', 'pop'], ascending=False)   # flood districts with drought arrivals stay under flood
act = d[d.stage.isin([ACT_NOW, PREPOS])]; acc_a = act[act.access == 'constrained']
nat = np.nansum(d.season_pct * d['pop']) / d['pop'][d.season_pct.notna()].sum()
tparts = [f'{SC(ACT_NOW)} districts to act on now' if SC(ACT_NOW) else '', f'{SC(PREPOS)} to pre-position' if SC(PREPOS) else '']
title = f'{season} {yr}: ' + (' and '.join(p_ for p_ in tparts if p_) or 'no district needs action now')
nat3 = np.nansum(d.last3_pct * d['pop']) / d['pop'][d.last3_pct.notna()].sum()
since = f'{pd.Timestamp(recent_d[0]):%-d %B}'
rain_s = (f'{season} rain so far is {nat:.0f}% of normal, but it came early: rain since {since} is {nat3:.0f}% of normal' + (' (preliminary)' if prelim else '') + '. '
          if nat >= 100 and nat3 < 80 else f'{season} rain so far is {nat:.0f}% of normal; since {since} it is {nat3:.0f}%' + (' (preliminary)' if prelim else '') + '. ')
act_h = act[act.hnrp]
nw = lambda n: ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine'][n] if n < 10 else str(n)
lede = ((f'{names(act)} need action now, with about {k(act.births_3m.sum())} births in the next 3 months. '
         + (f'{nw(len(act_h))} {"is an" if len(act_h) == 1 else "are"} HNRP 2026 priority district{"" if len(act_h) == 1 else "s"} ({names(act_h, 4)})' if len(act_h) else 'None is an HNRP 2026 priority district')
         + (f'; {len(acc_a)} {"is" if len(acc_a) == 1 else "are"} hard to reach. ' if len(acc_a) else '. ') if len(act) else 'No district needs action now. ')
        + (f'{SC(READY)} more show warning signs.' if SC(READY) else ''))
datal = (rain_s.strip() + ' ' + f'Rain to {dd(dek_end(last))}' + (' (latest dekads preliminary)' if prelim else '') + f' · vegetation to {dd(dek_end(ndvi_last))}'
         + f' · flood water to {dd(fs_end)} · IOM to {dd(dtm_end)} · ACLED to {ac_end:%b %Y}'
         + (f' · Daad Watch {dd(dw["generated"])}' if dw_live else f' · Daad Watch levels not used: last copy {dd(dw["generated"]) if dw else "missing"}'))
strip = ''.join(f'<div class="st" style="--c:{SCOL[s_]}"><b>{SC(s_)}</b><span>{s_}</span></div>' for s_ in STAGES)
strip += (f'<div class="st big"><b>{k(act.births_3m.sum())}</b><span>births in 3 months, Act now and Pre-position</span></div>' if len(act) else '')
strip += f'<div class="st big"><b>{len(act_h)} of {len(act)}</b><span>HNRP 2026 priority districts among them</span></div>' if len(act) else ''
act_p = act[act.pres_n > 0]
strip += f'<div class="st big"><b>{len(act_p)} of {len(act)}</b><span>of them with {html.escape(PRES_NAME)}</span></div>' if PRES and len(act) else ''
tabs = ''.join(f'<button role="tab" data-l="{k_}" aria-selected="{str(k_ == "stage").lower()}">{L["name"]}</button>' for k_, L in LAYERS.items())
sg_ = d[d.surge].sort_values('fat_lastm', ascending=False)
conf_html = ('<p class="event conf"><b>Conflict surge.</b> ' + html.escape('; '.join(f'{x.district}, {x.fat_lastm} deaths in {ac_end:%B} (usually about {x.fat_usual})' for _, x in sg_.iterrows()))
             + '. Expect displacement and harder access.</p>') if len(sg_) else ''
ev_html = ('<p class="event"><b>Event update.</b> ' + html.escape('; '.join(f"{e['n']} moved to {e['now']}" for e in EVENT))
           + '. Send the flash note to the humanitarian unit today.</p>') if EVENT else ''
ch_text = (f'Since {prev_run}: ' + ('no district changed stage.' if not CH else '; '.join(f"{c['n']} {c['was']} to {c['now']}" for c in CH[:10])
           + (f' and {len(CH)-10} more.' if len(CH) > 10 else '.'))) if prev_run else ''
PKT = pk[['plan_pop', 'wra_at_risk', 'births_3m', 'comp_3m']].sum() if len(pk) else None
fmtv = lambda v_: '' if v_ != v_ else f'{int(v_):,}'
now_of = lambda pcs: ', '.join(f'{d.loc[pc, "district"]} ({d.loc[pc, "stage"]})' for pc in str(pcs).split() if pc in d.index and d.loc[pc, 'stage'])
GD_URL = 'https://www.gdacs.org/report.aspx?eventtype=FL&eventid='
past_rows = ''.join(f'<tr><td><a href="{GD_URL}{g_.event_id}" target="_blank" rel="noopener">{html.escape(g_.season)}</a></td><td class="n">{fmtv(g_.deaths)}</td><td class="n">{fmtv(g_.displaced)}</td>'
                    f'<td>{html.escape(g_["where"])}' + (f'<span class="wy">{OTHER[g_.event_id][0]} (<a href="{OTHER[g_.event_id][1]}" target="_blank" rel="noopener">source</a>)</span>' if g_.event_id in OTHER else '')
                    + f'</td><td>{html.escape(now_of(g_.pcodes))}</td></tr>' for _, g_ in gd.iterrows())
fl_now = d[(d.status == FLOOD) & d.stage.isin([ACT_NOW, PREPOS])]
past_note = (f'{len(gd)} Somalia floods since {gd["from"].min():%Y} carry impact figures in GDACS, which takes them from the JRC Global Reporting Tool. '
             + (f'None is recorded after {gd["to"].max():%-d %B %Y}, although {names(fl_now, 3)} are in flood now. ' if len(fl_now) and gd['to'].max() < pd.Timestamp(yr, months[0], 1) else '')
             + (f'GDACS lists {len(GD_NEW)} newer events not yet added ({", ".join(GD_NEW)}).' if GD_NEW else ''))

# ---------------- 12b. where every number comes from ----------------
HX = 'https://data.humdata.org/dataset/'
A_ = lambda url, txt: f'<a href="{url}" target="_blank" rel="noopener">{html.escape(txt)}</a>'
bl = pk[pk.PCODE == 'SO2001'].iloc[0] if (pk.PCODE == 'SO2001').any() else None
SOURCES = [
  ('Rain, % of normal', f'{season} so far {nat:.0f}%; since {since} {nat3:.0f}%',
   A_(HX + 'som-rainfall-subnational', 'WFP CHIRPS rainfall by district (HDX)') + f', dekads to {dd(dek_end(last))} {last.year}' + (f'; {len(prelim)} newest dekads preliminary' if prelim else ''),
   'Season rain (rfh) divided by WFP\'s long-term average for the same dekads (rfh_avg). National figure weighted by district population.'),
  ('Rain, SPI-3 and SPI-6', 'card, Rain layer',
   'Same file, 1981 onwards',
   f'Rain total over the last 9 or 18 dekads, ranked against the same window in {BASE[0]}-{BASE[1]} with a gamma fit per district (WMO SPI method). +1.0 is about a 1-in-6 wet season.'),
  ('Rain upstream in Ethiopia', ', '.join(f'{k_} {v_:+.1f}' for k_, v_ in up.items()),
   A_(HX + 'eth-rainfall-subnational', 'WFP CHIRPS rainfall, Ethiopia (HDX)'),
   'SPI of the last 3 dekads, area-weighted over Arsi, West and East Hararge and Bale (Shabelle) and Bale, Guji and Borena (Juba).'),
  ('Vegetation (VCI)', 'card, Vegetation layer',
   A_(HX + 'som-ndvi-subnational', 'WFP MODIS NDVI by district (HDX)') + f', {v.index[0].year + 1} to {dd(dek_end(ndvi_last))} {ndvi_last.year}',
   'Mean NDVI of the last 3 dekads placed between the lowest (0) and highest (100) value for the same dekads in every year on record.'),
  ('Flood water from satellite', 'card, Flood water layer',
   A_(HX + 'floodscan-som', 'AER FloodScan, district zonal statistics (HDX)') + f', {s0:%-d %b} to {dd(fs_end)}',
   f'Return period of the flooded share of each district, as published. A signal needs 1-in-{FS_RP} years or rarer on at least {FS_DAYS_MIN} days.'),
  ('New arrivals', f'{dd(dtm_start)} to {dd(dtm_end)}',
   A_(HX + SRC['iom_ett.xlsx'][0], 'IOM DTM Emergency Trends Tracking (HDX)') + f', {len(COVER)} districts',
   'Sum of "Total new arrivals since last week" over 8 weeks, by main cause: flood (flash or riverine), drought, conflict. Eviction and other causes are left out.'),
  ('Violent incidents, deaths, conflict surge', f'{int(d.pv_events.sum()):,} incidents, {int(d.pv_fatal.sum()):,} deaths',
   A_(HX + 'somalia-acled-conflict-data', 'ACLED political violence by district and month (HDX)') + f', {ac_start:%b %Y} to {ac_end:%b %Y}',
   f'Events and fatalities summed over 12 complete months; the newest month is still being filled and is left out. Surge: last month\'s deaths at least {SURGE_X} times the mean of the 11 months before, and at least {SURGE_MIN}.'),
  ('People in the river flood zone (modelled)', f'{k(d.pop_rp10.sum())} people along the Juba and Shabelle (1-in-10); {k(d.pop_rp100.sum())} (1-in-100)',
   A_('https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/CEMS-GLOFAS/flood_hazard/', 'JRC Copernicus GloFAS river flood hazard maps v2.1.2') + ' (LISFLOOD-FP, 90 m, 1-in-10 and 1-in-100 year); WorldPop 2025 constrained age-sex grids (R2025A, 100 m, rescaled to 18.6 million); OCHA COD-AB districts',
   f'People and women 15-49 in cells with any modelled water depth, summed by district (hazard_exposure.py). The river zone covers the {int(d.riverine.sum())} districts that reach within 25 km of the Juba or Shabelle (Natural Earth river lines); elsewhere the JRC modelled water lies in seasonal riverbeds (toggas) and forms the flash-flood zone. A river district is in the flood zone when at least {PRONE}% of its people are in the 1-in-10-year modelled water, or were inside 2023 flood water. Outside the river zone, a district is in the flash-flood zone when at least {PRONE}% of its people are in modelled togga flooding, or were inside 2023 flood water; {int(d.flash_zone.sum())} districts are. Satellite water there is a warning sign; a flash-flood stage needs satellite water and {MOVE:,}+ flood arrivals together, or a Daad Watch flash-flood alert.'),
  ('People in 2023 flood water (check)', 'card',
   'UNOSAT VIIRS flood water 28 Nov to 2 Dec 2023 (FL20231105SOM); WorldPop 2025',
   f'People inside the 2023 flood water, summed by district: the observed check on the model. Banadir is left out (VIIRS errors on the coast).'),
  ('SRH sites in the 2023 flood zone', 'package CSV',
   'WHO health sites, 2022 (HDX)', 'Hospitals, MCH centres and health centres within 1 km of the 2023 flood water.'),
  ('Births, next 3 months', f'Belet Weyne {int(bl.births_3m):,}' if bl is not None else '',
   f'Crude birth rate {CBR} per 1,000 a year: UN World Population Prospects 2024, Somalia, 2024 (42.4)',
   f'People in the affected area x {CBR} / 1,000 / 4. Affected area: flood, people in the modelled 1-in-10-year flood zone (2023 flood water where only that puts the district in the zone); drought, the whole district.'),
  ('Complicated births', '15% of births', 'MISP for sexual and reproductive health in crises (IAWG)', 'Births x 0.15: births likely to need emergency obstetric care.'),
  ('Supply quantities', 'not shown', 'To come from the RH and humanitarian teams',
   'RH kits, clean delivery kits and dignity kits are not estimated here. The tool can add them from these figures (IAWG MISP calculator) once the teams confirm stock, standards and the facility list.'),
  ('Drought signs', f'{len(dsx)} districts', 'Rain (SPI-6), vegetation (VCI) and IOM drought arrivals, as above',
   f'Count of three signs: SPI-6 at or below {DRY_SPI}, VCI under {VCI_LOW}, {MOVE:,}+ drought arrivals in 8 weeks. Drought status needs the first two together.'),
  ('Food security (IPC)', f'{k(IPC_P3)} people in Phase 3+', A_(HX + 'somalia-acute-food-insecurity-country-data', 'IPC Somalia acute food insecurity (HDX)') + f', analysis {IPC_PERIOD} {IPC_FROM:%b} to {IPC_TO:%b %Y}',
   f'Highest overall phase among rural IPC areas covering at least {IPC_SHARE:.0%} of the district, and among IDP sites in it. Context only: it does not change the stage.'),
  ('HNRP 2026 priority districts', f'{int(d.hnrp.sum())} of the monitor districts ({len(act_h)} at Act now or Pre-position)', A_('https://reliefweb.int/report/somalia/somalia-humanitarian-needs-and-response-plan-2026', 'OCHA Somalia Humanitarian Needs and Response Plan 2026') + ', priority districts table (21 districts, 1.6 million people prioritised)',
   'The 21 districts where the HCT prioritises people at intersectoral severity 4. Daynile and Kahda are counted under Banadir, which the monitor treats as one district. Context only: it does not change the stage.'),
  *([(PRES_NAME, f'{int((d.pres_n > 0).sum())} districts, {int(d.pres_n.sum())} service points' + (f' ({len(act_p)} of {len(act)} Act now or Pre-position districts)' if len(act) else ''),
      f'Operational presence sheet, as of {PRES_ASOF}',
      'SRH (hospitals, CEmONC and BEmONC, midwife deployment, mobile clinics, outreach, cash for SRH), GBV (safe spaces for women and girls, one-stop centres, SASA!, cash for GBV) and youth centres, counted by district from presence_prep.py. Banadir sub-districts and Badhan (counted under Laasqoray) are merged into pre-war districts. A facility funded by two grants may be counted twice. Context only: it does not change the stage.')] if PRES else []),
  ('Past floods', f'{len(gd)} events since {gd["from"].min():%Y}',
   A_('https://www.gdacs.org/', 'GDACS flood events') + ' with impacts from the JRC Global Reporting Tool; each season in the table links to its event. Checked against the GDACS API on 11 Dec 2026.',
   'Largest figure reported for each place; where one event has several entries for the same place, they are not added. Media-based, so these are floors.'),
  ('District names', '74 pre-war districts', 'OCHA COD-AB Somalia', 'Banadir counted as one district. Baidoa and Kismayo are spelt Baydhaba and Kismaayo in the COD.'),
]
src_rows = ''.join(f'<tr><td><b>{html.escape(a_)}</b></td><td>{html.escape(b_)}</td><td>{c_}</td><td>{html.escape(e_)}</td></tr>' for a_, b_, c_, e_ in SOURCES)

# ---------------- 13. PNG for reports ----------------
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt, matplotlib.patches as mp
plt.rcParams['hatch.linewidth'] = 0.7
GP = G.to_crs(32638); GP['c'] = GP.stage.map(lambda s_: SCOL.get(s_, '#eff1f7'))
fig, ax = plt.subplots(figsize=(6.4, 7.6), dpi=200); GP.plot(ax=ax, color=GP.c, edgecolor='white', linewidth=0.4)
hp = GP[GP.index.isin(d.index[d.access == 'constrained'])]
if len(hp): hp.plot(ax=ax, facecolor='none', edgecolor='#131619', linewidth=1, hatch='////')
ax.legend(handles=[mp.Patch(color=SCOL[s_], label=f'{s_} ({SC(s_)})') for s_ in STAGES if SC(s_)] +
          ([mp.Patch(facecolor='white', edgecolor='#131619', hatch='////', label=f'Hard to reach ({len(hp)})')] if len(hp) else []),
          loc='upper left', bbox_to_anchor=(0, .8), frameon=False, fontsize=8)
ax.set_title(title, fontsize=10, loc='left'); ax.set_axis_off()
fig.text(0.02, 0.01, f'Source: Somalia climate risk monitor, data to {dd(dek_end(last))} {last.year}; OCHA COD-AB districts.\nThe names and boundaries on this map do not imply any position on legal status or borders.', fontsize=6, color='#686a6c'); plt.tight_layout(); plt.savefig(OUT / 'map.png', bbox_inches='tight'); plt.close()

# ---------------- 14. page ----------------
R_ = {'CSS': (OUT / 'style.css').read_text(), 'JS': (OUT / 'app.js').read_text(), 'DATAL': html.escape(datal), 'TITLE': html.escape(title),
      'LEDE': html.escape(lede), 'STRIP': strip, 'EVENT': ev_html + conf_html, 'TABS': tabs, 'VB': f'0 0 {VW} {VH}', 'PATHS': paths, 'HATCH': hatch,
      'REG': reglines, 'LABELS': labels_svg, 'CHANGES': html.escape(ch_text), 'PAST_ROWS': past_rows, 'PAST_NOTE': html.escape(past_note),
      'PK_TOT': html.escape(f'{len(pk)} districts: {k(PKT["plan_pop"])} people in the affected area, {k(PKT["wra_at_risk"])} of them women 15-49; {k(PKT["births_3m"])} births expected in the next 3 months, {k(PKT["comp_3m"])} of them likely to need emergency obstetric care.') if len(pk) else 'No district is at Act now or Pre-position.',
      'SOURCES': src_rows, 'CBR': str(CBR), 'DW_PAGE': DW_PAGE, 'PILOTS': ', '.join(PILOTS.values()), 'IOM_N': str(len(COVER)), 'PREV': prev_label,
      'UP': ', '.join(f'{k_} {v_:+.1f}' for k_, v_ in up.items()), 'ROUTINE': html.escape(ROUTINE),
      'WET_SPI': str(WET_SPI), 'DRY_SPI': str(DRY_SPI), 'VCI_LOW': str(VCI_LOW), 'FS_RP': str(FS_RP), 'MOVE': f'{MOVE:,}', 'PRONE': str(PRONE),
      'UP_SPI': str(UP_SPI), 'INSECURE': str(INSECURE), 'DATA': json.dumps(DATA, separators=(',', ':')).replace('</', '<\\/')}
page = (OUT / 'template.html').read_text()
for k_ in sorted(R_, key=lambda z: z == 'DATA'):          # data last, so no placeholder inside the data is replaced
    page = page.replace('{{' + k_ + '}}', R_[k_])
assert '{{' not in page.split('<script id="data"')[0], 'unfilled placeholder'
(OUT / 'climate-risk-monitor.html').write_text(page)
print('page', len(page) // 1024, 'KB')
