// Runs the prototype's JavaScript engine and saves its results, so Python can be compared with it.
// Usage: node make_reference.js <engine.js> <candles.json> <state.json> <random traders> <out.json>
const fs = require('fs'), vm = require('vm');
const [enginePath, candlesPath, statePath, randomCount, outPath] = process.argv.slice(2);
const read = p => JSON.parse(fs.readFileSync(p, 'utf8'));
vm.runInThisContext(fs.readFileSync(enginePath, 'utf8') + ';globalThis.P={CFG,FAMILIES,prepData,maskOf,simulate,newGenome,rng};');
const { CFG, FAMILIES, prepData, maskOf, simulate, newGenome, rng } = globalThis.P;
const candles = read(candlesPath), data = prepData(candles), n = data.t.length, random = rng(2026);
const traders = read(statePath).champions.map(c => ({ style: c.fam, weights: c.genome }));
for (let i = 0; i < +randomCount; i++) traders.push({ style: FAMILIES[i % 4].id, weights: Array.from(newGenome(random)) });
for (const t of traders) {
  const r = simulate(Float64Array.from(t.weights), maskOf(FAMILIES.find(f => f.id === t.style)), data, CFG.warmup, n, true);
  Object.assign(t, { equity: r.equity, worstDrop: r.maxDD, pauses: r.pauses, curveSum: r.curve.reduce((s, p) => s + p[1], 0),
    open: r.open.map(p => [CFG.coins.indexOf(p.coin), p.entryT, p.entry]),
    trades: r.trades.map(x => [CFG.coins.indexOf(x.coin), x.entryT, x.entry, x.exitT, x.exit, x.pnl, x.exitWhy.includes('stop') ? 2 : x.exitWhy.includes('drop') ? 3 : 1]) });
}
fs.writeFileSync(outPath, JSON.stringify({ candles, traders }));
console.log(`${traders.length} traders, ${traders.reduce((s, t) => s + t.trades.length, 0)} trades, ${traders.reduce((s, t) => s + t.pauses, 0)} pauses, ${n} candles`);
