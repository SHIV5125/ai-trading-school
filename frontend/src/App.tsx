import { useEffect, useState } from 'react'
import { useLive, type Overview, type Prices } from './api/client'
import { coin, usd } from './format'
import { Brains } from './pages/Brains'
import { Details } from './pages/Details'
import { Home } from './pages/Home'
import { RealMoney } from './pages/RealMoney'
import { Thinking } from './pages/Thinking'
import { Trades } from './pages/Trades'

const PAGES = { home: 'Home', trades: 'All trades', thinking: 'AI thinking', brains: 'Test results', details: 'Details', 'real-money': 'Real money' }
type Page = keyof typeof PAGES
const pageFromAddress = (): Page => {
  const name = location.hash.slice(1)
  return name in PAGES ? (name as Page) : 'home'
}

export function App() {
  const [page, setPage] = useState(pageFromAddress)
  const overview = useLive<Overview>('overview', 15)
  const prices = useLive<Prices>('prices', 10)
  useEffect(() => {
    const change = () => {
      setPage(pageFromAddress())
      scrollTo(0, 0)
    }
    addEventListener('hashchange', change)
    return () => removeEventListener('hashchange', change)
  }, [])

  return (
    <>
      <header className="top">
        <div>
          <h1>AI Trading School</h1>
          <span className="dim">
            {prices.data ? Object.entries(prices.data).map(([s, p]) => `${coin(s)} ${usd(p)}`).join('  ·  ') : prices.error ?? 'Loading prices…'}
            {prices.data && prices.error && ' (not updating right now)'}
          </span>
        </div>
        <nav>
          {Object.entries(PAGES).map(([key, label]) => (
            <a key={key} href={`#${key}`} aria-current={page === key ? 'page' : undefined}>{label}</a>
          ))}
        </nav>
        <span className="badge">Pretend money only</span>
      </header>
      <main>
        {overview.error && <p className="warning" role="alert">Cannot reach the backend: {overview.error}. {overview.data && 'Showing the last known numbers.'}</p>}
        {!overview.data ? !overview.error && <p className="dim">Loading…</p>
          : page === 'home' ? <Home overview={overview.data} prices={prices.data} />
          : page === 'trades' ? <Trades overview={overview.data} prices={prices.data} />
          : page === 'thinking' ? <Thinking overview={overview.data} />
          : page === 'brains' ? <Brains />
          : page === 'details' ? <Details overview={overview.data} />
          : <RealMoney overview={overview.data} prices={prices.data} />}
      </main>
      <footer className="dim">Real prices from Binance's free public feed. Headlines from public news feeds. Past results do not tell you what will happen next.</footer>
    </>
  )
}
