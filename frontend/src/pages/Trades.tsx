import { useLive, type Fill, type Overview } from '../api/client'
import { Glyph } from '../components/Glyph'
import { coin, moment, tone, traderColor, traderGlyph, traderName, usd } from '../format'

const WHY: Record<Fill['reason'], string> = {
  trader_buy: 'Its own choice',
  trader_sell: 'Its own choice',
  stop_loss: 'Safety rule: the coin fell 8%',
  drop_limit: 'Safety rule: the account fell 15%',
}

export function Trades({ overview }: { overview: Overview }) {
  const { data: fills, error } = useLive<Fill[]>('fills?limit=200', 30)
  if (!fills) return <p className={error ? 'warning' : 'dim'}>{error ? `Could not load the trades: ${error}.` : 'Loading trades…'}</p>
  const finished = fills.filter((f) => f.profit !== null)
  const won = finished.filter((f) => f.profit! > 0).length
  const sum = finished.reduce((total, f) => total + f.profit!, 0)
  return (
    <>
      <h2>Every purchase and sale</h2>
      {!fills.length && <section className="card"><p>No trades yet. The first one will show up here.</p></section>}
      {finished.length > 0 && (
        <p>{finished.length} finished trades: {won} made money, {finished.length - won} did not. Together they {sum < 0 ? 'lost' : 'made'} <b className={tone(sum)}>{usd(Math.abs(sum))}</b>.</p>
      )}
      {fills.length > 0 && (
        <section className="card scroll">
          <table>
            <thead><tr><th>Trader</th><th>What</th><th>Result</th><th>Why</th><th>Price</th><th>When</th></tr></thead>
            <tbody>
              {fills.map((f) => {
                const trader = overview.traders.find((t) => t.id === f.trader_id)
                return (
                  <tr key={`${f.trader_id}-${f.candle}-${f.symbol}-${f.reason}`}>
                    <td>{trader && <span className="who"><Glyph name={traderGlyph(trader)} color={traderColor(trader.id)} />{traderName(trader)}</span>}</td>
                    <td>{f.quantity > 0 ? 'Bought' : 'Sold'} {usd(Math.abs(f.price * f.quantity))} of {coin(f.symbol)}</td>
                    <td className={tone(f.profit ?? 0)}>{f.profit === null ? '' : `${f.profit < 0 ? '▼ Lost' : '▲ Made'} ${usd(Math.abs(f.profit))}`}</td>
                    <td className="dim">{WHY[f.reason]}</td>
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
