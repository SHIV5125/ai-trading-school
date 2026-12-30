import { useLive } from '../api/client'
import { traderColor } from '../format'
import { LineChart } from './LineChart'

type School = {
  accounts: number
  traders: { id: string; name: string; done: number; result: number; costs: number; trades: number; line: [number, number][] }[]
  holding: [number, number][]
} | null

const COLOR: Record<string, string> = { small: traderColor(1), learns: traderColor(2), 'careful-small': traderColor(3), 'careful-large': traderColor(4), daily: traderColor(7), experienced: traderColor(5), rule: 'var(--ink)', 'daily-large': traderColor(6), 'experienced-large': traderColor(8) }
const percent = (part: number) => `${part < 0 ? '−' : '+'}${(Math.abs(part) * 100).toFixed(1)}%`

/** AI traders living through past months in one night: what $10,000 became for each version, next to simply holding the coins. */
export function AtSchool() {
  const { data } = useLive<School>('school', 300)
  if (!data?.traders.length) return null
  const lines = [...data.traders.map((t) => ({ name: t.name, color: COLOR[t.id] ?? 'var(--ink)', points: t.line })), { name: 'Just holding', color: 'var(--dim)', points: data.holding }]
  return (
    <>
      <h2>AI traders at school</h2>
      <section className="card contest">
        <LineChart lines={lines} />
        {[...data.traders].sort((a, b) => b.result - a.result).map((t) => (
          <div key={t.id} className="contest-row">
            <span>{t.name}</span>
            <span className="bar" title={`${t.done} of ${data.accounts} practice accounts finished`}><span style={{ width: `${(t.done / data.accounts) * 100}%`, background: COLOR[t.id] }} /></span>
            <span className={`number ${t.result < 0 ? 'down' : 'up'}`}>{percent(t.result)}</span>
          </div>
        ))}
        <p className="dim">Real past prices, pretend money. Bars: how much of school is done.</p>
      </section>
    </>
  )
}
