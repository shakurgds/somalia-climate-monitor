# Daad Watch — scientific review (hydrology / ML / EO)

Reviewer run: 23 Oct 2026, read-only against the repo snapshot. All numbers below were recomputed from `data/` and `out/` unless a file:line is cited.

## Verdict

The pipeline is well engineered and honest in places (persistence baseline, coverage reported, explicit "bands too narrow"), but the headline forecast is not yet a rainfall-driven flood model and the exposure tiers are not yet a floodplain. A read-only ablation of the stage LSTM shows that replacing the 15 future days of rain and GloFAS flow with climatology/persistence changes 5-day NSE at Belet Weyne by ≤0.01 and *improves* 15-day NSE from 0.17 to 0.56: the model is an autoregressive stage extrapolator whose "82-member" spread is cosmetic, which is also why the 80 % band covers 30–57 % beyond lead 5. The skill table is computed with perfect future forcing (ERA5 rain and GloFAS *reanalysis* for the lead days), on a test set with two independent moderate events at Belet Weyne, against a SWALIM archive that is censored at bankfull (no station ever records a value above its bankfull threshold; Belet Weyne sits at exactly 8.30 m for 29 consecutive days in Deyr 2023). The GloFAS flow model's exceedance probabilities are meaningless on the Shabelle (GloFAS reanalysis peaked at 617 m³/s in Deyr 2023 against an rp2 of 1,053). The Sentinel-1 mapper has 0.99 precision but 9 % recall for the flood class, mostly because of a −17 dB cap and single-pass vs season-composite comparison. The HAND proxy from a DSM is building/tree height in towns: all 50 Belet Weyne IDP sites that SWALIM mapped under water in 2023 sit at 7.5–8.9 m "above the river", and at Jowhar 98 % of the frame is ≤5 m. Usable as a monitoring front-end on SWALIM data after the P0 fixes; not yet usable for anticipatory-action triggers.

## P0 — must fix before operational use

**1. Evaluation uses future observed forcing (perfect-prog), and the model barely uses forcing at all.**
Evidence: `stage_lstm.py:73` feeds `rain[i-HIST:i+LEAD]` from the reanalysis for the lead days during *evaluation*; `07_stage_model.py:23,29` adds `log1p(q)` from GloFAS reanalysis as a feature and the test samples carry the reanalysis for days i…i+14. The forecast path instead uses ensemble rain + GloFAS forecast median (`07:38,49`). Ablation (same training seed, Belet Weyne / Jowhar, NSE at L5/L10/L15):
perfect 0.90/0.66/0.17 → GloFAS persisted 0.90/0.65/0.12 → rain = climatology 0.91/0.65/−0.04 → rain zeroed + GloFAS persisted 0.91/0.79/0.56. Jowhar: 0.90/0.74/0.56 → 0.90/0.71/0.51. Persistence is 0.88/0.68/0.48 at Belet Weyne; the model loses to persistence at leads 1–2 and 10–15 (`stage_model.json`).
Fix: (a) evaluate with the forcing you will have operationally — build a hindcast of the GloFAS 30-day forecast and ECMWF/GFS ensembles (Open-Meteo previous-runs API, or CDS GloFAS forecast archive) and score *that*; (b) until then, label the table "perfect-forcing upper bound"; (c) make the model use rainfall: use catchment-aggregated rain (area-mean over the Wabe Shebele / Genale-Dawa basins from CHIRPS or IMERG, not 6 point samples of a 0.25° blend), add 3/7/14-day antecedent sums as explicit features, and train with *noised* future forcing (replace lead-day rain with a random past ensemble member) so that the LSTM learns that the lead window is uncertain.
Expected effect: honest 5–7-day skill will drop to roughly persistence; genuine >7-day skill only appears once catchment rainfall carries signal.

**2. Stage target is censored at bankfull; P(bankfull) is therefore the probability of hitting the gauge cap.**
Evidence: in `swalim_archive.json` every station's maximum equals its bankfull threshold exactly (Belet Weyne max 8.3 = bankfull, 49 days at 8.3, 0 above; Bulo Burti 8.0, 37 days; Dollow 6.0, 21 days; Luuq 7.0; Bualle 12.0). Belet Weyne 12 Nov–10 Dec 2023 reads 8.30 every day. A pinball-loss model trained on this will never forecast above bankfull, and the "Extreme" trigger (`app.js:95`, P(bankfull in 15 d) ≥ 30 %) is testing an event the data cannot represent.
Fix: treat values ≥ bankfull as right-censored. Easiest: drop the `bankfull` exceedance product and define the top trigger on `high`; better: censored pinball loss (`loss = where(y_cens & pred>=cap, 0, pinball)`), and ask SWALIM for the uncapped readings (FRRIMS graph shows the plateau; the field sheets may not).
Expected effect: removes a false "0 % bankfull" on days when the river is already overbank; raises P(high) correctly.

**3. Flow-model exceedance probabilities and return periods on the Shabelle are unusable.**
Evidence: `forecast.json` thresholds at Belet Weyne rp2 = 1,052.8 m³/s, record 1,562 on 1998-09-03; GloFAS reanalysis maximum in Nov–Dec 2023 (the largest observed flood, stage capped at 8.3 m) is 617 m³/s. P(≥rp2 within 15 d) = 0.000 at all four Shabelle stations during an active Deyr. GloFAS does not route the Ethiopian abstractions, Ferfer swamps or breakages, so a Gumbel on its annual maxima (`stage_lstm.py:156`) has no relation to stage thresholds.
Fix: remove rp-based exceedance for the Shabelle from any product; keep the flow model as a *feature* (02's output or GloFAS forecast quantiles) feeding the stage model, and express all thresholds in SWALIM metres. On the Juba, GloFAS is more coherent (record 4,730 on 2023-11-22 at Dollow) but the rating in `06_stage_translate.py` has out-of-sample R² of 0.29 (Dollow), 0.17 (Luuq), 0.03 (Belet Weyne), −0.07 (Bulo Burti), −11,583 (Bardheere): `stage_fc.json` must not be surfaced (currently it is dead code — keep it that way).

**4. "Within L days" probabilities are not cumulative probabilities and the sample pooling is quantised.**
Evidence: `stage_lstm.py:214` and `07:57` use `np.maximum.accumulate(per_lead)` — that is max over leads of the *marginal* probability, a lower bound on P(any lead ≤ L exceeds). Per member, the 7 quantiles are treated as 7 equiprobable samples (`07:55`), so a single member's tail probability is quantised to {0, 1/7, 2/7, …}: a true P = 0.07 is reported as 0.143, P = 0.03 as 0. Averaging over 82 near-identical members (see P0-1) does not undo this.
Fix (short): per member, interpolate the quantile function to a CDF and evaluate it exactly; for the cumulative, use the comonotone-path approximation (quantile k across leads is one path):
```python
# samples: (members, LEAD, nq) in metres
path_max = np.maximum.accumulate(samples, axis=1)          # (m, LEAD, nq)
within   = (path_max >= thr).mean(axis=(0, 2))             # P(any lead ≤ L ≥ thr)
# marginal per lead, exact from quantile function:
F = lambda s: np.interp(thr, s, QS, left=0.0, right=1.0)   # s = sorted quantiles of one member/lead
per_lead = 1 - np.array([[F(samples[m, l]) for m in range(M)] for l in range(LEAD)]).mean(1)
```
Expected effect: `within` rises (it is currently ≤ the marginal maximum); small-probability triggers stop snapping to 0 or 14 %.

**5. HAND proxy is DSM height, not height above the channel; tiers are non-informative where it matters.**
Evidence: `sar.py:124–126`: HAND = Copernicus DSM − 5 km minimum filter. Against SWALIM's Deyr 2023 footprint (259.7 km² in the Belet Weyne frame): tier ≤5 m precision 0.54 / recall 0.24; ≤8 m 0.64 / 0.82; ≤10 m 0.60 / 0.99 — i.e. 36–46 % of every tier lies outside the largest flood on record. All 50 IDP sites flagged `d23` at Belet Weyne have `hand_m` 7.5–8.9 (median 8.1), none ≤5 m, 23 ≤8 m — the "first-to-flood" tier contains zero of the sites that flooded. At Jowhar the proxy collapses: 71.7 % of the frame ≤3 m, 98 % ≤5 m, so hand5 pop = 162,905 of 166,712 (`exposure_all.json`). FABDEM was never obtained (`08:46` — no `fabdem_*.tif` under `data/swalim_geonode/`).
Fix: (a) get a bare-earth DEM (FABDEM via the SWALIM WCS with `format=image/geotiff`, or MERIT-Hydro HAND directly); (b) compute HAND as elevation minus the elevation of the *nearest channel pixel*, using the mapped channel (`water_ref`) as the drainage mask rather than a windowed minimum:
```python
ch = water_ref & (dem < np.nanpercentile(dem[water_ref], 90))      # channel pixels
_, idx = ndi.distance_transform_edt(~ch, return_indices=True)
hand = dem - dem[idx[0], idx[1]]
```
(c) for point features, read the 100 m neighbourhood minimum of HAND, not the single 11 m pixel under a roof (`03:25–27`); (d) re-derive the tier heights empirically from the 2023 and 2024 footprints (choose h so that recall ≈ 0.9), rather than 5/8/10.
Expected effect: Jowhar tiers become usable; Belet Weyne IDP sites move into the right tier; "people ≤8 m" at Belet Weyne (32,470) will move closer to SWALIM's 2023 footprint population (31,057) with far fewer false inclusions.

## P1 — should fix

**6. Sentinel-1 recall (9 % flood / 12 % water) is a threshold choice, not a sensor limit.**
Evidence: inside the 2023 footprint on the 26 Nov scene, median VV is −12.4 dB (ref −9.3), only 20 % of footprint pixels are < −17 dB, but 48 % show a ≥3 dB drop. `sar.py:104` `thr = min(otsu, −17)` overrides Otsu downward. Re-running the rule on the saved dB rasters with the same HAND ≤10 gate: VV<−17 & drop3 → 48.6 km², recall 0.19; VV<−15 & drop3 → 80.3 km², precision 0.99, recall 0.31; drop ≥6 dB alone → 68.5 km², 0.99/0.26. The rest is flooded vegetation/urban (double bounce, brighter, not darker) and recession between the 12 Nov peak and the 26 Nov pass versus a season composite.
Fix: −15 dB cap or trust Otsu on the `change` population only; add a bright-change class (VV increase > 3 dB & HAND ≤ 3 m) for flooded vegetation; validate against a *same-date* reference (GFM archive or the Sentinel-1 scene closest to SWALIM's acquisition) and report both per-pass and season-max union; report precision excluding the permanent channel (`water_now` precision 0.98 is inflated by 6.3 km² of river that is trivially inside the footprint). Expected recall ≥0.3 per pass, ~0.5 for a season union, at ≥0.95 precision.

**7. Band calibration: apply split-conformal scaling per lead.**
Evidence: `cover80` at Belet Weyne 0.79/0.57/0.41/0.30 at L1/5/10/15; hindcast lead-5 median band width 0.50 m against a 0.30 m MAE and 1.58 m observed SD. Validation set is 180 days (`07:26`), adjacent to test.
Fix: on the validation residuals compute per-lead scale factors s_L so that 80 % of `(y − q50)/(q90 − q10)` falls in band, apply `q = q50 + s_L (q − q50)`; recompute coverage on test; re-fit s_L monthly from the rolling archive. Expected coverage 0.75–0.85 at all leads at the cost of wider, honest bands (≈2–3× at L10+).

**8. Event-based verification with n stated.**
Evidence: POD = 1.0 at Belet Weyne rests on 14–15 event-days that form 2 distinct events (May 2025, May 2026); Jowhar 34–45 event-days = 6 events, FAR 0.52–0.82 (`stage_model.json`); Dollow has 1 event-day and is shown with "0 % hits / 100 % false". Six years = ~12 seasons.
Fix: define events as runs ≥ moderate separated by >3 days; score first-crossing within ±2 days; print "n events" beside POD/FAR and hide cells with n < 5; add a seasonal-climatology baseline (same calendar day, 2021–24 mean) beside persistence, because persistence is the wrong baseline for a rising river.

**9. Forcing mismatch and off-by-one in the ensemble window.**
Evidence: ensemble `time` runs 2026-10-23…11-06 (`fetch_ensemble_rain`, `forecast_days=15`) while lead dates are 10-24…11-07 (`stage_lstm.py:175`); `d.get(x, 0.0)` at `:186` and `07:43` gives lead 15 zero rain for every member. Ensemble precipitation is on a different climatology from the training forcing: at the Genale headwaters the ERA5 (Open-Meteo "best_match", not ERA5-Land as the docstring says) 15-day climatological median for this window is 247 mm; ECMWF member median 150 mm, GFS 62 mm.
Fix: `forecast_days=16` and drop day 0; quantile-map each ensemble point to the ERA5 climatology (empirical CDF matching on the training years) before scaling; use one product family for training and forcing (e.g. IMERG for history, ECMWF for leads, with the mapping fitted on the overlap).

**10. `seamless_v4` history mixes reanalysis and forecast-initialised days.**
Evidence: history days 2026-10-16…23 equal the forecast `control` exactly (`glofas.json`): the last ~7 days are the forecast run, not reanalysis. Not leakage (it is what you have operationally) but the target/feature is a different product in its last week than in 1997–2025. Fix: fetch `models=consolidated_v4` for training history; use `seamless` only for the current state.

**11. Per-station LSTM on 1,221 samples is the wrong architecture for 6 years.**
Nearing et al. train one model across thousands of basins with static attributes; per-basin LSTMs on short records overfit and under-disperse (exactly what the tables show). Options in order of effort: (i) a single model over all 8 stations with a station embedding and the GloFAS forecast quantiles as inputs (≈10k samples); (ii) hybrid post-processing — quantile regression / EMOS of GloFAS forecast (and Google Flood Hub, which covers the Juba/Shabelle) onto SWALIM stage with 1–3-day stage lags, which is the standard "GloFAS MOS" approach and what 6 years can support; (iii) keep the LSTM for research. Benchmark against Flood Hub's 7-day virtual gauges before claiming to go "beyond" anything.

## P2 — nice to have

**12. Population resampling and point tests.** `pop_window` (exposure.py:34–41) conserves the window total, but bilinear resampling of counts smears population ~100 m across tier boundaries; test tiers on the native 100 m grid or use area-weighted resampling. Single-pixel `rowcol` tests for IDP/health points should use the 100 m buffer already used for `flooded`.

**13. MISP ratios.** 24 % WRA, 4 % pregnant, 15 % complicated, 11 % adolescent girls (`09:16`) are MISP calculator defaults applied to WorldPop 2020; label as planning figures and replace with SDS 2025 district age structure.

**14. Dead code.** `stage_fc.json` and the Shabelle rp-exceedances are produced daily but unused; delete or gate them. `README.md` still presents the GloFAS-target model as the headline.

## Dashboard / README claims that are over-stated

- "forecasts the next 15 days with a probabilistic deep-learning model driven by 82 weather-model members" — the ablation shows forcing is ignored; it is a stage-persistence extrapolator with a learned seasonal drift; beyond 7–9 days it is worse than persistence at Belet Weyne.
- "Forecast skill on 2025–26 (never used in training)" (`app.js:102`) — scored with perfect future rain and GloFAS reanalysis; 2 independent events at Belet Weyne, 1 event-day at Dollow.
- README skill table (0.99/0.97 … 0.80/0.43) — those are for an emulator of GloFAS reanalysis driven by the same ERA5 that drives GloFAS, with perfect future rain; not gauge skill.
- "P(bankfull within 15 d)" and the "Extreme" trigger — the archive never exceeds bankfull; the model cannot represent the event.
- "maps actual flooding from Sentinel-1 radar every pass" — 9 % of the 2023 footprint per pass; "conservative snapshot" in the About pane is fairer, but the map legend should say "open water detected", not "flooding".
- "Our water inside their footprint 98 %" — includes 6.3 km² of permanent channel; flood-class precision is 0.998, recall 0.09.
- "the tiers carry the exposure counts and match SWALIM's observed footprint" — 64 % precision at 82 % recall for the 8 m tier; non-informative at Jowhar (98 % of frame ≤5 m).
- "No synthetic data anywhere" is true, but the 82 "members" are 82 near-identical runs of the same model; present the ensemble spread only after P0-1/P1-7.
- "Anticipatory-action trigger template: P(≥5-yr flow within 7 d) ≥ 0.4 at Belet Weyne" — GloFAS 5-yr flow was not reached in Deyr 2023; this trigger would not have fired for the largest flood on record.

Order of work: P0-2 and P0-4 are a day each; P0-5 (bare-earth HAND) is the biggest gain for exposure numbers; P0-1/P1-11 (GloFAS post-processing with conformal bands, scored on forecast hindcasts) is the credible path to a 7-day product with the data you have.
