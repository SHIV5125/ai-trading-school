import { useLive } from '../api/client'
import { traderColor } from '../format'
import { LineChart } from './LineChart'
import { SchoolFilm, type Film } from './SchoolFilm'

type School = {
  traders: { id: string; name: string; done: number; result: number; holding: number; costs: number; trades: number; line: [number, number][] }[]
  holding: [number, number][]
  film: Film | null
} | null

/** The most interesting first. Only the first five that have finished something get a line, so the lines can be told apart. The bars below show everybody. */
const COLORS: Record<string, string> = {
  forecaster: 'var(--up)', thinks: 'var(--warn)', weekly: traderColor(3), mirror: traderColor(2), 'all-skills': traderColor(4), rule: 'var(--ink)', small: traderColor(1), 'words-large': traderColor(7),
  'experienced-large': traderColor(5), 'daily-large': 'var(--edge)', experienced: traderColor(6), daily: traderColor(8),
}
const MOST_LINES = 5
const percent = (part: number) => `${part < 0 ? '−' : '+'}${(Math.abs(part) * 100).toFixed(1)}%`

/** AI traders living through past months in one night: what $10,000 became for each version, next to simply holding the coins. */
export function AtSchool() {
  const { data } = useLive<School>('school', 300)
  if (!data?.traders.length) return null
  const drawn = Object.keys(COLORS).flatMap((id) => data.traders.filter((t) => t.id === id)).slice(0, MOST_LINES)
  const lines = [...drawn.map((t) => ({ name: t.name, color: COLORS[t.id] ?? '', points: t.line })), { name: 'Just holding', color: 'var(--dim)', points: data.holding }]
  return (
    <>
      <h2>AI traders at school</h2>
      <section className="card contest">
        {data.film && <SchoolFilm key={data.film.begins + data.film.name} film={data.film} />}
        <LineChart lines={lines} />
        {[...data.traders].sort((a, b) => b.result - b.holding - (a.result - a.holding)).map((t) => (
          <div key={t.id} className="contest-row school-row">
            <span>{t.name}</span>
            <span className="bar" title={`${Math.round(t.done * 100)}% of school finished`}><span style={{ width: `${t.done * 100}%`, background: drawn.includes(t) ? COLORS[t.id] : 'var(--dim)' }} /></span>
            <span className={`number ${t.result < 0 ? 'down' : 'up'}`}>{percent(t.result)}<small className="dim">holding {percent(t.holding)}</small></span>
          </div>
        ))}
        <p className="dim">Real past prices, pretend money. Bars: how much of school is done. The best compared with holding on the same days comes first.</p>
      </section>
    </>
  )
}
