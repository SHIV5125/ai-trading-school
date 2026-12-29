import { useEffect, useState } from 'react'
import { useLive, type NewsStory, type Overview } from '../api/client'
import { ago } from '../format'
import { Glyph, type GlyphName } from './Glyph'

interface Check { name: string; ok: boolean; last: string | null; problem: string }

/** The time now, once a second. */
export function useNow(): number {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return now
}

/** Anything that needs the user, shown at the top of the page. Nothing is shown when all is well. */
export function NeedsYou() {
  const problems = useLive<Check[]>('health', 30).data?.filter((c) => !c.ok) ?? []
  return problems.map((c) => <p className="card alert" role="alert" key={c.name}>⚠ <b>{c.name}:</b> {c.problem}</p>)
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
