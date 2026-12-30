import { useEffect, useState } from 'react'
import { coin, percent, tone, usd } from '../format'
import { usePhone } from '../phone'

export type Film = {
  name: string
  begins: number
  equity: number[]
  trades: [number, string, 'buy' | 'sell'][]
  thoughts: [number, string][]
  prices: Record<string, number[]>
}

const CANDLE = 4 * 3_600_000, START = 10_000
const HEIGHT = 96, EDGE = 12
const STEP = 120, REST = 30 // milliseconds per candle, and steps to stand still at the end

/** One coin: the price until now, thick and green while the trader owns it. */
function Track({ symbol, film, now, width }: { symbol: string; film: Film; now: number; width: number }) {
  const prices = film.prices[symbol] ?? []
  const low = Math.min(...prices), high = Math.max(...prices)
  const x = (n: number) => EDGE + (n / (prices.length - 1)) * (width - 2 * EDGE)
  const y = (price: number) => EDGE + ((high - price) / (high - low || 1)) * (HEIGHT - 2 * EDGE)
  const line = (from: number, to: number) => prices.slice(from, to + 1).map((p, i) => `${x(from + i).toFixed(1)},${y(p).toFixed(1)}`).join(' ')
  const trades = film.trades.filter(([, s]) => s === symbol).map(([at, , act]) => ({ n: Math.round((at - film.begins) / CANDLE), act })).filter((t) => t.n <= now)
  const owned = trades.flatMap((t, i) => (t.act === 'buy' ? [[t.n, trades[i + 1]?.n ?? now] as const] : []))
  const owns = trades.at(-1)?.act === 'buy'
  return (
    <div className="film-track">
      <span className={owns ? 'up' : 'dim'}>{coin(symbol)} <br />{owns ? 'owns it' : 'in cash'}</span>
      <svg viewBox={`0 0 ${width} ${HEIGHT}`} role="img" aria-label={`${coin(symbol)}: ${film.trades.filter(([, s]) => s === symbol).length} purchases and sales`}>
        <polyline points={line(0, prices.length - 1)} className="ahead" />
        <polyline points={line(0, now)} className="passed" />
        {owned.map(([from, to]) => <polyline key={from} points={line(from, to)} className="owned" />)}
        {trades.map((t) => <path key={`${t.n}${t.act}`} className={t.act} d={t.act === 'buy' ? 'M0 8l8 14h-16z' : 'M0-8l8-14h-16z'} transform={`translate(${x(t.n)} ${y(prices[t.n] ?? low)})`} />)}
        <circle cx={x(now)} cy={y(prices[now] ?? low)} r={5} />
      </svg>
    </div>
  )
}

/** A trader living through its days at school, 24 days in about 20 seconds. A click stops it. */
export function SchoolFilm({ film }: { film: Film }) {
  const last = film.equity.length - 1, width = usePhone() ? 320 : 700
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches
  const [step, setStep] = useState(calm ? last : 0)
  const [playing, setPlaying] = useState(!calm)
  useEffect(() => {
    if (!playing) return
    const timer = setInterval(() => { if (!document.hidden) setStep((n) => (n >= last + REST ? 0 : n + 1)) }, STEP)
    return () => clearInterval(timer)
  }, [playing, last])
  const now = Math.min(step, last), at = film.begins + now * CANDLE
  const value = film.equity[now] ?? START
  const thought = film.thoughts.findLast(([t]) => t <= at)?.[1]
  return (
    <button type="button" className="film" onClick={() => setPlaying(!playing)} aria-label={playing ? 'Stop the replay' : 'Play the replay'}>
      <span className="film-head">
        <b>{film.name}</b>
        <span className="dim">{new Date(at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}</span>
        <span className="number">{usd(value)} <span className={tone(value - START)}>{percent(value / START - 1)}</span></span>
        <span className="dim" aria-hidden="true">{playing ? '❚❚' : '▶'}</span>
      </span>
      {Object.keys(film.prices).map((symbol) => <Track key={symbol} symbol={symbol} film={film} now={now} width={width} />)}
      <span className="film-thought">{thought ? `“${thought}${thought.length >= 160 ? '…' : ''}”` : ' '}</span>
    </button>
  )
}
