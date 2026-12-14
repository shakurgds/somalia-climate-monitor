# Site restyle (14 Dec 2026): plain, minimal look

Abdishakur (14 Dec) asked for a professional, minimal style. Visual change only: every figure, stage and table is as before (status.csv and the package CSV rebuild byte for byte).

- One type family, IBM Plex Sans, with tabular figures; neutral greys, hairline rules, square corners, one ink-blue accent for links and selection.
- Stage and map colours move from the orange ramp to a red-to-blue scale (ColorBrewer RdBu): Act now deep red, Pre-position red, Readiness pale red, Follow-up light blue; flood layers in blues. IPC keeps its official scale.
- Landing page, monitor, Daad Watch page, Daad Watch map app and the Daad Watch placeholder share the same look.

# Monitor v10 (13 Dec 2026): two flood zones, river and flash

Abdishakur (13 Dec): the flood zone was wrong; floods here are riverine. Hobyo and Iskushuban have no river but sat in the zone because the JRC GloFAS hazard maps also model seasonal riverbeds (toggas). He chose two zones.

- **River zone**: the 25 districts that reach within 25 km of the Juba or Shabelle (Natural Earth river lines, `hazard_exposure.py`, column `riverine`). A district is in the zone with at least 5% of people in the JRC 1-in-10-year flood, or in 2023 flood water. Rules for River flood are as in v9.
- **Flash-flood zone**: every other district with at least 5% of people in modelled togga flooding or in 2023 flood water (16 districts). Satellite water there is a warning sign (Readiness). A Flash flood status needs satellite water and 500+ IOM flood arrivals together (Act now), or a Daad Watch flash-flood alert (Pre-position). Flood arrivals plus another sign no longer make a River flood in these districts.
- New map layer "Flash zone"; cards show the flash-zone share; hazard chips read River flood, Flash flood, Flash flood signs.
- Result on data to 30 Nov 2026: Act now 9 to 6 (Jowhar, Belet Weyne, Kismayo, Balcad, Bulo Burto, Baardheere), 615,000 people, 6,460 births in 3 months. Hobyo, Ceel Waaq and Buur Hakaba move to Readiness (satellite water in the flash-flood zone); Iskushuban and Rab Dhuure drop from Follow-up.
- Nationally 1.8 million people in the river zone (1-in-10), 0.4 million in the flash-flood zone.
- **HNRP 2026 priority districts** (OCHA Somalia HNRP 2026, priority districts table: 21 districts at intersectoral severity 4, 1.6 million people prioritised; Daynile and Kahda counted under Banadir): new input `inputs/hnrp_priority_2026.csv`, a map layer, a card row with OCHA's PiN, a column in the package table and CSV, and a header box. Context only, the stage is unchanged. Of the 6 Act now districts, Jowhar and Belet Weyne are HNRP priorities.
- **Shorter opening**: two sentences (districts, births, HNRP priority, hard to reach, warning signs); rain moved to the data line; drought and IPC sentences removed from the top (still in the layers and sources); conflict box one line.
- **Works outside Claude**: the CSV download no longer needs the Claude downloads capability, so the page runs on GitHub Pages or any web server.

# Monitor v9 (11 Dec 2026)

Same page link as v8: https://claude.ai/artifact/WrkpHeRRoPHd3yDTo7pEPE . v8 files stay in combined_v8/. Thresholds and the monthly inputs are unchanged. The flood zone is now modelled (below), so four districts move from Readiness to Act now: 9 Act now, 11 Readiness, 3 Follow-up.

## Why
Abdishakur (11 Dec): the kit and dignity kit figures rest on our own planning ratios, not agency data, and invite questions; drought was not visible.

## People in need instead of supply quantities
- Removed: Block 1 RH kit sets, clean delivery kits (1.2 per birth, our assumption), dignity kits (IOM arrivals x WorldPop share of women 15-49, our assumption).
- Shown instead, per Act now / Pre-position / Follow-up district: people in the affected area, women 15-49 there (WorldPop age-sex), births in the next 3 months (crude birth rate 42, UN WPP 2024) and complicated births (15%, MISP).
- The page says supply quantities can be added once the RH and humanitarian teams confirm stock, standards and facility lists.
- aa_package.csv and status.csv lose kit_sets, cdk and dignity.

## Drought made visible
- New map layer "Drought": count of three drought signs (SPI-6 at or below -1, VCI under 35, 500+ drought arrivals in 8 weeks).
- New map layer "Food security": IPC acute food insecurity (Nov 2026 analysis, projection Oct-Dec 2026, HDX somalia-acute-food-insecurity-country-data): highest phase among rural IPC areas covering at least 10% of the district, and among IDP sites in it. Context only, does not change the stage.
- Each card has a hazard chip (Flood, Drought, Drought signs, Flood signs) and rows for drought signs and IPC phase.
- The lede says no district meets the drought rule and names the 11 with a drought sign; IPC Phase 3+ total (5.3 million) added; a header box counts districts with drought signs.
- "Check before acting" is split into Drought signs and Flood signs and follow-up.

## Flood zone modelled, not only 2023 (added 11 Dec, after jeodpp.jrc.ec.europa.eu was allowed)
- hazard_exposure.py: JRC Copernicus GloFAS river flood hazard maps v2.1.2 (LISFLOOD-FP, 90 m), 1-in-10 and 1-in-100 year, any depth, x WorldPop 2025 (R2025A, rescaled to 18.6 million) -> inputs/flood_hazard_exposure.csv. Nationally 2.2 million people in the 1-in-10 zone, 2.8 million in the 1-in-100. JRC's spurious-depth mask removes almost nothing here (0.01%).
- Flood zone = at least 5% of people in the 1-in-10 zone, or inside 2023 flood water (40 districts, was 21). Where only the model puts a district in the zone, heavy rain alone is not enough (the model also floods seasonal riverbeds); it needs satellite water, flood arrivals, upstream rain or a Daad Watch trigger. Without that rule 8 central districts (Gaalkacyo, Dhuusamarreeb and others) would have gone to Follow-up on rain alone.
- People in need for flood districts = people in the 1-in-10 zone (2023 flood water where only that puts the district in the zone); the 1-in-100 figure is on the card and in the CSV.
- Stage changes: Balcad (4,397 flood arrivals) and Kismayo (1,132) on the rivers, Hobyo and Buur Hakaba (satellite water) move from Readiness to Act now. v8 missed them because the 2023 footprint did not reach them. Act now: 9 districts, 680,000 people, 7,100 births in 3 months (was 5, 360,000, 3,700).
- New map layer "Flood zone"; the card shows % in the 1-in-10 and 1-in-100 zones and in 2023 water (the observed check).
- Limits: river floods only, no flash floods in towns or coast; the 2023 event exceeded the 1-in-10 extent in Ceel Waaq and Bu'aale.
- The HDX GloFAS forecast files are coloured map images (RGBA, 0.1 degree), not data, so they are not used.

## Rerun
`python combined_v9/monitor.py --offline` reproduces this page from inputs/ (add no flag to download the newest HDX files).
