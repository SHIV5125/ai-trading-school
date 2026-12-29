import { useLive } from '../api/client'

type Row = { name: string; how: string; ai: boolean; days: number; skill: number | null; passed: boolean | null }
type Standings = { days: number; judged_on: number | null; next_look: number | null; contestants: Row[] }

const WIDEST = 0.15 // skill at the end of a bar; real skill is rarely above 0.05
const PAYS_COSTS = 0.05 // skill needed to pay the trading costs, measured in docs/findings.md

/** Which way of using an AI predicts best? One bar per contestant: right of the middle is better than guessing, left is worse. */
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
      <div className="contest-scale dim" aria-hidden="true"><span /><span className="ends"><span>worse</span><span>guessing</span><span>better</span></span><span /></div>
      {data.contestants.map((row) => {
        const width = Math.min(1, Math.abs(row.skill ?? 0) / WIDEST) * 50
        return (
          <div key={row.name} className={`contest-row ${row.ai ? '' : 'dim'}`} title={row.how}>
            <span>{row.name}{row.passed && <span className="up"> ✓ passed</span>}</span>
            <span className="lane">
              <s style={{ left: `${50 + (PAYS_COSTS / WIDEST) * 50}%` }} />
              {row.skill !== null && <b className={row.skill < 0 ? 'below' : 'above'} style={{ width: `${width}%` }} />}
            </span>
            <span className="number">{row.skill === null ? '–' : `${row.skill < 0 ? '−' : '+'}${Math.abs(row.skill).toFixed(3)}`}</span>
          </div>
        )
      })}
      <p className="dim"><s className="sample" /> Past this line it earns more than trading costs. {data.judged_on ? `Judged on day ${data.judged_on}.` : `160 coins a day. Before day ${goal}, any lead can be luck.`}</p>
    </section>
  )
}
