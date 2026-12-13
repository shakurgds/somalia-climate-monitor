"""Pooled stage model for the SWALIM gauges (v2, after the scientific review).

What changed from v1 and why
- ONE model for all modelled stations, with a station embedding (one-hot), so
  the six-year records are pooled (~6,000 samples instead of 1,200 each).
- Catchment forcing: the six upstream points are kept, plus their mean and
  3/7/14/30-day antecedent sums, so the network is handed the quantities a
  hydrologist would use rather than six noisy point series.
- Forcing dropout in training: for half the samples the 15 lead days of rain
  are replaced by rain from the same calendar window of another training year.
  The model therefore learns that the lead window is uncertain and cannot rely
  on perfect future rainfall (the v1 model had it at train AND test time).
- Censoring: SWALIM readings never exceed the bankfull threshold (the gauge
  record is capped), so pinball loss is zeroed where the observation sits at
  the cap and the prediction is at or above it. Probabilities are only issued
  for moderate and high; "bankfull" is reported as "at the cap".
- Honest evaluation: three forcing settings on the 2025–26 holdout —
  perfect (upper bound), climatology-sampled future rain (the operational
  proxy, reported on the page), and zero rain (the floor). Baselines:
  persistence and day-of-year climatology. Event-based hit/false-alarm counts.
- Split-conformal scaling of the quantile spread per lead, fitted on a
  validation block, so the 80 % band covers ~80 %.
- Exceedance: per member, the quantile function is interpolated to a CDF;
  "within L days" uses comonotone quantile paths (max over leads of each
  quantile path), not the max of marginal probabilities.
"""
import math, datetime as dt
import numpy as np, torch, torch.nn as nn

QS = [0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95]
HIST, LEAD = 60, 15
torch.manual_seed(3); np.random.seed(3)


# ----------------------------------------------------------------- features ---
def antecedent(rain_mean):
    out = []
    for w in (3, 7, 14, 30):
        k = np.ones(w); c = np.convolve(rain_mean, k, mode="full")[:len(rain_mean)]
        out.append(c)
    return np.stack(out, 1)


def build_station(st_hist, rain_pts, stage_dict, start_date="2021-01-01"):
    """Daily frame from the first stage reading: rain(6) + mean + antecedent(4),
    log GloFAS flow, season(2); target = stage (m)."""
    t = np.array(st_hist["time"]); q = np.array([np.nan if v is None else v for v in st_hist["q"]], float)
    rain = []
    for p in rain_pts:
        d = {a: (np.nan if b is None else b) for a, b in zip(p["era5"]["time"], p["era5"]["p"])}
        for a, b in zip(p["recent"]["time"], p["recent"]["p"]):
            if a in d and np.isnan(d[a]) and b is not None: d[a] = b
        col = np.array([d.get(x, np.nan) for x in t], float)
        m = np.isnan(col)
        if m.any():
            idx = np.where(~m, np.arange(len(col)), 0); np.maximum.accumulate(idx, out=idx); col[m] = col[idx][m]; col[np.isnan(col)] = 0
        rain.append(col)
    rain = np.stack(rain, 1)
    q = np.where(np.isnan(q), np.nanmean(q), q)
    stage = np.array([stage_dict.get(d, np.nan) for d in t]); ok = ~np.isnan(stage); first = int(np.argmax(ok))
    idx = np.where(ok, np.arange(len(stage)), 0); np.maximum.accumulate(idx, out=idx); stage = stage[idx]
    sl = slice(first, None)
    doy = np.array([dt.date.fromisoformat(x).timetuple().tm_yday for x in t])
    season = np.stack([np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)], 1)
    return dict(t=t[sl], rain=rain[sl], q=q[sl], season=season[sl], stage=stage[sl], doy=doy[sl])


def forcing_matrix(rain6, q):
    """rain6 (n,6), q (n,) → (n, 12): 6 points, mean, 4 antecedent sums, log flow."""
    rm = rain6.mean(1)
    return np.concatenate([rain6, rm[:, None], antecedent(rm), np.log1p(q)[:, None]], 1)


class Scaler:
    def __init__(self, F, y):
        self.fm, self.fs = F.mean(0), F.std(0) + 1e-6; self.ym, self.ys = y.mean(), y.std() + 1e-6
    def f(self, x): return (x - self.fm) / self.fs
    def y(self, v): return (v - self.ym) / self.ys
    def inv(self, z): return z * self.ys + self.ym


def make_samples(S, sc, idx, nstation, sid, rng=None, dropout=0.0, years_pool=None):
    """Window [i-HIST, i+LEAD). Future rain optionally replaced by rain from the
    same calendar window of another year (forcing dropout / climatology proxy)."""
    X, Y, C = [], [], []
    rain, q, season, y = S["rain"], S["q"], S["season"], S["stage"]
    oh = np.zeros(nstation); oh[sid] = 1
    for i in idx:
        if i - HIST < 0 or i + LEAD > len(y): continue
        r = rain[i - HIST:i + LEAD].copy(); qq = q[i - HIST:i + LEAD].copy()
        if rng is not None and dropout > 0 and rng.random() < dropout:
            j = rng.choice(years_pool)  # index of same doy in another year
            jj = i + j
            if 0 <= jj - 0 and jj + LEAD <= len(y) and jj != i:
                r[HIST:] = rain[jj:jj + LEAD]
            qq[HIST:] = qq[HIST - 1]       # GloFAS persisted: no future flow knowledge either
        F = sc.f(forcing_matrix(r, qq))
        s = season[i - HIST:i + LEAD]
        yy = sc.y(y[i - HIST:i + LEAD]).copy(); mask = np.zeros(HIST + LEAD); mask[HIST:] = 1; yy[HIST:] = 0
        X.append(np.concatenate([F, s, np.tile(oh, (HIST + LEAD, 1)), yy[:, None], mask[:, None]], 1))
        Y.append(sc.y(y[i:i + LEAD]) - sc.y(y[i - 1])); C.append(sc.y(y[i - 1]))
    return np.array(X, np.float32), np.array(Y, np.float32), np.array(C, np.float32)


# -------------------------------------------------------------------- model ---
class QLSTM(nn.Module):
    def __init__(self, nin, hidden=96, nq=len(QS)):
        super().__init__()
        self.lstm = nn.LSTM(nin, hidden, num_layers=2, batch_first=True, dropout=0.15)
        self.head = nn.Sequential(nn.Linear(hidden, hidden), nn.ReLU(), nn.Linear(hidden, nq))
    def forward(self, x):
        h, _ = self.lstm(x); out = self.head(h[:, HIST:, :])
        base = out[..., :1]; inc = torch.nn.functional.softplus(out[..., 1:])
        return torch.cat([base, base + torch.cumsum(inc, -1)], -1)


def pinball_censored(pred, y, last, cap):
    """pred: residual quantiles (B,L,nq); y residual target; last: scaled stage at
    issue; cap: scaled bankfull per sample. Loss is zero where the observation is
    at the cap (right-censored) and the prediction is at or above it."""
    q = torch.tensor(QS, dtype=pred.dtype, device=pred.device)
    e = y.unsqueeze(-1) - pred
    loss = torch.maximum(q * e, (q - 1) * e)
    obs_abs = (y + last[:, None]).unsqueeze(-1); pred_abs = pred + last[:, None, None]
    censored = (obs_abs >= cap[:, None, None] - 1e-6) & (pred_abs >= obs_abs)
    return torch.where(censored, torch.zeros_like(loss), loss).mean()


def train(X, Y, C, cap, Xv, Yv, Cv, capv, nin, epochs=40, lr=2e-3, bs=128):
    m = QLSTM(nin); opt = torch.optim.Adam(m.parameters(), lr=lr, weight_decay=1e-5)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    T = lambda a: torch.tensor(a)
    Xt, Yt, Ct, capt = T(X), T(Y), T(C), T(cap); Xvt, Yvt, Cvt, capvt = T(Xv), T(Yv), T(Cv), T(capv)
    best, best_state, hist = 9e9, None, []
    for ep in range(epochs):
        m.train(); perm = torch.randperm(len(Xt)); tl = 0
        for b in range(0, len(Xt), bs):
            ii = perm[b:b + bs]; opt.zero_grad()
            loss = pinball_censored(m(Xt[ii]), Yt[ii], Ct[ii], capt[ii]); loss.backward()
            nn.utils.clip_grad_norm_(m.parameters(), 1.0); opt.step(); tl += loss.item() * len(ii)
        sched.step(); m.eval()
        with torch.no_grad(): vl = pinball_censored(m(Xvt), Yvt, Cvt, capvt).item()
        hist.append((ep, round(tl / len(Xt), 4), round(vl, 4)))
        if vl < best: best, best_state = vl, {k: v.clone() for k, v in m.state_dict().items()}
    m.load_state_dict(best_state); m.eval(); return m, hist


def predict(m, X, C, sc):
    with torch.no_grad(): P = m(torch.tensor(X)).numpy()
    return sc.inv(P + C[:, None, None])         # absolute metres (n, LEAD, nq)


# --------------------------------------------------------------- calibration ---
def conformal_scales(P, obs):
    """Per-lead scale s_L so that 80 % of validation outcomes fall inside
    q50 ± s_L·(q90−q10)/2 of the issued band. Returns s_L (LEAD,)."""
    med = P[:, :, QS.index(0.5)]; half = (P[:, :, QS.index(0.9)] - P[:, :, QS.index(0.1)]) / 2 + 1e-6
    r = np.abs(obs - med) / half
    return np.quantile(r, 0.8, axis=0).clip(0.8, 6.0)


def apply_scales(P, s):
    med = P[:, :, QS.index(0.5):QS.index(0.5) + 1]
    return med + (P - med) * s[None, :, None]


# ----------------------------------------------------------------- scoring ---
def nse(sim, obs): return 1 - np.sum((sim - obs) ** 2) / np.sum((obs - obs.mean()) ** 2)


def events(series, thr, gap=3):
    """Runs of days ≥ thr separated by > gap days → list of (start, end) indices."""
    above = np.where(series >= thr)[0]; ev = []
    if len(above) == 0: return ev
    s = e = above[0]
    for i in above[1:]:
        if i - e > gap: ev.append((s, e)); s = i
        e = i
    ev.append((s, e)); return ev


def score(P, obs, persist, clim, issue, full_stage, thr_mod, lead_eval=(1, 3, 5, 7, 10, 15)):
    """Per-lead NSE vs persistence & climatology, coverage, and event-based
    POD/FAR for the moderate level (first crossing within ±2 days)."""
    med = P[:, :, QS.index(0.5)]; lo = P[:, :, QS.index(0.1)]; hi = P[:, :, QS.index(0.9)]
    out = []
    lo_i, hi_i = int(issue[0]), int(issue[-1]) + LEAD
    ev = [(a, b) for (a, b) in events(full_stage, thr_mod) if lo_i <= a <= hi_i]; n_ev = len(ev)
    for L in lead_eval:
        o, s, p, c = obs[:, L - 1], med[:, L - 1], persist[:, L - 1], clim[:, L - 1]
        # event detection: forecast says ≥thr by lead L for an issue day within 2 days before an event start
        pred_cross = s >= thr_mod
        hits = sum(1 for (a, b) in ev if any(pred_cross[k] for k in range(len(issue)) if 0 <= a - issue[k] <= L + 2 and a - issue[k] >= 0))
        # false alarms: predicted crossings whose target date is not within any event ±2 d
        fa_days = sum(1 for k in range(len(issue)) if pred_cross[k] and not any(a - 2 <= issue[k] + L - 1 <= b + 2 for (a, b) in ev))
        out.append(dict(lead=L, nse=round(float(nse(s, o)), 3), nse_persist=round(float(nse(p, o)), 3), nse_clim=round(float(nse(c, o)), 3),
                        mae=round(float(np.abs(s - o).mean()), 3), bias=round(float((s - o).mean()), 3), cover80=round(float(((o >= lo[:, L - 1]) & (o <= hi[:, L - 1])).mean()), 3),
                        events=n_ev, hits=int(hits), false_alarm_days=int(fa_days), n_days=int(len(o))))
    return out


# ---------------------------------------------------------------- exceedance ---
def exceedance(samples, thr):
    """samples: (members, LEAD, nq) absolute metres, quantiles ascending.
    per_lead: P(stage_L ≥ thr), exact from each member's quantile function;
    within:   P(any lead ≤ L ≥ thr) via comonotone quantile paths."""
    M, L, K = samples.shape; qs = np.array(QS)
    per_lead = np.zeros(L)
    for l in range(L):
        per_lead[l] = np.mean([1 - np.interp(thr, samples[m, l], qs, left=0.0, right=1.0) for m in range(M)])
    path_max = np.maximum.accumulate(samples, axis=1)
    within = np.array([np.mean([1 - np.interp(thr, path_max[m, l], qs, left=0.0, right=1.0) for m in range(M)]) for l in range(L)])
    within = np.maximum(within, per_lead)
    return dict(per_lead=per_lead.round(3).tolist(), within=np.maximum.accumulate(within).round(3).tolist())
