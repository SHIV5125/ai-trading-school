import type { Overview, Prices, Trader } from '../api/client'
import { clock, coin, holdingNow, percent, tone, traderAbout, traderColor, traderGlyph, traderName, usd, valueNow } from '../format'
import { Glyph } from './Glyph'

const FOUR_HOURS = 4 * 3600_000

/** What the trader is doing, in plain words. */
function doing(trader: Trader, prices: Prices | null): string {
  if (!trader.last_candle) return `Makes its first choice at ${clock(Date.parse(trader.first_candle) + FOUR_HOURS)}`
  // An order is filled the moment the round is over, but the row that says so is only written one round later.
  const lines = Object.keys(trader.positions).filter((symbol) => !(symbol in trader.now.positions)).map((symbol) => `Just sold its ${coin(symbol)}`)
  for (const [symbol, position] of Object.entries(trader.now.positions)) {
    const has = symbol in trader.positions ? 'Owns' : 'Just bought', price = prices?.[symbol]
    const change = price === undefined ? null : price / position.paid_price - 1
    lines.push(`${has} ${coin(symbol)}${change === null ? '' : `, ${change >= 0 ? 'up' : 'down'} ${Math.abs(change * 100).toFixed(1)}% since buying`}`)
  }
  return lines.join('. ') || 'In cash'
}

/** The account so far, with a dashed line at the starting money. No axes: the shape is the message. */
function Spark({ points, start, color }: { points: number[]; start: number; color: string }) {
  if (points.length < 2) return null
  const low = Math.min(start, ...points)
  const size = Math.max(start, ...points) - low || 1
  const y = (value: number) => 38 - ((value - low) / size) * 36
  return (
    <svg className="spark" viewBox="0 0 200 40" preserveAspectRatio="none" aria-hidden="true">
      <line x1="0" x2="200" y1={y(start)} y2={y(start)} />
      <polyline points={points.map((v, i) => `${(i / (points.length - 1)) * 200},${y(v)}`).join(' ')} stroke={color} />
    </svg>
  )
}

export function TraderCard({ trader, overview, prices, points }: { trader: Trader; overview: Overview; prices: Prices | null; points: number[] }) {
  const value = valueNow(trader, prices, overview)
  const change = value / overview.start_cash - 1
  const holding = holdingNow(trader, prices, overview)
  const better = holding === null ? 0 : Math.round(value - holding)
  return (
    <article className="card" title={traderAbout(trader)}>
      <header>
        <Glyph name={traderGlyph(trader)} color={traderColor(trader.id)} />
        <h3>{traderName(trader)}</h3>
      </header>
      <div className="money">{usd(value)}</div>
      <div className={tone(change)}>{Math.abs(change) < 0.00005 ? 'No change' : `${change > 0 ? '▲ Up' : '▼ Down'} ${usd(Math.abs(value - overview.start_cash))} (${percent(change, 2)})`}</div>
      <Spark points={points} start={overview.start_cash} color={traderColor(trader.id)} />
      <p className="now">{doing(trader, prices)}</p>
      {better !== 0 && <p className="dim compare"><b className={tone(better)}>{usd(Math.abs(better))} {better > 0 ? 'better' : 'worse'}</b> than holding</p>}
      {!trader.up_to_date && <p className="warning">⚠ Behind schedule. Is the worker running?</p>}
    </article>
  )
}
