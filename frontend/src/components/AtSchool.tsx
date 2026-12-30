import { useLive } from '../api/client'
import { share, traderColor } from '../format'
import { LineChart } from './LineChart'
import { ResultBar } from './ResultBar'
import { SchoolRoad, type Exam } from './SchoolRoad'
import { SchoolFilm, type Film } from './SchoolFilm'

type School = {
  traders: { id: string; name: string; done: number; result: number; holding: number; costs: number; trades: number; line: [number, number][] }[]
  holding: [number, number][]
  film: Film | null
  practice: number
  exam: Exam
  live: boolean
} | null

/** The most interesting first. Only the first five that have finished something get a line, so the lines can be told apart. The boxes below show everybody. */
const COLORS: Record<string, string> = {
  forecaster: 'var(--up)', thinks: 'var(--warn)', weekly: traderColor(3), mirror: traderColor(2), 'all-skills': traderColor(4), rule: 'var(--ink)', small: traderColor(1), 'words-large': traderColor(7),
  'experienced-large': traderColor(5), 'daily-large': 'var(--edge)', experienced: traderColor(6), daily: traderColor(8),
}
const MOST_LINES = 5

/** AI traders living through past months in one night: what $10,000 became for each version, next to simply holding the coins.
    Some versions are further than others. Only results from the same days are fair to compare, so each box holds one such group, with holding on those same days in it. */
export function AtSchool() {
  const { data } = useLive<School>('school', 300)
  if (!data?.traders.length) return null
  const drawn = Object.keys(COLORS).flatMap((id) => data.traders.filter((t) => t.id === id)).slice(0, MOST_LINES)
  const lines = [...drawn.map((t) => ({ name: t.name, color: COLORS[t.id] ?? '', points: t.line })), { name: 'Just holding', color: 'var(--dim)', points: data.holding }]
  const sameDays = (t: { done: number; holding: number }) => `${t.done} ${t.holding}` // as far as each other, and the same market
  const boxes = [...new Set([...data.traders].sort((a, b) => b.done - a.done).map(sameDays))].map((days) => data.traders.filter((t) => sameDays(t) === days))
  const largest = Math.max(0.01, ...data.traders.flatMap((t) => [Math.abs(t.result), Math.abs(t.holding)]))
  return (
    <>
      <h2>AI traders at school</h2>
      <section className="card contest">
        <SchoolRoad practice={data.practice} exam={data.exam} live={data.live} />
        {data.film && <SchoolFilm key={data.film.begins + data.film.name} film={data.film} />}
        <LineChart lines={lines} />
        <div className="lived">
          {boxes.map((group) => (
            <div key={sameDays(group[0]!)}>
              <div className="lived-head"><span className="bar"><span style={{ width: `${group[0]!.done * 100}%` }} /></span><b>{share(group[0]!.done)}</b><span className="dim">of school</span></div>
              <ul className="results">
                {[...group.map((t) => ({ id: t.id, name: t.name, value: t.result, dot: drawn.includes(t) ? COLORS[t.id] : 'transparent' })), { id: 'holding', name: 'Just holding', value: group[0]!.holding, dot: 'var(--dim)' }]
                  .sort((a, b) => b.value - a.value).map(({ id, ...row }) => <ResultBar key={id} {...row} largest={largest} dim={id === 'holding'} />)}
              </ul>
            </div>
          ))}
        </div>
      </section>
    </>
  )
}
