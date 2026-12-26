// Simple line icons. Decoration only: there is always text next to them.
const PATHS = {
  trend: 'M4 17l5-5 4 3 7-8M15 7h5v5',
  reversal: 'M5 8h9a5 5 0 0 1 0 10H8M8 5L5 8l3 3',
  volatility: 'M3 12h4l3-8 4 16 3-8h4',
  allround: 'M12 4a8 8 0 1 0 .01 0M12 9a3 3 0 1 0 .01 0M12 1v4M12 19v4M1 12h4M19 12h4',
  news: 'M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M7 9h7M7 12h7M7 15h4',
  robot: 'M6 8h12v10H6zM12 8V4M9.5 12v1.500M14.500 12v1.500M10 16h4M3 12v3M21 12v3',
  learn: 'M12 7c-2-2-5-2-8-2v13c3 0 6 0 8 2 2-2 5-2 8-2V5c-3 0-6 0-8 2zM12 7v13',
  prices: 'M6 4v16M4 8h4v7H4zM12 3v16M10 6h4v5h-4zM18 6v15M16 11h4v6h-4z',
  clock: 'M12 4a8 8 0 1 0 .01 0M12 8v4l3 2',
  coins: 'M12 4a8 8 0 1 0 .01 0M14.500 9.500c-1-1.300-5-1.300-5 .5s5 1.300 5 3.200-4 1.800-5 .3M12 7v10',
  lock: 'M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 0 1 7 0v3M12 14.500v2',
  safe: 'M12 3l8 3v6c0 5-3.500 8-8 9-4.500-1-8-4-8-9V6zM8.500 12l2.500 2.500 4.500-5',
}
export type GlyphName = keyof typeof PATHS

export const Glyph = ({ name, color }: { name: GlyphName; color?: string }) => (
  <span className="glyph" style={color ? { background: color } : undefined}>
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d={PATHS[name]} /></svg>
  </span>
)
