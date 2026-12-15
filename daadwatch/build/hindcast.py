"""Hindcast of the 2025-26 test period (never seen in training): what Daad Watch would have
said each day, without knowing the future weather. Same model and training as step 7
(train <= 2024); future rain is drawn from the same calendar window of PAST years only,
GloFAS flow is held at its issue-day value. Writes out/hindcast.json. Not part of the daily run."""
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

# ---------------------------------------------------------------- hindcast ---
NM = 30   # rain members per issue day
PAST = [-365 * j for j in (1, 2, 3, 4, 5)]
out = {"generated": dt.datetime.now(dt.timezone.utc).isoformat(), "members": NM,
       "rain": "same calendar window of a past year (no weather forecast)", "stations": {}}
for k in ["belet_weyne", "bulo_burti", "jowhar"]:
    f = frames[k]; sp = splits[k]; thr = A[k]["thresholds"]
    issue = np.array([i for i in sp["te"] if i - S.HIST >= 0 and i + S.LEAD <= len(f["stage"])])
    d3 = np.array([f["stage"][i - 1] - f["stage"][i - 4] for i in issue])
    mem = []
    for j in range(NM):
        Xt, Yt, Ct = S.make_samples(f, sc, issue, len(KEYS), sp["sid"], rng=np.random.default_rng(100 + j), dropout=1.0, years_pool=PAST)
        P = S.apply_scales(debias(S.predict(m, Xt, Ct, sc), d3), scales)
        mem.append(np.minimum(P, thr["bankfull"] + 0.3))
    mem = np.stack(mem, 1)   # (issue, members, LEAD, nq)
    rows = []
    for n_, i in enumerate(issue):
        em = S.exceedance(mem[n_], thr["moderate"]); eh = S.exceedance(mem[n_], thr["high"])
        flat = mem[n_].transpose(1, 0, 2).reshape(S.LEAD, -1)
        rows.append(dict(issue=f["t"][i], last_obs=float(f["stage"][i - 1]),
                         pm7=em["within"][6], ph7=eh["within"][6], ph15=eh["within"][14],
                         p50=np.quantile(flat, 0.5, axis=1).round(2).tolist(),
                         p10=np.quantile(flat, 0.1, axis=1).round(2).tolist(),
                         p90=np.quantile(flat, 0.9, axis=1).round(2).tolist()))
    out["stations"][k] = dict(thresholds=thr, obs=[[d, float(v)] for d, v in zip(f["t"], f["stage"]) if d >= "2025-01-01"], days=rows)
    print(k, len(rows), "issue days", flush=True)
json.dump(out, open(ROOT / "out/hindcast.json", "w"))
print("done", round(time.time() - t0), "s")
