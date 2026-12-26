import { useLive, type Equity, type Overview, type Prices } from '../api/client'
import { EvolvingBrain } from '../components/EvolvingBrain'
import { Journey } from '../components/Journey'
import { JustHappened } from '../components/JustHappened'
import { LineChart } from '../components/LineChart'
import { Countdown, NeedsYou, RightNow } from '../components/RightNow'
import { SkillOrLuck } from '../components/SkillOrLuck'
import { TraderCard } from '../components/TraderCard'
import { clock, inShort, percent, tone, traderColor, traderName, usd, valueNow } from '../format'

/** Answers, from top to bottom: how are we doing, what is happening, who is winning, what just happened, can I trust it. */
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
  const winning = values.filter((v) => v.value > start_cash).length
  const losing = values.filter((v) => v.value < start_cash).length
  const lines = traders
    .map((t) => ({ name: traderName(t), color: traderColor(t.id), points: (equity?.[t.id] ?? []).map(([at, v]): [number, number] => [Date.parse(at), v]) }))
    .filter((line) => line.points.length > 0)

  return (
    <>
      <NeedsYou />
      <section className="card hero">
        <div>
          <span className="dim">{traders.length} AI traders, pretend money, all together</span>
          <div className="total">{usd(total)}</div>
          <div className={`change ${tone(change)}`}>
            {change === 0 ? (active ? 'Exactly where they started' : 'Waiting to make the first trade') : `${change > 0 ? '▲ Up' : '▼ Down'} ${usd(Math.abs(change))} (${percent(change / started, 2)})`}
          </div>
          <p className="short">{inShort(traders)}</p>
          <p className="dim">
            They started with {usd(started)}.{' '}
            {(winning > 0 || losing > 0) && `${winning} ${winning === 1 ? 'is' : 'are'} making money and ${losing} ${losing === 1 ? 'is' : 'are'} losing.`}
          </p>
        </div>
        <Countdown overview={overview} />
      </section>

      <h2>How far are we?</h2>
      <Journey overview={overview} />

      <h2>The traders</h2>
      <section className="cards">
        {traders.map((t) => (
          <TraderCard key={t.id} trader={t} overview={overview} prices={prices} points={(equity?.[t.id] ?? []).map((p) => p[1])} leading={leader === t} />
        ))}
      </section>

      <div className="columns">
        <div>
          <h2>What just happened</h2>
          <JustHappened overview={overview} />
        </div>
        <div>
          <h2>Skill or luck?</h2>
          <SkillOrLuck overview={overview} />
        </div>
      </div>

      <h2>The brain that evolves by itself</h2>
      <EvolvingBrain />

      <h2>Money over time</h2>
      <section className="card">
        {lines.length ? <LineChart lines={lines} /> : <p className="dim">The chart starts after the first choices at {clock(overview.next_decision)}.</p>}
      </section>

      <h2>How the system works</h2>
      <RightNow overview={overview} />
    </>
  )
}
