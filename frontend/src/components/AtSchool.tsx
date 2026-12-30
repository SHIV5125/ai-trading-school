import { useLive } from '../api/client'
import { traderColor } from '../format'
import { LineChart } from './LineChart'
import { SchoolFilm, type Film } from './SchoolFilm'

type School = {
  traders: { id: string; name: string; done: number; result: number; costs: number; trades: number; line: [number, number][] }[]
  holding: [number, number][]
  film: Film | null
} | null

/** Only these get a line, so the lines can be told apart. The bars below show everybody. */
const LINES: Record<string, string> = { small: traderColor(1), 'daily-large': traderColor(4), 'experienced-large': traderColor(5), 'words-large': traderColor(7), 'all-skills': traderColor(3), rule: 'var(--ink)' }
const percent = (part: number) => `${part < 0 ? '−' : '+'}${(Math.abs(part) * 100).toFixed(1)}%`

/** AI traders living through past months in one night: what $10,000 became for each version, next to simply holding the coins. */
export function AtSchool() {
  const { data } = useLive<School>('school', 300)
  if (!data?.traders.length) return null
  const lines = [...data.traders.filter((t) => t.id in LINES).map((t) => ({ name: t.name, color: LINES[t.id] ?? '', points: t.line })), { name: 'Just holding', color: 'var(--dim)', points: data.holding }]
  return (
    <>
      <h2>AI traders at school</h2>
      <section className="card contest">
        {data.film && <SchoolFilm key={data.film.begins + data.film.name} film={data.film} />}
        <LineChart lines={lines} />
        {[...data.traders].sort((a, b) => b.result - a.result).map((t) => (
          <div key={t.id} className="contest-row">
            <span>{t.name}</span>
            <span className="bar" title={`${Math.round(t.done * 100)}% of school finished`}><span style={{ width: `${t.done * 100}%`, background: LINES[t.id] ?? 'var(--dim)' }} /></span>
            <span className={`number ${t.result < 0 ? 'down' : 'up'}`}>{percent(t.result)}</span>
          </div>
        ))}
        <p className="dim">Real past prices, pretend money. Bars: how much of school is done.</p>
      </section>
    </>
  )
}
