# Daad Watch — Somalia flood intelligence (Juba & Shabelle)

A forecast-and-impact system built on FAO SWALIM data: it reads SWALIM's observed levels
and official thresholds, issues a calibrated short-range stage forecast (skilful at 5–10
days on the Shabelle, monitoring-only on the Juba), maps open water from each Sentinel-1
pass, and counts the women and girls, IDP sites and health facilities inside each observed
flood footprint, with a proposed action-trigger ladder.

Everything in the demo build of 23 Oct 2026 was produced from live sources on
that day. No synthetic data anywhere.

## Pipeline

| Step | Script | What it does | Live sources |
|---|---|---|---|
| 1 | `build/01_ingest.py` | SWALIM levels + thresholds; GloFAS v4 reanalysis (consolidated, 1997→) and 50-member forecast at each gauge's river cell; ERA5 rainfall at 12 upstream points; 16-day ECMWF (51) + GFS (31) ensembles | frrims.faoswalim.org, Open-Meteo |
| 2 | `build/05_swalim_archive.py` | Public daily stage archive since 2021 for all stations (FRRIMS `rivers/graph`) | frrims.faoswalim.org |
| 3 | `build/10_fabdem.py`, `build/08_swalim_geonode.py` | FABDEM tiles (byte-range from Bristol); SWALIM GeoNode layers: flood footprints, breakages, higher grounds, river channel | data.bris.ac.uk, spatial.faoswalim.org |
| 4 | `build/07_stage_model.py` | Pooled stage model, honest evaluation, today's forecast | — |
| 5 | `build/02b_sar.py`, `build/03_exposure.py` | Sentinel-1 open water; calibrated floodplain; exposure by footprint class | Planetary Computer, WorldPop, HDX |
| 6 | `build/09_app_data.py`, `build/04_dashboard.py` | One data bundle (`app/data/latest.json`, run_id) for the app and the briefing page | — |

Run everything: `PYTHONPATH=src python3 build/run_daily.py` (the scheduled daily job; log in `out/run_log.json`).
Step order in `run_daily.py` is fabdem → flash → ingest → …: the flash-flood step's few small
Open-Meteo requests go out before ingest's 30-year archive pulls use up the free-tier quota.
The archive ships the five flash catchments' ERA5 climatologies (`data/flash/era5_*.json`),
the last good `out/flash.json` (fallback: previous thresholds and rain, flagged "rain as of"
on the page) and `out/validation_deyr2023.json` (radar check against SWALIM's Deyr 2023
footprint, read by `09_app_data.py`), so a fresh workspace never has to refetch them.
Open-Meteo's free daily bucket (10k weighted calls) is counted per egress IP and shared
across all its endpoints; it refills continuously, so `ingest._get` retries a 429 up to
four times over ~8 min regardless of the (misleading) `Retry-After`. The 30-year ERA5
archive request is too heavy to pass once the bucket is empty, so `fetch_history_points`
falls back to NASA POWER (MERRA-2 corrected precipitation, same points and dates); the
stage model retrains on whichever history was used, and the page names it under
"Data vintages → rainfall_history" (added 3 Nov 2026, when the quota was exhausted by
the GloFAS pulls). HDX's file endpoint answers 202/empty to the project user-agent, so
the CCCM IDP-site download goes out with the library's standard identity.
GeoNode renames a layer whenever SWALIM re-uploads it (a hash suffix is added or dropped: `..._merge_of_historical0b4a617fc9d78` became `..._merge_of_historical0` in Dec 2026), so `08_swalim_geonode.py` resolves every layer name against WFS GetCapabilities (exact match, else the published name sharing the longest prefix) and keeps a layer's stale cache rather than aborting if a fetch still fails; it exits non-zero only when a layer has neither.
`bootstrap.sh` installs dependencies and the WorldPop grid on a fresh machine. The two
review reports that drove v2 are in `out/review_science.md` and `out/review_product.md`.
Requirements: Python 3.11+, `torch` (CPU is enough), `rasterio`, `scikit-image`,
`shapely`, `requests`, `openpyxl`, `matplotlib`.

## Model (v2, after independent scientific review on 23 Oct 2026)

`src/daadwatch/stage_model.py`, run by `build/07_stage_model.py`: one quantile LSTM pooled
across the five modelled SWALIM stations (station embedding), catchment rainfall features
(six upstream ERA5 points, their mean, 3/7/14/30-day antecedent sums) and GloFAS flow, 60-day
window, residual target, **forcing dropout** in training (half the samples see another year's
rain for the lead window, so the model cannot lean on perfect future rain), **censored pinball
loss at bankfull** (SWALIM readings never exceed the bankfull threshold), a trend-conditional
bias correction and **split-conformal band scaling** fitted on a validation block, and
exceedance probabilities from each member's quantile function with comonotone paths for
"within N days". Train ≤ 2024, test 2025–26.

Test skill is reported under three forcing settings; the page shows the honest one
(climatology-sampled future rain, i.e. no knowledge of future weather). NSE of the median vs
persistence at 5 / 7 / 10 days: Belet Weyne 0.92/0.88, 0.87/0.80, 0.79/0.68; Bulo Burti
0.95/0.93, 0.93/0.87, 0.88/0.76; Jowhar 0.88/0.87, 0.84/0.80, 0.78/0.69; Dollow and Luuq do
not beat persistence and are labelled "monitoring only". Band coverage at 5 days 0.72 (Belet
Weyne). Known weakness: a +0.1–0.3 m overshoot at 1–3 day leads during fast rises, shown on
the page as a 30-day hindcast check. The v1 numbers in earlier builds (0.99/0.97 …) were a
perfect-forcing upper bound for a GloFAS emulator and should not be quoted.

**Still the biggest gain available:** SWALIM's pre-2021 gauge record, and scoring on archived
GloFAS/ECMWF forecasts rather than climatology-sampled rain.

## Flood mapping and floodplain

Radar: VV < −15 dB (or Otsu if lower), VH < VV−5, drop of ≥3 dB against a same-orbit
dry-season reference, HAND ≤ 12 m and slope < 6°, objects ≥ 30 px. Against SWALIM's Deyr
2023 footprint one pass has ~0.99 precision and ~0.3 recall (open water only; flooded
vegetation is not detected). Floodplain: FABDEM v1.2 bare-earth tiles (fetched by byte-range
from Bristol by `build/10_fabdem.py`) minus the elevation of the nearest pixel of SWALIM's
river-channel polygon; the floodplain height is calibrated per town against SWALIM's
2013–2023 flood footprints (smallest h with recall ≥ 0.9, used only if precision ≥ 0.6 and the
plain lies above the river). Belet Weyne: ≤ 3.5 m floodplain, ≤ 1.8 m floods first. Bulo
Burti (incised) and Jowhar (plain below the river, perched channel) fall back to SWALIM's
observed footprints and breakage points. Severity is never a height slider: it is the
Gu 2024 footprint (moderate) and the Deyr 2023 footprint (record). The
deep-learning upgrade (TerraMind / Prithvi-EO fine-tuned on Sen1Floods11 +
FloodsNet + these scenes) is a drop-in at the classification step.

## Coverage (v2.1)

- **Riverine towns (12)**: Belet Weyne, Bulo Burti, Jalalaqsi, Mahaday, Jowhar, Balcad,
  Afgooye on the Shabelle; Dollow, Luuq, Bardheere, Jilib, Jamaame on the Juba
  (`src/daadwatch/towns.py`). Towns without a gauge take the nearest upstream gauge's
  forecast with a travel time estimated from the gauge archive (Belet Weyne → Bulo Burti
  5 d measured; others scaled by river distance and shown as estimates).
- **Season** (`build/11_season.py`): NOAA ONI and PSL DMI state, analogue Deyr seasons by
  ONI, Juba OND flow index from GloFAS at Dollow, exposure inside the Deyr 2023 footprint
  per town, links to ICPAC/GHACOF and IRI. A planning signal, not a forecast.
- **Flash floods** (`build/12_flash.py`): Baidoa, Garowe, Bossaso, Hargeisa, Gaalkacyo.
  Catchment = SWALIM BasinATLAS level 8; rainfall climatology (ERA5 1997→), last 72 h (IFS
  analysis), ECMWF+GFS 7-day ensembles; watch/alert on the catchment's 95th/99th percentile
  wet-day 1- and 3-day totals; hazard zone = SWALIM HEC-RAS extent where published, else an
  indicative wadi zone (FABDEM ≤ 2 m above SWALIM's wadi polygons within 1 km). Thresholds
  are climatological until an event list (SODMA/OCHA) allows event-based calibration.

## Deployment notes

- Schedule steps 1–4 daily after 06:00 EAT (ECMWF 00Z run available ~08:00 UTC;
  GloFAS by ~10:00 UTC). The SWALIM scrape appends to `data/swalim_history.jsonl`
  from day one, building the stage archive.
- Publish `out/flood_*.geojson`, floodplain tiers and the forecast table as
  hosted layers on gis.nbs.gov.so (`arcpy` publishing recipe in the SDS build
  notes applies).
- Trigger ladder (Watch / Prepare / Act / Record flood) is a proposal on P(moderate),
  P(high) and P(reaching the gauge cap); to be agreed with the AA working group, RH and
  GBV teams. Women-and-girls figures are MISP planning ratios on WorldPop 2020 until SDS
  2025 district values replace them.
- Built on SWALIM data; SWALIM issues the official flood warnings.

## Look back

`/daadwatch/lookback/` shows, for any day of 2025–26 at Belet Weyne, Bulo Burti and Jowhar, what the model forecast that morning and what the river then did. It reads `lookback/hindcast.json`, a one-off re-run made by `build/hindcast.py` (trained on data to 2024, past years' rain for the days ahead, no weather forecast). `build/lookback.py OUT.html` writes the page as one file; the daily build publishes it and adds it to the offline pack. Links open a given day: `/daadwatch/lookback/#belet_weyne/2026-10-18`. Arrow keys step a day.
