# Where we are and what comes next

Read this first in a new chat, then `docs/findings.md`. Last updated 27 December 2026, about 02:30 IST.

## The goal
Find a trader with real skill, prove it on live prices with pretend money for at least 6 months, and only then think
about real money. So far nothing tested has shown skill. The system works; what is missing is information that predicts
prices by more than the trading costs.

## Runs without Claude
- Worker and dashboard (http://localhost:8000): 7 live traders with pretend money, from 26 December 2026. They need the
  laptop on. Do not change their model, prompts, engine or signals: that ends the experiment.
- First opinion about skill or luck: after 30 days.

## Waiting for results
| Test | Where | How to read it |
|---|---|---|
| 1-hour traders | GitHub, run 52003787015 | branch `results/hourly-1` |
| News headlines | Kaggle, private notebook `notebook1c82870b5b` | download `kaggle_scores.jsonl`, see below |

Pass marks are already written in `findings.md`. Read each result once and record it, pass or fail.

**News:** the scripts and the first 1,424 scores are copied to `data/news_test`. Each Kaggle line has `i`, a position in
`kaggle_keys.json`, which gives the link of the headline. Add those rows to `scores.jsonl` with the title and time from
`cryptoslate.json`, then run `news_test.py --check`, then `news_test.py` once.

## Next ideas
First: the one bets signal that passed (7-day growth of money in open bets) needs a trading test with costs, and a check
that it is not just the trade-count signal again. Expect it to be too small to beat the costs.

Then: Slow trend following on many coins, in both directions, with smaller positions when prices swing wildly. Read
https://arxiv.org/abs/2602.11708 first, write the pass mark, then test with our own costs and funding payments. A simpler
buy-only version already failed its pass mark (see "Slow trend following" in `findings.md`).

After that: expected volatility from options, and Bitcoin fund flows (short history, from early 2024).

## Tools
- Quick check of new information: put a script in `backend/research/NAME.py` and push `main` to a branch `research/NAME`.
- Training: push to a branch `experiment/NAME`. Both use GitHub's free computers, and everything there is public.
- Before every upload, check that the database password, email and `C:\Users` paths are not in it.

## Known problems
- The laptop charger overheats and drops out under load. Keep heavy work off the laptop until it is replaced.
