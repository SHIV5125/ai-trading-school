// Trading engine: features, neural trader, fake exchange, evolution.
// Loaded by both the page and worker.js. No DOM access here.
const CFG = {
  coins: ['BTC', 'ETH'], startCash: 10000, cost: 0.0015, // 0.10% fee + 0.05% slippage, per side
  warmup: 200, stop: 0.08, maxDD: 0.15, pauseBars: 180, cooldown: 6, maxPos: 0.5,
  hidden: 8, pop: 40, gens: 40, segments: 4, trainEnd: 0.6, valEnd: 0.8,
};
const FEATURES = ['Last candle move', '1-day move', '1-week move', '1-month move', 'Price vs 50-candle average',
  'Price vs 200-candle average', 'RSI (overbought/oversold)', 'Drop from 1-month high', 'Volatility change',
  'Volume change', 'Already holding', 'Open profit/loss', 'Memory of recent results'];
const NF = 10, NI = FEATURES.length, GENOME = (NI + 1) * CFG.hidden + CFG.hidden + 1;
const FAMILIES = [
  { id: 'trend', name: 'Trend', desc: 'Follows moves already under way', use: [1, 2, 3, 4, 5, 10, 11, 12] },
  { id: 'reversal', name: 'Reversal', desc: 'Looks for overreactions', use: [0, 1, 6, 7, 10, 11, 12] },
  { id: 'volatility', name: 'Volatility', desc: 'Watches calm, panic and volume', use: [0, 2, 7, 8, 9, 10, 11, 12] },
  { id: 'allround', name: 'All-rounder', desc: 'Sees every signal', use: FEATURES.map((_, i) => i) },
];

function rng(seed) { // mulberry32
  let a = seed >>> 0;
  return () => { a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
const gauss = r => Math.sqrt(-2 * Math.log(1 - r())) * Math.cos(2 * Math.PI * r());
const squash = x => x / (1 + Math.abs(x));

// rows: [time, open, high, low, close, volume]. Row i of the features only uses candles <= i.
function prepCoin(rows) {
  const n = rows.length, col = k => Float64Array.from(rows, r => r[k]);
  const o = col(1), h = col(2), l = col(3), c = col(4), v = col(5), F = new Float64Array(n * NF);
  const lr = new Float64Array(n);
  for (let i = 1; i < n; i++) lr[i] = Math.log(c[i] / c[i - 1]);
  const mean = (a, i, w) => { let s = 0; for (let k = i - w + 1; k <= i; k++) s += a[k]; return s / w; };
  const std = (i, w) => { const m = mean(lr, i, w); let s = 0; for (let k = i - w + 1; k <= i; k++) s += (lr[k] - m) ** 2; return Math.sqrt(s / w) + 1e-6; };
  for (let i = CFG.warmup; i < n; i++) {
    const vol = std(i, 100), mv = w => Math.log(c[i] / c[i - w]) / (vol * Math.sqrt(w));
    let up = 0, dn = 0, hi = 0;
    for (let k = i - 13; k <= i; k++) lr[k] > 0 ? up += lr[k] : dn -= lr[k];
    for (let k = i - 179; k <= i; k++) if (h[k] > hi) hi = h[k];
    F.set([mv(1), mv(6), mv(42), mv(180), (c[i] / mean(c, i, 50) - 1) / (vol * 7), (c[i] / mean(c, i, 200) - 1) / (vol * 14),
      ((up / (up + dn + 1e-9)) - 0.5) * 4, (c[i] / hi - 1) * 5, Math.log(std(i, 20) / vol) * 2,
      Math.log((mean(v, i, 6) + 1e-9) / (mean(v, i, 100) + 1e-9))].map(x => Math.max(-3, Math.min(3, x))), i * NF);
  }
  return { o, h, l, c, F };
}
function prepData(raw) { // align coins on candles that every coin has
  const maps = CFG.coins.map(k => new Map(raw[k].map(r => [r[0], r])));
  const t = raw[CFG.coins[0]].map(r => r[0]).filter(x => maps.every(m => m.has(x)));
  return { t, coins: maps.map(m => prepCoin(t.map(x => m.get(x)))) };
}

const maskOf = fam => FEATURES.map((_, i) => fam.use.includes(i) ? 1 : 0);
function think(g, mask, F, off, s0, s1, s2, detail) {
  const H = CFG.hidden; let out = g[GENOME - 1], p = 0;
  for (let j = 0; j < H; j++) {
    let s = g[p + NI];
    for (let k = 0; k < NF; k++) if (mask[k]) s += g[p + k] * F[off + k];
    s += g[p + 10] * s0 + g[p + 11] * s1 + g[p + 12] * s2;
    p += NI + 1; out += g[(NI + 1) * H + j] * squash(s);
  }
  return squash(out);
}
// Which signals pushed this decision: change in output when each one is removed.
function explain(g, mask, F, off, s) {
  const base = think(g, mask, F, off, ...s);
  return FEATURES.map((name, k) => {
    if (!mask[k]) return null;
    let y; if (k < NF) { const m = mask.slice(); m[k] = 0; y = think(g, m, F, off, ...s); }
    else { const q = s.slice(); q[k - NF] = 0; y = think(g, mask, F, off, ...q); }
    return { name, push: base - y };
  }).filter(Boolean).sort((a, b) => Math.abs(b.push) - Math.abs(a.push)).slice(0, 3);
}

// Trades bars [from, to). Decisions at a candle's close are filled at the NEXT candle's open.
function simulate(g, mask, data, from, to, rec) {
  const K = CFG.coins.length, X = data.coins, C = CFG.cost;
  let cash = CFG.startCash, peak = cash, truePeak = cash, maxDD = 0, pause = -1, mem = 0, eq = cash, pauses = 0;
  const qty = new Array(K).fill(0), entry = new Array(K).fill(0), order = new Array(K).fill(0), cool = new Array(K).fill(-1);
  const open = new Array(K).fill(null), trades = [], curve = rec ? [] : null, signals = new Array(K).fill(0), whys = new Array(K).fill(null);
  let nTrades = 0;
  const sell = (k, px, i, why) => {
    const got = qty[k] * px * (1 - C), paid = qty[k] * entry[k], ret = got / paid - 1;
    cash += got; qty[k] = 0; nTrades++; mem = 0.7 * mem + 0.3 * Math.max(-1, Math.min(1, ret * 10));
    if (rec) trades.push({ ...open[k], exitT: data.t[i], exit: px, pnl: got - paid, ret, exitWhy: why }); open[k] = null;
  };
  for (let i = from; i < to; i++) {
    for (let k = 0; k < K; k++) {
      const x = X[k];
      if (order[k] < 0 && qty[k]) sell(k, x.o[i], i, i <= pause ? 'Risk manager: account drop limit' : 'Trader chose to sell');
      else if (order[k] > 0 && !qty[k]) {
        const spend = Math.min(cash, eq * order[k]);
        if (spend > 10) {
          const px = x.o[i]; qty[k] = spend * (1 - C) / px; entry[k] = spend / qty[k]; cash -= spend;
          if (rec) open[k] = { coin: CFG.coins[k], entryT: data.t[i], entry: px, size: spend, conf: signals[k], why: whys[k], feat: Array.from(x.F.subarray((i - 1) * NF, i * NF)) };
        }
      }
      order[k] = 0;
      if (qty[k]) { const sp = entry[k] * (1 - CFG.stop); if (x.l[i] <= sp) { sell(k, Math.min(sp, x.o[i]), i, 'Risk manager: 8% stop loss'); cool[k] = i + CFG.cooldown; } }
    }
    eq = cash; for (let k = 0; k < K; k++) eq += qty[k] * X[k].c[i] * (1 - C);
    if (eq > truePeak) truePeak = eq; if (eq > peak) peak = eq;
    const dd = 1 - eq / truePeak; if (dd > maxDD) maxDD = dd;
    if (rec) curve.push([data.t[i], eq]);
    if (i > pause && eq < peak * (1 - CFG.maxDD)) { pause = i + CFG.pauseBars; peak = eq; pauses++; for (let k = 0; k < K; k++) order[k] = -1; continue; }
    if (i <= pause) { peak = eq; continue; }
    for (let k = 0; k < K; k++) {
      const s = [qty[k] ? 1 : 0, qty[k] ? (X[k].c[i] / entry[k] - 1) * 10 : 0, mem], y = think(g, mask, X[k].F, i * NF, s[0], s[1], s[2]);
      signals[k] = y;
      if (!qty[k] && y > 0.3 && i > cool[k]) { order[k] = CFG.maxPos * Math.min(1, 0.4 + y); if (rec) whys[k] = explain(g, mask, X[k].F, i * NF, s); }
      else if (qty[k] && y < -0.1) order[k] = -1;
    }
  }
  const res = { equity: eq, ret: eq / CFG.startCash - 1, maxDD, n: nTrades, pauses };
  if (rec) Object.assign(res, { trades, curve, signals, order, paused: to - 1 <= pause, open: open.map((p, k) => p && { ...p, now: X[k].c[to - 1], pnl: qty[k] * X[k].c[to - 1] * (1 - C) - qty[k] * entry[k] }).filter(Boolean) });
  return res;
}
function holdCurve(data, from, to) { // benchmark: split evenly, buy once, never sell
  const each = CFG.startCash / CFG.coins.length, q = data.coins.map(x => each * (1 - CFG.cost) / x.o[from]);
  const curve = []; let peak = CFG.startCash, maxDD = 0;
  for (let i = from; i < to; i++) { let e = 0; data.coins.forEach((x, k) => e += q[k] * x.c[i] * (1 - CFG.cost)); peak = Math.max(peak, e); maxDD = Math.max(maxDD, 1 - e / peak); curve.push([data.t[i], e]); }
  const last = curve.length ? curve[curve.length - 1][1] : CFG.startCash;
  return { curve, equity: last, ret: last / CFG.startCash - 1, maxDD };
}
const score = r => Math.log(Math.max(r.equity, 1) / CFG.startCash) - r.maxDD - (r.n < 5 ? 0.3 : 0);
function splits(data) { const n = data.t.length; return { train: [CFG.warmup, Math.floor(n * CFG.trainEnd)], val: [Math.floor(n * CFG.trainEnd), Math.floor(n * CFG.valEnd)], exam: [Math.floor(n * CFG.valEnd), n] }; }
const newGenome = r => Float64Array.from({ length: GENOME }, () => gauss(r) * 0.7);

function evolve(fam, data, seed, onGen) {
  const r = rng(seed), mask = maskOf(fam), sp = splits(data), [a, b] = sp.train, w = (b - a) / CFG.segments;
  // Half average, half WORST period: a trader cannot hide its mistakes behind one lucky era.
  const fit = g => { const s = []; for (let k = 0; k < CFG.segments; k++) s.push(score(simulate(g, mask, data, Math.floor(a + k * w), Math.floor(a + (k + 1) * w)))); return (s.reduce((x, y) => x + y) / s.length + Math.min(...s)) / 2; };
  let pop = Array.from({ length: CFG.pop }, () => { const g = newGenome(r); return { g, f: fit(g) }; }), best = null;
  for (let gen = 1; gen <= CFG.gens; gen++) {
    pop.sort((x, y) => y.f - x.f);
    const val = score(simulate(pop[0].g, mask, data, ...sp.val));
    if (!best || val > best.val) best = { g: pop[0].g, val, gen };
    onGen({ gen, best: pop[0].f, avg: pop.reduce((s, x) => s + x.f, 0) / pop.length, val });
    if (gen === CFG.gens) break;
    const pick = () => { let x = pop[Math.floor(r() * pop.length)]; for (let k = 0; k < 2; k++) { const y = pop[Math.floor(r() * pop.length)]; if (y.f > x.f) x = y; } return x.g; };
    const next = pop.slice(0, 4), sd = 0.5 * (1 - gen / CFG.gens) + 0.1;
    while (next.length < CFG.pop) { const p = pick(), q = pick(), g = Float64Array.from(p, (x, k) => (r() < 0.5 ? x : q[k]) + (r() < 0.15 ? gauss(r) * sd : 0)); next.push({ g, f: fit(g) }); }
    pop = next;
  }
  return best;
}
// How often do untrained random traders do at least this well? High = probably luck.
function luckTest(fam, data, from, to, ret, seed, n = 100) {
  const r = rng(seed), m = maskOf(fam); let better = 0;
  for (let k = 0; k < n; k++) if (simulate(newGenome(r), m, data, from, to).ret >= ret) better++;
  return better / n;
}
