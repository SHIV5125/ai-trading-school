import { useLive, type Overview } from '../api/client'
import { percent, traderColor, traderGlyph, traderName } from '../format'
import { Glyph } from './Glyph'

export interface Verdict {
  verdict: 'too_early' | 'never_traded' | 'cannot_tell' | 'skill' | 'harmful'
  days: number
  days_needed?: number
  extra_per_year?: number
}
export interface Verdicts { traders: Record<string, Verdict>; news: Verdict | null; learning: Verdict | null }

const LABEL: Record<Verdict['verdict'], string> = {
  too_early: 'Too early to say', never_traded: 'Has not traded', cannot_tell: 'Could be luck', skill: 'Looks like skill', harmful: 'Losing by its own choices',
}
const HELPS: Record<Verdict['verdict'], string> = {
  too_early: 'Too early to say', never_traded: 'No difference yet', cannot_tell: 'No clear difference', skill: 'Yes, so far', harmful: 'No, it makes things worse',
}

function detail({ verdict, days, days_needed, extra_per_year = 0 }: Verdict): string {
  if (verdict === 'too_early') return `${days} of ${days_needed} days watched`
  if (verdict === 'never_traded') return `${days} days watched`
  return `${percent(extra_per_year, 0)} a year compared with the market, over ${days} days`
}

/** How sure we can be. The bar fills until there are enough days for a first opinion. */
function Judged({ verdict, label }: { verdict: Verdict; label: string }) {
  const done = verdict.days_needed ? verdict.days / verdict.days_needed : 1
  return (
    <div className="judged">
      <b className={verdict.verdict === 'skill' ? 'up' : verdict.verdict === 'harmful' ? 'down' : ''}>{label}</b>
      <span className="dim">{detail(verdict)}</span>
      {done < 1 && <div className="bar"><span style={{ width: `${done * 100}%` }} /></div>}
    </div>
  )
}

export function SkillOrLuck({ overview }: { overview: Overview }) {
  const { data, error } = useLive<Verdicts>('verdicts', 300)
  if (!data) return <section className="card"><p className={error ? 'warning' : 'dim'}>{error ? `Could not load this: ${error}.` : 'Loading…'}</p></section>
  const judged = overview.traders.flatMap((t) => data.traders[t.id] ?? []), one = judged[0]
  const alike = judged.length > 1 && one?.verdict === 'too_early' && judged.every((v) => v.verdict === 'too_early' && v.days === one.days) // then one row says it for everybody
  return (
    <section className="card">
      <p className="dim">When all prices rise, everyone makes money. This looks only at what a trader earned by its own choices.</p>
      <ul className="feed">
        {alike && <li className="everybody"><span>{overview.traders.map((t) => <span key={t.id} title={traderName(t)}><Glyph name={traderGlyph(t)} color={traderColor(t.id)} /></span>)}</span><Judged verdict={one} label={LABEL.too_early} /></li>}
        {!alike && overview.traders.map((t) => {
          const verdict = data.traders[t.id]
          return verdict && (
            <li key={t.id}>
              <Glyph name={traderGlyph(t)} color={traderColor(t.id)} />
              <b>{traderName(t)}</b>
              <Judged verdict={verdict} label={LABEL[verdict.verdict]} />
            </li>
          )
        })}
        {data.news && <li><Glyph name="news" /><b>Does reading news help?</b><Judged verdict={data.news} label={HELPS[data.news.verdict]} /></li>}
        {data.learning && <li><Glyph name="learn" /><b>Does learning from mistakes help?</b><Judged verdict={data.learning} label={HELPS[data.learning.verdict]} /></li>}
      </ul>
    </section>
  )
}
