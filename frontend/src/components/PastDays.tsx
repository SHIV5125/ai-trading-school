import { Fragment } from 'react'
import { useLive } from '../api/client'
import { Lane, LaneScale, skillText } from './Lane'

type Verdict = { skill: number; passed: boolean }
type Progress = { days: number; ais: { name: string; done: number; day: Verdict | null; week: Verdict | null }[] } | null

const PAYS_COSTS = { day: 0.049, week: 0.018 } // measured in docs/findings.md: a week moves prices further, but costs the same

/** Three AIs, small to big, answer the same past days. Only progress is shown until every day is answered and judged. */
export function PastDays() {
  const { data } = useLive<Progress>('past-days', 300)
  if (!data) return null
  const judged = data.ais.every((ai) => ai.day && ai.week)
  return (
    <>
      <h2>Is a bigger AI smarter?</h2>
      <section className="card contest">
        {judged && <LaneScale />}
        {data.ais.map((ai) => judged ? (
          <Fragment key={ai.name}>
            {(['day', 'week'] as const).map((held) => (
              <div key={held} className={`contest-row ${held === 'week' ? 'last' : ''}`}>
                <span>{ai.name} <span className="dim">1 {held}</span>{ai[held]?.passed && <span className="up"> ✓ passed</span>}</span>
                <Lane skill={ai[held]?.skill ?? null} paysCosts={PAYS_COSTS[held]} />
                <span className="number">{skillText(ai[held]?.skill ?? null)}</span>
              </div>
            ))}
          </Fragment>
        ) : (
          <div key={ai.name} className="contest-row">
            <span>{ai.name}</span>
            <span className="bar"><span style={{ width: `${(ai.done / data.days) * 100}%` }} /></span>
            <span className="number">{ai.done}/{data.days}</span>
          </div>
        ))}
        <p className="dim">{judged ? <><s className="sample" /> Past this line it earns more than trading costs. {data.days} past days that no AI can know.</> : 'Past days answered. The result comes when all are done.'}</p>
      </section>
    </>
  )
}
