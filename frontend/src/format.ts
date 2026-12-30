import type { Overview, Prices, Trader } from './api/client'
import type { GlyphName } from './components/Glyph'

export const usd = (value: number) => `${value < 0 ? '-' : ''}$${Math.abs(Math.round(value)).toLocaleString('en-US')}`
export const percent = (value: number, digits = 1) => `${value > 0 ? '+' : ''}${(value * 100).toFixed(digits)}%`
export const share = (value: number) => `${(value * 100).toFixed(0)}%`
export const tone = (value: number) => (value > 0 ? 'up' : value < 0 ? 'down' : 'dim')
export const clock = (at: string | number) => new Date(at).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })
export const moment = (at: string | number) =>
  new Date(at).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
export const coin = (symbol: string) => ({ BTCUSDT: 'Bitcoin', ETHUSDT: 'Ethereum' })[symbol] ?? symbol.replace('USDT', '')

/** "5 min ago" for today, otherwise the date. */
export function ago(at: string): string {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(at)) / 60_000))
  return minutes < 1 ? 'just now' : minutes < 60 ? `${minutes} min ago` : minutes < 24 * 60 ? `${Math.floor(minutes / 60)} h ago` : moment(at)
}

const ABOUT: Record<string, string> = {
  trend: 'Follows prices that are already moving',
  reversal: 'Looks for overreactions',
  volatility: 'Watches for calm and panic',
  allround: 'Looks at everything',
}
export const traderName = (trader: Trader) => trader.name.replace(' (prototype)', '')
export const traderAbout = ({ analyst, style }: Trader) =>
  analyst ? (analyst.forecasts ? 'Says how likely a rise is, a fixed rule trades' : analyst.careful ? 'Must know what it owns before it may trade' : analyst.learns ? 'Studies how its past choices turned out' : analyst.reads_news ? 'Reads prices and the news' : 'Reads prices only') : ABOUT[style ?? ''] ?? 'Several traders voting together'
export const traderGlyph = ({ analyst, style }: Trader): GlyphName =>
  analyst ? (analyst.careful ? 'safe' : analyst.learns ? 'learn' : analyst.reads_news ? 'news' : 'robot') : style && style in ABOUT ? (style as GlyphName) : 'allround'

/** Each trader keeps its color everywhere, whatever order it is listed in. */
export const traderColor = (id: number) => `var(--line-${((id - 1) % 8) + 1})`

/** What coins would bring in if sold now, costs included. Null until live prices have loaded. */
function sellValue(quantities: Record<string, number>, prices: Prices | null, cost: number): number | null {
  let total = 0
  for (const [symbol, quantity] of Object.entries(quantities)) {
    const price = prices?.[symbol]
    if (price === undefined) return null
    total += quantity * price * (1 - cost)
  }
  return total
}

/** Account value at live prices, or at the last finished candle when prices are unavailable. */
export function valueNow(trader: Trader, prices: Prices | null, overview: Overview): number {
  const quantities = Object.fromEntries(Object.entries(trader.now.positions).map(([symbol, p]) => [symbol, p.quantity]))
  const coins = sellValue(quantities, prices, overview.cost)
  return coins === null ? trader.equity : trader.now.cash + coins
}

export function holdingNow(trader: Trader, prices: Prices | null, overview: Overview): number | null {
  return trader.holding && sellValue(trader.holding, prices, overview.cost)
}
