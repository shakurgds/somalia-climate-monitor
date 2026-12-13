"""Decide whether today's run rebuilds the climate risk monitor. Prints 'yes' or 'no'.

Rhythm agreed on 4 Dec 2026: monthly in Gu (Apr-Jun) and Deyr (Oct-Dec), one issue in each dry season
(Jan Deyr summary, Mar pre-Gu, Aug pre-Deyr), plus a same-day update when Daad Watch puts a district at
Prepare or higher that was not there in the last monitor build.
Usage: python scripts/monitor_due.py <previous daadwatch.json> <new daadwatch.json> [force]"""
import sys, json, datetime as dt
from pathlib import Path
ISSUE_MONTHS = {1, 3, 4, 5, 6, 8, 10, 11, 12}
ISSUE_DAY = 2            # day of the month for the routine issue (HDX dekadal files are out by then)
HIGH = ('Prepare', 'Act', 'Record flood')

def high(path):
    p = Path(path)
    if not p.exists(): return set()
    d = json.loads(p.read_text()).get('districts', {})
    return {pc for pc, v in d.items() if v.get('river') in HIGH or v.get('flash') == 'alert'}

old, new = sys.argv[1], sys.argv[2]
force = len(sys.argv) > 3 and sys.argv[3].lower() == 'true'
today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
routine = today.day == ISSUE_DAY and today.month in ISSUE_MONTHS
event = sorted(high(new) - high(old))
if event: print('Daad Watch event in', ', '.join(event), file=sys.stderr)
print('yes' if force or routine or event else 'no')
