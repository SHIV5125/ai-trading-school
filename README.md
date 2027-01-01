# Which way of using an AI predicts best?

Every day each contestant looks at 160 coins and picks the ones it expects to do best and worst over the next 24 hours. The picks are published
before those 24 hours begin. Pretend only, nothing is bought.

**1 days scored.** It is judged after 30 days. Until then every number here can be luck.

| Contestant | How it works | Days | Skill (0 = guessing) | t (mark: 3) | Best picks against the average coin, a day | Verdict |
|---|---|---|---|---|---|---|
| One AI | Sees a table of numbers and picks. | 1 | -0.093 | +0.0 | -1.40% | too early |
| One AI with news | The same, and also sees the newest headlines. | 1 | -0.004 | +0.0 | -0.80% | too early |
| Three AIs averaged | Three different views, added together. | 1 | +0.077 | +0.0 | +0.05% | too early |
| Debate | One argues for, one argues against, then one decides. | 1 | -0.012 | +0.0 | -0.72% | too early |
| A bigger AI | The same question for a model twice as large. | 1 | +0.028 | +0.0 | -0.06% | too early |
| Last week's winners | No AI: picks what rose most in a week. | 1 | +0.023 | +0.0 | -0.03% | for comparison |
| Yesterday's losers | No AI: picks what fell most in a day. | 1 | -0.146 | +0.0 | -1.26% | for comparison |

Buying and selling again costs 0.3%, so the best picks must beat the average coin by more than that.

| Question | Difference in skill | t (mark: 3) | Answer |
|---|---|---|---|
| Do headlines help? | +0.089 | +0.0 | too early |
| Is a debate better than averaging? | -0.089 | +0.0 | too early |
| Is a bigger AI better? | +0.121 | +0.0 | too early |

The rules were written before the first prediction: `docs/findings.md` on the branch `main`.
