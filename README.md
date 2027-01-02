# Which way of using an AI predicts best?

Every day each contestant looks at 160 coins and picks the ones it expects to do best and worst over the next 24 hours. The picks are published
before those 24 hours begin. Pretend only, nothing is bought.

**2 days scored.** It is judged after 30 days. Until then every number here can be luck.

| Contestant | How it works | Days | Skill (0 = guessing) | t (mark: 3) | Best picks against the average coin, a day | Verdict |
|---|---|---|---|---|---|---|
| One AI | Sees a table of numbers and picks. | 2 | -0.192 | -1.9 | -0.95% | too early |
| One AI with news | The same, and also sees the newest headlines. | 2 | -0.133 | -1.0 | -0.65% | too early |
| Three AIs averaged | Three different views, added together. | 2 | -0.051 | -0.4 | -0.12% | too early |
| Debate | One argues for, one argues against, then one decides. | 2 | -0.133 | -1.1 | -0.72% | too early |
| A bigger AI | The same question for a model twice as large. | 2 | -0.091 | -0.8 | -0.29% | too early |
| Last week's winners | No AI: picks what rose most in a week. | 2 | -0.057 | -0.7 | +0.13% | for comparison |
| Yesterday's losers | No AI: picks what fell most in a day. | 2 | +0.038 | +0.2 | +0.35% | for comparison |

Buying and selling again costs 0.3%, so the best picks must beat the average coin by more than that.

| Question | Difference in skill | t (mark: 3) | Answer |
|---|---|---|---|
| Do headlines help? | +0.059 | +2.0 | too early |
| Is a debate better than averaging? | -0.081 | -10.9 | too early |
| Is a bigger AI better? | +0.101 | +5.1 | too early |

The rules were written before the first prediction: `docs/findings.md` on the branch `main`.
