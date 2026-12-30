import type { Decision, Trader } from '../api/client'
import { coin, moment, traderColor, traderGlyph, traderName } from '../format'
import { Glyph } from './Glyph'

type After = Decision['after'][string]

const SIGN: Record<After['did'], string> = { bought: '▲', sold: '▼', kept: '●', 'stayed in cash': '○' }
const signed = (move: number) => `${move > 0 ? '+' : ''}${(move * 100).toFixed(1)}%`

/** The three days of prices before a choice, the choice, and what the price did in the day after it. */
export function PriceAround({ after }: { after: After }) {
  const { path, at, move } = after
  if (path.length < 2) return null
  const low = Math.min(...path), high = Math.max(...path), size = high - low || 1
  const x = (i: number) => 4 + (i / 24) * 192
  const y = (v: number) => 40 - ((v - low) / size) * 34
  const line = (from: number, to: number) => path.slice(from, to).map((v, i) => `${x(from + i)},${y(v)}`).join(' ')
  const tone = move === null || move === 0 ? 'var(--dim)' : move > 0 ? 'var(--up)' : 'var(--down)'
  return (
    <svg className="around" viewBox="0 0 200 46" role="img" aria-label={`Price before the choice${move === null ? '' : `, then ${signed(move)}`}`}>
      <polyline points={line(0, at + 1)} fill="none" stroke="var(--dim)" strokeWidth="1.5" />
      <line x1={x(at)} x2={x(at)} y1="2" y2="44" stroke="var(--edge)" strokeDasharray="2 3" />
      {path.length > at + 1 && <polyline points={line(at, path.length)} fill="none" stroke={tone} strokeWidth="2.5" strokeLinejoin="round" />}
      <circle cx={x(at)} cy={y(path[at] ?? 0)} r="3.5" fill="var(--ink)" />
    </svg>
  )
}

/** Every choice of one AI trader in a row, oldest first. Filled: right a day later. Crossed out: wrong. Empty: the day is not over. */
export function ChoiceStrip({ trader, decisions }: { trader: Trader; decisions: Decision[] }) {
  const mine = decisions.filter((d) => d.trader_id === trader.id).sort((a, b) => Date.parse(a.candle) - Date.parse(b.candle))
  const judged = mine.flatMap((d) => Object.values(d.after)).filter((a) => a.right !== null)
  const right = judged.filter((a) => a.right).length
  return (
    <div className="strip">
      <div className="strip-head"><Glyph name={traderGlyph(trader)} color={traderColor(trader.id)} /><b>{traderName(trader)}</b>
        {judged.length > 0 && <span className="dim">{right} of {judged.length} right</span>}</div>
      {Object.keys(mine[0]?.after ?? {}).map((symbol) => (
        <div key={symbol} className="strip-row">
          <span className="dim">{coin(symbol)}</span>
          <span className="cells">
            {mine.map((d) => {
              const a = d.after[symbol]!
              return <span key={d.candle} className={a.right === null ? 'open' : a.right ? 'right' : 'wrong'}
                title={`${moment(d.candle)}: ${a.did}${a.move === null ? '' : `, price then ${signed(a.move)}`}${a.right === null ? '' : a.right ? ', right' : ', wrong'}`}>{SIGN[a.did]}</span>
            })}
          </span>
        </div>
      ))}
    </div>
  )
}
