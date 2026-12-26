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
- Order book recording (`app/market_data/order_book.py`), since 27 December 2026. Test it from 27 March 2027, plan first.

- The evolving brain (`.github/workflows/evolve.yml`): trained and graded on GitHub on the 1st of every month, laptop off or
  on. It keeps two records, Bitcoin + Ethereum and 20 coins. The report is the README of the branch `evolution`. It can pass at the end of June 2027 at the earliest.

## Waiting for results
| Test | Where | How to read it |
|---|---|---|
| News headlines | Kaggle, private notebook `notebook1c82870b5b` | download `kaggle_scores.jsonl`, see below |

Pass marks are already written in `findings.md`. Read each result once and record it, pass or fail.

**News:** the scripts and the first 1,424 scores are copied to `data/news_test`. Each Kaggle line has `i`, a position in
`kaggle_keys.json`, which gives the link of the headline. Add those rows to `scores.jsonl` with the title and time from
`cryptoslate.json`, then run `news_test.py --check`, then `news_test.py` once.

## Next ideas
To build: show the evolving brain's report on the dashboard.

Tested and failed on 27 December 2026: wider economy, betting against overheated coins, two-way trend following,
expected volatility, blockchain activity, other traders' bets, one model of all 15 timing signals together, 1-hour traders, holding
less in wild markets, and collecting funding fees (closest so far: steady, but 4.7% a year against a mark of 5%). All in `findings.md`; do not repeat them with small changes.

Bitcoin fund flows were dropped: they start in 2024, after the practice period ends.

The plan for the final trader: one main brain (it may be a small team that votes and acts as one), trained only with
information that passed, with the stop loss and other safety rules outside its control.
## Tools
- Quick check of new information: put a script in `backend/research/NAME.py` and push `main` to a branch `research/NAME`.
- Training: push to a branch `experiment/NAME`. Both use GitHub's free computers, and everything there is public.
- Before every upload, check that the database password, email and `C:\Users` paths are not in it.

## Known problems
- The laptop charger overheats and drops out under load. Keep heavy work off the laptop until it is replaced.
