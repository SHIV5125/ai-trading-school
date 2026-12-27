import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { useLive, type Practice } from '../api/client'

const STYLE: Record<string, string> = { trend: 'Trend', reversal: 'Reversal', volatility: 'Volatility', allround: 'All-rounder' }
const WAITING = { decision: 'Paused: live traders are deciding', charger: 'Paused: charger unplugged', battery: 'Paused: battery is charging' }
const HIGH = 0.15, LOW = -0.35 // scores outside are drawn at the edge
const EDGE = { left: 46, right: 10, top: 10, bottom: 24 }
const gain = (score: number) => `${score > 0 ? '+' : ''}${((Math.exp(score) - 1) * 100).toFixed(1)}%`
const failing = (scores: number[]) => scores.filter((s) => s <= 0).length

/** Every trader of every generation as a dot. Below the middle line it did worse than simply holding. */
function Dots({ data }: { data: Practice }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState({ width: 700, height: 340 })
  const [hover, setHover] = useState<number | null>(null)
  const [dark, setDark] = useState(() => matchMedia('(prefers-color-scheme: dark)').matches)
  useEffect(() => {
    const watcher = new ResizeObserver(([e]) => e && setSize({ width: e.contentRect.width, height: e.contentRect.height }))
    if (canvas.current) watcher.observe(canvas.current)
    const scheme = matchMedia('(prefers-color-scheme: dark)')
    const change = () => setDark(scheme.matches)
    scheme.addEventListener('change', change)
    return () => { watcher.disconnect(); scheme.removeEventListener('change', change) }
  }, [])

  const step = (size.width - EDGE.left - EDGE.right) / data.generations
  const x = (generation: number) => EDGE.left + (generation + 0.5) * step
  const y = (score: number) => EDGE.top + ((HIGH - Math.max(LOW, Math.min(HIGH, score))) / (HIGH - LOW)) * (size.height - EDGE.top - EDGE.bottom)

  useEffect(() => {
    const element = canvas.current
    const pen = element?.getContext('2d')
    if (!element || !pen) return
    const scale = devicePixelRatio || 1
    element.width = size.width * scale
    element.height = size.height * scale
    pen.scale(scale, scale)
    const css = getComputedStyle(element)
    const color = (name: string) => css.getPropertyValue(name).trim()
    pen.font = '12px "Segoe UI", system-ui, sans-serif'
    pen.fillStyle = color('--dim')
    pen.textAlign = 'right'
    for (const mark of [0.1, 0, -0.1, -0.2, -0.3]) {
      pen.fillText(mark === 0 ? '0%' : gain(mark).replace(/\.\d/, ''), EDGE.left - 8, y(mark) + 4)
      pen.fillStyle = color(mark === 0 ? '--ink' : '--rule')
      pen.fillRect(EDGE.left, y(mark) - 0.5, size.width - EDGE.left - EDGE.right, 1)
      pen.fillStyle = color('--dim')
    }
    pen.textAlign = 'left'
    pen.fillText('first generation', EDGE.left, size.height - 6)
    pen.textAlign = 'right'
    pen.fillText(`generation ${data.generations}`, size.width - EDGE.right, size.height - 6)
    if (hover !== null) {
      pen.fillStyle = color('--rule')
      pen.fillRect(x(hover) - step / 2, EDGE.top, step, size.height - EDGE.top - EDGE.bottom)
    }
    const [up, down] = [color('--up'), color('--down')]
    data.history.forEach(({ scores }, generation) => {
      scores.forEach((score, n) => {
        pen.globalAlpha = 0.45
        pen.fillStyle = score > 0 ? up : down
        pen.beginPath()
        pen.arc(x(generation) + (((n * 37) % 100) / 100 - 0.5) * step * 0.75, y(score), 1.8, 0, 7)
        pen.fill()
      })
    })
    pen.globalAlpha = 1
    const tested = data.history.flatMap((g, n) => (g.unseen === null ? [] : [[x(n), y(g.unseen)] as const]))
    pen.lineWidth = 2.5
    pen.lineJoin = 'round'
    pen.strokeStyle = pen.fillStyle = color('--line-1')
    pen.beginPath()
    tested.forEach(([a, b], n) => (n ? pen.lineTo(a, b) : pen.moveTo(a, b)))
    pen.stroke()
    const end = tested.at(-1)
    if (end) { pen.beginPath(); pen.arc(end[0], end[1], 5, 0, 7); pen.fill() }
  }, [data, size, hover, dark])

  const point = (event: PointerEvent<HTMLCanvasElement>) => {
    const n = Math.floor((event.clientX - event.currentTarget.getBoundingClientRect().left - EDGE.left) / step)
    setHover(n >= 0 && n < data.history.length ? n : null)
  }
  const seen = hover === null ? undefined : data.history[hover]
  return (
    <div className="plot">
      <canvas ref={canvas} role="img" onPointerMove={point} onPointerLeave={() => setHover(null)}
        aria-label={`${data.traders} AIs in each of ${data.history.length} generations. Most recent: ${failing(data.history.at(-1)?.scores ?? [])} failing.`} />
      {hover !== null && seen && (
        <div className="tip" style={x(hover) > size.width / 2 ? { right: size.width - x(hover) + 10 } : { left: x(hover) + 10 }}>
          Generation {hover + 1}
          <div className="down">✗ {failing(seen.scores)} failing</div>
          <div className="up">✓ {seen.scores.length - failing(seen.scores)} doing well</div>
          {seen.unseen !== null && <div>Best one on new prices: <b>{gain(seen.unseen)}</b></div>}
        </div>
      )}
    </div>
  )
}

/** The training going on right now, as a picture. */
export function TrainingSchool() {
  const { data } = useLive<Practice | null>('practice', 2)
  const latest = data?.history.at(-1)
  if (!data || !latest) return <section className="card"><p className="dim">No training to show yet.</p></section>
  const bad = failing(latest.scores)
  const unseen = data.history.findLast((g) => g.unseen !== null)?.unseen ?? null
  const good = data.finished.filter((g) => g.unseen > 0).length
  const state = !data.running ? 'Not training now' : data.waiting ? WAITING[data.waiting] : 'Training now'
  return (
    <section className="card school">
      <header>
        <h3>{STYLE[data.style] ?? data.style} group</h3>
        <span className="dim">each dot is one AI</span>
        <span className="state">{data.running && !data.waiting && <i className="live-dot" />}{state}</span>
      </header>
      <div className="legend">
        <span><i style={{ background: 'var(--up)' }} />✓ Beats holding</span>
        <span><i style={{ background: 'var(--down)' }} />✗ Failing</span>
        <span><i style={{ background: 'var(--line-1)' }} />Best AI on prices it never saw</span>
      </div>
      <div className="split">
        <Dots data={data} />
        <div className="figures">
          <div><b>{data.history.length}<span className="dim"> / {data.generations}</span></b><span className="dim">generation</span></div>
          <div><b className="down">{bad}<span className="dim"> / {latest.scores.length}</span></b><span className="dim">failing now</span></div>
          <div><b className={unseen === null ? 'dim' : unseen > 0 ? 'up' : 'down'}>{unseen === null ? '…' : gain(unseen)}</b><span className="dim">best AI, new prices</span></div>
        </div>
      </div>
      {data.finished.length > 0 && (
        <>
          <div className="groups" role="img" aria-label={`${good} of the last ${data.finished.length} groups beat holding on new prices`}>
            {data.finished.map((g) => <span key={g.seed} className={g.unseen > 0 ? 'up' : 'down'} title={`${STYLE[g.style] ?? g.style}: ${gain(g.practice)} in practice, ${gain(g.unseen)} on new prices`}>{g.unseen > 0 ? '✓' : '✗'}</span>)}
          </div>
          <span className="dim">Finished groups on new prices: {good} ✓ and {data.finished.length - good} ✗. A few ✓ can be luck.</span>
        </>
      )}
    </section>
  )
}
