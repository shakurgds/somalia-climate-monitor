# Somalia climate risk tools

Two tools for climate and flood early warning in Somalia, built only from open data and run by GitHub Actions. No server and no API keys.

| Tool | What it is | Updated | Page |
|---|---|---|---|
| **Climate risk monitor** (`monitor/`) | District map and action list: rain (CHIRPS SPI), vegetation (VCI), satellite flood water (FloodScan), displacement (IOM DTM), Daad Watch river triggers, insecurity (ACLED), IPC phase, JRC flood hazard x WorldPop. One action stage per district and the women and births in the affected area. | Monthly in Gu and Deyr, once in each dry season, and the same day Daad Watch puts a new district at Prepare or higher | `/monitor/` |
| **Daad Watch** (`daadwatch/`) | Juba and Shabelle river stage forecast (quantile LSTM on FAO SWALIM gauges), Sentinel-1 radar flood maps, exposure in 12 river towns, flash-flood watch in 5 towns | Daily, 12:40 EAT | `/daadwatch/` (briefing), `/daadwatch/app/` (map), `/daadwatch/lookback/` (any past day of 2025–26: what the model said, and what the river did) |

Live site: https://shakurgds.github.io/somalia-climate-monitor/

## How it runs

`.github/workflows/build.yml`, every day at 09:40 UTC (12:40 EAT):

1. Installs Python 3.12, CPU PyTorch and `requirements.txt`.
2. Restores yesterday's Daad Watch working data from the Actions cache (WorldPop grid, FABDEM tiles, SWALIM layers, last good outputs).
3. Builds Daad Watch: `daadwatch/build/run_daily.py`. A step that fails is logged in `daadwatch/out/run_log.json` and the page is built from that step's last good output; the run shows a warning.
4. Copies Daad Watch's trigger level per district into `monitor/inputs/daadwatch.json`.
5. Decides whether the monitor is due (`scripts/monitor_due.py`) and, if so, downloads the newest HDX files and rebuilds `monitor/climate-risk-monitor.html`, `map.png` and the CSVs.
6. Commits the monitor outputs, assembles the site and deploys it to GitHub Pages.

Run it by hand: **Actions → Build and publish → Run workflow**. Tick "Rebuild the climate risk monitor too" for an extra monitor issue.

## Run locally

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cd daadwatch && bash bootstrap.sh && PYTHONPATH=src python build/run_daily.py && cd ..   # 20-40 min
python monitor/daadwatch_bundle.py daadwatch/app/data/latest.json
python monitor/monitor.py              # add --offline to reuse monitor/inputs/ without downloading
```

Outputs: `daadwatch/out/daadwatch.html` (one self-contained page), `daadwatch/app/` (static map app), `monitor/climate-risk-monitor.html` (one self-contained page). Each HTML file opens in any browser with no login; only the map tiles and fonts need the internet.

## Seeding the river-flow history (once)

Daad Watch needs 30 years of GloFAS river flow and upstream rainfall. GitHub's shared runners are refused by Open-Meteo's per-address limit on that large first download, so it is done once from an ordinary computer and committed to `daadwatch/seed/history/`. The daily build reads the seed and then fetches only the last 120 days.

```
git clone https://github.com/shakurgds/somalia-climate-monitor
cd somalia-climate-monitor/daadwatch
pip install requests
python build/seed_history.py
cd ..
git add daadwatch/seed
git commit -m "Seed river-flow and rainfall history"
git push
```

The script takes 10 to 30 minutes and can be run again if it stops. Then start **Build and publish** from the Actions tab, or wait for the next daily run.

## Moving it to other hosting

Both tools are static pages. To host on SharePoint or an organisation web server, copy the published files (`monitor/climate-risk-monitor.html`, `daadwatch/out/daadwatch.html` and the `daadwatch/app/` folder) after each run, or point the server at this repository's Pages output. The schedule can move to any machine with Python 3.11+ and a daily cron job running the commands above. `daadwatch/app/DEPLOY.md` has notes for IIS or nginx on gis.nbs.gov.so.

## Data hosts the runs need

data.humdata.org, data.worldpop.org, jeodpp.jrc.ec.europa.eu (flood hazard, only for `monitor/hazard_exposure.py`), frrims.faoswalim.org, spatial.faoswalim.org, Open-Meteo (api, archive-api, ensemble-api, flood-api), planetarycomputer.microsoft.com, data.bris.ac.uk, power.larc.nasa.gov, psl.noaa.gov, www.cpc.ncep.noaa.gov, www.gdacs.org.

Open-Meteo's free quota is counted per IP address. GitHub's runners share addresses, so on a busy day the 30-year rainfall archive can be refused; Daad Watch then falls back to NASA POWER rainfall and says so on the page under "Data vintages".

## Method notes

- Monitor rules, thresholds and changes by version: `monitor/CHANGES.md` and the top of `monitor/monitor.py`.
- Daad Watch model, skill scores and limits: `daadwatch/README.md`; the reviews that shaped v2 are in `daadwatch/out/review_*.md`.
- Daad Watch issues forecasts, not warnings. FAO SWALIM issues the official flood warnings for Somalia.
- The names and boundaries on these maps do not imply any position on legal status or borders.
