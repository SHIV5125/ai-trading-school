import { useLive, type Equity, type Overview, type Prices } from '../api/client'
import { BrainPicture } from '../components/BrainPicture'
import { LineChart } from '../components/LineChart'
import { Countdown, NeedsYou } from '../components/RightNow'
import { TraderCard } from '../components/TraderCard'
import { TrainingSchool } from '../components/TrainingSchool'
import { clock, percent, tone, traderColor, traderName, usd, valueNow } from '../format'

/** Pictures and numbers only: the training, the live traders, their money. Words live on the Details page. */
export function Home({ overview, prices }: { overview: Overview; prices: Prices | null }) {
  const { data: equity } = useLive<Equity>('equity', 60)
  const { traders, start_cash } = overview
  const values = traders.map((trader) => ({ trader, value: Math.round(valueNow(trader, prices, overview)) }))
  const ranked = [...values].sort((a, b) => b.value - a.value)
  const active = traders.some((t) => t.trades > 0 || Object.keys(t.positions).length > 0)
  const leader = active && ranked[0] && ranked[0].value !== ranked[1]?.value ? ranked[0].trader : null
  const total = values.reduce((sum, v) => sum + v.value, 0)
  const started = traders.length * start_cash
  const change = total - started
  const lines = traders
    .map((t) => ({ name: traderName(t), color: traderColor(t.id), points: (equity?.[t.id] ?? []).map(([at, v]): [number, number] => [Date.parse(at), v]) }))
    .filter((line) => line.points.length > 0)

  return (
    <>
      <NeedsYou />
      <h2>The brain we are making</h2>
      <BrainPicture />

      <h2>AI in training</h2>
      <TrainingSchool />

      <h2>Live traders, pretend money</h2>
      <section className="card hero">
        <div>
          <div className="total">{usd(total)}</div>
          <div className={`change ${tone(change)}`}>
            {change === 0 ? (active ? 'No change' : 'No trades yet') : `${change > 0 ? '▲' : '▼'} ${usd(Math.abs(change))} (${percent(change / started, 2)})`}
          </div>
        </div>
        <Countdown overview={overview} />
      </section>
      <section className="cards compact">
        {traders.map((t) => (
          <TraderCard key={t.id} trader={t} overview={overview} prices={prices} points={(equity?.[t.id] ?? []).map((p) => p[1])} leading={leader === t} />
        ))}
      </section>

      <h2>Money over time</h2>
      <section className="card">
        {lines.length ? <LineChart lines={lines} /> : <p className="dim">Starts at {clock(overview.next_decision)}.</p>}
      </section>
    </>
  )
}
