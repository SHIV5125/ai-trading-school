import { useLive, type Decision, type NewsStory, type Overview, type Story, type Trader } from '../api/client'
import { ChoiceStrip, PriceAround } from '../components/ChoicePicture'
import { Glyph } from '../components/Glyph'
import { ago, clock, coin, moment, traderColor, traderGlyph, traderName } from '../format'

type Choice = Decision['choices'][string]

/** A buy of 0% places no order, so it is shown as waiting. */
const label = ({ action, percent }: Choice) => action === 'buy' && percent > 0 ? `▲ Buy with ${percent}%` : action === 'sell' ? '▼ Sell' : 'Wait'
const color = ({ action, percent }: Choice) => action === 'buy' && percent > 0 ? 'up' : action === 'sell' ? 'down' : 'dim'

const Headline = ({ story }: { story: Story }) => (
  <><a href={story.link} target="_blank" rel="noreferrer">{story.title}</a> <span className="dim">{story.source}</span></>
)

function Card({ trader, decision: d }: { trader?: Trader; decision: Decision }) {
  return (
    <article className="card">
      <header>
        {trader && <Glyph name={traderGlyph(trader)} color={traderColor(trader.id)} />}
        <div><h3>{trader ? traderName(trader) : `Trader ${d.trader_id}`}</h3><span className="dim">{ago(d.recorded_at)}</span></div>
      </header>
      <ul className="choices">
        {Object.entries(d.choices).map(([symbol, c]) => <li key={symbol}><span>{coin(symbol)}{c.chance !== undefined && <span className="dim"> {c.chance}% up</span>}</span>{d.after[symbol] && <PriceAround after={d.after[symbol]} />}<b className={color(c)}>{label(c)}</b></li>)}
      </ul>
      <p>“{d.reason}”</p>
      {d.stories.length > 0 && (
        <details>
          <summary>Headlines it was shown ({d.stories.length})</summary>
          <ul>{d.stories.map((s) => <li key={s.link}><Headline story={s} /></li>)}</ul>
        </details>
      )}
    </article>
  )
}

export function Thinking({ overview }: { overview: Overview }) {
  const decisions = useLive<Decision[]>('decisions', 60)
  const news = useLive<NewsStory[]>('news', 60)
  const analysts = overview.traders.filter((t) => t.analyst)
  const error = decisions.error ?? news.error
  const all = decisions.data ?? []
  const candles = [...new Set(all.map((d) => d.candle))].sort((a, b) => Date.parse(b) - Date.parse(a))
  const cards = (candle: string) => all.filter((d) => d.candle === candle).sort((a, b) => a.trader_id - b.trader_id)
    .map((d) => <Card key={d.trader_id} trader={analysts.find((t) => t.id === d.trader_id)} decision={d} />)
  return (
    <>
      <h2>What the AI traders are thinking</h2>
      <p className="dim">
        Copies of the same AI trade with pretend money. One gets the news, one gets only prices, and one also studies how its past
        choices turned out. Comparing them shows what helps. They decide every 4 hours.
        {analysts.some((t) => t.analyst?.careful) && ' The careful one has a bigger model and must first say correctly what it owns, otherwise it may not trade.'}
      </p>
      {error && <p className="warning" role="alert">Could not load everything: {error}.</p>}
      {analysts.length === 0 && <section className="card"><p>The AI traders have not started yet.</p></section>}
      {analysts.length > 0 && decisions.data?.length === 0 && <section className="card"><p>No choices yet. The first ones appear shortly before {clock(overview.next_decision)}.</p></section>}
      {candles.slice(0, 1).map((candle) => <section className="cards wide" key={candle}>{cards(candle)}</section>)}
      {all.length > 0 && (
        <section className="card every">
          <h3>Every choice so far</h3>
          <p className="dim key">
            {[['▲', 'bought', ''], ['▼', 'sold', ''], ['●', 'kept', ''], ['○', 'stayed in cash', ''], ['', 'right a day later', 'right'], ['', 'wrong', 'wrong']].map(([sign, text, look]) => (
              <span key={text}><span className="cells"><span className={look}>{sign}</span></span> {text}</span>
            ))}
          </p>
          {analysts.map((t) => <ChoiceStrip key={t.id} trader={t} decisions={all} />)}
        </section>
      )}
      {candles.length > 1 && (
        <details>
          <summary>Earlier choices</summary>
          {candles.slice(1).map((candle) => <div key={candle}><h3>{moment(candle)}</h3><section className="cards wide">{cards(candle)}</section></div>)}
        </details>
      )}
      <h2>Latest news</h2>
      <section className="card">
        {news.data?.length ? <ul>{news.data.map((s) => <li key={s.id}><Headline story={s} /> <span className="dim">{ago(s.published_at)}</span></li>)}</ul>
          : <p className="dim">{news.data ? 'No headlines collected yet.' : 'Loading…'}</p>}
      </section>
    </>
  )
}
