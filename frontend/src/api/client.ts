// Everything the dashboard asks the Python backend for.
import { useEffect, useState } from 'react'

export type Prices = Record<string, number>
export interface Trader {
  id: number
  name: string
  brain_id: number | null
  analyst: { model: string; reads_news: boolean; learns?: boolean; careful?: boolean; forecasts?: boolean } | null
  style: string | null
  first_candle: string
  last_candle: string | null
  equity: number
  cash: number
  positions: Record<string, { quantity: number; paid_price: number }>
  orders: Record<string, number>
  /** The account with the last orders already carried out. The books show that only a round later. */
  now: { cash: number; positions: Trader['positions'] }
  trades: number
  holding: Record<string, number> | null
  last_decision: string | null
  break_until: string | null
  up_to_date: boolean
}
export interface Overview { traders: Trader[]; next_decision: string; start_cash: number; cost: number }
export interface Fill {
  trader_id: number
  candle: string
  symbol: string
  reason: 'trader_buy' | 'trader_sell' | 'stop_loss' | 'drop_limit'
  price: number
  quantity: number
  profit: number | null
  recorded_at: string
}
export interface Story { source: string; title: string; link: string }
export interface Decision {
  /** What came after it. `right` is null until 24 hours are over. `path`: prices as a difference to the price at the choice, which is number `at`. */
  after: Record<string, { did: 'bought' | 'kept' | 'sold' | 'stayed in cash'; move: number | null; right: boolean | null; path: number[]; at: number }>
  trader_id: number
  candle: string
  choices: Record<string, { action: 'buy' | 'sell' | 'wait'; percent: number; chance?: number }>
  reason: string
  recorded_at: string
  stories: Story[]
}
export interface NewsStory extends Story { id: number; published_at: string }
export type Equity = Record<string, [string, number][]>
export interface Exam {
  live_pair: { return: number; worst_drop: number; trades: number; buy_and_hold: number; random_as_good: number }
  all_coins: { coins: number; average_return: number; median_return: number; made_money: number; beat_holding: number; average_buy_and_hold: number }
}
export interface Brain {
  id: number
  name: string
  created_at: string
  exam: Partial<Exam>
  members: { style: string; seed?: number; generation?: number; exam?: Exam }[]
}

export interface Practice {
  style: string
  generations: number
  traders: number
  waiting: 'decision' | null
  running: boolean
  history: { scores: number[]; unseen: number | null }[]
  finished_count: number
  finished: { at: string; style: string; seed: number; practice: number; unseen: number }[]
}

/** Loads a path now and again every few seconds. Keeps the last good data when a request fails.
    `loading` is true only until the first answer, so an empty answer is not mistaken for waiting. */
export function useLive<T>(path: string, seconds: number): { data: T | null; error: string | null; loading: boolean } {
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>({ data: null, error: null, loading: true })
  useEffect(() => {
    let stopped = false
    let timer = 0
    let shown = '' // the last answer, so that the same answer again redraws nothing
    const load = async () => {
      try {
        const reply = await fetch(`/api/${path}`)
        if (!reply.ok) throw new Error(`The server answered ${reply.status}`)
        const text = await reply.text()
        if (!stopped && text !== shown) {
          setState({ data: JSON.parse(text) as T, error: null, loading: false })
          shown = text
        }
      } catch (problem) {
        shown = ''
        if (!stopped) setState((old) => ({ ...old, loading: false, error: problem instanceof Error ? problem.message : String(problem) }))
      }
      if (!stopped) timer = window.setTimeout(load, seconds * 1000)
    }
    void load()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [path, seconds])
  return state
}
