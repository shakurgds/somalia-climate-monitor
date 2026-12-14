"""Turn the programme's operational presence sheet into one row per monitor district.

Usage: python presence_prep.py <presence workbook .xlsx> [sheet name]
Writes inputs/presence.csv: PCODE, district, sites (service points), srh, gbv, youth, survey, types.
Only counts by district and type go into the CSV: no facility names, partners or donors.
"""
import sys, re
from pathlib import Path
import pandas as pd

OUT = Path(__file__).resolve().parent / 'inputs' / 'presence.csv'
SHEET = sys.argv[2] if len(sys.argv) > 2 else 'Raw data (dropdown)'

# sheet spelling -> OCHA COD-AB pre-war district (PCODE). Banadir is one district in the monitor.
PC = {'Bossaso': 'SO1601', 'Laas Caanood': 'SO1401', 'Jowhar': 'SO2101', 'Burco': 'SO1301', 'Ceerigabo': 'SO1501',
      'Baki': 'SO1102', 'Lughaya': 'SO1103', 'Borama': 'SO1101', 'Hargeisa': 'SO1201', 'Garoowe': 'SO1701',
      'Kismayo': 'SO2801', 'Baidoa': 'SO2401', 'Belet Weyne': 'SO2001', 'Harardheere': 'SO1805', 'Xudur': 'SO2501',
      'Dollow': 'SO2605', 'Dhuusamarreeb': 'SO1901', 'Jariiban': 'SO1804', 'Marka': 'SO2301',
      'Badhan': 'SO1503',   # Badhan district is carved out of pre-war Laasqoray
      }
BANADIR = {'Hodan', 'Dharkenley', 'Dayniile', 'Daynile', 'Kahda', 'Wadajir', 'Banadir'}


def kind(typ, name):
    t, n = str(typ).lower(), str(name).lower()
    if t == 'survey': return 'survey'
    if 'youth' in t or 'youth' in n or t == 'nap': return 'youth'
    if t in ('wgss', 'one-stop centre') or 'gbv' in n or 'sasa' in n: return 'gbv'
    return 'srh'   # hospitals, CEmONC/BEmONC, midwives, mobile clinics, outreach, SRH cash


LABEL = {'Hospital': 'hospital', 'CEmOC Facility': 'CEmONC', 'BEmOC Facility': 'BEmONC', 'Midwife deployment': 'midwives',
         'Mobile Clinic': 'mobile clinic', 'Outreach Campaign': 'outreach', 'WGSS': 'women and girls safe space',
         'One-Stop Centre': 'GBV one-stop centre', 'Youth Centre': 'youth centre', 'NAP': 'youth, peace and security plan'}


def label(typ, name, k):
    if typ == 'CVA': return 'cash for GBV' if k == 'gbv' else 'cash for SRH'
    if typ == 'Activity': return 'GBV prevention (SASA!)' if 'sasa' in name.lower() else 'youth engagement'
    return LABEL.get(typ, typ.lower())


def main(xlsx):
    s = pd.read_excel(xlsx, sheet_name=SHEET)
    s.columns = [re.sub(r'\s+', ' ', str(c)).strip() for c in s.columns]
    s = s.rename(columns={'Name of the facilities / activities': 'name', 'Facility/Activity Types': 'type'})
    s = s[s['type'].notna()].copy()
    for c in ['District', 'Region', 'name', 'type']: s[c] = s[c].fillna('').astype(str).str.strip()
    s['district'] = s.District.where(s.District.ne(''), s.Region)
    s['PCODE'] = s.district.map(lambda x: 'SO2201' if x in BANADIR else PC.get(x))
    miss = sorted(set(s.loc[s.PCODE.isna(), 'district']))
    if miss: sys.exit(f'no PCODE for: {miss}; add them to PC')
    s = s.drop_duplicates(['PCODE', 'District', 'name', 'type'])
    s['k'] = [kind(t, n) for t, n in zip(s['type'], s['name'])]
    g = s.groupby(['PCODE', 'k']).size().unstack(fill_value=0).reindex(columns=['srh', 'gbv', 'youth', 'survey'], fill_value=0)
    g['sites'] = g[['srh', 'gbv', 'youth']].sum(axis=1)
    s['lab'] = [label(t, n, k) for t, n, k in zip(s['type'], s['name'], s['k'])]
    g['types'] = s[s.k != 'survey'].groupby('PCODE')['lab'].agg(lambda v: '; '.join(f'{t} x{n}' if n > 1 else t for t, n in v.value_counts().items()))
    g['types'] = g['types'].fillna('')
    g = g.reset_index()
    g.insert(1, 'district', g.PCODE.map(lambda p: 'Banadir' if p == 'SO2201' else s.loc[s.PCODE.eq(p), 'district'].iloc[0]))
    g[['PCODE', 'district', 'sites', 'srh', 'gbv', 'youth', 'survey', 'types']].to_csv(OUT, index=False)
    print(f'{len(g)} districts, {int(g.sites.sum())} service points -> {OUT}')


if __name__ == '__main__':
    main(sys.argv[1])
