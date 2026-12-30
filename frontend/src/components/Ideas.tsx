import { useState } from 'react'
import { useLive } from '../api/client'

type Status = 'failed' | 'unknown' | 'close' | 'now' | 'passed'
interface Idea { name: string; market: string; result: string; status: Status }

const LABEL: Record<Status, string> = { failed: 'Failed', unknown: 'Too little data to tell', close: 'Close, but failed', now: 'Being tested', passed: 'Passed' }
// Every state has its own shape, so colour is never the only sign.
const SHAPE: Record<Status, string> = {
  failed: 'M5.500 5.500l13 13M18.500 5.500l-13 13',
  unknown: 'M5 12h14',
  close: 'M12 2.500l9.500 9.500-9.500 9.500L2.500 12zM8 13q2-3 4-1t4-1',
  now: 'M12 3.500a8.500 8.500 0 1 0 .01 0M12 8v4l3 2',
  passed: 'M12 2.500l2.900 6.100 6.600.900-4.800 4.600 1.200 6.700-5.900-3.300-5.900 3.300 1.200-6.700L2.500 9.500l6.600-.900z',
}
const Mark = ({ status, empty }: { status: Status; empty?: boolean }) => <svg className={`mark ${status} ${empty ? 'empty' : ''}`} viewBox="0 0 24 24" aria-hidden="true"><path d={SHAPE[status]} /></svg>

/** What the file says about an idea, without repeating the state. */
const about = ({ status, market, result }: Idea) => [LABEL[status], market, result.replace(/^(fail\b[ /:,]*)+/, '')].filter(Boolean).join(' · ')

const useIdeas = () => useLive<Idea[] | null>('ideas', 600).data

/** Every idea tested so far as one mark, in the order of the file. Comes from docs/tested.md, and hides itself when that cannot be read. */
export function Ideas() {
  const ideas = useIdeas()
  const [chosen, setChosen] = useState<number | null>(null)
  if (!ideas?.length) return null
  const at = Math.min(chosen ?? Infinity, ideas.length - 1) // the last one, the newest test, until another is pointed at
  const idea = ideas[at]!
  const count = (status: Status) => ideas.filter((i) => i.status === status).length
  return (
    <>
      <h2>The search for a real trader</h2>
      <section className="card">
        <div className="legend">
          {(Object.keys(LABEL) as Status[]).filter((s) => s === 'passed' || count(s)).map((s) => <span key={s}><Mark status={s} empty={!count(s)} /><b>{count(s)}</b> {LABEL[s].toLowerCase()}</span>)}
        </div>
        <div className="ideas" role="radiogroup" aria-label="Ideas tested so far">
          {ideas.map((i, n) => (
            <label key={n} onPointerEnter={() => setChosen(n)}>
              <input type="radio" name="idea" checked={n === at} onChange={() => setChosen(n)} aria-label={`${i.name}. ${about(i)}`} />
              <Mark status={i.status} />
            </label>
          ))}
        </div>
        <p className="idea"><b>{idea.name}</b><br /><span className="dim">{about(idea)}</span></p>
      </section>
    </>
  )
}

/** The same ideas as a table, for reading. */
export function IdeasTable() {
  const ideas = useIdeas()
  if (!ideas?.length) return null
  return (
    <>
      <h2>Every idea tested</h2>
      <details className="card">
        <summary>Show all {ideas.length} ideas</summary>
        <div className="scroll">
        <table>
          <thead><tr><th>Idea</th><th>Tested on</th><th>Result</th></tr></thead>
          <tbody>
            {ideas.map((i, n) => <tr key={n}><td>{i.name}</td><td>{i.market}</td><td><Mark status={i.status} />{LABEL[i.status]}<br /><span className="dim">{i.result}</span></td></tr>)}
          </tbody>
        </table>
        </div>
      </details>
    </>
  )
}
