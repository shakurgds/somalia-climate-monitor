"""Data-source registry for the deployed system.

Every entry is something the production ingest layer reads on a schedule.
`role` says which model consumes it. `latency` is typical time from
observation to availability. Nothing here is fetched by the demo build —
the sandbox has no route to these services — but the registry is what the
ingest scheduler is generated from.
"""

SOURCES = [
    # ---- River observations ------------------------------------------------
    dict(id="swalim_gauges", name="FAO SWALIM river gauges (Juba & Shabelle)",
         provider="FAO SWALIM", kind="in-situ", variable="river stage (m)",
         resolution="13 stations, daily (sub-daily at key sites)", latency="same day",
         access="Flood Early Warning Tool / SWALIM data request", role="stage_lstm target; assimilation",
         url="https://frrims.faoswalim.org", status="have account"),
    dict(id="swalim_archive", name="FAO SWALIM daily stage archive 2021–today (FRRIMS rivers/graph)",
         provider="FAO SWALIM", kind="in-situ", variable="river stage (m)", resolution="8 stations, daily", latency="same day",
         access="public endpoint", role="stage model target & input", status="live"),
    dict(id="swalim_thresholds", name="SWALIM moderate / high / bankfull thresholds",
         provider="FAO SWALIM", kind="reference", variable="stage thresholds",
         resolution="per station", latency="static",
         access="SWALIM", role="alert levels, trigger definitions", status="load official table"),
    # ---- Rainfall: observed & NRT -------------------------------------------
    dict(id="imerg_late", name="GPM IMERG Late Run", provider="NASA GES DISC",
         kind="satellite precip", variable="precipitation (mm/30 min)", resolution="0.1°, 30 min",
         latency="~14 h", access="GES DISC / Earthdata", role="stage_lstm input (upstream Ethiopian highlands)"),
    dict(id="chirps", name="CHIRPS v3 daily / CHIRPS-GEFS", provider="UCSB CHC",
         kind="blended precip", variable="precipitation (mm/day)", resolution="0.05°, daily",
         latency="~2 days (prelim)", access="CHC FTP / GEE", role="stage_lstm training archive 1981–"),
    dict(id="tamsat", name="TAMSAT v3.1", provider="Univ. of Reading",
         kind="satellite precip", variable="precipitation (mm/day)", resolution="4 km, daily",
         latency="~1 day", access="TAMSAT", role="ensemble rainfall input (Africa-calibrated)"),
    # ---- Rainfall & weather forecasts ----------------------------------------
    dict(id="ecmwf_open", name="ECMWF Open Data IFS / ENS (0.25°)", provider="ECMWF",
         kind="NWP forecast", variable="precip, 2m T, 10-day ensemble", resolution="0.25°, 6-hourly, 51 members",
         latency="~8 h after run", access="ecmwf-opendata (free)", role="stage_lstm forecast forcing (ensemble → quantiles)"),
    dict(id="gefs", name="NOAA GEFS", provider="NOAA", kind="NWP forecast",
         variable="precip ensemble 16-day", resolution="0.25°, 31 members", latency="~6 h",
         access="NOMADS / AWS", role="second forcing ensemble (multi-model spread)"),
    dict(id="icpac", name="ICPAC / IGAD weekly outlook & GHACOF seasonal", provider="ICPAC",
         kind="regional outlook", variable="weekly/seasonal rainfall tercile", resolution="regional",
         latency="weekly", access="icpac.net", role="context for bulletin; seasonal priors"),
    # ---- Global flood forecasts (benchmarks and blend members) ---------------
    dict(id="glofas", name="GloFAS v4 (Copernicus EMS)", provider="ECMWF / JRC",
         kind="hydrological forecast", variable="discharge, return-period exceedance", resolution="0.05°, daily, 30-day",
         latency="~1 day", access="CDS API", role="benchmark; blend member; post-processing input"),
    dict(id="floodhub", name="Google Flood Hub (Nearing et al. 2024 LSTM)", provider="Google Research",
         kind="hydrological forecast", variable="gauge-level forecast, 7-day", resolution="virtual gauges",
         latency="daily", access="Flood Hub API (free for humanitarian use)", role="benchmark; blend member"),
    # ---- Land state ---------------------------------------------------------
    dict(id="era5_land", name="ERA5-Land soil moisture, evaporation", provider="ECMWF / C3S",
         kind="reanalysis", variable="SM layers 1–4, ET", resolution="9 km, hourly", latency="~5 days",
         access="CDS API", role="stage_lstm state input (antecedent wetness)"),
    dict(id="smap", name="SMAP L3 soil moisture", provider="NASA", kind="satellite",
         variable="surface SM", resolution="9 km, 2–3 days", latency="~1 day", access="NSIDC",
         role="NRT antecedent wetness (replaces ERA5-Land lag)"),
    # ---- Terrain ------------------------------------------------------------
    dict(id="fabdem", name="FABDEM v1.2 (forest & building-removed Copernicus DEM)", provider="Univ. of Bristol",
         kind="DEM", variable="bare-earth elevation", resolution="30 m", latency="static",
         access="Bristol data portal (non-commercial)", role="HAND, inundation library, flow routing"),
    dict(id="copdem", name="Copernicus DEM GLO-30", provider="ESA", kind="DEM",
         variable="DSM", resolution="30 m", latency="static", access="AWS open data", role="fallback DEM"),
    dict(id="merit_hydro", name="MERIT Hydro / HydroSHEDS v2", provider="Yamazaki lab / WWF",
         kind="hydrography", variable="flow direction, HAND, river network", resolution="90 m",
         latency="static", access="open", role="HAND surfaces, catchment delineation"),
    # ---- Flood extent observation -------------------------------------------
    dict(id="s1_grd", name="Sentinel-1 A/C IW GRD", provider="ESA / Copernicus", kind="SAR",
         variable="VV, VH backscatter", resolution="10 m, ~6-day per orbit", latency="~3–6 h via CDSE",
         access="Copernicus Data Space (STAC) / GEE", role="sar_unet input — all-weather extent"),
    dict(id="gfm", name="Copernicus Global Flood Monitoring (GFM)", provider="EODC / TU Wien / LIST / DLR",
         kind="flood product", variable="observed flood extent, ensemble of 3 algorithms", resolution="20 m, per S1 pass",
         latency="~8 h", access="GFM API (free)", role="sar_unet benchmark & training labels; QC"),
    dict(id="s2", name="Sentinel-2 L2A", provider="ESA", kind="optical", variable="NDWI / MNDWI",
         resolution="10 m, 5-day", latency="~1 day", access="CDSE / GEE", role="extent when cloud-free; S1+S2 fusion training"),
    dict(id="viirs_nrt", name="NASA LANCE MODIS/VIIRS NRT flood", provider="NASA", kind="optical flood product",
         variable="flood water composite", resolution="250–375 m, daily", latency="~3 h", access="LANCE",
         role="daily wide-area screen; cloud-permitting"),
    dict(id="jrc_gsw", name="JRC Global Surface Water + Microsoft 10-yr S1 flood archive", provider="JRC / Microsoft AI for Good",
         kind="historical", variable="water occurrence, recurrence; historical flood masks", resolution="30 m / 10 m",
         latency="static", access="GEE / Planetary Computer", role="permanent-water mask; historical flood-prone areas; training labels"),
    dict(id="training_sets", name="Sen1Floods11, FloodsNet, UrbanSARFloods, WorldFloods", provider="Cloud to Street / various",
         kind="labelled chips", variable="hand-labelled flood masks", resolution="10 m",
         latency="static", access="open", role="sar_unet pre-training; TerraMind fine-tune"),
    # ---- Exposure layers ----------------------------------------------------
    dict(id="pop_grid", name="SNBS/UNFPA modelled population grid (SDS-anchored) + WorldPop", provider="SNBS / UNFPA P&D",
         kind="population", variable="people per 100 m cell", resolution="100 m", latency="annual",
         access="internal", role="exposure counts"),
    dict(id="sds", name="SDS 2025 household indicators", provider="SNBS", kind="survey",
         variable="demographics, WASH, shelter, displacement", resolution="district / operational extent",
         latency="static", access="gis.nbs.gov.so", role="vulnerability percentages (never counts)"),
    dict(id="dtm_cccm", name="IOM DTM + CCCM IDP site master list", provider="IOM / CCCM Cluster",
         kind="sites", variable="IDP sites, households", resolution="point", latency="quarterly",
         access="DTM / CCCM", role="exposed IDP sites"),
    dict(id="hfs", name="Health facilities (MoH master list, UNFPA-supported)", provider="MoH / WHO / UNFPA",
         kind="facilities", variable="HF type, services", resolution="point", latency="static",
         access="internal", role="exposed facilities, access cut-off"),
    dict(id="osm_roads", name="OSM roads & HOT buildings", provider="OSM / HOT", kind="vector",
         variable="roads, buildings", resolution="feature", latency="live", access="Overpass / Planetary Computer",
         role="access disruption; building footprints for urban extent"),
    dict(id="sodma", name="SODMA situation reports; OCHA flash updates", provider="SODMA / OCHA",
         kind="reports", variable="affected / displaced", resolution="district", latency="days",
         access="public", role="impact validation; post-event skill scoring"),
]


def by_role(prefix):
    return [s for s in SOURCES if s["role"].startswith(prefix)]
