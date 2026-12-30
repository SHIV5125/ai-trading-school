import type { ReactNode } from 'react'
import { useLive, type Fill, type Overview, type Prices } from '../api/client'
import { Glyph } from '../components/Glyph'
import { coin, moment, tone, traderColor, traderGlyph, traderName, usd, valueNow } from '../format'

const WHY: Record<Fill['reason'], string> = {
  trader_buy: 'Its own choice',
  trader_sell: 'Its own choice',
  stop_loss: 'Safety rule: the coin fell 8%',
  drop_limit: 'Safety rule: the account fell 15%',
}

const SHOWN = 200

/** An amount won or lost, with what it is underneath. */
const Amount = ({ value, children }: { value: number; children: ReactNode }) => (
  <span><b className={tone(Math.round(value))}>{value < 0 ? '▼' : '▲'} {usd(Math.abs(value))}</b><span className="dim">{children}</span></span>
)

export function Trades({ overview, prices }: { overview: Overview; prices: Prices | null }) {
  const { data: fills, error } = useLive<Fill[]>('fills?limit=1000', 30)
  if (!fills) return <p className={error ? 'warning' : 'dim'}>{error ? `Could not load the trades: ${error}.` : 'Loading trades…'}</p>
  const finished = fills.filter((f) => f.profit !== null)
  const sum = finished.reduce((total, f) => total + f.profit!, 0)
  const all = overview.traders.reduce((total, t) => total + valueNow(t, prices, overview) - overview.start_cash, 0) // the same amount as on Home
  return (
    <>
      <h2>Every purchase and sale</h2>
      {!fills.length && <section className="card"><p>No trades yet. The first one will show up here.</p></section>}
      {finished.length > 0 && (
        <p className="sum">
          <Amount value={sum}>{finished.length} finished trades</Amount> + <Amount value={all - sum}>not in the list yet</Amount> = <Amount value={all}>all traders now</Amount>
        </p>
      )}
      {fills.length > 0 && (
        <section className="card scroll">
          <table className="trades">
            <thead><tr><th>Trader</th><th>What</th><th>Result</th><th>Why</th><th>Price</th><th>When</th></tr></thead>
            <tbody>
              {fills.slice(0, SHOWN).map((f) => {
                const trader = overview.traders.find((t) => t.id === f.trader_id)
                return (
                  <tr key={`${f.trader_id}-${f.candle}-${f.symbol}-${f.reason}`}>
                    <td>{trader && <span className="who"><Glyph name={traderGlyph(trader)} color={traderColor(trader.id)} />{traderName(trader)}</span>}</td>
                    <td>{f.quantity > 0 ? 'Bought' : 'Sold'} {usd(Math.abs(f.price * f.quantity))} of {coin(f.symbol)}</td>
                    <td className={tone(f.profit ?? 0)}>{f.profit === null ? '' : `${f.profit < 0 ? '▼ Lost' : '▲ Made'} ${usd(Math.abs(f.profit))}`}</td>
                    <td className={f.reason.startsWith('trader') ? 'dim own' : 'warning'}>{WHY[f.reason]}</td>
                    <td>{usd(f.price)}</td>
                    <td className="dim">{moment(f.candle)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </section>
      )}
    </>
  )
}
