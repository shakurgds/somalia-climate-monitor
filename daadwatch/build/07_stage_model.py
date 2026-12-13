"""Step 7 — pooled stage model (see src/daadwatch/stage_model.py for the design).
Train ≤ 2024 (last 180 days of that period = validation / conformal block),
test 2025 → today under three forcing settings. Issue today's forecast from the
82 NWP members and write out/stage_model.json."""
import json, sys, pathlib, time, datetime as dt
import numpy as np, torch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from daadwatch import stage_model as S
ROOT = pathlib.Path(__file__).resolve().parents[1]
G = json.load(open(ROOT / "data/glofas.json"))["stations"]; R = json.load(open(ROOT / "data/rain.json"))["rivers"]
A = json.load(open(ROOT / "data/swalim_archive.json"))["stations"]
KEYS = ["belet_weyne", "bulo_burti", "jowhar", "dollow", "luuq"]
rng = np.random.default_rng(3)
t0 = time.time()

frames = {k: S.build_station(G[k]["history"], R[G[k]["river"]], A[k]["stage"]) for k in KEYS}
# one scaler for all stations (pooled); stage scaled per station via its own mean/std would hide
# threshold meaning, so stage is scaled globally in metres.
Fall = np.concatenate([S.forcing_matrix(f["rain"], f["q"]) for f in frames.values()]); yall = np.concatenate([f["stage"] for f in frames.values()])
sc = S.Scaler(Fall, yall)
tr_X, tr_Y, tr_C, tr_cap, va_X, va_Y, va_C, va_cap = [], [], [], [], [], [], [], []
splits = {}
for sid, k in enumerate(KEYS):
    f = frames[k]; yrs = np.array([x[:4] for x in f["t"]])
    tr = np.where(yrs <= "2024")[0]; te = np.where(yrs >= "2025")[0]; va = tr[-180:]; tr = tr[:-180]
    pool = [365 * j for j in (-3, -2, -1, 1, 2, 3)]   # same calendar window, other years
    X, Y, C = S.make_samples(f, sc, tr, len(KEYS), sid, rng, dropout=0.5, years_pool=pool)
    Xv, Yv, Cv = S.make_samples(f, sc, va, len(KEYS), sid)
    cap = sc.y(A[k]["thresholds"]["bankfull"])
    tr_X.append(X); tr_Y.append(Y); tr_C.append(C); tr_cap.append(np.full(len(X), cap, np.float32))
    va_X.append(Xv); va_Y.append(Yv); va_C.append(Cv); va_cap.append(np.full(len(Xv), cap, np.float32))
    splits[k] = dict(sid=sid, te=te, va=va, n_train=len(X))
X, Y, C, CAP = map(np.concatenate, (tr_X, tr_Y, tr_C, tr_cap)); Xv, Yv, Cv, CAPv = map(np.concatenate, (va_X, va_Y, va_C, va_cap))
print("pooled train", X.shape, "val", Xv.shape, flush=True)
m, hist = S.train(X, Y, C, CAP, Xv, Yv, Cv, CAPv, X.shape[2], epochs=40)
print("trained", round(time.time() - t0), "s; best val", min(h[2] for h in hist), flush=True)
torch.save(m.state_dict(), ROOT / "out/stage_model_pooled.pt")

# conformal scales on the validation block (all stations pooled)
Pv = S.predict(m, Xv, Cv, sc)
obs_v = np.concatenate([np.array([frames[k]["stage"][i:i + S.LEAD] for i in splits[k]["va"] if i - S.HIST >= 0 and i + S.LEAD <= len(frames[k]["stage"])]) for k in KEYS])
# bias model on the validation block: median error per lead as a linear function of the 3-day change at issue
d3_v = np.concatenate([np.array([frames[k]["stage"][i - 1] - frames[k]["stage"][i - 4] for i in splits[k]["va"] if i - S.HIST >= 0 and i + S.LEAD <= len(frames[k]["stage"])]) for k in KEYS])
err_v = Pv[:, :, S.QS.index(0.5)] - obs_v
BIAS = np.array([np.linalg.lstsq(np.stack([np.ones_like(d3_v), d3_v], 1), err_v[:, L], rcond=None)[0] for L in range(S.LEAD)])   # (LEAD, 2)
def debias(P, d3): return P - (BIAS[:, 0] + BIAS[:, 1] * np.asarray(d3)[:, None])[:, :, None]
Pv = debias(Pv, d3_v)
scales = S.conformal_scales(Pv, obs_v); print("bias a,b per lead (first 5):", BIAS[:5].round(3).tolist()); print("conformal scales", scales.round(2))

res = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(), "run_id": dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%MZ"),
       "design": "pooled quantile LSTM, station embedding, catchment rain + antecedent sums, forcing dropout 0.5, censored at bankfull, trend-conditional bias correction and split-conformal bands fitted on a validation block",
       "conformal_scales": scales.round(3).tolist(), "bias_model": BIAS.round(4).tolist(), "n_train": int(len(X)), "n_val": int(len(Xv)), "train_seconds": round(time.time() - t0), "stations": {}}
for k in KEYS:
    f = frames[k]; sp = splits[k]; te = sp["te"]; thr = A[k]["thresholds"]
    issue = np.array([i for i in te if i - S.HIST >= 0 and i + S.LEAD <= len(f["stage"])])
    obs = np.array([f["stage"][i:i + S.LEAD] for i in issue])
    persist = np.repeat(f["stage"][issue - 1][:, None], S.LEAD, 1)
    # day-of-year climatology from training years
    yrs = np.array([x[:4] for x in f["t"]]); trmask = yrs <= "2024"
    clim_doy = {d: f["stage"][trmask & (f["doy"] == d)].mean() for d in range(1, 367)}
    clim = np.array([[clim_doy.get(f["doy"][i + l], f["stage"][trmask].mean()) if i + l < len(f["doy"]) else f["stage"][trmask].mean() for l in range(S.LEAD)] for i in issue])
    skill = {}
    for setting, kw in (("perfect", dict()), ("climatology_rain", dict(rng=np.random.default_rng(11), dropout=1.0, years_pool=[365 * j for j in (-3, -2, -1, 1, 2, 3)])), ("zero_rain", "zero")):
        if kw == "zero":
            Xt, Yt, Ct = S.make_samples(f, sc, te, len(KEYS), sp["sid"])
            # zero future rain columns (0..6 = points+mean) and antecedent (7..10) frozen; flow persisted
            Fz = Xt.copy(); Fz[:, S.HIST:, 0:7] = sc.f(np.zeros(12))[0:7]; Fz[:, S.HIST:, 7:12] = Xt[:, S.HIST - 1:S.HIST, 7:12]; Xt = Fz
        else:
            Xt, Yt, Ct = S.make_samples(f, sc, te, len(KEYS), sp["sid"], **kw)
        d3_t = np.array([f["stage"][i - 1] - f["stage"][i - 4] for i in issue])
        P = S.apply_scales(debias(S.predict(m, Xt, Ct, sc), d3_t), scales)
        skill[setting] = S.score(P, obs, persist, clim, issue, f["stage"], thr["moderate"])
    # recent hindcast check: lead-1/3 medians vs observed over the 30 most recent issue days whose
    # 3-day outcome is already known, so the window ends 3 days before the latest reading (it used
    # to end LEAD = 15 days before it, because make_samples needs a full 15-day window). The LSTM
    # is causal, so leads 1-3 only see the first three lead days of forcing; the frame is padded
    # past its end with zero rain / persisted flow, which those leads never read.
    n = len(f["stage"]); pad = S.LEAD; last_day = dt.date.fromisoformat(f["t"][-1])
    pad_doy = np.array([(last_day + dt.timedelta(k + 1)).timetuple().tm_yday for k in range(pad)])
    fp = dict(t=list(f["t"]) + [(last_day + dt.timedelta(k + 1)).isoformat() for k in range(pad)],
              rain=np.concatenate([f["rain"], np.zeros((pad, f["rain"].shape[1]))]), q=np.concatenate([f["q"], np.full(pad, f["q"][-1])]),
              season=np.concatenate([f["season"], np.stack([np.sin(2 * np.pi * pad_doy / 365.25), np.cos(2 * np.pi * pad_doy / 365.25)], 1)]),
              stage=np.concatenate([f["stage"], np.full(pad, f["stage"][-1])]))
    ir = np.arange(n - 2 - 30, n - 2)           # last issue day i = n-3: its lead-3 verifies on the latest reading
    Xr, Yr, Cr = S.make_samples(fp, sc, ir, len(KEYS), sp["sid"])
    Pr = debias(S.predict(m, Xr, Cr, sc), np.array([f["stage"][i - 1] - f["stage"][i - 4] for i in ir]))
    recent_check = dict(dates=[f["t"][i] for i in ir], valid=[f["t"][i + 2] for i in ir], obs_l1=[float(f["stage"][i]) for i in ir], med_l1=Pr[:, 0, S.QS.index(0.5)].round(2).tolist(), med_l3=Pr[:, 2, S.QS.index(0.5)].round(2).tolist(), obs_l3=[float(f["stage"][i + 2]) for i in ir])
    # ---- today's forecast from the ensembles
    pts = R[G[k]["river"]]; n = len(f["stage"]); last = dt.date.fromisoformat(f["t"][-1])
    fut = [(last + dt.timedelta(d + 1)).isoformat() for d in range(S.LEAD)]
    gf = G[k]["forecast"]; gmap = dict(zip(gf["time"], gf["median"]))
    qf = np.array([gmap.get(d) if gmap.get(d) is not None else f["q"][-1] for d in fut], float)
    doy = np.array([dt.date.fromisoformat(x).timetuple().tm_yday for x in fut]); s_fut = np.stack([np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)], 1)
    def mem(src, j):
        cols = []
        for p in src:
            mm = p["members"][j % len(p["members"])]; d = {a: (0.0 if b is None else b) for a, b in zip(p["time"], mm)}; cols.append([d.get(x, 0.0) for x in fut])
        return np.array(cols, float).T
    ec = [p["ens_ecmwf"] for p in pts]; gfs = [p["ens_gfs"] for p in pts]
    mats = [mem(ec, j) for j in range(len(ec[0]["members"]))] + [mem(gfs, j) for j in range(len(gfs[0]["members"]))]
    oh = np.zeros(len(KEYS)); oh[sp["sid"]] = 1
    Xf = []
    for M in mats:
        r = np.concatenate([f["rain"][n - S.HIST:n], M], 0); qq = np.concatenate([f["q"][n - S.HIST:n], qf])
        Fm = sc.f(S.forcing_matrix(r, qq)); s_ = np.concatenate([f["season"][n - S.HIST:n], s_fut], 0)
        yy = np.concatenate([sc.y(f["stage"][n - S.HIST:n]), np.zeros(S.LEAD)]); mask = np.concatenate([np.zeros(S.HIST), np.ones(S.LEAD)])
        Xf.append(np.concatenate([Fm, s_, np.tile(oh, (S.HIST + S.LEAD, 1)), yy[:, None], mask[:, None]], 1))
    Cf = np.full(len(Xf), sc.y(f["stage"][-1]), np.float32)
    d3_now = np.full(len(Xf), f["stage"][-1] - f["stage"][-4])
    samples = S.apply_scales(debias(S.predict(m, np.array(Xf, np.float32), Cf, sc), d3_now), scales)
    samples = np.minimum(samples, thr["bankfull"] + 0.3)   # censored record: nothing above the cap is learnable
    flat = samples.transpose(1, 0, 2).reshape(S.LEAD, -1)
    fc = {f"p{int(qv*100):02d}": np.quantile(flat, qv, axis=1).round(2).tolist() for qv in S.QS}
    ex = {lvl: S.exceedance(samples, thr[lvl]) for lvl in ("moderate", "high")}
    ex["at_cap"] = S.exceedance(samples, thr["bankfull"] - 0.05)
    res["stations"][k] = dict(skill=skill, fc=dict(time=fut, **fc), exceed=ex, thresholds=thr, n_test=int(len(issue)), recent_check=recent_check,
                              last=dict(date=f["t"][-1], stage=float(f["stage"][-1])), obs_recent=[(d, float(v)) for d, v in zip(f["t"][-60:], f["stage"][-60:])])
    sk = skill["climatology_rain"]; pf = skill["perfect"]
    rc = recent_check; print(f"   recent L1 bias {np.mean(np.array(rc['med_l1'])-np.array(rc['obs_l1'])):+.2f} m; last 5 obs/med L1: {list(zip(rc['obs_l1'][-5:], rc['med_l1'][-5:]))}; test bias L1/L5 {sk[0]['bias']:+.2f}/{sk[2]['bias']:+.2f}")
    print(f"{k:12s} test days {len(issue)} events {sk[0]['events']} | clim-rain NSE L3/5/7/10 {sk[1]['nse']:.2f}/{sk[2]['nse']:.2f}/{sk[3]['nse']:.2f}/{sk[4]['nse']:.2f} (persist {sk[1]['nse_persist']:.2f}/{sk[2]['nse_persist']:.2f}/{sk[3]['nse_persist']:.2f}/{sk[4]['nse_persist']:.2f}; clim {sk[2]['nse_clim']:.2f}) perfect L5 {pf[2]['nse']:.2f} | cover80 L5/10 {sk[2]['cover80']:.2f}/{sk[4]['cover80']:.2f} | hits L5 {sk[2]['hits']}/{sk[2]['events']} FA days {sk[2]['false_alarm_days']} | today {f['stage'][-1]} → p50 L7 {fc['p50'][6]} p90 {fc['p90'][6]} | P(mod 7d) {ex['moderate']['within'][6]} P(high 15d) {ex['high']['within'][14]}", flush=True)
json.dump(res, open(ROOT / "out/stage_model.json", "w"))
print("done", round(time.time() - t0), "s")
