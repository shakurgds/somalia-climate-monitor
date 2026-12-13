"""Pull the public SWALIM daily stage archive (rivers/graph, seconds epoch) for all stations."""
import requests, json, datetime as dt, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
IDS = {'dollow':2,'luuq':1,'bardheere':17,'bualle':3,'belet_weyne':4,'deefow':79,'bulo_burti':5,'jowhar':6}
H={'X-Requested-With':'XMLHttpRequest','Referer':'https://frrims.faoswalim.org/rivers/levels','User-Agent':'daadwatch/0.1'}
def get(sid,s,e):
    j=requests.post("https://frrims.faoswalim.org/rivers/graph",data={'station_id':sid,'start_timestamp':s,'end_timestamp':e},headers=H,timeout=120).json()
    return j
out={}
for k,sid in IDS.items():
    j=get(sid,int(dt.datetime(2000,1,1).timestamp()),int(dt.datetime.now().timestamp()))
    rows={}
    for g in j['gaugeReadingList']:
        d=g['dateOfReadingStr']; iso=f"{d[6:10]}-{d[3:5]}-{d[0:2]}"
        try: rows[iso]=float(g['readingValue'])
        except: pass
    ind=j.get('indicator') or {}
    out[k]=dict(station_id=sid, stage=dict(sorted(rows.items())), thresholds=dict(moderate=float(ind.get('moderateRiskLevelVal') or 0),high=float(ind.get('highRiskLevelVal') or 0),bankfull=float(ind.get('bankFullVal') or 0)))
    ks=list(out[k]['stage']); print(f"{k:12s} n={len(ks)} {ks[0] if ks else None}..{ks[-1] if ks else None} max={max(out[k]['stage'].values()) if ks else None}")
json.dump(dict(fetched=dt.datetime.now(dt.timezone.utc).isoformat(),source='https://frrims.faoswalim.org/rivers/graph',stations=out),open(ROOT/'data/swalim_archive.json','w'))
