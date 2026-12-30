import { useState } from 'react'
import { useLive, type Equity, type Fill, type Overview, type Prices, type Trader } from '../api/client'
import { clock, coin, moment, percent, tone, traderColor, traderName, usd, valueNow } from '../format'
import { useNow } from './RightNow'
import { TraderCard } from './TraderCard'

const ROUND = 4 * 3600_000
const DECIDES_BEFORE = 15 * 60_000 // the same as DECIDE_BEFORE_CLOSE in the backend

type Pose = 'type' | 'coffee' | 'cheer' | 'sad' | 'think' | 'sleep' | 'guard'
interface State { pose: Pose; text: string; tone?: 'up' | 'down' | 'warning' }

const names = (symbols: string[]) => (new Set(symbols).size > 1 ? 'both coins' : coin(symbols[0]!))
const first = (text: string) => text[0]!.toUpperCase() + text.slice(1)

/** What a trader is doing. Only stored facts count: orders, trades, decisions and missed rounds.
    A round ends when its candle closes. Its orders are filled at that moment, but the trade is only written down when the next candle closes. */
export function stateOf(trader: Trader, fills: Fill[], next: number, now: number): State {
  const forming = next - ROUND
  const finished = forming - ROUND // the newest candle that is over, so the one last decided on
  const news = fills.filter((f) => f.trader_id === trader.id && (Date.parse(f.candle) >= finished || Date.parse(f.recorded_at) >= forming))
  const symbols = (list: Fill[]) => names(list.map((f) => f.symbol))

  // The latest trades, the safety rule first.
  let trades: State | null = null
  const saved = news.filter((f) => f.reason === 'stop_loss' || f.reason === 'drop_limit'), sold = news.filter((f) => f.reason === 'trader_sell')
  if (saved.length) trades = { pose: 'guard', text: `Safety rule sold ${symbols(saved)}`, tone: 'warning' }
  else if (sold.length) {
    const profit = sold.reduce((sum, f) => sum + (f.profit ?? 0), 0)
    trades = { pose: profit < 0 ? 'sad' : 'cheer', text: `Sold ${symbols(sold)}: ${profit < 0 ? 'lost' : 'made'} ${usd(Math.abs(profit))}`, tone: profit < 0 ? 'down' : 'up' }
  }
  const also = trades ? `. ${trades.text}` : ''

  if (!trader.up_to_date) return { pose: 'sleep', text: `Behind schedule${also}`, tone: 'warning' }
  if (trader.break_until && Date.parse(trader.break_until) > now) return { pose: 'guard', text: `Safety break until ${moment(trader.break_until).split(',')[0]}`, tone: 'warning' }
  if (trader.analyst) {
    if (!trader.last_decision && Date.parse(trader.first_candle) > forming) return { pose: 'coffee', text: 'Starts soon' }
    const last = trader.last_decision ? Date.parse(trader.last_decision) : Date.parse(trader.first_candle) - ROUND
    if (last >= forming) return { pose: 'type', text: 'Has decided' }
    if (now >= next - DECIDES_BEFORE && now < next) return { pose: 'think', text: 'Deciding…' }
    const missed = Math.round((finished - last) / ROUND)
    if (missed > 0) return { pose: 'sleep', text: `Missed ${missed} round${missed > 1 ? 's' : ''}${also}`, tone: 'warning' }
  }

  const ordered = (wanted: (size: number) => boolean) => Object.entries(trader.orders).filter(([, size]) => wanted(size)).map(([symbol]) => symbol)
  const buys = ordered((size) => size > 0), sells = ordered((size) => size < 0)
  if (buys.length || sells.length) {
    const text = first([sells.length ? `sold ${names(sells)}` : '', buys.length ? `bought ${names(buys)}` : ''].filter(Boolean).join(', '))
    return saved.length ? { ...trades!, text: `${trades!.text}. ${text}` } : { pose: buys.length ? 'cheer' : 'type', text }
  }
  if (trades) return trades
  const owned = Object.keys(trader.positions)
  return owned.length ? { pose: 'type', text: `Keeps ${names(owned)}` } : { pose: 'coffee', text: 'Waits in cash' }
}

const SKIN = ['#f0c29b', '#c98d62', '#8d5b3a', '#e5ad80', '#a86f48', '#f3cdaa', '#7a4c30']
const HAIR = ['#3a2417', '#1d1a18', '#c9a13b', '#7a3b1c', '#2b2b33', '#8a8a92', '#4a2c1a']

/** One blocky person. The parts that move are named, and the pose decides how. */
function Person({ trader, state, coins, points, start }: { trader: Trader; state: State; coins: Record<string, number>; points: number[]; start: number }) {
  const k = (trader.id - 1) % SKIN.length
  const shirt = traderColor(trader.id), skin = SKIN[k], hair = HAIR[k]
  const recent = points.slice(-20)
  const low = Math.min(start, ...recent), size = Math.max(start, ...recent) - low || 1
  const line = recent.map((v, i) => `${116 + (i / Math.max(1, recent.length - 1)) * 32},${103 - ((v - low) / size) * 18}`).join(' ')
  const asleep = state.pose === 'sleep'
  return (
    <svg className={`person ${state.pose}`} viewBox="0 0 160 156" aria-hidden="true">
      <rect x="50" y="62" width="60" height="58" rx="5" fill="var(--chair)" />
      <g className="torso">
        <rect x="56" y="74" width="48" height="46" fill={shirt} />
        <rect x="74" y="74" width="12" height="9" fill={skin} />
        <g className="head">
          <rect x="58" y="32" width="44" height="42" fill={skin} />
          <rect x="55" y="25" width="50" height="13" fill={hair} />
          {k % 2 === 0 && <><rect x="55" y="38" width="6" height="14" fill={hair} /><rect x="99" y="38" width="6" height="14" fill={hair} /></>}
          {trader.analyst?.learns && <><path d="M50 26l30-11 30 11-30 11z" fill="#26262c" /><path d="M106 27v13" stroke="#f2a600" strokeWidth="2.5" /></>}
          {trader.style === 'trend' && <><rect x="55" y="20" width="50" height="13" fill={shirt} /><rect x="55" y="32" width="58" height="5" fill={shirt} /></>}
          <g className="eyes" fill="#1b1b1f"><rect x="68" y="48" width="6" height="8" /><rect x="86" y="48" width="6" height="8" /></g>
          {trader.analyst?.careful && <g fill="none" stroke="#1b1b1f" strokeWidth="2.5"><circle cx="71" cy="52" r="8" /><circle cx="89" cy="52" r="8" /><path d="M79 51h2" /></g>}
          {trader.style === 'reversal' && <g fill="none" stroke="#1b1b1f" strokeWidth="2.5"><rect x="64" y="45" width="14" height="13" /><rect x="82" y="45" width="14" height="13" /><path d="M78 51h4" /></g>}
          {state.pose === 'sad' || state.pose === 'guard'
            ? <path d="M73 68q7-6 14 0" fill="none" stroke="#7c2b2b" strokeWidth="3" />
            : state.pose === 'cheer' ? <rect x="72" y="62" width="16" height="6" fill="#7c2b2b" /> : <rect x="74" y="64" width="12" height="3" fill="#7c2b2b" />}
        </g>
      </g>
      <rect x="6" y="116" width="148" height="9" rx="2" fill="var(--desk)" />
      <rect x="12" y="125" width="136" height="31" fill="var(--desk-front)" />
      <rect x="112" y="80" width="40" height="28" rx="2" fill="#15171c" />
      <rect x="128" y="108" width="8" height="8" fill="#2c2f37" />
      {recent.length > 1 && !asleep && <polyline points={line} fill="none" stroke={(recent.at(-1) ?? start) < start ? '#eb6263' : '#53c556'} strokeWidth="2" />}
      {Object.entries(coins).map(([symbol, count], c) => Array.from({ length: count }, (_, i) => (
        <ellipse key={`${symbol} ${i}`} cx={18 + c * 19} cy={113 - i * 5} rx="8.500" ry="3.500" fill={symbol === 'BTCUSDT' ? '#f2a600' : '#8a9bf0'} stroke="#0003" />
      )))}
      {trader.analyst?.careful && <g><rect x="64" y="127" width="32" height="27" rx="2" fill="#f4f1e8" /><rect x="74" y="124" width="12" height="5" rx="1" fill="#8a8a92" /><path d="M71 141l6 6 12-12" fill="none" stroke="#2f9e44" strokeWidth="4" /></g>}
      {trader.analyst?.reads_news && !trader.analyst.careful && <g><rect x="60" y="129" width="40" height="22" fill="#f4f1e8" /><path d="M64 134h32M64 139h14M64 143h14M82 139h14v7H82z" stroke="#555" strokeWidth="1.5" fill="none" /></g>}
      <g className="arm left"><rect x="43" y="76" width="13" height="32" fill={shirt} /><rect x="43" y="106" width="13" height="10" fill={skin} /></g>
      <g className="arm right">
        <rect x="104" y="76" width="13" height="32" fill={shirt} /><rect x="104" y="106" width="13" height="10" fill={skin} />
        {state.pose === 'coffee' && <rect x="103" y="114" width="13" height="11" rx="2" fill="#f4f1e8" stroke="#0003" />}
      </g>
      {state.pose === 'guard' && <path d="M24 58l15 6v13c0 11-7 16-15 19-8-3-15-8-15-19V64z" fill="var(--warn)" />}
      {asleep && <g className="zzz" fill="var(--dim)"><text x="106" y="40">z</text><text x="116" y="29">z</text><text x="127" y="17">z</text></g>}
      {state.pose === 'think' && <g className="dots" fill="var(--dim)"><circle cx="112" cy="26" r="4" /><circle cx="125" cy="18" r="5" /><circle cx="141" cy="9" r="6" /></g>}
    </svg>
  )
}

/** The sky outside follows the real time of day. */
function Window({ now }: { now: number }) {
  const hour = new Date(now).getHours()
  const night = hour < 6 || hour >= 19, dusk = !night && (hour < 7 || hour >= 17)
  return (
    <svg className="window" viewBox="0 0 150 90" aria-hidden="true">
      <rect width="150" height="90" rx="4" fill={night ? '#141b36' : dusk ? '#e59a6a' : '#8fc7f2'} />
      <circle cx="116" cy="24" r="11" fill={night ? '#e8e6d5' : '#ffd95a'} />
      {night && [[20, 14], [44, 26], [66, 11], [88, 30], [136, 44]].map(([x, y]) => <circle key={x} cx={x} cy={y} r="1.300" fill="#fff" />)}
      <path d="M0 90V58h18V42h20v22h14V34h22v30h14V50h20v16h16V46h26v44z" fill={night ? '#0a0e1e' : '#5d7389'} />
      {night && [[24, 50], [30, 58], [58, 42], [66, 52], [94, 58], [132, 54], [140, 64]].map(([x, y]) => <rect key={x} x={x} y={y} width="4" height="4" fill="#ffd95a" />)}
      <path d="M75 0v90M0 45h150" stroke="var(--frame)" strokeWidth="4" />
      <rect x="1.500" y="1.500" width="147" height="87" rx="4" fill="none" stroke="var(--frame)" strokeWidth="5" />
    </svg>
  )
}

/** A real clock. The ring fills up until the next round. */
function WallClock({ now, next }: { now: number; next: number }) {
  const left = Math.max(0, next - now), done = 1 - left / ROUND, time = new Date(now)
  const minutes = Math.ceil(left / 60_000)
  const words = left === 0 ? 'now' : minutes >= 60 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min` : `${minutes} min`
  const hand = (turn: number, length: number) => ({ x2: 50 + length * Math.sin(turn * 2 * Math.PI), y2: 50 - length * Math.cos(turn * 2 * Math.PI) })
  return (
    <div className="wall-clock">
      <svg viewBox="0 0 100 100" role="img" aria-label={`Next round in ${words}`}>
        <circle cx="50" cy="50" r="44" fill="var(--card)" stroke="var(--frame)" strokeWidth="7" />
        <circle cx="50" cy="50" r="44" fill="none" stroke="var(--line-1)" strokeWidth="7" pathLength={1} strokeDasharray={`${done} 1`} transform="rotate(-90 50 50)" />
        <line x1="50" y1="50" {...hand((time.getHours() % 12 + time.getMinutes() / 60) / 12, 20)} stroke="var(--ink)" strokeWidth="5" strokeLinecap="round" />
        <line x1="50" y1="50" {...hand(time.getMinutes() / 60, 31)} stroke="var(--ink)" strokeWidth="3.500" strokeLinecap="round" />
      </svg>
      <div><span className="dim">Next round</span><b>{words}</b><span className="dim">at {clock(next)}</span></div>
    </div>
  )
}

/** All live traders at their desks. They only react to things that really happened. */
export function Office({ overview, prices, equity }: { overview: Overview; prices: Prices | null; equity: Equity | null }) {
  const now = useNow()
  const [open, setOpen] = useState<number | null>(null)
  const fills = useLive<Fill[]>('fills?limit=30', 30)
  const { traders, start_cash } = overview
  const next = Date.parse(overview.next_decision)
  const values = traders.map((t) => valueNow(t, prices, overview))
  const total = values.reduce((sum, v) => sum + v, 0), change = Math.round(total - traders.length * start_cash)
  const best = Math.max(...values.map(Math.round))
  const alone = traders.length > 1 && values.filter((v) => Math.round(v) === best).length === 1
  const chosen = traders.find((t) => t.id === open)
  if (!fills.data) return <section className="card"><p className={fills.error ? 'warning' : 'dim'}>{fills.error ? `The office cannot be shown: ${fills.error}.` : 'Opening the office…'}</p></section>
  const trades = fills.data

  return (
    <section className="office">
      <div className="wall">
        <Window now={now} />
        <div className="board">
          <span>All traders, pretend money</span>
          <b>{usd(total)}</b>
          <span className={tone(change)}>{change === 0 ? 'No change' : `${change < 0 ? '▼' : '▲'} ${usd(Math.abs(change))} (${percent(change / (traders.length * start_cash), 2)})`}</span>
        </div>
        <WallClock now={now} next={next} />
      </div>
      <div className="floor">
        {traders.map((t, i) => {
          const state = stateOf(t, trades, next, now)
          const value = values[i]!, change = value / start_cash - 1
          // Share of the account in each coin, with the last orders already carried out.
          const shares = Object.fromEntries(Object.entries(t.now.positions).map(([symbol, p]) => [symbol, (p.quantity * (prices?.[symbol] ?? p.paid_price)) / value]))
          const coins = Object.fromEntries(Object.entries(shares).filter(([, share]) => share > 0).sort()
            .map(([symbol, share]) => [symbol, Math.max(1, Math.min(5, Math.round(share * 10)))])) // a full pile is half the account, the most one coin may take
          return (
            <button key={t.id} className="desk" aria-pressed={open === t.id} onClick={() => setOpen(open === t.id ? null : t.id)}>
              <span className={`bubble ${state.tone ?? ''}`}>{state.text}</span>
              <Person trader={t} state={state} coins={coins} points={(equity?.[t.id] ?? []).map((p) => p[1])} start={start_cash} />
              <b>{traderName(t)}{alone && Math.round(value) === best && ' 🏆'}</b>
              <span className="worth">{usd(value)}</span>
              <span className={tone(Math.round(value - start_cash))}>{Math.abs(change) < 0.0005 ? 'No change' : `${change > 0 ? '▲' : '▼'} ${percent(Math.abs(change), 1).replace('+', '')}`}</span>
            </button>
          )
        })}
      </div>
      {fills.error && <p className="warning" role="alert">Showing the last known trades: {fills.error}.</p>}
      {chosen
        ? <div className="cards"><TraderCard trader={chosen} overview={overview} prices={prices} points={(equity?.[chosen.id] ?? []).map((p) => p[1])} /></div>
        : <p className="dim hint"><i style={{ background: '#f2a600' }} />Bitcoin <i style={{ background: '#8a9bf0' }} />Ethereum. Click a trader.</p>}
    </section>
  )
}
