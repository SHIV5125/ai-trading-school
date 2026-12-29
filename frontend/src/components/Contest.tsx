import { useLive } from '../api/client'
import { Lane, LaneScale, skillText } from './Lane'

type Row = { name: string; how: string; ai: boolean; days: number; skill: number | null; passed: boolean | null }
type Standings = { days: number; judged_on: number | null; next_look: number | null; contestants: Row[] }

const PAYS_COSTS = 0.05 // measured in docs/findings.md

/** Which way of using an AI predicts best? One bar per contestant. */
export function Contest() {
  const { data, error } = useLive<Standings>('contest', 600)
  if (!data) return <section className="card"><p className="dim">{error ? `The contest cannot be shown: ${error}.` : 'Loading the contest…'}</p></section>
  const goal = data.next_look ?? data.judged_on ?? 1
  return (
    <section className="card contest">
      <div className="contest-head">
        <span className="contest-days"><b>{data.days}</b> of {goal} days</span>
        <progress max={goal} value={Math.min(data.days, goal)} aria-label={`${data.days} of ${goal} days scored`} />
      </div>
      <LaneScale />
      {data.contestants.map((row) => (
        <div key={row.name} className={`contest-row ${row.ai ? '' : 'dim'}`} title={row.how}>
          <span>{row.name}{row.passed && <span className="up"> ✓ passed</span>}</span>
          <Lane skill={row.skill} paysCosts={PAYS_COSTS} />
          <span className="number">{skillText(row.skill)}</span>
        </div>
      ))}
      <p className="dim"><s className="sample" /> Past this line it earns more than trading costs. {data.judged_on ? `Judged on day ${data.judged_on}.` : `160 coins a day. Before day ${goal}, any lead can be luck.`}</p>
    </section>
  )
}
