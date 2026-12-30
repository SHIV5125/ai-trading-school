import { useLive, type Equity, type Overview, type Prices } from '../api/client'
import { AtSchool } from '../components/AtSchool'
import { BrainPicture } from '../components/BrainPicture'
import { Contest } from '../components/Contest'
import { Ideas } from '../components/Ideas'
import { LineChart } from '../components/LineChart'
import { Office } from '../components/Office'
import { OneTrader } from '../components/OneTrader'
import { PastDays } from '../components/PastDays'
import { NeedsYou } from '../components/RightNow'
import { TrainingSchool } from '../components/TrainingSchool'
import { WorkingNow } from '../components/WorkingNow'
import { clock, traderColor, traderName, valueNow } from '../format'

const ROUND = 4 * 3600_000

/** Pictures and numbers only: the live traders, their money, the brain and its training. Words live on the Details page. */
export function Home({ overview, prices }: { overview: Overview; prices: Prices | null }) {
  const { data: equity } = useLive<Equity>('equity', 60)
  // Every stored value is counted when its round ends. The last point is this moment, the same amount as on the desks.
  const now = Date.now()
  const lines = overview.traders
    .map((t) => ({ name: traderName(t), color: traderColor(t.id), points: (equity?.[t.id] ?? []).map(([at, v]): [number, number] => [Date.parse(at) + ROUND, v]), value: valueNow(t, prices, overview) }))
    .filter((line) => line.points.length > 0)
    .map(({ value, ...line }) => (prices ? { ...line, points: [...line.points, [now, value] as [number, number]] } : line))

  return (
    <>
      <NeedsYou />
      <Office overview={overview} prices={prices} equity={equity} />

      <OneTrader />

      <WorkingNow />

      <h2>Money over time</h2>
      <section className="card">
        {lines.length ? <LineChart lines={lines} /> : <p className="dim">Starts at {clock(overview.next_decision)}.</p>}
      </section>

      <AtSchool />

      <Ideas />

      <h2>Which AI predicts best?</h2>
      <Contest />
      <PastDays />

      <h2>The brain we are making</h2>
      <BrainPicture />

      <h2>AI in training</h2>
      <TrainingSchool />
    </>
  )
}
