"""Copy what the climate risk monitor needs from a Daad Watch build into inputs/daadwatch.json.

Daad Watch is the daily river-flood forecast for the Juba and Shabelle (12 towns) and the flash-flood
watch for 5 towns, built every day at 12:40 EAT by its own scheduled run and published with this repository's site (daadwatch/). The page carries its whole data bundle as `const D={...}`;
the run also writes app/data/latest.json. Either file works:

    python monitor/daadwatch_bundle.py <daadwatch page .html | latest.json>

Only the trigger level per district (and the one-line ENSO season reading) crosses over; forecasts, maps and exposure stay on the Daad Watch page.
Nothing here re-derives a Daad Watch number. Trigger rungs use the same rules as Daad Watch's render.js
(triggers()), so the monitor and the Daad Watch page cannot disagree."""
import sys, json
from pathlib import Path

OUT = Path(__file__).resolve().parent / 'inputs' / 'daadwatch.json'

def load(path):
    txt = Path(path).read_text(encoding='utf-8')
    if path.endswith('.json'):
        return json.loads(txt)
    i = txt.find('const D=')
    if i < 0:
        sys.exit('No `const D=` bundle found in ' + path)
    return json.JSONDecoder().raw_decode(txt[i + 8:])[0]

def rung(st):
    """Highest Daad Watch trigger on at this gauge, and how it was decided."""
    if st is None:
        return None, 'no gauge'
    m, lvl = st.get('model'), st.get('level')
    if lvl == 'nodata':
        return None, 'gauge not reporting'
    if m and m.get('beats_persistence'):
        ex = m['exceed']; w = lambda k, i: ((ex.get(k) or {}).get('within') or [0] * 15)[i]
        pM7, pH7, pH15, pC15 = w('moderate', 6), w('high', 6), w('high', 14), w('at_cap', 14)
        on = [('Watch', pM7 >= .3), ('Prepare', pH7 >= .4 or pM7 >= .7),
              ('Act', pH15 >= .6 or lvl in ('high', 'bankfull')), ('Record flood', pC15 >= .3)]
        top = [n for n, ok in on if ok]
        return (top[-1] if top else None), 'forecast'
    # monitoring-only stations (model does not beat persistence): observed level only
    return ({'moderate': 'Watch', 'high': 'Act', 'bankfull': 'Act'}.get(lvl)), 'observed level (monitoring only)'

# Daad Watch town -> monitor district (74 pre-war districts). Mahaday sits in Jowhar district.
TOWN_PC = {'belet_weyne': 'SO2001', 'bulo_burti': 'SO2002', 'jalalaqsi': 'SO2003', 'mahaday': 'SO2101', 'jowhar': 'SO2101',
           'balcad': 'SO2103', 'afgooye': 'SO2302', 'dollow': 'SO2605', 'luuq': 'SO2606', 'bardheere': 'SO2602',
           'jilib': 'SO2702', 'jamaame': 'SO2804'}
FLASH_PC = {'baidoa': 'SO2401', 'garowe': 'SO1701', 'bossaso': 'SO1601', 'hargeisa': 'SO1201', 'gaalkacyo': 'SO1801'}
ORDER = [None, 'Watch', 'Prepare', 'Act', 'Record flood']

def main(path):
    """One line per covered district: the river trigger rung (or flash-flood level) and nothing else."""
    D = load(path)
    st = {s['key']: s for s in D['stations']}
    out = {}
    for k, t in D['towns'].items():
        r, how = rung(st.get(t['gauge']))
        pc = TOWN_PC[k]; prev = out.get(pc, {}).get('river')
        if pc not in out or ORDER.index(r) > ORDER.index(prev) or (r == prev and t['own_gauge']):
            out[pc] = dict(kind='river', river=r, basis=how, town=t['name'])
    for k, f in D['flash']['towns'].items():
        out.setdefault(FLASH_PC[k], dict(kind='flash', town=f['name']))['flash'] = f['level']   # quiet / watch / alert
    bundle = dict(generated=D['generated'][:10], run_id=D['run_id'], districts=out, season=(D.get('season') or {}).get('reading'),
                  source=__import__('os').environ.get('DW_PAGE', '../daadwatch/'))
    OUT.parent.mkdir(exist_ok=True); OUT.write_text(json.dumps(bundle, indent=1))
    print('wrote', OUT, 'run', D['run_id'], '| on:', {pc: v.get('river') or v.get('flash') for pc, v in out.items()
                                                     if v.get('river') or v.get('flash') not in (None, 'quiet')} or 'none')

if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
