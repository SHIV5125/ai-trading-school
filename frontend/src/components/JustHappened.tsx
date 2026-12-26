import { useLive, type Decision, type Fill, type Overview } from '../api/client'
import { ago, coin, traderColor, traderGlyph, traderName, usd } from '../format'
import { Glyph } from './Glyph'

interface Happening { key: string; at: string; trader: number; text: string; tone?: string }

function trade(f: Fill): Happening {
  const text = f.quantity > 0
    ? `bought ${usd(f.price * f.quantity)} of ${coin(f.symbol)}`
    : `${f.reason === 'stop_loss' ? 'was stopped by the safety rule and sold' : f.reason === 'drop_limit' ? 'lost too much, so the safety rule sold its' : 'sold its'} ${coin(f.symbol)} and ${(f.profit ?? 0) < 0 ? 'lost' : 'made'} ${usd(Math.abs(f.profit ?? 0))}`
  return { key: `${f.trader_id} ${f.candle} ${f.symbol} ${f.quantity > 0}`, at: f.candle, trader: f.trader_id, text, tone: f.profit === null ? undefined : f.profit < 0 ? 'down' : 'up' }
}

/** The latest events as sentences, newest first. */
export function JustHappened({ overview }: { overview: Overview }) {
  const fills = useLive<Fill[]>('fills?limit=8', 30)
  const decisions = useLive<Decision[]>('decisions?limit=8', 30).data ?? []
  if (!fills.data) return <section className="card"><p className={fills.error ? 'warning' : 'dim'}>{fills.error ? `Could not load this: ${fills.error}.` : 'Loading…'}</p></section>
  const waits = decisions
    .filter((d) => Object.values(d.choices).every((c) => c.action === 'wait'))
    .map((d): Happening => ({ key: `wait ${d.trader_id} ${d.candle}`, at: d.recorded_at, trader: d.trader_id, text: 'looked at the market and chose to wait' }))
  const latest = [...fills.data.map(trade), ...waits].sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, 6)
  if (!latest.length) return <section className="card"><p>Nothing yet. Every purchase and sale will appear here as a simple sentence.</p></section>
  return (
    <section className="card">
      <ul className="feed">
        {latest.map((e) => {
          const trader = overview.traders.find((t) => t.id === e.trader)
          return trader && (
            <li key={e.key}>
              <Glyph name={traderGlyph(trader)} color={traderColor(trader.id)} />
              <span><b>{traderName(trader)}</b> <span className={e.tone}>{e.text}</span></span>
              <span className="dim">{ago(e.at)}</span>
            </li>
          )
        })}
      </ul>
      <p><a href="#trades">See everything</a></p>
    </section>
  )
}
