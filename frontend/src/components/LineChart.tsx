import { useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { moment, usd } from '../format'

export interface Line { name: string; color: string; points: [number, number][] }
const HEIGHT = 300
const EDGE = { left: 62, right: 12, top: 10, bottom: 26 }
const DOT = 10, WEEKS = 14 * 86_400_000

/** Account values over time, with a tooltip that follows the pointer. A dot shows where a line ends, and dots side by side are lines that end on top of each other. */
export function LineChart({ lines }: { lines: Line[] }) {
  const box = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(800)
  const [hover, setHover] = useState<number | null>(null)
  useLayoutEffect(() => {
    if (!box.current) return
    const fit = (space: number) => setWidth(Math.max(260, space))
    fit(box.current.clientWidth) // before the first picture, so a phone never sees a chart wider than its screen
    const watcher = new ResizeObserver(([entry]) => entry && fit(entry.contentRect.width))
    watcher.observe(box.current)
    return () => watcher.disconnect()
  }, [])

  const times = [...new Set(lines.flatMap((l) => l.points.map((p) => p[0])))].sort((a, b) => a - b)
  const values = lines.flatMap((l) => l.points.map((p) => p[1]))
  const first = times[0] ?? 0
  const last = times.at(-1) ?? 1
  const padding = (Math.max(...values) - Math.min(...values)) * 0.08 || 50
  const low = Math.min(...values) - padding
  const high = Math.max(...values) + padding
  const rough = (high - low) / 4, power = 10 ** Math.floor(Math.log10(rough))
  const step = power * ([1, 2, 2.5, 5].find((n) => n * power >= rough) ?? 10) // round numbers on the axis
  const marks: number[] = []
  for (let value = Math.ceil(low / step) * step; value <= high; value += step) marks.push(value)
  const y = (v: number) => EDGE.top + ((high - v) / (high - low)) * (HEIGHT - EDGE.top - EDGE.bottom)
  const ends: { name: string; color: string; at: number; value: number; place: number }[] = []
  for (const { name, color, points } of lines) {
    const [at, value] = points.at(-1) ?? [first, low]
    const beside = ends.filter((e) => e.at === at && Math.abs(y(e.value) - y(value)) < DOT).map((e) => e.place)
    ends.push({ name, color, at, value, place: Math.max(-1, ...beside) + 1 })
  }
  const right = width - EDGE.right - DOT * Math.max(0, ...ends.filter((e) => e.at === last).map((e) => e.place)) // room for the dots
  const x = (t: number) => EDGE.left + ((t - first) / (last - first || 1)) * (right - EDGE.left)
  const when = (at: number) => last - first > WEEKS ? new Date(at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : moment(at)
  const nearest = (event: PointerEvent<SVGSVGElement>) => {
    const at = event.clientX - event.currentTarget.getBoundingClientRect().left
    setHover(times.reduce((best, t) => (Math.abs(x(t) - at) < Math.abs(x(best) - at) ? t : best), first))
  }
  const onRight = hover !== null && x(hover) > width / 2

  return (
    <div ref={box} className="plot">
      <div className="legend">
        {lines.map((l) => <span key={l.name}><i style={{ background: l.color }} />{l.name}</span>)}
      </div>
      <svg width={width} height={HEIGHT} role="img" aria-label={`Account value of ${lines.map((l) => l.name).join(', ')}`}
        onPointerMove={nearest} onPointerLeave={() => setHover(null)}>
        {marks.map((value) => (
          <g key={value}>
            <line x1={EDGE.left} x2={right} y1={y(value)} y2={y(value)} className="grid-line" />
            <text x={EDGE.left - 8} y={y(value) + 4} textAnchor="end">{usd(value)}</text>
          </g>
        ))}
        <text x={EDGE.left} y={HEIGHT - 6}>{when(first)}</text>
        {last > first && <text x={right} y={HEIGHT - 6} textAnchor="end">{when(last)}</text>}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={EDGE.top} y2={HEIGHT - EDGE.bottom} className="cross" />}
        {lines.map((l) => <polyline key={l.name} points={l.points.map(([t, v]) => `${x(t)},${y(v)}`).join(' ')} stroke={l.color} />)}
        {ends.map((e) => <circle key={e.name} cx={x(e.at) + e.place * DOT} cy={y(e.value)} r={5} fill={e.color} className="end" />)}
      </svg>
      {hover !== null && (
        <div className="tip" style={onRight ? { right: width - x(hover) + 10 } : { left: x(hover) + 10 }}>
          {when(hover)}
          {lines.map((l) => {
            const point = l.points.find((p) => p[0] === hover)
            return point && <div key={l.name}><i style={{ background: l.color }} />{l.name} <b>{usd(point[1])}</b></div>
          })}
        </div>
      )}
    </div>
  )
}
