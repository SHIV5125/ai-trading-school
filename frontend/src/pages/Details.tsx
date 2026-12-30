import type { Overview } from '../api/client'
import { EvolvingBrain } from '../components/EvolvingBrain'
import { IdeasTable } from '../components/Ideas'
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
      <IdeasTable />
      <h2>How to read the pictures on Home</h2>
      <section className="card">
        <ul>
          <li><b>AI traders at school.</b> Versions of an AI trader live through real past prices with pretend money. Some are further than others, so compare only inside a box: there everybody had the same days. Below “just holding” means that doing nothing was better.</li>
          <li><b>Which AI predicts best?</b> Every day each way of using an AI predicts 160 coins. Right of the middle is better than guessing. Past the green line the skill pays for the trading costs.</li>
          <li><b>Is a bigger AI smarter?</b> Three AIs answer the same past days, days that no AI can know. Nothing is judged until all are answered.</li>
          <li><b>The brain we are making</b> is still being tested and is not the final brain. The picture shows what it would do if it owned no coins. A thicker line is a stronger push.</li>
          <li><b>AI in training.</b> Each square is a finished group: did its best AI beat simply holding, on prices it never saw?</li>
        </ul>
      </section>
      <h2>The brain that evolves by itself</h2>
      <EvolvingBrain />
      <h2>How the system works</h2>
      <RightNow overview={overview} />
    </>
  )
}
