import { useLive } from '../api/client'

type Progress = { days: number; ais: { name: string; done: number; skill: number | null; passed: boolean | null }[] } | null

/** Three AIs, small to big, answer the same past days. Only progress is shown until every day is answered and judged. */
export function PastDays() {
  const { data } = useLive<Progress>('past-days', 300)
  if (!data) return null
  return (
    <>
      <h2>Is a bigger AI smarter?</h2>
      <section className="card contest">
        {data.ais.map((ai) => (
          <div key={ai.name} className="contest-row">
            <span>{ai.name}{ai.passed && <span className="up"> ✓ passed</span>}</span>
            <span className="bar"><span style={{ width: `${(ai.done / data.days) * 100}%` }} /></span>
            <span className="number">{ai.skill === null ? `${ai.done}/${data.days}` : `${ai.skill < 0 ? '−' : '+'}${Math.abs(ai.skill).toFixed(3)}`}</span>
          </div>
        ))}
        <p className="dim">{data.ais.every((ai) => ai.skill !== null) ? 'Skill on past days no AI can know. 0 = guessing.' : 'Past days answered. The result comes when all are done.'}</p>
      </section>
    </>
  )
}
