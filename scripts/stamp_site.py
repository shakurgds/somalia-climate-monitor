"""Fill the dates on the landing page from the data actually published. Usage: python scripts/stamp_site.py _site"""
import sys, json, re, datetime as dt
from pathlib import Path
site = Path(sys.argv[1]); root = Path(__file__).resolve().parents[1]
f = root / 'daadwatch/app/data/latest.json'
dw_date = str(json.loads(f.read_text()).get('generated', ''))[:10] if f.exists() else ''
m = re.search(r'"asof":"(\d{4}-\d{2}-\d{2})"', (root / 'monitor/climate-risk-monitor.html').read_text())
fmt = lambda s: dt.date.fromisoformat(s).strftime('%-d %b %Y') if s else 'pending'
p = site / 'index.html'
p.write_text(p.read_text().replace('{{DW_DATE}}', fmt(dw_date)).replace('{{MONITOR_DATE}}', fmt(m.group(1) if m else ''))
             .replace('{{BUILT}}', dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime('%-d %b %Y, %H:%M EAT')))
print('landing page stamped: Daad Watch', dw_date, '| monitor', m.group(1) if m else '?')
