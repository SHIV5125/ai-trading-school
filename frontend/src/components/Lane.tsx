const WIDEST = 0.15 // skill at the end of a bar; real skill is rarely above 0.05

/** Skill as a bar: right of the middle is better than guessing, left is worse. The green line is the skill that pays the trading costs. */
export function Lane({ skill, paysCosts }: { skill: number | null; paysCosts: number }) {
  return (
    <span className="lane">
      <s style={{ left: `${50 + (paysCosts / WIDEST) * 50}%` }} />
      {skill !== null && <b className={skill < 0 ? 'below' : 'above'} style={{ width: `${Math.min(1, Math.abs(skill) / WIDEST) * 50}%` }} />}
    </span>
  )
}

export const skillText = (skill: number | null) => (skill === null ? '–' : `${skill < 0 ? '−' : '+'}${Math.abs(skill).toFixed(3)}`)

export function LaneScale() {
  return <div className="contest-scale dim" aria-hidden="true"><span /><span className="ends"><span>worse</span><span>guessing</span><span>better</span></span><span /></div>
}
