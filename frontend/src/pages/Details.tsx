import type { Overview } from '../api/client'
import { EvolvingBrain } from '../components/EvolvingBrain'
import { Journey } from '../components/Journey'
import { JustHappened } from '../components/JustHappened'
import { RightNow } from '../components/RightNow'
import { SkillOrLuck } from '../components/SkillOrLuck'

/** Everything that needs explaining in words, kept off Home. */
export function Details({ overview }: { overview: Overview }) {
  return (
    <>
      <h2>How far are we?</h2>
      <Journey overview={overview} />
      <div className="columns">
        <div>
          <h2>What just happened</h2>
          <JustHappened overview={overview} />
        </div>
        <div>
          <h2>Skill or luck?</h2>
          <SkillOrLuck overview={overview} />
        </div>
      </div>
      <h2>The brain that evolves by itself</h2>
      <EvolvingBrain />
      <h2>How the system works</h2>
      <RightNow overview={overview} />
    </>
  )
}
