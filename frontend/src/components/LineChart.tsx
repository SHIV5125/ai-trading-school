import { useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { moment, usd } from '../format'

export interface Line { name: string; color: string; points: [number, number][] }
const HEIGHT = 300
const EDGE = { left: 62, right: 12, top: 10, bottom: 26 }

/** Account values over time, with a tooltip that follows the pointer. */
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
  const x = (t: number) => EDGE.left + ((t - first) / (last - first || 1)) * (width - EDGE.left - EDGE.right)
  const y = (v: number) => EDGE.top + ((high - v) / (high - low)) * (HEIGHT - EDGE.top - EDGE.bottom)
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
            <line x1={EDGE.left} x2={width - EDGE.right} y1={y(value)} y2={y(value)} className="grid-line" />
            <text x={EDGE.left - 8} y={y(value) + 4} textAnchor="end">{usd(value)}</text>
          </g>
        ))}
        <text x={EDGE.left} y={HEIGHT - 6}>{moment(first)}</text>
        {last > first && <text x={width - EDGE.right} y={HEIGHT - 6} textAnchor="end">{moment(last)}</text>}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={EDGE.top} y2={HEIGHT - EDGE.bottom} className="cross" />}
        {lines.map((l) =>
          l.points.length === 1
            ? <circle key={l.name} cx={x(l.points[0]![0])} cy={y(l.points[0]![1])} r={4} fill={l.color} />
            : <polyline key={l.name} points={l.points.map(([t, v]) => `${x(t)},${y(v)}`).join(' ')} stroke={l.color} />,
        )}
      </svg>
      {hover !== null && (
        <div className="tip" style={onRight ? { right: width - x(hover) + 10 } : { left: x(hover) + 10 }}>
          {moment(hover)}
          {lines.map((l) => {
            const point = l.points.find((p) => p[0] === hover)
            return point && <div key={l.name}><i style={{ background: l.color }} />{l.name} <b>{usd(point[1])}</b></div>
          })}
        </div>
      )}
    </div>
  )
}
