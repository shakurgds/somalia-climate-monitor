"""Probabilistic river-flow forecaster: LSTM with quantile (pinball) loss,
the same family as Google Flood Hub (Nearing et al., Nature 2024) but trained
here per river on the data the sandbox could reach.

Inputs per day  : rainfall at 6 upstream points (ERA5-Land) + the station's
                  own flow + day-of-year sin/cos.
Window          : 90 days of history, then 15 forecast days where the flow
                  is masked and rainfall comes from the NWP ensemble.
Outputs         : quantiles q05…q95 of the CHANGE in log(1+Q) relative to the
                  last observed day, for each of the 15 lead days (residual
                  target: lead-1 starts from persistence instead of the mean).
Target (today)  : GloFAS v4 reanalysis discharge at the river cell. In
                  deployment the target column becomes the SWALIM observed
                  stage archive — `target` is a parameter; nothing else
                  changes. Training on observed stage is what turns this from
                  a GloFAS emulator into something that beats GloFAS at the
                  gauge, which is exactly what Flood Hub showed.
Split           : time-ordered. train ≤2019, val 2020–22, test 2023–26
                  (includes the Deyr 2023 flood, the largest on record).
"""
import json, math, pathlib, datetime as dt
import numpy as np
import torch, torch.nn as nn

ROOT = pathlib.Path(__file__).resolve().parents[2]
QS = [0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95]
HIST, LEAD = 90, 15
torch.manual_seed(7); np.random.seed(7)


# ------------------------------------------------------------ data -------
def build_frame(station, rain_pts):
    """Align station flow with upstream rainfall on a daily index."""
    t = np.array(station["history"]["time"])
    q = np.array([np.nan if v is None else v for v in station["history"]["q"]], float)
    rain = []
    for p in rain_pts:
        tt = p["era5"]["time"]; pp = p["era5"]["p"]
        d = {a: (np.nan if b is None else b) for a, b in zip(tt, pp)}
        # fill the ERA5-Land lag (~5 d) with the IFS analysis days
        for a, b in zip(p["recent"]["time"], p["recent"]["p"]):
            if a in d and np.isnan(d[a]) and b is not None:
                d[a] = b
        rain.append(np.array([d.get(x, np.nan) for x in t], float))
    rain = np.stack(rain, 1)
    ok = ~np.isnan(q) & ~np.isnan(rain).any(1)
    # forward-fill tiny gaps
    for j in range(rain.shape[1]):
        col = rain[:, j]; m = np.isnan(col)
        if m.any():
            idx = np.where(~m, np.arange(len(col)), 0); np.maximum.accumulate(idx, out=idx); col[m] = col[idx][m]
    q = np.where(np.isnan(q), np.nanmean(q), q)
    doy = np.array([dt.date.fromisoformat(x).timetuple().tm_yday for x in t])
    season = np.stack([np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)], 1)
    return t, q, rain, season


class Scaler:
    def __init__(self, rain, q):
        self.rm, self.rs = rain.mean(0), rain.std(0) + 1e-6
        lq = np.log1p(q); self.qm, self.qs = lq.mean(), lq.std() + 1e-6
    def r(self, x): return (x - self.rm) / self.rs
    def q(self, x): return (np.log1p(x) - self.qm) / self.qs
    def inv(self, z): return np.expm1(z * self.qs + self.qm)


def make_samples(q, rain, season, sc, idx):
    """One sample per issue day i in idx: window [i-HIST, i+LEAD)."""
    X, Y = [], []
    nr = rain.shape[1]
    for i in idx:
        if i - HIST < 0 or i + LEAD > len(q): continue
        r = sc.r(rain[i - HIST:i + LEAD])
        s = season[i - HIST:i + LEAD]
        qq = sc.q(q[i - HIST:i + LEAD]).copy()
        mask = np.zeros(HIST + LEAD); mask[HIST:] = 1
        qq[HIST:] = 0.0
        X.append(np.concatenate([r, s, qq[:, None], mask[:, None]], 1))
        Y.append(sc.q(q[i:i + LEAD]) - sc.q(q[i - 1]))
    return np.array(X, np.float32), np.array(Y, np.float32)


# ------------------------------------------------------------ model ------
class QLSTM(nn.Module):
    def __init__(self, nin, hidden=64, nq=len(QS)):
        super().__init__()
        self.lstm = nn.LSTM(nin, hidden, num_layers=2, batch_first=True, dropout=0.1)
        self.head = nn.Sequential(nn.Linear(hidden, hidden), nn.ReLU(), nn.Linear(hidden, nq))
    def forward(self, x):
        h, _ = self.lstm(x)
        out = self.head(h[:, HIST:, :])          # (B, LEAD, nq)
        # enforce monotone quantiles
        base = out[..., :1]
        inc = torch.nn.functional.softplus(out[..., 1:])
        return torch.cat([base, base + torch.cumsum(inc, -1)], -1)


def pinball(pred, y):
    q = torch.tensor(QS, dtype=pred.dtype, device=pred.device)
    e = y.unsqueeze(-1) - pred
    return torch.maximum(q * e, (q - 1) * e).mean()


def train(X, Y, Xv, Yv, nin, epochs=40, lr=2e-3, bs=256):
    m = QLSTM(nin)
    opt = torch.optim.Adam(m.parameters(), lr=lr)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    Xt, Yt = torch.tensor(X), torch.tensor(Y); Xvt, Yvt = torch.tensor(Xv), torch.tensor(Yv)
    best, best_state, hist = 9e9, None, []
    for ep in range(epochs):
        m.train(); perm = torch.randperm(len(Xt)); tl = 0
        for b in range(0, len(Xt), bs):
            ii = perm[b:b + bs]
            opt.zero_grad(); loss = pinball(m(Xt[ii]), Yt[ii]); loss.backward()
            nn.utils.clip_grad_norm_(m.parameters(), 1.0); opt.step(); tl += loss.item() * len(ii)
        sched.step()
        m.eval()
        with torch.no_grad(): vl = pinball(m(Xvt), Yvt).item()
        hist.append((ep, tl / len(Xt), vl))
        if vl < best: best, best_state = vl, {k: v.clone() for k, v in m.state_dict().items()}
    m.load_state_dict(best_state); m.eval()
    return m, hist


# ------------------------------------------------------------ skill ------
def nse(sim, obs): return 1 - np.sum((sim - obs) ** 2) / np.sum((obs - obs.mean()) ** 2)
def kge(sim, obs):
    r = np.corrcoef(sim, obs)[0, 1]; a = sim.std() / obs.std(); b = sim.mean() / obs.mean()
    return 1 - math.sqrt((r - 1) ** 2 + (a - 1) ** 2 + (b - 1) ** 2)


def evaluate(m, X, Y, q_full, idx, sc, thresholds):
    """Per-lead skill of the median vs persistence & climatology, band coverage,
    and exceedance hit / false-alarm rates at the 2-yr flow."""
    with torch.no_grad():
        P = m(torch.tensor(X)).numpy()
    issue = np.array([i for i in idx if i - HIST >= 0 and i + LEAD <= len(q_full)])
    last = sc.q(q_full[issue - 1])[:, None]
    med = sc.inv(P[:, :, QS.index(0.5)] + last); lo = sc.inv(P[:, :, QS.index(0.1)] + last); hi = sc.inv(P[:, :, QS.index(0.9)] + last)
    obs = sc.inv(Y + last)
    pers = np.repeat(q_full[issue - 1][:, None], LEAD, 1)
    out = []
    thr = thresholds["rp2"]
    for L in range(LEAD):
        o, s, p, l, h = obs[:, L], med[:, L], pers[:, L], lo[:, L], hi[:, L]
        ev = o >= thr; pr = s >= thr
        hits = (ev & pr).sum(); miss = (ev & ~pr).sum(); fa = (~ev & pr).sum()
        out.append(dict(lead=L + 1, nse_lstm=round(float(nse(s, o)), 3), nse_persist=round(float(nse(p, o)), 3),
                        kge_lstm=round(float(kge(s, o)), 3), kge_persist=round(float(kge(p, o)), 3),
                        cover80=round(float(((o >= l) & (o <= h)).mean()), 3),
                        pod=round(float(hits / max(hits + miss, 1)), 3), far=round(float(fa / max(hits + fa, 1)), 3),
                        n_events=int(ev.sum())))
    return out, dict(med=med, lo=lo, hi=hi, obs=obs, issue=issue)


def return_periods(t, q):
    """Gumbel fit to annual maxima of the reanalysis → 2, 5, 10, 20-yr flows."""
    years = np.array([int(x[:4]) for x in t])
    am = np.array([q[years == y].max() for y in np.unique(years) if (years == y).sum() > 300])
    mu, sig = am.mean(), am.std(ddof=1)
    beta = sig * math.sqrt(6) / math.pi; loc = mu - 0.5772 * beta
    rp = {f"rp{T}": round(float(loc - beta * math.log(-math.log(1 - 1 / T))), 1) for T in (2, 5, 10, 20)}
    rp["annual_max_mean"] = round(float(mu), 1); rp["n_years"] = int(len(am))
    rp["record_max"] = round(float(q.max()), 1); rp["record_max_date"] = t[int(q.argmax())]
    return rp


# ------------------------------------------------------------ forecast ---
def forecast_today(m, q, rain, season, sc, t, rain_pts, n_members=82):
    """Run the model for every NWP member (ECMWF 51 + GFS 31) and pool."""
    i = len(q)                              # issue = tomorrow's first lead
    r_hist = rain[i - HIST:i]
    s_hist = season[i - HIST:i]
    last = dt.date.fromisoformat(t[-1])
    fut_dates = [(last + dt.timedelta(d + 1)).isoformat() for d in range(LEAD)]
    doy = np.array([dt.date.fromisoformat(x).timetuple().tm_yday for x in fut_dates])
    s_fut = np.stack([np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)], 1)
    # ensemble members: each member = vector over the 6 points for 15 days
    ec = [p["ens_ecmwf"] for p in rain_pts]; gf = [p["ens_gfs"] for p in rain_pts]
    def member_matrix(src, k):
        cols = []
        for p in src:
            mem = p["members"][k % len(p["members"])]
            tt = p["time"]
            d = {a: (0.0 if b is None else b) for a, b in zip(tt, mem)}
            cols.append([d.get(x, 0.0) for x in fut_dates])
        return np.array(cols, float).T
    mats = [member_matrix(ec, k) for k in range(len(ec[0]["members"]))] + \
           [member_matrix(gf, k) for k in range(len(gf[0]["members"]))]
    X = []
    for M in mats:
        r = sc.r(np.concatenate([r_hist, M], 0)); s = np.concatenate([s_hist, s_fut], 0)
        qq = np.concatenate([sc.q(q[i - HIST:i]), np.zeros(LEAD)]); mask = np.concatenate([np.zeros(HIST), np.ones(LEAD)])
        X.append(np.concatenate([r, s, qq[:, None], mask[:, None]], 1))
    with torch.no_grad():
        P = m(torch.tensor(np.array(X, np.float32))).numpy()      # (members, LEAD, nq)
    # pool: sample from each member's quantile function, then take pooled quantiles
    samples = sc.inv(P + sc.q(q[i - 1])).reshape(-1, LEAD, len(QS))
    flat = samples.transpose(1, 0, 2).reshape(LEAD, -1)
    pooled = {f"p{int(qv*100):02d}": np.quantile(flat, qv, axis=1).round(1).tolist()
              for qv in (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)}
    pooled["time"] = fut_dates
    pooled["rain_members"] = [m_.sum(0).round(1).tolist() for m_ in mats]   # total upstream rain per member per lead (sum of 6 pts)
    return pooled, samples


def exceedance_probs(samples, thresholds):
    """P(flow ≥ threshold) at any lead ≤ L, from the pooled member × quantile samples."""
    flat = samples.transpose(1, 0, 2).reshape(LEAD, -1)
    out = {}
    for k in ("rp2", "rp5", "rp10", "rp20"):
        thr = thresholds[k]
        per_lead = (flat >= thr).mean(1)
        cum = np.maximum.accumulate(per_lead)
        out[k] = dict(per_lead=per_lead.round(3).tolist(), within=cum.round(3).tolist())
    return out
