import { useLive, type Overview } from '../api/client'
import type { Verdicts } from './SkillOrLuck'

/** The road from practice to real money. The current step comes from the results, never from a fixed date. */
export function Journey({ overview }: { overview: Overview }) {
  const { data } = useLive<Verdicts>('verdicts', 300)
  const verdicts = Object.values(data?.traders ?? {})
  const skilled = verdicts.filter((v) => v.verdict === 'skill').length
  const watching = verdicts.find((v) => v.verdict === 'too_early')
  const traded = overview.traders.some((t) => t.trades > 0 || Object.keys(t.positions).length > 0)
  const current = skilled ? 3 : 2
  const steps = [
    { title: 'Learn from old prices', text: 'Traders practise on years of real history' },
    { title: 'Trade live, pretend money', text: traded ? 'Running now with real prices' : 'Running now. Nobody has bought yet' },
    {
      title: 'Show skill, not luck',
      text: !data ? 'Checking…' : skilled ? `${skilled} of ${verdicts.length} traders look skilled`
        : watching ? `${watching.days} of ${watching.days_needed} days until a first opinion` : 'No trader has shown real skill yet',
    },
    { title: 'Keep proving it', text: 'At least 6 months of good live results' },
    { title: 'Real money', text: 'Locked until every test is passed' },
  ]
  return (
    <section className="card">
      <ol className="journey">
        {steps.map((step, n) => {
          const state = n < current ? 'done' : n === current ? 'current' : 'later'
          return (
            <li key={step.title} className={state} aria-current={state === 'current' ? 'step' : undefined}>
              <span className="dot" aria-hidden="true">{state === 'done' ? '✓' : n + 1}</span>
              <span><b>{step.title}</b>{state === 'current' && <em>We are here</em>}<br /><span className="dim">{step.text}</span></span>
            </li>
          )
        })}
      </ol>
      <p><a href="#real-money">See every test a trader must pass</a></p>
    </section>
  )
}
