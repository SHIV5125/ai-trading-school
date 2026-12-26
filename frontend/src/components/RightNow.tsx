import { useEffect, useState } from 'react'
import { useLive, type NewsStory, type Overview } from '../api/client'
import { ago, clock } from '../format'
import { Glyph, type GlyphName } from './Glyph'

interface Check { name: string; ok: boolean; last: string | null; problem: string }
const FOUR_HOURS = 4 * 3600_000

function useNow(): number {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return now
}

/** Time left until the traders decide, as words and as a filling bar. */
export function Countdown({ overview }: { overview: Overview }) {
  const left = Math.max(0, Date.parse(overview.next_decision) - useNow())
  const hours = Math.floor(left / 3600_000)
  const minutes = Math.floor(left / 60_000) % 60
  const words = left === 0 ? 'Deciding now…' : hours ? `${hours} h ${minutes} min` : minutes ? `${minutes} min` : `${Math.ceil(left / 1000)} sec`
  return (
    <div className="countdown">
      <span className="dim">Traders decide again in</span>
      <b>{words}</b>
      <div className="bar" role="progressbar" aria-label="Time until the next decision" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((1 - left / FOUR_HOURS) * 100)}>
        <span style={{ width: `${(1 - left / FOUR_HOURS) * 100}%` }} />
      </div>
      <span className="dim">at {clock(overview.next_decision)}, then every 4 hours</span>
    </div>
  )
}

/** Anything that needs the user, shown at the top of the page. Nothing is shown when all is well. */
export function NeedsYou() {
  const problems = useLive<Check[]>('health', 30).data?.filter((c) => !c.ok) ?? []
  return problems.map((c) => <p className="card alert" role="alert" key={c.name}>⚠ <b>{c.name === 'Power' ? 'Check the charger' : c.name}:</b> {c.problem}</p>)
}

/** The whole system as a row of steps. A step that is broken says so in plain words. */
export function RightNow({ overview }: { overview: Overview }) {
  const { data: checks, error } = useLive<Check[]>('health', 30)
  const news = useLive<NewsStory[]>('news?limit=1', 60).data
  const check = (name: string) => checks?.find((c) => c.name === name)
  const owned = overview.traders.filter((t) => Object.keys(t.positions).length > 0).length
  const trades = overview.traders.reduce((sum, t) => sum + t.trades, 0)
  const steps: { glyph: GlyphName; title: string; text: string; check?: Check }[] = [
    { glyph: 'prices', title: 'Watch prices', text: 'Real Bitcoin and Ethereum prices', check: check('Prices and trading') },
    { glyph: 'news', title: 'Read news', text: news?.[0] ? `Newest story ${ago(news[0].published_at)}` : 'Collecting headlines', check: check('News') },
    { glyph: 'robot', title: 'Decide', text: `${overview.traders.length} AI traders choose: buy, sell or wait`, check: check('AI traders') },
    { glyph: 'coins', title: 'Trade pretend money', text: owned ? `${owned} of ${overview.traders.length} own coins now` : trades ? 'All in cash right now' : 'No trades yet' },
    { glyph: 'safe', title: 'Save a copy', text: 'Backed up every day', check: check('Backups') },
  ]
  return (
    <>
      {error && <p className="warning" role="alert">Could not check the system: {error}.</p>}
      <ol className="steps">
        {steps.map((step) => {
          const broken = step.check && !step.check.ok
          return (
            <li key={step.title} className={broken ? 'broken' : ''}>
              <Glyph name={step.glyph} />
              <b>{step.title} {step.check?.ok && <span className="up" title="Working">✓</span>}</b>
              <span className={broken ? 'warning' : 'dim'} role={broken ? 'alert' : undefined}>{broken ? `⚠ Problem: ${step.check!.problem}` : step.text}</span>
            </li>
          )
        })}
      </ol>
    </>
  )
}
