import { useLive } from '../api/client'
import { percent, tone } from '../format'

type Rec = { days: number; return: number; trades: number; random_as_good: number; passed: boolean; brains: number }
type Evolution = { updated: string; days_needed: number; trades_needed: number; records: { name: string; result: Rec }[] } | null

/** The brain that trains itself every month on GitHub. Graded only on prices that came after its training. */
export function EvolvingBrain() {
  const { data } = useLive<Evolution>('evolution', 3600)
  if (!data) return <section className="card"><p className="dim">The evolving brain's report cannot be reached right now. It keeps running on GitHub without this computer.</p></section>
  return (
    <section className="card">
      <p>One brain that trains itself again every month and is then tested on prices it has never seen. It runs even when this computer is off.</p>
      {data.records.map(({ name, result: r }) => (
        <div key={name}>
          <p><b>{name}:</b>{' '}
            {r.passed ? 'passed every test so far. Worth a closer look.' : r.days < 1 ? 'just trained, waiting for its first test.' : 'no proven skill yet.'}
            {r.days >= 1 && <> <span className={tone(r.return)}>{percent(r.return, 1)}</span> after fees.</>}
          </p>
          <progress max={data.days_needed} value={Math.min(r.days, data.days_needed)} aria-label={`${name}: days tested`} style={{ width: '100%' }} />
          <p className="dim">{Math.floor(r.days)} of {data.days_needed} days tested, {r.trades} of {data.trades_needed} trades needed</p>
        </div>
      ))}
      <p className="dim">Last updated {new Date(data.updated).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}. It updates once a month.</p>
    </section>
  )
}
