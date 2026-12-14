{
const claude = window.claude || {use: () => Promise.resolve(null)};
const D = JSON.parse(document.getElementById('data').textContent);
const R = D.rows, byPc = Object.fromEntries(R.map(r => [r.pc, r]));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = x => x == null ? '–' : x === 0 ? '0' : Number(Number(x).toPrecision(2)).toLocaleString('en');
const full = x => Number(x).toLocaleString('en');
const sg = x => x == null ? '–' : (x > 0 ? '+' : '') + x.toFixed(1);
const rp = x => x >= 10 ? '10 yr+' : x >= 1.5 ? `1-in-${x} yr` : 'normal';
const lum = c => { if (!c || c[0] !== '#') return 1; const v = [1,3,5].map(i => parseInt(c.slice(i,i+2),16)/255); return .2126*v[0]+.7152*v[1]+.0722*v[2]; };
const ink = c => !c || c[0] !== '#' ? 'var(--ink)' : lum(c) < .45 ? '#fff' : '#15191e';
const val = {
  stage: r => (r.stg || 'no action') + (r.acc ? ', hard to reach' : ''),
  spi3: r => r.spi3 == null ? 'no data' : `SPI-3 ${sg(r.spi3)}`,
  vci: r => r.vci == null ? 'no data' : `VCI ${r.vci}`,
  floodscan_rp: r => r.fs >= 1.5 ? `${rp(r.fs)} water, ${r.fsd}` : 'normal',
  moved: r => r.mf == null ? 'not tracked by IOM' : `${num(r.mf + r.md + r.mc)} arrivals`,
  insec: r => `${r.ev} violent incidents`,
  hz: r => `${r.h10}% of people in the 1-in-10-year river flood zone`,
  fz: r => `${r.fzp}% of people in modelled togga flooding`,
  dsig: r => r.ds ? `${r.ds} drought sign${r.ds > 1 ? 's' : ''}` : 'no drought sign',
  hnrp: r => r.hn ? `HNRP 2026 priority district, ${num(r.hnp)} people in need` : 'not an HNRP 2026 priority district',
  pres: r => r.psn ? `${D.pres.name}: ${r.pst}` : `no ${D.pres.name}`,
  ipc: r => r.ipc == null ? 'not analysed' : `IPC Phase ${r.ipc} ${D.ipcl[r.ipc]}` + (r.ipci ? `, IDPs Phase ${r.ipci}` : ''),
};
let layer = 'stage';
const paths = [...document.querySelectorAll('#dist path')];
function legend() {
  const L = D.layers[layer];
  document.getElementById('ltitle').textContent = L.title;
  let items = layer === 'stage'
    ? Object.entries(D.stages).filter(([k]) => D.scounts[k]).map(([k, c]) => [c, `${k} (${D.scounts[k]})`]).concat([[D.none, 'no action']])
    : L.cols.map((c, i) => [c, L.labels[i]]).filter(x => x[1]);
  let h = items.map(([c, t]) => `<span><i style="background:${c}"></i>${esc(t)}</span>`).join('');
  if (layer === 'stage' && R.some(r => r.acc)) h += `<span><i class="h"></i>hard to reach (${R.filter(r => r.acc).length})</span>`;
  if (L.nodata) h += `<span><i style="background:${D.nodata}"></i>${esc(L.nodata)}</span>`;
  document.getElementById('legend').innerHTML = h;
}
function paint() {
  paths.forEach(p => { const r = byPc[p.id.slice(2)]; p.style.fill = r ? r.col[layer] : D.none; });
  document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-selected', String(b.dataset.l === layer)));
  document.getElementById('hatch').classList.toggle('off', layer !== 'stage');
  document.getElementById('lbl').classList.toggle('off', layer !== 'stage');
  legend();
}
const row = (c, label, value, note) => `<i style="background:${c}"></i><span>${esc(label)}</span><b>${esc(value)}</b>` + (note ? `<small>${esc(note)}</small>` : '');
function card(pc, scroll) {
  const r = byPc[pc]; if (!r) return;
  const c = D.stages[r.stg] || D.none;
  const ev = [
    row(r.col.spi3, 'Rain, last 3 months', r.spi3 == null ? '–' : `SPI ${sg(r.spi3)}`, r.spi6 == null ? '' : `Six months: SPI ${sg(r.spi6)}`),
    row(D.none, `Rain since ${D.l3from}`, r.l3 == null ? '–' : `${r.l3}% of normal`, ''),
    row(r.col.vci, 'Vegetation', r.vci == null ? '–' : `VCI ${r.vci}`, r.vprev == null ? '' : `${D.prev_label}: VCI ${r.vprev}${r.vprev < D.vci_low ? ', stressed' : ''}`),
    row(r.col.dsig, 'Drought signs', `${r.ds} of 3`, ''),
    row(r.hn ? '#b2182b' : D.none, 'HNRP 2026 priority', r.hn ? 'Yes' : 'No', r.hn ? `OCHA: ${num(r.hnp)} people in need, severity 4` : 'Not among OCHA\'s 21 priority districts'),
    D.pres.on ? row(r.col.pres, D.pres.name, r.psn ? `${r.psn} service point${r.psn > 1 ? 's' : ''}` : 'none', r.psn ? `${r.pst} · as of ${D.pres.asof}` : `None recorded as of ${D.pres.asof}`) : '',
    row(r.col.ipc, 'Food security (IPC)', r.ipc == null ? 'not analysed' : `Phase ${r.ipc} ${D.ipcl[r.ipc]}`, (r.ipci ? `IDP sites: Phase ${r.ipci} ${D.ipcl[r.ipci]} · ` : '') + D.ipcp),
    row(r.col.floodscan_rp, 'Flood water from satellite', rp(r.fs), r.fs >= 1.5 ? `Peak on ${r.fsd}` : ''),
    r.riv ? row(r.up >= D.T.wet ? '#4393c3' : D.none, `Rain upstream, ${r.riv}`, `SPI ${sg(r.up)}`, 'Ethiopian highlands, last 30 days') : '',
    row(r.col.moved, 'New arrivals, 8 weeks', r.mf == null ? 'not tracked' : num(r.mf + r.md + r.mc), r.mf == null ? '' : `Floods ${num(r.mf)} · drought ${num(r.md)} · conflict ${num(r.mc)}`),
    r.dwc ? row(D.none, r.dwc === 'river' ? 'Daad Watch river trigger' : 'Daad Watch flash floods', r.dwc === 'river' ? (r.dwr || 'none') : (r.dwf || '–'), D.dw.live ? `Run of ${D.dw.date}` : `Not used: last copy ${D.dw.date || 'missing'}`) : '',
    row(r.col.insec, 'Violent incidents, 12 months', String(r.ev), (r.surge ? `Surge: ${r.fl} deaths last month, usually about ${r.fu} · ` : '') + `${r.fat} deaths in 12 months · year before ${r.evp} incidents`),
    (r.fzn || r.fzp >= 1) ? row(r.col.fz, 'People in the flash-flood zone', `${r.fzp}%`, 'Seasonal riverbeds (toggas), 1-in-10-year model' + (r.fzn ? ' · in the flash-flood zone' : '')) : '',
    row(r.col.hz, 'People in the river flood zone', `${r.h10}%`, `1-in-10-year model · 1-in-100: ${r.h100}% · in 2023 flood water: ${r.fp}%` + (r.srh ? ` · ${r.srh} SRH sites within 1 km of 2023 water` : '')),
  ].join('');
  const pk = r.stg ? `<div class="pk" style="--c:${c}"><p><b>${esc(r.stg)}</b>${r.acc ? ' · <span class="hard">hard to reach</span>' : ''}</p><p>${esc(D.pkg[r.stg])}</p>` +
    (r.acc ? `<p class="note">${esc(D.access)}</p>` : '') +
    (r.pp ? `<dl><dt>People in the affected area</dt><dd>${full(r.pp)}</dd>${r.p100 != null ? `<dt>If a 1-in-100-year flood</dt><dd>${full(r.p100)}</dd>` : ''}<dt>Women 15-49</dt><dd>${full(r.wr)}</dd><dt>Births, next 3 months</dt><dd>${full(r.b3)}</dd><dt>Complicated births</dt><dd>${full(r.comp)}</dd></dl>` : '') + '</div>' : '';
  document.getElementById('card').innerHTML =
    `<span class="chip" style="background:${c};color:${ink(c)}">${esc(r.stg || 'No action')}</span>` + (r.hz ? ` <span class="chip tagc">${esc(r.hz)}</span>` : '') +
    (r.acc ? ' <span class="chip tagc">hard to reach</span>' : '') + (r.surge ? ' <span class="chip tagc">conflict surge</span>' : '') +
    `<h3>${esc(r.n)}${r.pilot ? '<span class="pilot">pilot</span>' : ''}</h3><p class="reg2">${esc(r.r)}</p>` +
    (r.why ? `<p class="why">${esc(r.why)}${r.ad ? ' Flooded after a dry year.' : ''}</p>` : '') + `<div class="ev">${ev}</div>` + pk +
    (r.past.length ? `<p class="note"><b>Floods reported here:</b> ${esc(r.past.join('; '))}.</p>` : '') +
    (r.dwc ? `<p class="note"><a href="${esc(D.dw.page)}" target="_blank" rel="noopener">Open Daad Watch</a> for the river forecast and flood map.</p>` : '');
  paths.forEach(p => p.classList.toggle('on', p.id === 'p-' + pc));
  const on = document.getElementById('p-' + pc); if (on) on.parentNode.appendChild(on);
  document.querySelectorAll('[data-pc]').forEach(t => t.classList.toggle('on', t.dataset.pc === pc));
  if (scroll && innerWidth <= 860) document.getElementById('card').scrollIntoView({behavior: 'smooth', block: 'nearest'});
  else if (scroll) document.querySelector('.main').scrollIntoView({behavior: 'smooth', block: 'start'});
}
// package table
const PC = D.pkcols, num_k = ['plan_pop', 'wra_at_risk', 'births_3m', 'comp_3m'];
const pt = document.getElementById('pktbl');
pt.querySelector('thead').innerHTML = '<tr><th>District</th>' + num_k.map(k => `<th class="n">${esc(PC[k])}</th>`).join('') + '</tr>';
pt.querySelector('tbody').innerHTML = D.pk.map(r => `<tr data-pc="${esc(r.PCODE)}" tabindex="0"><td><span class="sw" style="background:${D.stages[r.stage]}"></span><b>${esc(r.district)}</b> ${esc(r.stage)}${r.hnrp === 'Yes' ? ' · HNRP priority' : ''}${D.pres.on ? (r.presence && r.presence !== 'No' ? ` · ${esc(D.pres.name)}` : ` · <span class="hard">no ${esc(D.pres.name)}</span>`) : ''}${r.access ? ' · <span class="hard">hard to reach</span>' : ''}<span class="wy">${esc(r.reason)}</span></td>` +
  num_k.map(k => `<td class="n">${r[k] == null ? 'not tracked' : full(r[k])}</td>`).join('') + '</tr>').join('');
if (D.pk.length) pt.querySelector('tfoot').innerHTML = '<tr><td>Total</td>' + num_k.map(k => `<td class="n">${full(D.pk.reduce((a, r) => a + Number(r[k]), 0))}</td>`).join('') + '</tr>';
// readiness list
const rli = r =>
  `<li data-pc="${esc(r.pc)}" tabindex="0"><b><span class="sw" style="background:${D.stages[r.stg]}"></span>${esc(r.n)}${r.pilot ? '<span class="pilot">pilot</span>' : ''}${r.acc ? ' <span class="hard">· hard to reach</span>' : ''}${r.surge ? ' <span class="hard">· conflict surge</span>' : ''}</b><span>${r.stg === 'Follow-up' ? 'Follow-up. ' : ''}${esc(r.why)}${r.ipc ? ` IPC Phase ${r.ipc}.` : ''}</span></li>`;
const chk = R.filter(r => r.stg === 'Readiness' || r.stg === 'Follow-up');
const isD = r => r.stg === 'Readiness' && r.ds > 0;   // a district with both kinds of sign is listed once, under drought; its line names the flood sign
document.getElementById('rlist_d').innerHTML = chk.filter(isD).map(rli).join('') || '<li>None.</li>';
document.getElementById('rlist').innerHTML = chk.filter(r => !isD(r)).map(rli).join('') || '<li>None.</li>';
// events
document.querySelector('.tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (b) { layer = b.dataset.l; paint(); } });
const tip = document.getElementById('tip'), box = document.querySelector('.map'), dist = document.getElementById('dist');
dist.addEventListener('pointermove', e => {
  const p = e.target.closest('path'), r = p && byPc[p.id.slice(2)]; if (!r) { tip.hidden = true; return; }
  const b = box.getBoundingClientRect();
  tip.textContent = `${r.n}: ${val[layer](r)}`; tip.hidden = false;
  tip.style.left = Math.min(Math.max(e.clientX - b.left, 90), b.width - 90) + 'px'; tip.style.top = (e.clientY - b.top) + 'px';
});
dist.addEventListener('pointerleave', () => tip.hidden = true);
dist.addEventListener('click', e => { const p = e.target.closest('path'); if (p) card(p.id.slice(2)); });
document.querySelectorAll('#pktbl tbody, #rlist, #rlist_d').forEach(el => {
  el.addEventListener('click', e => { const t = e.target.closest('[data-pc]'); if (t) card(t.dataset.pc, true); });
  el.addEventListener('keydown', e => { if (e.key === 'Enter') { const t = e.target.closest('[data-pc]'); if (t) card(t.dataset.pc, true); } });
});
// CSV download
const dlb = document.getElementById('dl'); let dlns = null;
// works inside Claude (downloads capability) and on any ordinary web host (a plain file download)
if (D.pk.length) dlb.hidden = false;
if (typeof claude !== 'undefined' && claude.use) claude.use('downloads').then(ns => { dlns = ns; }).catch(() => {});
dlb.addEventListener('click', () => {
  const q = v => /[",\n]/.test(String(v)) ? '"' + String(v).replace(/"/g, '""') + '"' : String(v);
  const keys = Object.keys(PC);
  const csv = [['PCODE', ...keys.map(k => PC[k])].map(q).join(','), ...D.pk.map(r => [r.PCODE, ...keys.map(k => r[k] == null ? 'not tracked' : r[k])].map(q).join(','))].join('\n');
  const blob = new Blob([csv], {type: 'text/csv'}), fn = 'somalia_aa_package.csv';
  if (dlns) { dlns.save({filename: fn, data: blob}).catch(() => {}); return; }
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = fn; document.body.appendChild(a); a.click(); a.remove();
});
// theme: Auto follows the viewer or the device; Light and Dark are remembered in this browser
{
  const root = document.body, btns = [...document.querySelectorAll('.theme button')];
  const set = m => { if (m === 'auto') delete root.dataset.mode; else root.dataset.mode = m; btns.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.m === m))); };
  let m = 'auto'; try { m = localStorage.getItem('crm-theme') || 'auto'; } catch (e) {}
  set(m);
  btns.forEach(b => b.addEventListener('click', () => { set(b.dataset.m); try { localStorage.setItem('crm-theme', b.dataset.m); } catch (e) {} }));
}
// how old the situation is, counted on the day the page is opened
{
  const [Y, M, Dd] = D.asof.split('-').map(Number), asof = new Date(Y, M - 1, Dd), now = new Date();
  const days = Math.max(0, Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - asof) / 864e5));
  const el = document.getElementById('age'), old = days > D.stale;
  el.classList.toggle('old', old);
  el.innerHTML = `Situation as of ${esc(asof.toLocaleDateString('en-GB', {day: 'numeric', month: 'long'}))} (${days === 0 ? 'today' : days === 1 ? '1 day ago' : days + ' days ago'}). ` +
    (old ? 'This is old: ' : '') + `For anything newer, check <a href="${esc(D.dw.page)}" target="_blank" rel="noopener">Daad Watch</a>, SWALIM river gauges and partner reports.`;
}
paint(); card((D.pk[0] && D.pk[0].PCODE) || R[0].pc);
}
