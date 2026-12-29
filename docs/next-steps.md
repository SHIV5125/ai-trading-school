# Where we are and what comes next

Read this first in a new chat, then `docs/findings.md`. Last updated 30 December 2026, about 0:40 IST.

## The goal
Find a trader with real skill, prove it on live prices with pretend money for at least 6 months, and only then think
about real money. So far nothing tested has shown skill. The system works; what is missing is information that predicts
prices by more than the trading costs.

## Runs without Claude
- Worker and dashboard (http://localhost:8000): 7 live traders with pretend money, from 26 December 2026. The laptop is not
  always on. The four number-based traders catch up when it is on again.
- The AI traders decide on GitHub (`.github/workflows/ai-traders.yml`), laptop on or off. Their choices are on the branch `decisions`.
  Do not change their model, prompts, engine or signals: that ends the experiment.
- First opinion about skill or luck: after 30 days.
- **To do about 6 January 2027:** count how many rounds GitHub decided in time (files in `rounds` on the branch `decisions`, 6 a day).
- **Waiting for the user's yes:** "AI that learns" may only decide on GitHub when its short reasons may be public. Then set
  `LEARNERS_REASONS_ARE_PUBLIC` in `cloud.py`, upload, and run `-m app.analyst.cloud publish`.

- The evolving brain (`.github/workflows/evolve.yml`): trained and graded on GitHub on the 1st of every month, laptop off or
  on. It keeps two records, Bitcoin + Ethereum and 20 coins. Shown on Home; the full report is the README of the branch `evolution`. It can pass at the end of June 2027 at the earliest.

## Waiting for results
Pass marks are already written in `findings.md`. Read each result once and record it, pass or fail.

**No test is open.** The next date is 1-2 January 2027: the evolving brain's monthly run and first grade.

**Failed on 29 and 30 December 2026**, all in `findings.md`: option gamma (GEX), order blocks with liquidity, following proven traders, old order books,
price gaps with the US and Korea, Bitcoin moving apart from US shares.

**News:** finished on 27 December 2026 and failed, see `findings.md`. The Kaggle notebook is no longer needed.

## Next ideas
**US share market, 27 December 2026: failed its exam narrowly** (5 of 6 conditions, see `findings.md`). The user wants a working product, not more features: add nothing that does not lead to a trader that passes.

Tested and failed on 27 December 2026: wider economy, betting against overheated coins, two-way trend following,
expected volatility, blockchain activity, other traders' bets, one model of all 15 timing signals together, 1-hour traders, holding
less in wild markets, and collecting funding fees (closest so far: steady, but 4.7% a year against a mark of 5%). All in `findings.md`; do not repeat them with small changes.

Bitcoin fund flows were dropped: they start in 2024, after the practice period ends.

The plan for the final trader: one main brain (it may be a small team that votes and acts as one), trained only with
information that passed, with the stop loss and other safety rules outside its control.

**A pass needs a second opinion:** call the `skeptic` agent before believing any pass.
The live test is too short to prove skill: treat 25 January as a health check, not a verdict.

## Tools
- Quick check of new information: put a script in `backend/research/NAME.py` and push `main` to a branch `research/NAME`.
- Training: push to a branch `experiment/NAME`. Both use GitHub's free computers, and everything there is public.
- Before every upload, check that the database password, email and `C:\Users` paths are not in it.
