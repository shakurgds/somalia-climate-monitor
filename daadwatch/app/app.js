/* Daad Watch interactive app. Reads data/latest.json (built daily) and uses render.js. */
const $ = s => document.querySelector(s);
const { fmt, sig2, fd, pct } = DW;
const COL = { normal: '#2e7d5b', moderate: '#c9850a', high: '#c8431f', bankfull: '#c8431f', nodata: '#8a8f99' };
let TOWNOF = {};
let D, map, SEL = 'belet_weyne', TOWN = 'belet_weyne', LAY = {}, overlays = {}, markers = {}, by;

$('#pane-forecast').innerHTML = '<p class="note">Loading today\'s data…</p>';
fetch('data/latest.json').then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(d => { D = d; init(); })
  .catch(e => { $('#pane-forecast').innerHTML = `<p class="note">Could not load data/latest.json (${e.message}). The daily run may have failed; the last good issue is what you see on the briefing page.</p>`; });

function init() {
  by = Object.fromEntries(D.stations.map(s => [s.key, s]));
  const age = (Date.now() - new Date(D.generated)) / 36e5;
  $('#issued').innerHTML = `Issued ${new Date(D.generated).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Africa/Mogadishu' })} EAT · run ${D.run_id}` + (age > 36 ? ` <span class="stale">· ${Math.round(age / 24)} days old</span>` : '');
  for (const [k, t] of Object.entries(D.towns)) if (t.own_gauge) TOWNOF[t.gauge] = k;
  TOWNOF.deefow = 'belet_weyne';
  const ordered = Object.entries(D.towns).sort((a, b) => (a[1].river > b[1].river ? 1 : a[1].river < b[1].river ? -1 : a[1].order - b[1].order));
  $('#towns').innerHTML = `<select id="townsel" aria-label="Town">${['Shabelle', 'Juba'].map(r => `<optgroup label="${r}">${ordered.filter(([k, t]) => t.river === r).map(([k, t]) => `<option value="${k}" ${k === TOWN ? 'selected' : ''}>${t.name}${t.own_gauge ? '' : ' (no gauge)'}</option>`).join('')}</optgroup>`).join('')}</select>`;
  $('#townsel').onchange = e => { TOWN = e.target.value; SEL = D.towns[TOWN].gauge; render(); zoomTown(); };
  $('#tabs').querySelectorAll('button').forEach(b => b.onclick = () => { $('#tabs .on').classList.remove('on'); b.classList.add('on'); document.querySelectorAll('.pane').forEach(p => p.hidden = p.id !== 'pane-' + b.dataset.t); });
  $('#layerbtn').onclick = () => { $('#layers').classList.toggle('open'); };

  map = L.map('map', { zoomControl: true }).setView([3.8, 45.2], 7);
  const attr = 'Gauges, footprints & breakages: FAO SWALIM · Radar: Sentinel-1 (ESA) via Planetary Computer · Population: WorldPop 2020 · IDP sites: CCCM';
  const base = { 'Streets': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}', { maxZoom: 18, attribution: 'Esri, HERE, Garmin, FAO, NOAA, USGS, OSM · ' + attr }),
                 'Imagery': L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxZoom: 18, attribution: 'Esri, Maxar, Earthstar Geographics · ' + attr }),
                 'OpenStreetMap': L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© OpenStreetMap contributors · ' + attr }) };
  base['Streets'].addTo(map); L.control.layers(base, null, { position: 'bottomleft', collapsed: true }).addTo(map);
  L.geoJSON(D.adm2, { style: { color: '#777', weight: .8, fill: false, dashArray: '2 3' }, onEachFeature: (f, l) => l.bindTooltip(f.properties.district + ' district', { sticky: true }) }).addTo(map);
  for (const s of D.stations) {
    const m = L.circleMarker([s.lat, s.lon], { radius: 8, color: '#fff', weight: 2, fillColor: COL[s.level], fillOpacity: 1 }).addTo(map)
      .bindTooltip(`<b>${s.name}</b> · ${s.stage == null ? 'gauge down' : s.stage.toFixed(2) + ' m'}${s.model ? ` · P(moderate within 7 d) ${pct(s.model.exceed.moderate.within[6])}` : ''}`);
    m.on('click', () => { SEL = s.key; if (TOWNOF[s.key]) TOWN = TOWNOF[s.key]; render(); });
    markers[s.key] = m;
  }
  const BR = { O: 'open', Of: 'overflow', CI: 'canal intake (open)', P: 'potential', Po: 'potential', POf: 'potential overflow' };
  for (const [k, t] of Object.entries(D.towns)) {
    const [w, s0, e, n] = t.bbox, b = [[s0, w], [n, e]];
    const gj = (g, style, tip) => g ? L.geoJSON(g, { style }).bindTooltip(tip) : L.layerGroup();
    overlays[k] = {
      tiers: L.imageOverlay(`data/tiers_${k}.png`, b, { opacity: .8 }),
      flood: L.geoJSON(t.flood, { style: { color: '#d9401a', weight: 1, fillColor: '#d9401a', fillOpacity: .75 } }).bindTooltip(`Open water not present in the dry season, radar ${(t.scene.scene_time ? fd(t.scene.scene_time.slice(0, 10)) : "not available")}`),
      deyr2023: gj(t.geoms.deyr2023, { color: '#8a6d3b', weight: 1.5, dashArray: '6 4', fill: false }, 'SWALIM Deyr 2023 flood footprint'),
      gu2024: gj(t.geoms.gu2024, { color: '#b07c2a', weight: 1.2, dashArray: '2 3', fill: false }, 'SWALIM Gu 2024 flood footprint'),
      prone: gj(t.geoms.prone, { color: '#9a8a6a', weight: .8, fill: false }, 'Flooded at least once 2013–2023 (SWALIM)'),
      higher: t.higher_grounds ? gj(t.higher_grounds.geom, { color: '#2e7d5b', weight: 1, fillColor: '#2e7d5b', fillOpacity: .22 }, 'Evacuation higher ground (SWALIM)') : L.layerGroup(),
      breakages: L.layerGroup(t.breakages.map(p => { const st = p.status, c = /^(O|Of|CI)$/.test(st) ? '#d81b60' : /^(P|Po|POf)$/.test(st) ? '#f3b33d' : '#9e9e9e'; return L.circleMarker([p.lat, p.lon], { radius: 4, color: '#fff', weight: 1, fillColor: c, fillOpacity: c === '#9e9e9e' ? .5 : .95 }).bindTooltip(`Embankment ${BR[st] || 'closed'} (${st}) · ${p.settlement || ''} ${p.width ? p.width + ' m' : ''}<br>${p.comments || ''}`); })),
      facs: L.layerGroup(t.facs.map(f => L.marker([f.lat, f.lon], { icon: L.divIcon({ className: '', html: '<div style="width:11px;height:11px;background:#7b1fa2;border:1.5px solid #fff"></div>', iconSize: [11, 11] }) }).bindTooltip(`${f.n || 'Health facility (unnamed, OSM)'} (${f.t})${f.deyr2023 ? ' · inside the Deyr 2023 footprint' : ''}`))),
      sites: L.layerGroup(t.sites.map(x => L.circleMarker([x.lat, x.lon], { radius: x.ind ? Math.min(11, 3.5 + Math.sqrt(x.ind) / 9) : 3.5, color: '#fff', weight: 1, fillColor: siteColor(x), fillOpacity: .9 }).bindTooltip(`<b>${x.n}</b> · ${fmt(x.ind)} people (planning ratios: ${sig2((x.ind || 0) * D.ratio.wra)} women 15–49, ${sig2((x.ind || 0) * D.ratio.pregnant)} pregnant)<br>${[x.radar ? 'under water in last radar pass' : '', x.gu2024 ? 'flooded in Gu 2024' : '', x.deyr2023 ? 'flooded in Deyr 2023' : '', x.first ? 'floods first' : ''].filter(Boolean).join(' · ') || 'outside mapped floods'}${x.h != null ? ` · ${x.h.toFixed(1)} m above river` : ''}`)))
    };
  }
  if (D.flash) for (const [k, t] of Object.entries(D.flash.towns)) {
    const [w, s0, e, n] = t.frame;
    overlays['flash_' + k] = { flashzone: L.imageOverlay(`data/flash_${k}.png`, [[s0, w], [n, e]], { opacity: .8 }), sites: L.layerGroup(t.sites.map(x => L.circleMarker([x.lat, x.lon], { radius: x.ind ? Math.min(11, 3.5 + Math.sqrt(x.ind) / 9) : 3.5, color: '#fff', weight: 1, fillColor: (x.hecras || x.wadi) ? '#111' : '#777', fillOpacity: .9 }).bindTooltip(`<b>${x.n}</b> · ${fmt(x.ind)} people${x.hecras ? ' · in SWALIM flash-flood extent' : x.wadi ? ' · in wadi zone' : ''}`))), facs: L.layerGroup(t.facs.map(f => L.marker([f.lat, f.lon], { icon: L.divIcon({ className: '', html: '<div style="width:11px;height:11px;background:#7b1fa2;border:1.5px solid #fff"></div>', iconSize: [11, 11] }) }).bindTooltip(`${f.n || 'Health facility'} (${f.t})`))) };
    const m = L.circleMarker([t.lat, t.lon], { radius: 9, color: '#fff', weight: 2, fillColor: t.level === 'alert' ? '#c8431f' : t.level === 'watch' ? '#c9850a' : '#2e7d5b', fillOpacity: 1 }).addTo(map).bindTooltip(`<b>${t.name}</b> flash-flood watch: ${t.level} · ${t.rain.last72} mm in 72 h`);
    m.on('click', () => { map.fitBounds([[s0, w], [n, e]]); $('#tabs button[data-t=flash]').click(); });
  }
  const defs = [['tiers', 'Floodplain (light) · floods first (mid) · open water (dark)', '#94bff2', true], ['flood', 'New water, last radar pass', '#d9401a', true], ['sites', 'IDP sites (CCCM)', '#111', true], ['facs', 'Health facilities (OSM)', '#7b1fa2', true], ['breakages', 'Embankment breakages (SWALIM, Aug 2026)', '#d81b60', true], ['deyr2023', 'Deyr 2023 footprint (SWALIM)', '#8a6d3b', true], ['gu2024', 'Gu 2024 footprint (SWALIM)', '#b07c2a', false], ['prone', 'Flooded 2013–2023 (SWALIM)', '#9a8a6a', false], ['higher', 'Evacuation higher grounds (SWALIM)', '#2e7d5b', false], ['flashzone', 'Flash-flood hazard zone (wadi / SWALIM model)', '#e08030', true]];
  $('#layers').innerHTML = '<div class="eyebrow" style="margin-bottom:.3rem">Layers</div>' + defs.map(([k, lab, c, on]) => `<label><input type="checkbox" data-l="${k}" ${on ? 'checked' : ''}><i style="--c:${c}"></i>${lab}</label>`).join('') + '<div class="note" style="margin-top:.3rem">IDP sites: red = under water now, orange = floods first, black = flooded before, grey = outside mapped floods.</div>';
  $('#layers').querySelectorAll('input').forEach(i => { LAY[i.dataset.l] = i.checked; i.onchange = () => { LAY[i.dataset.l] = i.checked; applyLayers(); }; });
  applyLayers(); render(); zoomTown();
}
function siteColor(x) { return x.radar ? '#d9401a' : x.first ? '#c9850a' : (x.deyr2023 || x.gu2024 || x.prone) ? '#111' : '#777'; }
function applyLayers() { for (const o of Object.values(overlays)) for (const [n, l] of Object.entries(o)) { if (LAY[n]) l.addTo(map); else map.removeLayer(l); } }
function zoomTown() { const [w, s0, e, n] = D.towns[TOWN].bbox; map.fitBounds([[s0, w], [n, e]]); }

function render() {
  const s = by[SEL], t = D.towns[TOWN], R = D.ratio, ms = s.model ? s : by.belet_weyne;
  for (const [k, m] of Object.entries(markers)) m.setStyle({ radius: k === SEL ? 11 : 8 });
  if ($('#townsel')) $('#townsel').value = TOWN;

  // situation sentence (generated, never hard-coded)
  const bw = by.belet_weyne, m = bw.model;
  const sit = `${bw.name} is at ${bw.stage.toFixed(2)} m (${bw.change5 >= 0 ? '+' : ''}${bw.change5} m in 5 days), ${(bw.thr.moderate - bw.stage).toFixed(2)} m below moderate risk. The forecast gives a ${pct(m.exceed.moderate.within[6])} chance of passing moderate within 7 days and ${pct(m.exceed.high.within[14])} of reaching high within 15. ` +
    D.stations.filter(x => x.river === 'Juba' && x.stage != null).map(x => `${x.name} ${x.stage.toFixed(2)} m (${x.change5 >= 0 ? '+' : ''}${x.change5})`).join(', ') + ' on the Juba.';
  let h = `<p class="sit">${sit}</p>`;
  if (!t.own_gauge) h += `<p class="note"><b>${t.name}</b> has no gauge; its forecast is the ${by[t.gauge].name} gauge's, arriving about ${Math.abs(t.travel_days)} day${Math.abs(t.travel_days) === 1 ? '' : 's'} ${t.travel_days >= 0 ? 'later' : 'earlier'} (travel-time estimate from the gauge archive; levels are in ${by[t.gauge].name}'s metres, not ${t.name}'s).</p>`;
  h += `<h2>${s.name} · ${s.river} ${DW.skillBadge(s)}</h2>`;
  if (s.model) {
    const p7 = s.model.exceed.moderate.within[6], ph = s.model.exceed.high.within[14];
    h += `<div class="tiles"><div class="tile ${p7 >= .5 ? 'crit' : p7 >= .2 ? 'warn' : 'ok'}"><div class="big">${pct(p7)}</div><div class="lbl">passes moderate (${s.thr.moderate} m) within 7 days</div></div><div class="tile ${ph >= .5 ? 'crit' : ph >= .2 ? 'warn' : 'ok'}"><div class="big">${pct(ph)}</div><div class="lbl">reaches high (${s.thr.high} m) within 15 days</div></div></div>`;
    h += DW.fan(s) + `<p class="note">${DW.crossText(s)}</p>` + DW.exceedTable(s);
  } else h += `<p class="note">No forecast for ${s.name}: ${s.stage == null ? 'the gauge is out of service' : 'the record is too short to train on'}. Last readings: ${s.obs.slice(-7).map(o => o[1].toFixed(2)).join(', ')} m.</p>`;
  h += `<h3>All stations</h3><div class="tblwrap"><table><thead><tr><th>Station</th><th>Today</th><th>5 d</th><th>7 d median</th><th>P(mod, 7 d)</th><th>Skill</th></tr></thead><tbody>${DW.stationRows(D.stations, SEL)}</tbody></table></div><p class="note">Observed stage and thresholds: FAO SWALIM, ${fd(D.vintages.gauges)}. Forecast: pooled stage model trained on SWALIM's record since 2021, run per ECMWF and GFS member, bands calibrated.</p>`;
  $('#pane-forecast').innerHTML = h;
  $('#pane-forecast').querySelectorAll('tr.click').forEach(tr => tr.onclick = () => { SEL = tr.dataset.k; if (TOWNOF[SEL]) TOWN = TOWNOF[SEL]; render(); map.panTo([by[SEL].lat, by[SEL].lon]); });

  // impact
  const dr = D.districts.filter(r => r.town === TOWN);
  $('#pane-impact').innerHTML = `<h2>${t.name}</h2><p class="note">Counts marked <em>grid</em> are WorldPop 2020 cells; <em>ratio</em> figures apply MISP planning ratios (women 15–49 ${Math.round(R.wra * 100)} %, pregnant ${Math.round(R.pregnant * 100)} %, ${Math.round(R.complications * 100)} % of births complicated, adolescent girls ${Math.round(R.adolescent_girls * 100)} %) and are rounded to two figures. Replace with SDS 2025 district values when available.</p>` + DW.impact(t, R) +
    `<h3>By district, within the analysed frame</h3><div class="tblwrap"><table><thead><tr><th>District</th><th>People in floodplain</th><th>Women 15–49</th><th>IDP sites 2023</th><th>People in 2023 footprint</th></tr></thead><tbody>${dr.map(r => `<tr><td>${r.district}</td><td class="mono">${sig2(r.pop_floodplain)}</td><td class="mono">${sig2(r.pop_floodplain * R.wra)}</td><td class="mono">${r.sites_deyr2023}</td><td class="mono">${sig2(r.pop_deyr2023)}</td></tr>`).join('')}</tbody></table></div>` +
    `<h3>IDP sites, most exposed first</h3><div class="tblwrap"><table><thead><tr><th>Site</th><th>People</th><th>Women 15–49</th><th>Pregnant</th><th>Flooded</th><th>Above river</th></tr></thead><tbody>${DW.sitesRows(t, R)}</tbody></table></div><p class="note">Tap a site to fly to it. "Flooded": now = under water in the last radar pass; 2024 / 2023 = inside SWALIM's footprint that season.</p>`;
  $('#pane-impact').querySelectorAll('tr.click').forEach(tr => tr.onclick = () => map.setView([+tr.dataset.lat, +tr.dataset.lon], 15));

  // scenarios (replaces the metres slider: severity comes from observed footprints)
  const scen = [['gu2024', 'A moderate flood like Gu 2024'], ['deyr2023', 'A record flood like Deyr 2023'], ['prone', 'Everything flooded at least once since 2013']];
  $('#pane-whatif').innerHTML = `<h2>If it floods like…</h2><p class="note">Severity here comes from SWALIM's observed footprints, not from a height slider: on these flat floodplains a bare-earth DEM cannot separate a moderate flood from a record one, and at Jowhar the plain lies below the river.</p><div class="tabs" id="scen">${scen.map(([k, l], i) => `<button data-s="${k}" class="${i === 0 ? 'on' : ''}">${l}</button>`).join('')}</div><div id="scenout"></div>`;
  const showScen = k => { const c = t.classes[k], w = DW.women(c.pop, R); $('#scenout').innerHTML = `<div class="stat"><div><b>${sig2(c.pop)}</b><span>people <em>grid</em></span></div><div><b>${sig2(w.wra)}</b><span>women 15–49 <em>ratio</em></span></div><div><b>${sig2(w.preg)}</b><span>pregnant <em>ratio</em></span></div><div><b>${sig2(w.births)}</b><span>births in 30 d <em>ratio</em></span></div><div><b>${c.sites}</b><span>IDP sites, ${sig2(c.ind)} people</span></div><div><b>${c.hf}</b><span>health facilities</span></div></div><div class="eyebrow">Kits to plan (MISP)</div><div class="kv"><span>Clean delivery kits</span><b>~${Math.round(w.births * 1.2)}</b><span>Dignity kits</span><b>~${sig2(w.wra)}</b><span>Referral cases (complicated births)</span><b>~${Math.round(w.comp)}</b></div>`; overlays[TOWN].sites.eachLayer(l => { const x = t.sites.find(s => s.lat === l.getLatLng().lat && s.lon === l.getLatLng().lng); if (x) l.setStyle({ fillColor: x[k] ? '#c8431f' : '#999', fillOpacity: x[k] ? .95 : .4 }); }); };
  $('#scen').querySelectorAll('button').forEach(b => b.onclick = () => { $('#scen .on').classList.remove('on'); b.classList.add('on'); showScen(b.dataset.s); }); showScen('gu2024');

  // act
  $('#pane-act').innerHTML = `<h2>What to do, and when</h2><p class="note">Read for ${ms.name} / ${t.name} from today's forecast (run ${D.run_id}).</p>` + DW.triggers(ms, t, R) + `<button class="act" id="copy">Copy today's bulletin</button><pre id="bull" class="note" style="white-space:pre-wrap"></pre>`;
  const bull = DW.bulletin(D, ms, t); $('#bull').textContent = bull; $('#copy').onclick = () => navigator.clipboard.writeText(bull).then(() => $('#copy').textContent = 'Copied').catch(() => { });

  // season & flash
  $('#pane-season').innerHTML = `<h2>The season</h2>` + DW.season(D.season, D.towns, R);
  $('#pane-flash').innerHTML = `<h2>Flash-flood watch</h2><p class="note">Five towns without a river gauge: Baidoa, Garowe, Bossaso, Hargeisa, Gaalkacyo. Rain-triggered, on each town's own catchment.</p>` + DW.flash(D.flash, R, true);
  $('#pane-flash').querySelectorAll('[data-goto]').forEach(b => b.addEventListener('click', () => { const t = D.flash.towns[b.dataset.goto]; const [w, s0, e, n] = t.frame; map.fitBounds([[s0, w], [n, e]]); }));
  // about
  $('#pane-about').innerHTML = `<h2>How we know</h2><h3>Forecast skill on 2025–26</h3><div class="tblwrap">${DW.skillTable(D.stations)}</div><h3>Radar mapping checked against SWALIM's Deyr 2023 extent</h3>${DW.validation(D.validation)}<h3>Floodplain tiers</h3><p class="note">Height above the river from ${D.vintages.dem} and SWALIM's river channel, calibrated per town against SWALIM's 2013–2023 flood footprints. ${Object.values(D.towns).map(x => `${x.name}: ${x.hand.applicable ? `floodplain ≤ ${x.hand.floodplain_m} m, floods first ≤ ${x.hand.first_m} m` : x.hand.note}`).join(' ')}</p><h3>Data vintages</h3><div class="kv">${Object.entries(D.vintages).map(([k, v]) => `<span>${k}</span><b>${v}</b>`).join('')}</div><h3>What SWALIM provides, what this adds</h3><p class="note">SWALIM: daily gauge readings and thresholds, season flood extents after events, breakage points twice a year, rainfall forecast maps, and the official warnings. Daad Watch, built on those: a calibrated short-range stage forecast with probabilities against SWALIM's thresholds, open water from each radar pass, and the women and girls, IDP sites and facilities inside each observed footprint, with proposed action triggers.</p><p class="note">${D.swalim_notes.join(' ')}</p>`;
}
