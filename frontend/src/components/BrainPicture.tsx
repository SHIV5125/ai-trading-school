import { useState, useSyncExternalStore } from 'react'
import { useLive } from '../api/client'
import { clock, coin } from '../format'

interface Member { style: string; vote: number; neurons: number[]; wires: number[][] }
interface Thoughts { candle: string; signals: number[]; members: Member[]; vote: number; buy: boolean }
interface Brain { name: string; generations: number; signals: string[]; buy_above: number; sees: Record<string, boolean[]>; coins: Record<string, Thoughts> }

const STYLE: Record<string, string> = { trend: 'Trend', reversal: 'Reversal', volatility: 'Volatility', allround: 'All-rounder' }
// The same order as SIGNALS in the backend.
const INPUTS = ['Last 4 hours', 'Last day', 'Last week', 'Last month', 'Price vs 8 days', 'Price vs 33 days', 'Overheated?', 'Below month high',
  'Calm or wild', 'Trading volume', 'Owns coins', 'Profit so far', 'Recent results']
const FOUR_HOURS = 4 * 3600_000
const WIDE = { width: 940, height: 560, inputs: 150, neurons: 430, votes: 650, final: 830, radius: 52 }
const NARROW = { width: 420, height: 640, inputs: 150, neurons: 224, votes: 300, final: 372, radius: 44 } // the whole brain on a phone, with readable names
const phone = matchMedia('(max-width: 600px)')
const onTurn = (change: () => void) => {
  phone.addEventListener('change', change)
  return () => phone.removeEventListener('change', change)
}
const side = (value: number) => (value > 0 ? 'var(--up)' : 'var(--down)')
const score = (vote: number) => `${vote > 0 ? '+' : ''}${Math.round(vote * 100)}`

/** The evolving brain itself: what goes in, how each part votes, what comes out. Every line is a real connection. */
export function BrainPicture() {
  const { data, loading } = useLive<Brain | null>('brain', 60)
  const [chosen, setChosen] = useState('BTCUSDT')
  const narrow = useSyncExternalStore(onTurn, () => phone.matches)
  const at = narrow ? NARROW : WIDE, { width, height } = at
  const symbols = Object.keys(data?.coins ?? {})
  const symbol = symbols.includes(chosen) ? chosen : symbols[0]
  const now = symbol && data?.coins[symbol]
  if (!data || !now) return <section className="card"><p className="dim">{loading ? 'Loading the brain…' : 'The brain cannot be loaded right now.'}</p></section>

  const inputY = (k: number) => 30 + (k * (height - 60)) / (INPUTS.length - 1)
  const group = height / now.members.length
  const neuronY = (m: number, n: number) => m * group + 16 + (n * (group - 32)) / 7
  const voteY = (m: number) => (m + 0.5) * group
  const strongest = Math.max(0.01, ...now.members.flatMap((m) => m.wires.flat().map(Math.abs)))
  const loudest = Math.max(0.01, ...now.members.flatMap((m) => m.neurons.map(Math.abs)))

  return (
    <section className="card brain">
      <header>
        <div className="legend">
          <span><i style={{ background: 'var(--up)' }} />Pushes to buy</span>
          <span><i style={{ background: 'var(--down)' }} />Pushes against</span>
        </div>
        <div className="switch" role="group" aria-label="Coin">
          {symbols.map((s) => <button key={s} aria-pressed={s === symbol} onClick={() => setChosen(s)}>{coin(s)}</button>)}
        </div>
      </header>
      <div>
        <svg className={narrow ? 'narrow' : ''} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`It would ${now.buy ? 'buy' : 'wait'}. Four small networks vote on ${coin(symbol!)}: ${now.members.map((m) => `${STYLE[m.style] ?? m.style} ${score(m.vote)}`).join(', ')}. Together ${score(now.vote)}, and it buys above ${score(data.buy_above)}.`}>
          {now.members.map((member, m) => member.wires.map((row, n) => row.map((push, k) => {
            const strength = Math.abs(push) / strongest
            if (!data.sees[member.style]?.[k]) return null
            const middle = (at.inputs + at.neurons) / 2
            return <path key={`${m} ${n} ${k}`} d={`M${at.inputs} ${inputY(k)}C${middle} ${inputY(k)} ${middle} ${neuronY(m, n)} ${at.neurons} ${neuronY(m, n)}`}
              className={strength > 0.25 ? 'wire busy' : 'wire'} stroke={push === 0 ? 'var(--edge)' : side(push)} strokeWidth={0.5 + 4 * strength} opacity={0.12 + 0.8 * strength} />
          })))}
          {now.members.map((member, m) => member.neurons.map((push, n) => {
            const strength = Math.abs(push) / loudest
            return (
              <g key={`${m} ${n}`}>
                <line x1={at.neurons} y1={neuronY(m, n)} x2={at.votes} y2={voteY(m)} stroke={side(push)} strokeWidth={0.5 + 4 * strength} opacity={0.15 + 0.75 * strength} />
                <circle cx={at.neurons} cy={neuronY(m, n)} r={3.5 + 3.5 * strength} fill={side(push)}><title>{`Neuron ${n + 1} of ${STYLE[member.style] ?? member.style}`}</title></circle>
              </g>
            )
          }))}
          {now.members.map((member, m) => (
            <g key={member.style}>
              <line x1={at.votes} y1={voteY(m)} x2={at.final} y2={height / 2} stroke={side(member.vote)} strokeWidth={1 + 5 * Math.abs(member.vote)} opacity={0.6} />
              <circle cx={at.votes} cy={voteY(m)} r={27} fill="var(--card)" stroke={side(member.vote)} strokeWidth={3} />
              <text x={at.votes} y={voteY(m) + 5} textAnchor="middle" className="number">{score(member.vote)}</text>
              <text x={at.votes} y={voteY(m) + (narrow && m < 2 ? -36 : 46)} textAnchor="middle">{STYLE[member.style] ?? member.style}</text>
            </g>
          ))}
          {INPUTS.map((name, k) => (
            <g key={name}>
              <text x={at.inputs - 12} y={inputY(k) + 4} textAnchor="end">{name}</text>
              <circle cx={at.inputs} cy={inputY(k)} r={5} fill="var(--line-1)" opacity={0.3 + 0.7 * Math.min(1, Math.abs(now.signals[k] ?? 0) / 1.5)} />
            </g>
          ))}
          <circle cx={at.final} cy={height / 2} r={at.radius} fill="var(--card)" stroke={now.buy ? 'var(--up)' : 'var(--edge)'} strokeWidth={5} />
          <text x={at.final} y={height / 2 - 2} textAnchor="middle" className="number big">{score(now.vote)}</text>
          <text x={at.final} y={height / 2 + 21} textAnchor="middle" className="number">{now.buy ? 'BUY' : 'WAIT'}</text>
          <text x={at.final} y={height / 2 + at.radius + 26} textAnchor="middle">buys above{!narrow && ` ${score(data.buy_above)}`}</text>
          {narrow && <text x={at.final} y={height / 2 + at.radius + 46} textAnchor="middle">{score(data.buy_above)}</text>}
        </svg>
      </div>
      <span className="dim">Still being tested. Trained {data.name}, thought at {clock(Date.parse(now.candle) + FOUR_HOURS)}.</span>
    </section>
  )
}
