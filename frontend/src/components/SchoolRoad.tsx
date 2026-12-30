import { share } from '../format'
import { ResultBar } from './ResultBar'

export type Exam = { name: string; marks: Record<string, boolean>; result: number; small: number; rule: number; holding: number; luck: number } | null

const DICE = 5 // one of so many traders that decide by dice passes too (docs/findings.md, "How much a pass is worth")
const MARKS = ["Beats today's live one", 'Beats a simple rule', 'Makes money', 'Knows what it owns', 'Does what it says', 'Always answers']

/** The way of an AI trader: practice, one exam with six marks, and only after a pass live prices with pretend money. */
export function SchoolRoad({ practice, exam, nobody, live }: { practice: number; exam: Exam; nobody: boolean; live: boolean }) {
  const passed = exam !== null && Object.values(exam.marks).every(Boolean)
  const largest = exam ? Math.max(0.01, ...[exam.result, exam.small, exam.rule, exam.holding].map(Math.abs)) : 1
  return (
    <ol className="road">
      <li className={practice < 1 ? 'now' : 'done'}>
        <h3>1 Practice</h3>
        <div className="lived-head"><span className="bar"><span style={{ width: `${practice * 100}%` }} /></span><b>{share(practice)}</b></div>
      </li>
      <li className={nobody ? 'failed' : exam ? (passed ? 'done' : 'failed') : practice < 1 ? '' : 'now'}>
        <h3>2 Exam {exam && <b className={passed ? 'up' : 'down'}>{passed ? 'passed' : 'failed'}</b>}{nobody && <b className="down">nobody was good enough</b>}</h3>
        <ul className="marks">
          {MARKS.map((mark) => {
            const ok = exam?.marks[mark]
            return <li key={mark} className={ok === undefined ? 'dim' : ''}><i className={ok ? 'up' : ok === false ? 'down' : ''} aria-label={ok ? 'yes' : ok === false ? 'no' : 'not known yet'}>{ok ? '✓' : ok === false ? '✗' : '○'}</i>{mark}</li>
          })}
        </ul>
        {exam ? (
          <div className="luck" title="What it bought and sold, placed on other days with the same amounts and costs. 5% or less: its days were well chosen.">
            <span>🎲 As good on other days</span><span className="bar"><span style={{ width: `${exam.luck * 100}%` }} /></span><b className={exam.luck <= 0.05 ? 'up' : ''}>{share(exam.luck)}</b>
          </div>
        ) : <p className="dim dice" title={`1 of ${DICE} traders that only roll dice would pass too. Skill shows only live.`}>🎲<span>{'🎲'.repeat(DICE - 1)}</span> 1 of {DICE} dice traders passes too</p>}
        {exam && (
          <ul className="results">
            {[{ name: exam.name, value: exam.result }, { name: 'Like the live one', value: exam.small }, { name: 'Simple rule, no AI', value: exam.rule }, { name: 'Just holding', value: exam.holding, dim: true }]
              .sort((a, b) => b.value - a.value).map((row) => <ResultBar key={row.name} {...row} largest={largest} />)}
          </ul>
        )}
      </li>
      <li className={live ? 'done' : passed ? 'now' : ''}>
        <h3>3 Live</h3>
        <span className="dim">{live ? 'Trading with pretend money' : 'Only after a pass, with pretend money'}</span>
      </li>
    </ol>
  )
}
