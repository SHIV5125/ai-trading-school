import { useLive } from '../api/client'
import { Glyph, type GlyphName } from './Glyph'

type State = 'searching' | 'testing' | 'in' | 'out'
interface Skill { name: string; field: string; state: State; now: string }

const LABEL: Record<State, string> = { searching: '🔍 Searching', testing: '⏱ Being tested', in: '✓ In the trader', out: '✗ Thrown out' }
const PICTURE: Record<string, GlyphName> = { shares: 'prices', markets: 'allround', coins: 'coins', ai: 'robot', protection: 'safe' }

/** The one trader we are making and the skills it is made of. Comes from docs/skills.md, and hides itself when that cannot be read. */
export function OneTrader() {
  const { data: skills } = useLive<Skill[] | null>('skills', 60)
  if (!skills?.length) return null
  const ready = skills.filter((s) => s.state === 'in').length
  return (
    <>
      <h2>The one trader we are making</h2>
      <section className="card">
        <div className="skills-head"><Glyph name="robot" /><b>{ready}</b> {ready === 1 ? 'skill' : 'skills'} in it so far</div>
        <ul className="skills">
          {skills.map((s) => (
            <li key={s.name} className={s.state}>
              <Glyph name={PICTURE[s.field] ?? 'learn'} />
              <b>{s.name}</b>
              <span className="state">{LABEL[s.state]}</span>
              <span className="dim">{s.now}</span>
            </li>
          ))}
        </ul>
      </section>
    </>
  )
}
