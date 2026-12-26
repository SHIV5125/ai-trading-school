import { useLive, type Brain, type Exam } from '../api/client'
import { percent, share, tone } from '../format'

const STYLE: Record<string, string> = { trend: 'Trend', reversal: 'Reversal', volatility: 'Volatility', allround: 'All-rounder' }
const LUCKY = 0.05 // more random traders than this doing as well means it could be luck

/** The result in one sentence a beginner can use. */
function verdict({ live_pair: pair }: Exam): { passed: boolean; text: string } {
  if (pair.trades === 0) return { passed: false, text: 'It never bought Bitcoin or Ethereum, so it proved nothing.' }
  if (pair.return <= 0) return { passed: false, text: `It lost ${Math.abs(pair.return * 100).toFixed(1)}% of its money.` }
  if (pair.random_as_good > LUCKY) return { passed: false, text: `It made money, but so did ${share(pair.random_as_good)} of traders choosing at random. That looks like luck.` }
  return { passed: true, text: `It made ${percent(pair.return)}, and only ${share(pair.random_as_good)} of random traders did as well.` }
}

/** Gains grow to the right of the middle line, losses to the left. */
function ResultBar({ name, value, largest, dim }: { name: string; value: number; largest: number; dim?: boolean }) {
  const width = (Math.abs(value) / largest) * 50
  return (
    <li className={dim ? 'dim' : ''}>
      <span>{name}</span>
      <span className="track"><span className={value < 0 ? 'loss' : 'gain'} style={{ width: `${width}%`, left: value < 0 ? `${50 - width}%` : '50%' }} /></span>
      <b className={dim ? '' : tone(value)}>{percent(value)}</b>
    </li>
  )
}

function Row({ name, exam }: { name: string; exam: Exam }) {
  const { live_pair: pair, all_coins: all } = exam
  return (
    <tr>
      <td>{name}</td>
      <td className={tone(pair.return)}>{percent(pair.return)}</td>
      <td>{(pair.worst_drop * 100).toFixed(1)}%</td>
      <td>{pair.trades}</td>
      <td>{share(pair.random_as_good)}</td>
      <td className={tone(all.average_return)}>{percent(all.average_return)}</td>
      <td>{share(all.beat_holding)}</td>
    </tr>
  )
}

export function Brains() {
  const { data: brains, error } = useLive<Brain[]>('brains', 60)
  if (!brains) return <p className="dim">{error ?? 'Loading test results…'}</p>
  const trained = brains.filter((b): b is Brain & { exam: Exam } => !!b.exam.live_pair && !!b.exam.all_coins)
  return (
    <>
      <h2>Did our trained traders pass the exam?</h2>
      <p className="dim">
        Before going live, a trader must trade a stretch of real past prices it has never seen, starting February 2025. We compare it
        with traders that choose at random. If many of those do as well, the result was probably luck.
      </p>
      {!trained.length && <section className="card"><p>No trained trader has taken the exam yet.</p></section>}
      {trained.map((brain) => {
        const { passed, text } = verdict(brain.exam)
        const members = brain.members.flatMap((m, n) => m.exam ? [{ key: n, name: `${STYLE[m.style] ?? m.style} ${(m.seed ?? 0) >= 200 ? 'B' : 'A'}`, exam: m.exam }] : [])
        const holding = brain.exam.live_pair.buy_and_hold
        const largest = Math.max(0.01, Math.abs(holding), Math.abs(brain.exam.live_pair.return), ...members.map((m) => Math.abs(m.exam.live_pair.return)))
        return (
          <section className="card" key={brain.id}>
            <header>
              <h3>{brain.name}: {members.length} traders voting together</h3>
              <span className={`chip ${passed ? 'up' : 'down'}`}>{passed ? '✓ Passed' : '✗ Failed'}</span>
            </header>
            <p className="now">{text}</p>
            <ul className="results">
              <ResultBar name="Voting together" value={brain.exam.live_pair.return} largest={largest} />
              {members.map((m) => <ResultBar key={m.key} name={m.name} value={m.exam.live_pair.return} largest={largest} />)}
              <ResultBar name="Just buying and keeping" value={holding} largest={largest} dim />
            </ul>
            <details>
              <summary>All numbers</summary>
              <div className="scroll">
                <table>
                  <thead>
                    <tr><th>Trader</th><th>Bitcoin + Ethereum</th><th>Worst drop</th><th>Trades</th><th>Random did as well</th><th>All coins, average</th><th>Coins where it beat keeping</th></tr>
                  </thead>
                  <tbody>
                    <Row name="Voting together" exam={brain.exam} />
                    {members.map((m) => <Row key={m.key} name={m.name} exam={m.exam} />)}
                  </tbody>
                </table>
              </div>
            </details>
          </section>
        )
      })}
    </>
  )
}
