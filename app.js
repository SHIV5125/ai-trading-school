// Dashboard: loads prices, runs school in worker.js, replays live practice, draws everything.
const $ = id => document.getElementById(id), H4 = 4 * 3600e3, DAY = 864e5, START = Date.UTC(2017, 7, 17), API = 'https://api.binance.com/api/v3/';
const pct = (x, d = 1) => (x > 0 ? '+' : '') + (x * 100).toFixed(d) + '%', usd = x => '$' + Math.round(x).toLocaleString('en-US'), cls = x => x > 0 ? 'up' : x < 0 ? 'down' : '';
const date = t => new Date(t).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }), time = t => new Date(t).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const famOf = id => FAMILIES.find(f => f.id === id), color = id => `var(--${id})`;
let raw = {}, data, forming = {}, prices = {}, state = { schools: 0, champions: null, gens: {}, history: [] }, results = {}, holds = {}, busy = false;

async function getJSON(u) { const r = await fetch(u); if (!r.ok) throw Error(`${new URL(u, location).host} answered ${r.status}`); return r.json(); }
const klines = (coin, from, limit = 1000) => getJSON(`${API}klines?symbol=${coin}USDT&interval=4h&startTime=${from}&limit=${limit}`);
function addCandles(coin, rows) { // keep closed candles only; remember the one still forming
  const list = raw[coin]; let last = list.length ? list[list.length - 1][0] : 0;
  for (const r of rows) { const c = r.slice(0, 6).map(Number); if (r[6] >= Date.now()) forming[coin] = c; else if (c[0] > last) { list.push(c); last = c[0]; } }
}
async function loadHistory() {
  for (const coin of CFG.coins) {
    raw[coin] = []; const starts = []; for (let t = START; t < Date.now(); t += 1000 * H4) starts.push(t);
    for (let i = 0; i < starts.length; i += 6) (await Promise.all(starts.slice(i, i + 6).map(t => klines(coin, t)))).forEach(rows => addCandles(coin, rows));
  }
  data = prepData(raw);
}
async function save() { const r = await fetch('/state', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(state) }); if (!r.ok) throw Error('Progress could not be saved'); }

function replay() { // same brains + same prices = same trades, so live results are recomputed, never edited
  results = { exam: {}, live: {} }; holds = {}; if (!state.champions) return;
  const at = t => { const i = data.t.findIndex(x => x >= t); return i < 0 ? data.t.length : i; }, n = data.t.length;
  const range = { exam: [at(state.examFrom), at(state.examTo) + 1], live: [at(state.liveFrom), n] };
  for (const v of ['exam', 'live']) {
    const [a, b] = range[v]; if (a >= b) continue; holds[v] = holdCurve(data, a, b);
    for (const c of state.champions) results[v][c.fam] = simulate(Float64Array.from(c.genome), maskOf(famOf(c.fam)), data, a, b, true);
  }
}
const winRate = r => r && r.trades.length ? r.trades.filter(t => t.pnl > 0).length / r.trades.length : null;
function liveEquity(r) { return !r ? CFG.startCash : r.equity + r.open.reduce((s, p) => s + (prices[p.coin] ? p.size * (1 - CFG.cost) / p.entry * (prices[p.coin] - p.now) : 0), 0); }

function lineChart(el, series, fy, fx, h = 300) {
  const all = series.flatMap(s => s.pts); if (!all.length) return;
  const W = Math.max(240, el.clientWidth || 600), L = 58, R = 10, T = 10, B = 24, xs = all.map(p => p[0]), ys = all.map(p => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs) || 1; let y0 = Math.min(...ys), y1 = Math.max(...ys); const pad = (y1 - y0) * 0.06 || Math.abs(y1) * 0.02 || 1; y0 -= pad; y1 += pad;
  const X = x => L + (x - x0) / (x1 - x0 || 1) * (W - L - R), Y = y => T + (y1 - y) / (y1 - y0) * (h - T - B);
  let g = ''; for (let i = 0; i <= 4; i++) { const v = y0 + (y1 - y0) * i / 4; g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${fy(v)}</text>`; }
  g += `<text x="${L}" y="${h - 5}">${fx(x0)}</text><text x="${W - R}" y="${h - 5}" text-anchor="end">${fx(x1)}</text>`;
  g += series.map(s => `<polyline fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round" ${s.dash ? 'stroke-dasharray="5 4"' : ''} points="${s.pts.map(p => X(p[0]).toFixed(1) + ',' + Y(p[1]).toFixed(1)).join(' ')}"/>`).join('');
  el.innerHTML = `<div class="plot"><svg viewBox="0 0 ${W} ${h}" height="${h}" role="img" aria-label="${series.map(s => s.name).join(', ')}">${g}<line class="x" y1="${T}" y2="${h - B}" stroke="var(--axis)" visibility="hidden"/></svg><div class="tip" hidden></div></div>`;
  const svg = el.querySelector('svg'), tip = el.querySelector('.tip'), cross = el.querySelector('.x');
  svg.onpointermove = e => {
    const px = (e.clientX - svg.getBoundingClientRect().left) * W / svg.clientWidth, v = x0 + (px - L) / (W - L - R) * (x1 - x0), near = s => s.pts.reduce((a, b) => Math.abs(b[0] - v) < Math.abs(a[0] - v) ? b : a), at = near(series[0]);
    cross.setAttribute('x1', X(at[0])); cross.setAttribute('x2', X(at[0])); cross.setAttribute('visibility', 'visible'); tip.hidden = false;
    tip.innerHTML = fx(at[0]) + series.map(s => `<br><span class="key" style="border-color:${s.color}"></span>${s.name}: <b>${fy(near(s)[1])}</b>`).join('');
    const left = X(at[0]) * svg.clientWidth / W; tip.style.left = (left > svg.clientWidth / 2 ? left - tip.offsetWidth - 10 : left + 10) + 'px';
  };
  svg.onpointerleave = () => { tip.hidden = true; cross.setAttribute('visibility', 'hidden'); };
}
const thin = (a, n = 400) => { const s = Math.ceil(a.length / n); return a.filter((_, i) => i % s === 0 || i === a.length - 1); };
const table = (head, rows) => `<table><thead><tr>${head.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>`;

function drawTraders() {
  $('traders').innerHTML = FAMILIES.map(f => {
    const c = state.champions && state.champions.find(x => x.fam === f.id), head = `<h3><span class="dot" style="background:${color(f.id)}"></span>${f.name}</h3><div class="dim">${f.desc}</div>`;
    if (!c) return `<div class="card">${head}<p style="margin-top:12px">Not trained yet.</p></div>`;
    const r = results.live[f.id], ex = results.exam[f.id], eq = liveEquity(r), w = winRate(r), xw = winRate(ex);
    const next = r ? r.order.map((o, k) => o > 0 ? `Buying ${CFG.coins[k]}` : o < 0 && r.open.some(p => p.coin === CFG.coins[k]) ? `Selling ${CFG.coins[k]}` : '').filter(Boolean).join(', ') : '';
    const now = !r ? 'Waiting for the first 4-hour candle' : next ? next + ' (settles when this candle closes)' : r.paused ? 'On a break after a big drop' : r.open.length ? 'Holding ' + r.open.map(p => p.coin).join(' and ') : 'Watching, no position';
    const row = (a, b) => `<div class="row"><span class="dim">${a}</span><span>${b}</span></div>`;
    return `<div class="card">${head}<div class="big" style="margin-top:10px">${usd(eq)}</div><div class="${cls(eq - CFG.startCash)}">${pct(eq / CFG.startCash - 1, 2)} live</div><p style="margin-top:8px">${now}</p>`
      + row('Live trades', r ? r.n : 0) + row('Live win rate', w === null ? '–' : (w * 100).toFixed(0) + '%') + `<div style="border-top:1px solid var(--line);margin:8px 0"></div>`
      + row('Exam return', `<span class="${cls(c.exam.ret)}">${pct(c.exam.ret)}</span>`) + row('Buy and hold', holds.exam ? pct(holds.exam.ret) : '–') + row('Exam worst drop', '-' + (c.exam.maxDD * 100).toFixed(1) + '%')
      + row('Exam trades / win rate', `${c.exam.n} / ${xw === null ? '–' : (xw * 100).toFixed(0) + '%'}`) + row('Random traders that did as well', (c.exam.luck * 100).toFixed(0) + '%') + '</div>';
  }).join('');
}
function drawView() {
  const v = $('view').value, R = results[v] || {}, ids = FAMILIES.filter(f => R[f.id] && R[f.id].curve.length);
  $('viewNote').textContent = !state.champions ? '' : v === 'exam' ? `${date(state.examFrom)} to ${date(state.examTo)}, prices the traders never trained on` : `Since ${time(state.liveFrom)}, updated every 4 hours`;
  if (!ids.length) $('equity').innerHTML = $('coach').innerHTML = $('journal').innerHTML = `<span class="dim">${state.champions ? 'The first live result appears when the current 4-hour candle closes.' : 'Results appear after the history school.'}</span>`;
  else {
    const series = ids.map(f => ({ name: f.name, color: color(f.id), pts: thin(R[f.id].curve) })); series.push({ name: 'Buy and hold', color: 'var(--dim)', dash: 1, pts: thin(holds[v].curve) });
    $('equity').innerHTML = `<div class="legend">${series.map(s => `<span><span class="key" style="border-color:${s.color};${s.dash ? 'border-top-style:dashed' : ''}"></span>${s.name}</span>`).join('')}</div><div id="eqPlot"></div><details><summary>Show as table</summary><div class="scroll">${table(['Date', ...series.map(s => s.name)], thin(holds[v].curve, 12).map(([t]) => [date(t), ...series.map(s => usd(s.pts.reduce((a, b) => Math.abs(b[0] - t) < Math.abs(a[0] - t) ? b : a)[1]))]))}</div></details>`;
    lineChart($('eqPlot'), series, usd, date);
    const trades = ids.flatMap(f => R[f.id].trades.map(t => ({ ...t, fam: f }))).sort((a, b) => b.exitT - a.exitT);
    const groups = [['Bought after a big 1-month rise', t => t.feat[3] > 1], ['Bought after a big 1-month fall', t => t.feat[3] < -1], ['Bought when overbought', t => t.feat[6] > 0.6], ['Bought when oversold', t => t.feat[6] < -0.6], ['Bought while volatility was jumping', t => t.feat[8] > 0.5],
      ...CFG.coins.map(k => [`${k} trades`, t => t.coin === k]), ['Closed by the 8% stop loss', t => t.exitWhy.includes('stop')], ['All trades', () => true]];
    $('coach').innerHTML = table(['Situation', 'Trades', 'Win rate', 'Average result', 'Coach says'], groups.map(([name, fn]) => {
      const g = trades.filter(fn), n = g.length, avg = n ? g.reduce((s, t) => s + t.ret, 0) / n : 0;
      return [name, n, n ? (g.filter(t => t.pnl > 0).length / n * 100).toFixed(0) + '%' : '–', n ? `<span class="${cls(avg)}">${pct(avg, 2)}</span>` : '–', n < 20 ? 'Too few trades to judge' : name.startsWith('Closed') ? 'Losses cut by the risk manager' : avg < 0 ? 'Costly habit' : 'Has paid off so far'];
    }));
    $('journal').innerHTML = trades.length ? table(['Trader', 'Coin', 'Bought', 'Sold', 'Result', 'Why it bought', 'Why it sold'], trades.slice(0, 200).map(t => [`<span class="dot" style="background:${color(t.fam.id)}"></span>${t.fam.name}`, t.coin, `${time(t.entryT)}<br>${usd(t.entry)}`, `${time(t.exitT)}<br>${usd(t.exit)}`, `<span class="${cls(t.pnl)}">${pct(t.ret)}<br>${t.pnl < 0 ? '-' : '+'}${usd(Math.abs(t.pnl))}</span>`, t.why.filter(w => w.push > 0).map(w => w.name).join('<br>') || 'No single strong signal', t.exitWhy])) + (trades.length > 200 ? `<p class="dim">Latest 200 of ${trades.length} trades.</p>` : '') : '<span class="dim">No closed trades yet.</span>';
  }
}
function drawEvo() {
  FAMILIES.forEach(f => {
    let el = $('evo-' + f.id); if (!el) { $('evo').insertAdjacentHTML('beforeend', `<div class="card"><h3><span class="dot" style="background:${color(f.id)}"></span>${f.name}</h3><div id="evo-${f.id}"></div></div>`); el = $('evo-' + f.id); }
    const g = state.gens[f.id] || []; if (!g.length) { el.innerHTML = '<span class="dim">Waiting for school</span>'; return; }
    lineChart(el, [{ name: 'Practice', color: color(f.id), pts: g.map(x => [x[0], x[1]]) }, { name: 'Unseen test', color: 'var(--dim)', dash: 1, pts: g.map(x => [x[0], x[2]]) }], v => v.toFixed(2), x => 'Gen ' + Math.round(x), 170);
  });
}
function gate(id) { // rules a trader must pass on LIVE prices
  const r = results.live && results.live[id], days = state.liveFrom ? Math.max(0, (Date.now() - state.liveFrom) / DAY) : 0, eq = r ? r.equity : CFG.startCash, h = holds.live;
  const best = r ? r.trades.map(t => t.pnl).sort((a, b) => b - a).slice(0, 2).filter(x => x > 0).reduce((a, b) => a + b, 0) : 0;
  return [['6 months live', days >= 182, `${Math.floor(days)} of 182 days`], ['100 closed trades', !!r && r.n >= 100, `${r ? r.n : 0} of 100`], ['Profit after fees', eq > CFG.startCash, pct(eq / CFG.startCash - 1, 2)],
    ['Beats buy and hold', !!h && eq > h.equity, h ? `Holding: ${pct(h.ret, 2)}` : 'No data yet'], ['Worst drop under 15%', !!r && r.n > 0 && r.maxDD < 0.15, r ? '-' + (r.maxDD * 100).toFixed(1) + '%' : 'No data yet'], ['Profit without its 2 best trades', !!r && eq - best > CFG.startCash, r ? usd(eq - best) : 'No data yet']];
}
$('realBtn').onclick = () => {
  const G = FAMILIES.map(f => ({ f, g: gate(f.id) })), ok = G.filter(x => x.g.every(y => y[1]));
  $('realBody').innerHTML = `<h2 style="margin-top:0">Real money is ${ok.length ? 'ready for your decision' : 'locked'}</h2><p>${ok.length ? ok.map(x => x.f.name).join(', ') + ' passed every live test. That does not guarantee future profit.' : 'A trader must pass every live test first. Win rate is not one of them, because it can look great right up to a huge loss.'}</p><p><b>No exchange is connected.</b> This version cannot place real orders, even when the tests are passed.</p><div class="scroll">${table(['Live test', ...FAMILIES.map(f => f.name)], G[0].g.map((t, i) => [t[0], ...G.map(x => `${x.g[i][1] ? '✓ Pass' : '✗ Not yet'}<br><span class="dim">${x.g[i][2]}</span>`)]))}</div>`;
  $('real').showModal();
};
function drawStatus() {
  if (busy) return; $('go').disabled = !data; $('go').textContent = state.champions ? 'Start a new school' : 'Start history school';
  $('stTitle').textContent = state.champions ? 'Live practice is on' : 'Ready to train';
  $('stText').textContent = state.champions ? `School ${state.schools} finished. Next decision: ${time((Math.floor(Date.now() / H4) + 1) * H4)}. You can close the app; it catches up when you reopen it.` + (state.schools > 1 ? ` This exam has been used about ${state.schools} times, so trust live results more.` : '') : `${data.t.length.toLocaleString('en-US')} four-hour candles loaded, from ${date(data.t[0])}.`;
}
function drawPrices() { $('prices').textContent = CFG.coins.map(c => `${c} ${prices[c] ? usd(prices[c]) : '–'}`).join('   ·   '); }
function drawAll() { drawStatus(); drawSimple(); drawTraders(); drawView(); drawEvo(); }

function school() {
  busy = true; $('go').disabled = true; $('bar').hidden = false; $('bar').value = 0; state.gens = {}; drawEvo(); const t0 = performance.now(), found = [];
  const w = new Worker('worker.js'), fail = m => { busy = false; $('bar').hidden = true; $('banner').hidden = false; $('stTitle').textContent = 'School stopped'; $('stText').textContent = m; $('go').disabled = false; w.terminate(); };
  w.onerror = e => fail(e.message);
  w.onmessage = async ({ data: m }) => {
    if (m.type === 'gen') { (state.gens[m.fam] = state.gens[m.fam] || []).push([m.gen, +m.best.toFixed(4), +m.val.toFixed(4)]); $('bar').value = (found.length + m.gen / CFG.gens) / FAMILIES.length; $('stTitle').textContent = `Training the ${famOf(m.fam).name} trader`; $('stText').textContent = `Generation ${m.gen} of ${CFG.gens}. Keep this page open.`; drawEvo(); }
    else if (m.type === 'champ') found.push(m.champ);
    else {
      w.terminate(); if (state.champions) state.history.push({ school: state.schools, liveFrom: state.liveFrom, ended: Date.now(), traders: state.champions.map(c => ({ fam: c.fam, exam: c.exam, live: results.live[c.fam] ? { ret: results.live[c.fam].ret, n: results.live[c.fam].n } : null })) });
      Object.assign(state, { schools: state.schools + 1, champions: m.champions, examFrom: m.examFrom, examTo: m.examTo, liveFrom: Math.floor(Date.now() / H4) * H4, seconds: Math.round((performance.now() - t0) / 1000) });
      busy = false; $('bar').hidden = true; replay(); drawAll(); try { await save(); } catch (e) { $('stText').textContent = e.message + '. Is the server window still open?'; }
    }
  };
  w.postMessage({ raw, seed: state.schools + 1 });
}
$('go').onclick = () => { if (!state.champions) return school(); $('confirm').returnValue = 'no'; $('confirm').showModal(); };
$('confirm').onclose = () => { if ($('confirm').returnValue === 'yes') school(); };
$('view').onchange = drawView; let rz; onresize = () => { clearTimeout(rz); rz = setTimeout(() => { if (data) { drawView(); drawEvo(); } }, 200); };

// ---- Simple view: plain sentences for beginners ----
const COIN = { BTC: 'Bitcoin', ETH: 'Ethereum' }, clock = t => new Date(t).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }), nextDecision = () => (Math.floor(Date.now() / H4) + 1) * H4;
const diffSay = v => { const d = Math.round(v - CFG.startCash); return d ? `<span class="${cls(d)}">${d > 0 ? 'Up' : 'Down'} ${usd(Math.abs(d))}</span>` : '<span class="dim">No change yet</span>'; };
function doNothing() { // $5,000 in each coin at the live start, never sold
  const i = data.t.findIndex(t => t >= state.liveFrom); if (i < 0) return CFG.startCash;
  return data.coins.reduce((s, x, k) => s + CFG.startCash / CFG.coins.length * (1 - CFG.cost) ** 2 / x.o[i] * (prices[CFG.coins[k]] || x.c[x.c.length - 1]), 0);
}
function doing(r) {
  if (!r) return `Starts at ${clock(state.liveFrom + H4)}, when the first 4-hour period ends.`;
  const say = r.open.map(p => { const g = (prices[p.coin] || p.now) / p.entry * (1 - CFG.cost) - 1; return r.order[CFG.coins.indexOf(p.coin)] < 0 ? `Selling its ${COIN[p.coin]}.` : `Owns ${COIN[p.coin]}, ${g >= 0 ? 'up' : 'down'} ${Math.abs(g * 100).toFixed(1)}% since buying.`; });
  r.order.forEach((o, k) => { if (o > 0) say.push(`Buying ${COIN[CFG.coins[k]]}.`); });
  return say.join(' ') || (r.paused ? 'Taking a 30-day break after losing too much.' : 'Keeping its money in cash, waiting to buy.');
}
function drawSimple() {
  const on = !!state.champions && !!data, open = !$('details').hidden; $('simple').hidden = $('more').hidden = !on; $('banner').hidden = on && !busy && !open; if (!on) return;
  const list = FAMILIES.map(f => ({ f, r: results.live[f.id], v: liveEquity(results.live[f.id]) })), idle = doNothing(), top = Math.max(...list.map(x => x.v)), traded = list.some(x => x.r && (x.r.n || x.r.open.length));
  const leaders = list.filter(x => Math.round(x.v) === Math.round(top)), lead = traded && leaders.length === 1 ? leaders[0] : null;
  $('say').textContent = !traded ? 'No trades yet. The traders are waiting for a good moment.' : !lead ? 'Nobody is clearly ahead yet.' : top > CFG.startCash ? `${lead.f.name} is winning with ${usd(top)}.` : Math.round(top) < CFG.startCash ? `${lead.f.name} is in front, but still losing money.` : `${lead.f.name} is in front with its $10,000 untouched.`;
  $('sayMore').textContent = `Each trader started with $10,000 of pretend money. They decide again at ${clock(nextDecision())}.`;
  $('cards').innerHTML = list.map(x => `<div class="card ${x === lead ? 'lead' : ''}"><div class="row"><span class="who"><span class="dot" style="background:${color(x.f.id)}"></span>${x.f.name}</span>${x === lead ? '<span class="tag">In front</span>' : ''}</div><div class="money">${usd(x.v)}</div>${diffSay(x.v)}<p class="doing">${doing(x.r)}</p></div>`).join('')
    + `<div class="card"><span class="who">Doing nothing</span><div class="money">${usd(idle)}</div>${diffSay(idle)}<p class="doing">Bought both coins on day one and never sold. A good trader should beat this.</p></div>`;
  const ev = list.flatMap(x => !x.r ? [] : [...x.r.trades, ...x.r.open].flatMap(t => [{ t: t.entryT, s: `<b>${x.f.name}</b> bought ${COIN[t.coin]} at ${usd(t.entry)}.` }, ...(t.exitT ? [{ t: t.exitT, s: `<b>${x.f.name}</b> sold ${COIN[t.coin]} and <span class="${cls(t.pnl)}">${t.pnl < 0 ? 'lost' : 'made'} ${usd(Math.abs(t.pnl))}</span>.` }] : [])])).sort((a, b) => b.t - a.t).slice(0, 6);
  $('feed').innerHTML = ev.map(e => `<li>${e.s} <span class="dim">${time(e.t)}</span></li>`).join('') || '<li class="dim">Nothing yet. Purchases and sales will show up here.</li>';
  const ex = state.champions.map(c => ({ n: famOf(c.fam).name, v: CFG.startCash * (1 + c.exam.ret) })).sort((a, b) => b.v - a.v); if (holds.exam) ex.push({ n: 'Doing nothing', v: holds.exam.equity });
  $('examSay').innerHTML = `<p>We tested them on past prices they had never seen, from ${date(state.examFrom)} to ${date(state.examTo)}. $10,000 would have become:</p>${table(['Trader', 'Ended with', 'Result'], ex.map(x => [x.n, usd(x.v), diffSay(x.v)]))}<p style="margin:12px 0 0" class="dim">This is a test on the past. It does not tell you what will happen next.</p>`;
}
$('more').onclick = () => { const show = $('details').hidden; $('details').hidden = !show; $('more').textContent = show ? 'Hide details' : 'Show details'; $('more').setAttribute('aria-expanded', show); drawAll(); };

async function tick() { // live prices every 15s; a newly closed candle triggers new decisions
  try {
    const before = raw[CFG.coins[0]].length;
    for (const c of CFG.coins) { const last = raw[c][raw[c].length - 1][0]; addCandles(c, await klines(c, last + H4)); if (forming[c]) prices[c] = forming[c][4]; }
    drawPrices(); if (raw[CFG.coins[0]].length > before && !busy) { data = prepData(raw); replay(); drawAll(); } else if (!busy) { drawTraders(); drawSimple(); }
  } catch (e) { $('prices').textContent = 'Live prices unavailable, retrying: ' + e.message; }
}
(async () => {
  try {
    const s = await getJSON('/state'); if (s) state = s; await loadHistory(); replay(); drawAll(); await tick();
    (async function loop() { await new Promise(r => setTimeout(r, 15000)); await tick(); loop(); })();
  } catch (e) { $('banner').hidden = false; $('stTitle').textContent = 'Could not load'; $('stText').textContent = e.message + '. Check your internet connection, then reload.'; }
})();
