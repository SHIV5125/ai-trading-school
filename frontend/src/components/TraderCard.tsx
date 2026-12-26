import type { Overview, Prices, Trader } from '../api/client'
import { clock, coin, holdingNow, percent, tone, traderAbout, traderColor, traderGlyph, traderName, usd, valueNow } from '../format'
import { Glyph } from './Glyph'

const FOUR_HOURS = 4 * 3600_000

/** What the trader is doing, in plain words. */
function doing(trader: Trader, prices: Prices | null): string {
  if (!trader.last_candle) return `Makes its first choice at ${clock(Date.parse(trader.first_candle) + FOUR_HOURS)}`
  const lines = Object.entries(trader.positions).map(([symbol, position]) => {
    if ((trader.orders[symbol] ?? 0) < 0) return `Selling its ${coin(symbol)}`
    const price = prices?.[symbol]
    if (price === undefined) return `Owns ${coin(symbol)}`
    const change = price / position.paid_price - 1
    return `Owns ${coin(symbol)}, ${change >= 0 ? 'up' : 'down'} ${Math.abs(change * 100).toFixed(1)}% since buying`
  })
  for (const [symbol, order] of Object.entries(trader.orders)) if (order > 0) lines.push(`Buying ${coin(symbol)}`)
  return lines.join('. ') || 'Holding cash, waiting for a good moment'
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

export function TraderCard({ trader, overview, prices, points, leading }: { trader: Trader; overview: Overview; prices: Prices | null; points: number[]; leading: boolean }) {
  const value = valueNow(trader, prices, overview)
  const change = value / overview.start_cash - 1
  const holding = holdingNow(trader, prices, overview)
  const better = holding === null ? 0 : Math.round(value - holding)
  return (
    <article className={`card ${leading ? 'leading' : ''}`}>
      <header>
        <Glyph name={traderGlyph(trader)} color={traderColor(trader.id)} />
        <div>
          <h3>{traderName(trader)}</h3>
          <span className="dim">{traderAbout(trader)}</span>
        </div>
        {leading && <span className="chip up">1st</span>}
      </header>
      <div className="money">{usd(value)}</div>
      <div className={tone(change)}>{Math.abs(change) < 0.00005 ? 'No change yet' : `${change > 0 ? '▲ Up' : '▼ Down'} ${usd(Math.abs(value - overview.start_cash))} (${percent(change, 2)})`}</div>
      <Spark points={points} start={overview.start_cash} color={traderColor(trader.id)} />
      <p className="now">{doing(trader, prices)}</p>
      <p className="dim compare">
        {holding === null ? 'Comparison starts after its first choice'
          : better === 0 ? 'Same as just buying and keeping the coins'
          : <><b className={tone(better)}>{usd(Math.abs(better))} {better > 0 ? 'better' : 'worse'}</b> than just buying and keeping the coins</>}
      </p>
      {!trader.up_to_date && <p className="warning">⚠ Behind schedule. Is the worker running?</p>}
    </article>
  )
}
