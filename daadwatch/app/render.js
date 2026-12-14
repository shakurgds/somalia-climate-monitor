/* Shared rendering for the Daad Watch app and the daily briefing page.
   Pure functions: (data) -> HTML strings. No DOM access, no map. */
const DW = (() => {
  const fmt = n => n == null ? '—' : Math.round(n).toLocaleString('en');
  const sig2 = n => { if (n == null) return '—'; if (n < 100) return String(Math.round(n)); const p = Math.pow(10, Math.floor(Math.log10(n)) - 1); return (Math.round(n / p) * p).toLocaleString('en'); };
  const fd = s => new Date(s + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const pct = p => Math.round(p * 100) + ' %';
  const chip = (txt, cls = '') => `<span class="chip ${cls}">${txt}</span>`;
  const LVL = { normal: 'normal', moderate: 'moderate', high: 'high', bankfull: 'at bankfull (gauge cap)', nodata: 'gauge down' };

  function women(pop, R) {
    return { wra: pop * R.wra, preg: pop * R.pregnant, births: pop * R.births_30d, comp: pop * R.births_30d * R.complications, girls: pop * R.adolescent_girls };
  }

  /* ---------- station fan chart (SVG) ---------- */
  function fan(s, W = 420, H = 240) {
    const fs = Math.max(9.5, Math.round(W / 68 * 10) / 10), ml = Math.round(fs * 3.6), mr = 10, mt = Math.round(fs * 1.6), mb = Math.round(fs * 2.6), sm = s.model, obs = s.obs.slice(-60), n = obs.length, L = sm.fc.time.length;
    const vals = [...obs.map(o => o[1]), ...sm.fc.p95, ...sm.fc.p05, s.thr.bankfull], ymax = Math.max(...vals) * 1.05, ymin = Math.max(0, Math.min(...obs.map(o => o[1]), ...sm.fc.p05) - .6);
    const X = i => ml + i / (n + L - 1) * (W - ml - mr), Y = v => mt + (1 - (v - ymin) / (ymax - ymin)) * (H - mt - mb);
    let g = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto" role="img" aria-label="Observed and forecast river level at ${s.name}">`;
    const step = ymax - ymin > 6 ? 1 : .5; for (let v = Math.ceil(ymin / step) * step; v <= ymax; v += step) g += `<line x1="${ml}" x2="${W - mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${ml - 5}" y="${Y(v) + fs * .35}" text-anchor="end" font-size="${fs}" fill="var(--fg)" opacity=".8">${v.toFixed(1)}</text>`;
    g += `<text x="${ml - 5}" y="${mt - 4}" text-anchor="end" font-size="${fs * .9}" fill="var(--fg)" opacity=".8">m</text>`;
    const dates = [...obs.map(o => o[0]), ...sm.fc.time]; for (let i = 0; i < dates.length; i += 10) g += `<text x="${X(i)}" y="${H - fs * .6}" text-anchor="middle" font-size="${fs}" fill="var(--fg)" opacity=".8">${fd(dates[i])}</text>`;
    g += `<line x1="${X(n - 1)}" x2="${X(n - 1)}" y1="${mt}" y2="${H - mb}" stroke="var(--fg)" stroke-dasharray="3 3"/>`;
    for (const [k, c, lab] of [['moderate', 'var(--warn)', 'moderate'], ['high', 'var(--crit)', 'high'], ['bankfull', 'var(--crit)', 'bankfull (gauge cap)']]) { const v = s.thr[k]; if (v < ymax && v > ymin) g += `<line x1="${ml}" x2="${W - mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="${c}" stroke-dasharray="${k === 'bankfull' ? '2 3' : '6 4'}"/><text x="${W - mr - 4}" y="${Y(v) - fs * .45}" text-anchor="end" font-size="${fs}" font-weight="600" fill="${c}">${lab} ${v} m</text>`; }
    const band = (lo, hi, op) => `<path d="M${X(n - 1)} ${Y(obs[n - 1][1])}L${sm.fc[hi].map((v, i) => X(n + i) + ' ' + Y(v)).join('L')}L${sm.fc[lo].slice().reverse().map((v, i) => X(n + L - 1 - i) + ' ' + Y(v)).join('L')}Z" fill="var(--fan)" opacity="${op}"/>`;
    g += band('p05', 'p95', .12) + band('p10', 'p90', .18) + band('p25', 'p75', .26);
    g += `<path d="M${obs.map((o, i) => X(i) + ' ' + Y(o[1])).join('L')}" fill="none" stroke="var(--fg)" stroke-width="1.6"/><path d="M${X(n - 1)} ${Y(obs[n - 1][1])}L${sm.fc.p50.map((v, i) => X(n + i) + ' ' + Y(v)).join('L')}" fill="none" stroke="var(--fan)" stroke-width="2.2"/>`;
    g += `<text x="${X(n - 1) - 6}" y="${Y(obs[n - 1][1]) + fs * 1.5}" text-anchor="end" font-size="${fs * 1.1}" font-weight="600" fill="var(--fg)">${obs[n - 1][1].toFixed(2)} m today</text><text x="${X(n + L - 1) - 4}" y="${Y(sm.fc.p50[L - 1]) - fs * .7}" text-anchor="end" font-size="${fs * 1.1}" font-weight="600" fill="var(--fan)">${sm.fc.p50[L - 1].toFixed(1)} m median, ${fd(sm.fc.time[L - 1])}</text></svg>`;
    return g;
  }

  function crossText(s) {
    const sm = s.model, L = sm.fc.time.length, fc = (ser, lvl) => { for (let i = 0; i < L; i++) if (ser[i] >= lvl) return i + 1; return null };
    const m50 = fc(sm.fc.p50, s.thr.moderate), h90 = fc(sm.fc.p90, s.thr.high);
    return (m50 ? `The median crosses moderate on day ${m50} (${fd(sm.fc.time[m50 - 1])}). ` : 'The median stays below moderate for 15 days. ') + (h90 ? `The upper band reaches high on day ${h90}. ` : '') + (s.deyr2023 ? `Deyr 2023 peak: ${s.deyr2023[1]} m (gauge cap) on ${fd(s.deyr2023[0])}.` : '');
  }

  function exceedTable(s) {
    const m = s.model, D = [3, 7, 10, 15];
    const row = (lab, ex, thr) => `<tr><td>${lab} <span class="note mono">${thr} m</span></td>${D.map(d => { const p = ex.within[d - 1]; return `<td class="mono" style="color:${p >= .4 ? 'var(--crit)' : p >= .15 ? 'var(--warn)' : 'inherit'}">${pct(p)}</td>` }).join('')}</tr>`;
    return `<table><thead><tr><th>Reaches</th>${D.map(d => `<th>within ${d} d</th>`).join('')}</tr></thead><tbody>${row('Moderate', m.exceed.moderate, s.thr.moderate)}${row('High', m.exceed.high, s.thr.high)}${row('Gauge cap', m.exceed.at_cap, s.thr.bankfull)}</tbody></table><p class="note">SWALIM's record never exceeds the bankfull threshold (the gauge is capped), so the last row is the chance of reaching the cap, not of going over it.</p>`;
  }

  function skillBadge(s) {
    if (!s.model) return chip(s.stage == null ? 'gauge down' : 'no forecast', 'muted');
    return s.model.beats_persistence ? chip('beats persistence 5–10 d', 'ok') : chip('does not beat persistence', 'warn');
  }

  function stationRows(stations, sel) {
    return stations.map(x => `<tr class="click ${x.key === sel ? 'sel' : ''}" data-k="${x.key}"><td><b>${x.name}</b> <span class="note">${x.river}</span></td><td>${x.stage == null ? '<span class="pill nodata">down</span>' : `<span class="pill ${x.level}">${LVL[x.level]}</span> <span class="mono">${x.stage.toFixed(2)} m</span>`}</td><td class="mono" style="color:${x.change5 > .2 ? 'var(--crit)' : x.change5 < -.2 ? 'var(--ok)' : 'inherit'}">${x.change5 == null ? '—' : (x.change5 > 0 ? '▲ +' : '▼ ') + x.change5.toFixed(2)}</td><td class="mono">${x.model ? x.model.fc.p50[6].toFixed(2) + ' m' : '—'}</td><td class="mono">${x.model ? pct(x.model.exceed.moderate.within[6]) : '—'}</td><td>${skillBadge(x)}</td></tr>`).join('');
  }

  /* ---------- exposure ---------- */
  const CLASS_LABEL = { radar: 'Under water in the last radar pass', first: 'Floods first', gu2024: 'Flooded in Gu 2024 (moderate flood)', deyr2023: 'Flooded in Deyr 2023 (record flood)', prone: 'Flooded at least once, 2013–2023', floodplain: 'Floodplain' };

  function classStat(t, name, R, label) {
    const c = t.classes[name], w = women(c.pop, R);
    return `<div class="cls"><div class="eyebrow">${label || CLASS_LABEL[name]} <span class="note">· ${c.km2} km²</span></div><div class="stat">
      <div><b>${sig2(c.pop)}</b><span>people <em>grid</em></span></div><div><b>${sig2(w.wra)}</b><span>women 15–49 <em>ratio</em></span></div><div><b>${sig2(w.preg)}</b><span>pregnant <em>ratio</em></span></div><div><b>${sig2(w.births)}</b><span>births in 30 d, ~${Math.round(w.comp)} complicated <em>ratio</em></span></div><div><b>${sig2(w.girls)}</b><span>adolescent girls <em>ratio</em></span></div><div><b>${c.sites}</b><span>IDP sites, ${sig2(c.ind)} people <em>CCCM</em></span></div><div><b>${c.hf}</b><span>health facilities <em>OSM</em></span></div></div></div>`;
  }

  function impact(t, R) {
    let h = '';
    if (t.hand.applicable) h += classStat(t, 'first', R, `Floods first (≤ ${t.hand.first_m} m above the river)`) + classStat(t, 'floodplain', R, `Floodplain (≤ ${t.hand.floodplain_m} m above the river, or flooded before)`);
    else h += `<p class="note">${t.hand.note}</p>` + classStat(t, 'prone', R);
    h += classStat(t, 'gu2024', R) + classStat(t, 'deyr2023', R);
    h += `<div class="kv"><span>Embankments, Aug 2026</span><b>${bk(t.breakages_by_status)}</b>${t.higher_grounds ? `<span>Evacuation higher grounds</span><b>${t.higher_grounds.n} areas, ${fmt(t.higher_grounds.ha)} ha (SWALIM)</b>` : ''}<span>Last radar pass</span><b>${(t.scene.scene_time ? fd(t.scene.scene_time.slice(0, 10)) : "not available")}: ${t.classes.radar.km2} km² newly under water, ~${sig2(t.classes.radar.pop)} people within 100 m</b></div>`;
    return h;
  }
  function bk(b) { const g = (...k) => k.reduce((a, x) => a + (b[x] || 0), 0); return `${g('O', 'CI')} open · ${g('Of')} overflow · ${g('P', 'Po', 'POf')} potential · ${g('Cm', 'Cs', 'Co', 'CB')} closed`; }

  function sitesRows(t, R, limit = 30) {
    const rank = x => (x.radar ? 4 : 0) + (x.gu2024 ? 3 : 0) + (x.deyr2023 ? 2 : 0) + (x.first ? 1 : 0);
    return t.sites.slice().sort((a, b) => rank(b) - rank(a) || ((a.h ?? 99) - (b.h ?? 99))).slice(0, limit).map(x => `<tr class="click" data-lat="${x.lat}" data-lon="${x.lon}"><td>${x.n}</td><td class="mono">${fmt(x.ind)}</td><td class="mono">${sig2((x.ind || 0) * R.wra)}</td><td class="mono">${sig2((x.ind || 0) * R.pregnant)}</td><td>${x.radar ? '<span class="pill high">now</span> ' : ''}${x.gu2024 ? '<span class="pill moderate">2024</span> ' : ''}${x.deyr2023 ? '<span class="pill moderate">2023</span> ' : ''}${x.first ? '<span class="pill normal">floods first</span>' : ''}</td><td class="mono">${x.h == null ? '—' : x.h.toFixed(1) + ' m'}</td></tr>`).join('');
  }

  /* ---------- triggers ---------- */
  function triggers(s, t, R) {
    const m = s.model, sk = m.skill, at = L => sk.find(r => r.lead === L) || {};
    const pM7 = m.exceed.moderate.within[6], pH7 = m.exceed.high.within[6], pH15 = m.exceed.high.within[14], pC15 = m.exceed.at_cap.within[14];
    const base = t.hand.applicable ? t.classes.floodplain : t.classes.prone, w = women(base.pop, R), wd = women(t.classes.deyr2023.pop, R), wg = women(t.classes.gu2024.pop, R);
    const ev5 = at(5);
    const conf = `Forecast skill at this lead: ${ev5.events ? `${ev5.hits} of ${ev5.events} moderate events caught at 5 days, ${ev5.false_alarm_days} false-alarm days in ${ev5.n_days}` : 'no moderate events in the test period'}${m.beats_persistence ? '' : ' · this station does not beat persistence; treat as monitoring'}`;
    const steps = [
      { lvl: 'Watch', lead: 'about 7 days', cond: 'P(moderate within 7 d) ≥ 30 %', on: pM7 >= .3, p: pM7, items: [`Alert RH and GBV focal points in ${t.name}`, `Check stock against the Gu 2024 footprint: clean delivery kits for ~${Math.round(wg.births * 1.2)} births, dignity kits for ${sig2(wg.wra)} women`, `Confirm which facilities offer delivery and referral`] },
      { lvl: 'Prepare', lead: '3–7 days', cond: 'P(high within 7 d) ≥ 40 % or P(moderate within 7 d) ≥ 70 %', on: pH7 >= .4 || pM7 >= .7, p: Math.max(pH7, pM7), items: [`Pre-position kits and a mobile RH team${t.higher_grounds ? ' on the higher grounds SWALIM mapped' : ''}`, `Agree referral transport for ~${Math.round(w.comp)} complicated births expected in the floodplain`, `Brief the ${base.sites} IDP sites in the floodplain (${sig2(base.ind)} people); GBV safe-space contacts`] },
      { lvl: 'Act', lead: 'now to 3 days', cond: 'P(high within 15 d) ≥ 60 % or river above high risk', on: pH15 >= .6 || s.level === 'high' || s.level === 'bankfull', p: pH15, items: [`Deploy the mobile RH team; open the safe space`, `Move women near term from sites flooded in 2023/2024 to facilities on higher ground`, `Daily radar check of the sites; report to SODMA and the cluster`] },
      { lvl: 'Record flood', lead: 'planning', cond: 'P(reaching the gauge cap within 15 d) ≥ 30 %', on: pC15 >= .3, p: pC15, items: [`Plan for the Deyr 2023 footprint: ${sig2(wd.wra)} women 15–49, ${sig2(wd.preg)} pregnant, ${t.classes.deyr2023.sites} IDP sites`, `Scale kits to ~${Math.round(wd.births * 1.2)} births`, `Request CERF / EF top-up`] }];
    return `<p class="note">${conf}.</p>` + steps.map(x => `<div class="step ${x.on ? 'on' : x.p >= .15 ? 'warn' : ''}"><div class="eyebrow">${x.lvl} · ${x.on ? '<b style="color:var(--crit)">triggered</b>' : 'not triggered'} (${pct(x.p)}) · lead ${x.lead}</div><b>${x.cond}</b><ul>${x.items.map(i => `<li>${i}</li>`).join('')}</ul></div>`).join('') + `<p class="note">Trigger levels are a proposal for the anticipatory-action discussion. Kit quantities use the MISP planning ratios on the population grid; they are planning figures, not counts.</p>`;
  }

  function bulletin(D, s, t) {
    const m = s.model, R = D.ratio, base = t.hand.applicable ? t.classes.floodplain : t.classes.prone, w = women(base.pop, R);
    const on = ['Watch', 'Prepare', 'Act'].filter((l, i) => [m.exceed.moderate.within[6] >= .3, m.exceed.high.within[6] >= .4 || m.exceed.moderate.within[6] >= .7, m.exceed.high.within[14] >= .6 || s.level === 'high'][i]);
    return `DAAD WATCH — ${fd(D.generated.slice(0, 10))} (run ${D.run_id})\n${s.name}: ${s.stage} m (${s.change5 >= 0 ? '+' : ''}${s.change5} m in 5 d). Moderate ${s.thr.moderate} / high ${s.thr.high} / bankfull ${s.thr.bankfull} m.\nForecast: ${pct(m.exceed.moderate.within[6])} chance of moderate within 7 d; ${pct(m.exceed.high.within[14])} of high within 15 d; median ${m.fc.p50[6].toFixed(1)} m on ${fd(m.fc.time[6])}${m.beats_persistence ? '' : ' (monitoring only: model does not beat persistence here)'}.\nTriggers on: ${on.join(', ') || 'none'}.\n${t.name} ${t.hand.applicable ? 'floodplain' : 'flood-prone area (2013–2023)'}: ~${sig2(base.pop)} people, ~${sig2(w.wra)} women 15–49, ~${sig2(w.preg)} pregnant (planning ratios), ${base.sites} IDP sites (${sig2(base.ind)}).\nRadar ${(t.scene.scene_time ? fd(t.scene.scene_time.slice(0, 10)) : "not available")}: ${t.classes.radar.km2} km² newly under water.\nSources: FAO SWALIM gauges, footprints and breakages; Sentinel-1; ECMWF/GFS; WorldPop 2020; CCCM Q4 2024. Statistical forecast; SWALIM issues official warnings.`;
  }

  /* ---------- evidence ---------- */
  function skillTable(stations) {
    const Ls = [3, 5, 7, 10];
    return `<table><thead><tr><th>Station</th>${Ls.map(L => `<th>${L} d</th>`).join('')}<th>Events caught, 5 d</th><th>False-alarm days</th><th>Band coverage 5 d</th></tr></thead><tbody>${stations.filter(x => x.model).map(x => `<tr><td><b>${x.name}</b></td>${Ls.map(L => { const r = x.model.skill.find(k => k.lead === L); return `<td class="mono"><b style="color:${r.nse > r.nse_persist ? 'var(--ok)' : 'inherit'}">${r.nse.toFixed(2)}</b>/${r.nse_persist.toFixed(2)}</td>` }).join('')}<td class="mono">${(() => { const r = x.model.skill.find(k => k.lead === 5); return r.events ? `${r.hits} of ${r.events}` : 'no events' })()}</td><td class="mono">${x.model.skill.find(k => k.lead === 5).false_alarm_days}</td><td class="mono">${x.model.skill.find(k => k.lead === 5).cover80.toFixed(2)}</td></tr>`).join('')}</tbody></table>
    <p class="note">Nash–Sutcliffe efficiency of the forecast median / of persistence ("tomorrow equals today"), by lead, on 2025–26 which the model never saw; green where the model wins. Scored with climatology-sampled future rainfall, i.e. without knowledge of future weather: the honest operational estimate, not the perfect-rain upper bound. Events caught = moderate-level crossings predicted within 2 days of their start. Coverage = share of outcomes inside the 80 % band (ideal 0.80). Six years of record is short.</p>`;
  }

  function validation(v) {
    return `<div class="kv"><span>SWALIM Deyr 2023 season footprint</span><b>${v.swalim_km2} km²</b><span>Open water in one Sentinel-1 pass, ${fd(v.scene.scene_time.slice(0, 10))}</span><b>${v.ours_km2} km²</b><span>Share of that water inside the footprint</span><b>${pct(v.precision)}</b><span>Share of the season footprint visible in that one pass</span><b>${pct(v.recall)}</b></div><p class="note">What the radar calls water is almost always real, but one pass two weeks after the peak sees a fraction of the season's maximum, and standing water on flooded fields recedes between passes. Radar on the map is a snapshot of open water on the pass date, never the season total.</p>`;
  }

  /* ---------- season ---------- */
  function season(S, towns, R) {
    if (!S) return '<p class="note">Seasonal layer not available in this run.</p>';
    const an = S.analogues.map(a => `<tr><td><b>${a.year}</b></td><td class="mono">${a.oni >= 0 ? '+' : ''}${a.oni.toFixed(2)}</td><td class="mono">${a.juba_index == null ? '—' : a.juba_index.toFixed(2)}</td><td class="mono">${a.belet_weyne_peak_m ?? '—'}</td><td>${a.note}</td></tr>`).join('');
    const d23 = Object.values(towns).map(t => { const c = t.classes.deyr2023, w = women(c.pop, R); return `<tr><td>${t.name}</td><td class="mono">${c.km2}</td><td class="mono">${sig2(c.pop)}</td><td class="mono">${sig2(w.wra)}</td><td class="mono">${sig2(w.preg)}</td><td class="mono">${c.sites} (${sig2(c.ind)})</td></tr>` }).join('');
    return `<div class="tiles"><div class="tile ${/El Niño/.test(S.enso_state) ? 'crit' : 'ok'}"><div class="eyebrow">ENSO · ${S.oni_latest.season} ${S.oni_latest.year}</div><div class="big">${S.enso_state}</div><div class="lbl">Niño-3.4 anomaly ${S.oni_latest.oni >= 0 ? '+' : ''}${S.oni_latest.oni.toFixed(2)} °C (NOAA ONI)</div></div>${S.iod ? `<div class="tile ${S.iod.state.startsWith('positive') ? 'warn' : 'ok'}"><div class="eyebrow">Indian Ocean Dipole · to ${S.iod.year}-${String(S.iod.month).padStart(2, '0')}</div><div class="big">${S.iod.state}</div><div class="lbl">DMI ${S.iod.dmi >= 0 ? '+' : ''}${S.iod.dmi.toFixed(2)} (NOAA PSL, HadISST; lags 2–4 months)</div></div>` : ''}<div class="tile"><div class="eyebrow">El Niño Deyr seasons since 1997</div><div class="big">${S.elnino_deyr_above_normal || '—'}</div><div class="lbl">had Juba flows ≥ 20 % above the OND mean (${S.elnino_years.join(', ')})</div></div></div>
    <p class="note">A strong El Niño during Deyr is the single best-known precursor of large Juba–Shabelle floods (1997, 2015, 2023; 2023 also had a positive IOD). This is a seasonal signal, not a forecast of this week: it says how much to plan for, not when.</p>
    <h3>Analogue Deyr seasons (ONI within ±0.5 of now)</h3><div class="tblwrap"><table><thead><tr><th>Year</th><th>ONI</th><th>Juba OND flow index</th><th>Belet Weyne peak (m)</th><th>What happened</th></tr></thead><tbody>${an}</tbody></table></div><p class="note">${S.index_note}</p>
    <h3>If this season repeats Deyr 2023 — exposure inside SWALIM's 2023 footprint</h3><div class="tblwrap"><table><thead><tr><th>Town</th><th>km²</th><th>People</th><th>Women 15–49</th><th>Pregnant</th><th>IDP sites (people)</th></tr></thead><tbody>${d23}</tbody></table></div>
    <p class="note">Official outlooks: <a href="${S.outlook_links.icpac}" target="_blank" rel="noopener">ICPAC / GHACOF seasonal forecast</a> · <a href="${S.outlook_links.iri_enso}" target="_blank" rel="noopener">IRI ENSO forecast</a> · <a href="${S.outlook_links.noaa_oni}" target="_blank" rel="noopener">NOAA ONI</a>. Planning figures use the MISP ratios.</p>`;
  }

  /* ---------- flash floods ---------- */
  function flash(F, R, compact) {
    if (!F) return '<p class="note">Flash-flood watch not available in this run.</p>';
    const noteTxt = `<p class="note">Watch = rain in the last 24/72 h, or a ≥ 30 % ensemble chance in the next 7 days, above the catchment's own 95th-percentile wet-day total; alert = above the 99th. Catchments from SWALIM BasinATLAS level 8; rainfall from ERA5 (1997→, climatology), IFS analysis (last 72 h) and ECMWF + GFS ensembles. Hazard zone: SWALIM's HEC-RAS flash-flood extent where published; elsewhere an indicative wadi zone (FABDEM ≤ 2 m above SWALIM's wadi channels, within 1 km) that has not been validated against an event. Thresholds are climatological until a dated list of past flash floods (SODMA / OCHA) allows event-based ones; expect false alarms.</p>`;
    if (compact) {
      const cards = Object.entries(F.towns).map(([k, t]) => { const r = t.rain, c = t.classes.hecras || t.classes.wadi, w = women(c.pop, R); return `<div class="card flashcard" data-flash="${k}"><div class="row"><b>${t.name}</b> <span class="pill ${t.level === 'alert' ? 'high' : t.level === 'watch' ? 'moderate' : 'normal'}">${t.level}</span><span class="note" style="margin-left:auto">${t.region}${t.rain_stale ? ' · rain as of ' + t.rain_as_of : ''}</span></div>
        <div class="kv"><span>Rain last 24 / 72 h</span><span class="mono">${r.last24} / ${r.last72} mm</span></div>
        <div class="kv"><span>Chance of a 95th / 99th-pct 3-day total, next 7 d</span><span class="mono">${pct(r.probs.p3_gt_p95)} / ${pct(r.probs.p3_gt_p99)}</span></div>
        <div class="kv"><span>Thresholds (3-day, catchment ${fmt(t.catchment_km2)} km²)</span><span class="mono">${r.p95_3} / ${r.p99_3} mm</span></div>
        <div class="kv"><span>${t.has_hecras ? 'In SWALIM flash-flood extent' : 'In indicative wadi zone'}</span><span>${sig2(c.pop)} people · ${sig2(w.wra)} women 15–49 · ${c.sites} IDP sites · ${c.hf} health facilities</span></div>
        <button class="linkbtn" data-goto="${k}">Show on map</button></div>` }).join('');
      return cards + noteTxt;
    }
    const rows = Object.values(F.towns).map(t => { const r = t.rain, c = t.classes.hecras || t.classes.wadi, w = women(c.pop, R); return `<tr><td><b>${t.name}</b><br><span class="note">${t.region} · catchment ${fmt(t.catchment_km2)} km²${t.rain_stale ? ' · rain as of ' + t.rain_as_of : ''}</span></td><td><span class="pill ${t.level === 'alert' ? 'high' : t.level === 'watch' ? 'moderate' : 'normal'}">${t.level}</span></td><td class="mono">${r.last24} / ${r.last72}</td><td class="mono">${pct(r.probs.p3_gt_p95)} / ${pct(r.probs.p3_gt_p99)}</td><td class="mono">${r.p95_3} / ${r.p99_3} mm</td><td class="mono">${t.has_hecras ? 'SWALIM model' : 'wadi zone'}: ${sig2(c.pop)} people · ${sig2(w.wra)} women 15–49 · ${c.sites} IDP sites</td></tr>` }).join('');
    return `<div class="tblwrap"><table><thead><tr><th>Town</th><th>Level</th><th>Rain last 24 / 72 h (mm)</th><th>P(3-day total > 95th / 99th pct) next 7 d</th><th>95th / 99th pct 3-day (catchment)</th><th>In the hazard zone</th></tr></thead><tbody>${rows}</tbody></table></div>` + noteTxt;
  }

  return { fmt, sig2, fd, pct, women, fan, season, flash, crossText, exceedTable, skillBadge, stationRows, impact, sitesRows, triggers, bulletin, skillTable, validation, bk, LVL, CLASS_LABEL };
})();
