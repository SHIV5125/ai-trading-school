import { useLive, type Equity, type Fill, type Overview, type Prices, type Trader } from '../api/client'
import { Glyph } from '../components/Glyph'
import { type Verdicts } from '../components/SkillOrLuck'
import { holdingNow, percent, traderColor, traderGlyph, traderName, usd, valueNow } from '../format'

const DAY = 86_400_000
interface Test { name: string; passed: boolean; now: string }

/** Tests a trader must pass on live prices. Win rate is left out on purpose: it hides rare, huge losses. */
function tests(trader: Trader, overview: Overview, prices: Prices | null, equity: Equity, fills: Fill[], verdicts: Verdicts): Test[] {
  const days = Math.max(0, (Date.now() - Date.parse(trader.first_candle)) / DAY)
  const value = valueNow(trader, prices, overview)
  const holding = holdingNow(trader, prices, overview)
  let peak = overview.start_cash
  let drop = 0
  for (const [, amount] of equity[trader.id] ?? []) {
    peak = Math.max(peak, amount)
    drop = Math.max(drop, 1 - amount / peak)
  }
  const best = fills.filter((f) => f.trader_id === trader.id).map((f) => f.profit ?? 0).sort((a, b) => b - a)
  const withoutBest = value - Math.max(0, best[0] ?? 0) - Math.max(0, best[1] ?? 0)
  return [
    { name: 'Trade live for 6 months', passed: days >= 182, now: `${Math.floor(days)} of 182 days` },
    { name: 'Finish 100 trades', passed: trader.trades >= 100, now: `${trader.trades} of 100` },
    { name: 'Make a profit after costs', passed: value > overview.start_cash, now: percent(value / overview.start_cash - 1, 2) },
    { name: 'Beat just buying and keeping', passed: trader.trades > 0 && holding !== null && value > holding, now: !trader.trades ? 'Has not traded yet' : holding === null ? 'Not known yet' : `Keeping would give ${usd(holding)}` },
    { name: 'Never lose more than 15%', passed: trader.trades > 0 && drop < 0.15, now: `Worst drop ${(drop * 100).toFixed(1)}%` },
    { name: 'Profit even without its 2 best trades', passed: withoutBest > overview.start_cash, now: usd(withoutBest) },
    { name: 'Show skill, not luck', passed: verdicts.traders[trader.id]?.verdict === 'skill', now: verdicts.traders[trader.id]?.verdict === 'skill' ? 'Looks like skill' : 'Not shown yet' },
  ]
}

export function RealMoney({ overview, prices }: { overview: Overview; prices: Prices | null }) {
  const equity = useLive<Equity>('equity', 60)
  const fills = useLive<Fill[]>('fills?limit=1000', 60)
  const verdicts = useLive<Verdicts>('verdicts', 300)
  const error = equity.error ?? fills.error ?? verdicts.error
  if (!equity.data || !fills.data || !verdicts.data) return <p className={error ? 'warning' : 'dim'}>{error ? `Could not load this: ${error}.` : 'Loading…'}</p>
  const results = overview.traders.map((trader) => ({ trader, tests: tests(trader, overview, prices, equity.data!, fills.data!, verdicts.data!) }))
  const passed = results.filter((r) => r.tests.every((t) => t.passed))
  return (
    <>
      <section className="card hero">
        <div className="lockup">
          <Glyph name="lock" />
          <div>
            <h2>{passed.length ? `${passed.map((p) => traderName(p.trader)).join(', ')} passed every test` : 'Real money is locked'}</h2>
            <p>No exchange is connected, so this system cannot spend real money. Passing every test does not guarantee future profit.</p>
          </div>
        </div>
      </section>
      <h2>What each trader must prove first</h2>
      <section className="cards">
        {results.map(({ trader, tests }) => {
          const done = tests.filter((t) => t.passed).length
          return (
            <article className="card" key={trader.id}>
              <header>
                <Glyph name={traderGlyph(trader)} color={traderColor(trader.id)} />
                <div><h3>{traderName(trader)}</h3><span className="dim">{done} of {tests.length} proven</span></div>
              </header>
              <div className="bar tall"><span style={{ width: `${(done / tests.length) * 100}%` }} /></div>
              <ul className="checks">
                {tests.map((t) => (
                  <li key={t.name}>
                    <span className={t.passed ? 'up' : 'dim'} role="img" aria-label={t.passed ? 'Proven' : 'Not yet'}>{t.passed ? '✓' : '○'}</span>
                    <span>{t.name}<br /><span className="dim">{t.now}</span></span>
                  </li>
                ))}
              </ul>
            </article>
          )
        })}
      </section>
    </>
  )
}
