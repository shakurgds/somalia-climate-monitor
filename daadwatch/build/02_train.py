"""Step 2 — train one quantile-LSTM per river, score it on the 2023–26 holdout,
issue today's 15-day forecast for every station from 82 NWP members."""
import json, sys, pathlib, time
import numpy as np, torch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from daadwatch import stage_lstm as S
ROOT = pathlib.Path(__file__).resolve().parents[1]
G = json.load(open(ROOT / "data/glofas.json")); R = json.load(open(ROOT / "data/rain.json"))
ENTRY = {"Shabelle": "belet_weyne", "Jubba": "dollow"}
results = {"stations": {}, "models": {}}
models = {}
for river, entry in ENTRY.items():
    st = G["stations"][entry]; pts = R["rivers"][river]
    t, q, rain, season = S.build_frame(st, pts)
    yrs = np.array([int(x[:4]) for x in t])
    sc = S.Scaler(rain[yrs <= 2019], q[yrs <= 2019])
    tr = np.where(yrs <= 2019)[0]; va = np.where((yrs >= 2020) & (yrs <= 2022))[0]; te = np.where(yrs >= 2023)[0]
    X, Y = S.make_samples(q, rain, season, sc, tr); Xv, Yv = S.make_samples(q, rain, season, sc, va); Xt, Yt = S.make_samples(q, rain, season, sc, te)
    t0 = time.time(); m, hist = S.train(X, Y, Xv, Yv, X.shape[2], epochs=25)
    thr = S.return_periods(t, q)
    skill, _ = S.evaluate(m, Xt, Yt, q, te, sc, thr)
    results["models"][river] = dict(entry_station=entry, n_train=len(X), n_val=len(Xv), n_test=len(Xt),
                                     train_years="1997–2019", val_years="2020–2022", test_years="2023–2026",
                                     train_seconds=round(time.time() - t0), loss_curve=[(e, round(a, 4), round(b, 4)) for e, a, b in hist],
                                     skill=skill, features=["ERA5-Land rain × 6 upstream pts", "own flow (GloFAS v4 reanalysis)", "season sin/cos", "lead mask"],
                                     hidden=64, layers=2, quantiles=S.QS, lead_days=S.LEAD, history_days=S.HIST)
    models[river] = (m, sc)
    print(river, "trained", round(time.time() - t0), "s; lead-5 NSE lstm/persist", skill[4]["nse_lstm"], skill[4]["nse_persist"], " lead-10", skill[9]["nse_lstm"], skill[9]["nse_persist"])
    torch.save(m.state_dict(), ROOT / f"out/lstm_{river}.pt")
for key, st in G["stations"].items():
    river = st["river"]; m, sc = models[river]; pts = R["rivers"][river]
    t, q, rain, season = S.build_frame(st, pts)
    thr = S.return_periods(t, q)
    fc, samples = S.forecast_today(m, q, rain, season, sc, t, pts)
    ex = S.exceedance_probs(samples, thr)
    # hindcast on the test window for the chart (median & band, lead 5)
    results["stations"][key] = dict(river=river, name=st["frrims"], lat=st["lat"], lon=st["lon"], cell=[st["cell_lat"], st["cell_lon"]],
                                    thresholds=thr, forecast=fc, exceedance=ex, swalim=st["swalim"],
                                    recent=dict(time=t[-60:].tolist(), q=q[-60:].round(1).tolist()),
                                    glofas_fc=st["forecast"])
    print(f"{key:12s} last Q={q[-1]:.0f}  p50 lead1..15 = {[round(x) for x in fc['p50'][::2]]}  P(>=rp2 within 15d)={ex['rp2']['within'][-1]}  rp2={thr['rp2']} rp5={thr['rp5']} record={thr['record_max']} on {thr['record_max_date']}")
json.dump(results, open(ROOT / "out/forecast.json", "w"))
