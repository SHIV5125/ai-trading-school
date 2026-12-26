// Runs the history school off the main thread so the dashboard stays responsive.
importScripts('engine.js');
onmessage = ({ data: { raw, seed } }) => {
  const data = prepData(raw), sp = splits(data), champions = [];
  FAMILIES.forEach((fam, fi) => {
    const best = evolve(fam, data, seed * 1000 + fi, p => postMessage({ type: 'gen', fam: fam.id, ...p }));
    const m = maskOf(fam), val = simulate(best.g, m, data, ...sp.val), exam = simulate(best.g, m, data, ...sp.exam);
    const champ = { fam: fam.id, genome: Array.from(best.g), gen: best.gen, valRet: val.ret,
      exam: { ret: exam.ret, maxDD: exam.maxDD, n: exam.n, luck: luckTest(fam, data, ...sp.exam, exam.ret, seed * 77 + fi) } };
    champions.push(champ); postMessage({ type: 'champ', champ });
  });
  postMessage({ type: 'done', champions, examFrom: data.t[sp.exam[0]], examTo: data.t[data.t.length - 1] });
};
