# Deploying the Daad Watch app

The app is a static site: `index.html`, `app.js`, `style.css`, `leaflet.js`, `leaflet.css`
and the `data/` folder (`latest.json` + `tiers_<town>.png`). No server code, no database,
no API keys. Basemaps come from Esri (World Topo / Imagery) and OpenStreetMap.

## Host it
Any static web host works:
- **IIS or nginx on the gis.nbs.gov.so server**: copy the `app/` folder to a web root
  (e.g. `https://gis.nbs.gov.so/daadwatch/`). Serve `.json` and `.png` with their normal
  MIME types; nothing else to configure.
- **GitHub Pages / Netlify / S3 + CloudFront**: upload the folder as-is.
- **Local test**: `cd app && python3 -m http.server 8080` → http://localhost:8080

## Keep it current
The daily run (`build/run_daily.py`) rewrites `app/data/latest.json` and the three
`tiers_*.png`. Copy those four files to the host each day (rsync, a GitHub Actions
step, or an `arcpy`-free scheduled copy on the SNBS server). Nothing else changes
between days.

## Embed in the SNBS portal
The app can be embedded in an ArcGIS Hub / Experience Builder page with an embed
widget pointing at its URL, or linked from the SDS dashboards.

## Data contract (`data/latest.json`)
`generated`, `stations[]` (key, name, river, lat, lon, level, stage, thr, obs, model{fc, exceed, skill}),
`towns{}` (bbox, tiers, idp, hf, bins, flood GeoJSON, sites, facs, breakages, deyr2023, gu2024, higher_grounds, scene),
`districts[]`, `validation`, `ratio`, `adm2` (OCHA COD districts, simplified).
