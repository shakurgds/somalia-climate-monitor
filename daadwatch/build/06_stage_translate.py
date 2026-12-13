"""Translate flow forecasts into gauge metres using the SWALIM archive:
monotone (isotonic) rating stage = f(GloFAS flow) fitted on 2021–2026 matched days,
plus today's residual (observed − rating) decayed over lead. Also observed stage
trend and the Deyr-2023 peak for context."""
import json, pathlib, numpy as np, datetime as dt
from sklearn.isotonic import IsotonicRegression
ROOT = pathlib.Path(__file__).resolve().parents[1]
A = json.load(open(ROOT/'data/swalim_archive.json'))['stations']; F = json.load(open(ROOT/'out/forecast.json'))
G = json.load(open(ROOT/'data/glofas.json'))['stations']
TAU = 7.0
out = {}
for k, st in F['stations'].items():
    arch = A[k]['stage']; hist = G[k]['history']; qmap = dict(zip(hist['time'], hist['q']))
    days = [d for d in arch if d in qmap and qmap[d] is not None]
    x = np.array([qmap[d] for d in days]); y = np.array([arch[d] for d in days])
    iso = IsotonicRegression(out_of_bounds='clip').fit(x, y)
    yhat = iso.predict(x); r2 = 1 - ((y - yhat) ** 2).sum() / ((y - y.mean()) ** 2).sum(); rmse = float(np.sqrt(((y - yhat) ** 2).mean()))
    # split check: fit ≤2024, test 2025–26
    tr = np.array([d < '2025' for d in days]); 
    if tr.sum() > 300 and (~tr).sum() > 100:
        iso2 = IsotonicRegression(out_of_bounds='clip').fit(x[tr], y[tr]); yt = iso2.predict(x[~tr]); r2_oos = float(1 - ((y[~tr] - yt) ** 2).sum() / ((y[~tr] - y[~tr].mean()) ** 2).sum()); rmse_oos = float(np.sqrt(((y[~tr] - yt) ** 2).mean()))
    else: r2_oos = rmse_oos = None
    obs_days = sorted(arch); last = obs_days[-1]; s_last = arch[last]
    q_today = st['recent']['q'][-1]; resid = s_last - float(iso.predict([q_today])[0])
    fc = st['forecast']; stage_fc = {}
    for q in ('p10', 'p25', 'p50', 'p75', 'p90'):
        stage_fc[q] = [round(float(iso.predict([v])[0] + resid * np.exp(-(i + 1) / TAU)), 2) for i, v in enumerate(fc[q])]
    recent = [(d, arch[d]) for d in obs_days if d >= (dt.date.fromisoformat(last) - dt.timedelta(days=60)).isoformat()]
    prev5 = [arch[d] for d in obs_days[-6:]]; trend = round(prev5[-1] - prev5[0], 2)
    # same window last year and Deyr 2023 peak
    peak23 = max(((d, v) for d, v in arch.items() if '2023-10' <= d <= '2023-12-31'), key=lambda t: t[1], default=(None, None))
    thr = A[k]['thresholds']
    # days until first lead where p50 / p90 crosses moderate
    def first_cross(series, lvl): 
        for i, v in enumerate(series):
            if v >= lvl: return i + 1
        return None
    out[k] = dict(rating=dict(n=len(days), r2=round(float(r2), 3), rmse=round(rmse, 2), r2_oos=None if r2_oos is None else round(r2_oos, 3), rmse_oos=None if rmse_oos is None else round(rmse_oos, 2)),
                  observed=dict(last_date=last, last=s_last, trend5d=trend, recent=recent, peak_deyr2023=peak23),
                  stage_fc=dict(time=fc['time'], **stage_fc), resid_today=round(resid, 2),
                  cross=dict(moderate_p50=first_cross(stage_fc['p50'], thr['moderate']), moderate_p90=first_cross(stage_fc['p90'], thr['moderate']),
                             high_p50=first_cross(stage_fc['p50'], thr['high']), high_p90=first_cross(stage_fc['p90'], thr['high'])))
    print(f"{k:12s} rating n={len(days)} R2={r2:.2f} rmse={rmse:.2f} oosR2={r2_oos} | obs {last}={s_last} trend5d={trend:+.2f} resid={resid:+.2f} | stage p50 L1/7/15 = {stage_fc['p50'][0]}/{stage_fc['p50'][6]}/{stage_fc['p50'][14]} p90 L7={stage_fc['p90'][6]} | Deyr23 peak {peak23}")
json.dump(out, open(ROOT/'out/stage_fc.json', 'w'))
