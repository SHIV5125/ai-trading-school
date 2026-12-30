import { percent, tone } from '../format'

/** Gains grow to the right of the middle line, losses to the left. A dot in front of the name is the colour of its line in a chart. */
export function ResultBar({ name, value, largest, dim, dot }: { name: string; value: number; largest: number; dim?: boolean; dot?: string }) {
  const width = (Math.abs(value) / largest) * 50
  return (
    <li className={dim ? 'dim' : ''}>
      <span>{dot && <i style={{ background: dot }} />}{name}</span>
      <span className="track"><span className={value < 0 ? 'loss' : 'gain'} style={{ width: `${width}%`, left: value < 0 ? `${50 - width}%` : '50%' }} /></span>
      <b className={dim ? '' : tone(value)}>{percent(value)}</b>
    </li>
  )
}
