# Where we are and what comes next

Read this first in a new chat, then `docs/findings.md`. Last updated 27 December 2026, about 16:30 IST.

## The goal
Find a trader with real skill, prove it on live prices with pretend money for at least 6 months, and only then think
about real money. So far nothing tested has shown skill. The system works; what is missing is information that predicts
prices by more than the trading costs.

## Runs without Claude
- Worker and dashboard (http://localhost:8000): 7 live traders with pretend money, from 26 December 2026. They need the
  laptop on. Do not change their model, prompts, engine or signals: that ends the experiment.
- First opinion about skill or luck: after 30 days.
- Order book recording (`app/market_data/order_book.py`), since 27 December 2026. No longer needed: Binance's free futures archive
  goes back to 2023, and the test on it failed on 29 December 2026. Ask the user before stopping it.

- The evolving brain (`.github/workflows/evolve.yml`): trained and graded on GitHub on the 1st of every month, laptop off or
  on. It keeps two records, Bitcoin + Ethereum and 20 coins. Shown on Home; the full report is the README of the branch `evolution`. It can pass at the end of June 2027 at the earliest.

## Waiting for results
Pass marks are already written in `findings.md`. Read each result once and record it, pass or fail.

**Following proven traders** (`research/follow_traders.py`): running on GitHub since 29 December 2026, arrives on `results/follow_traders-*`.

**News:** finished on 27 December 2026 and failed, see `findings.md`. The Kaggle notebook is no longer needed.

## Next ideas
**US share market, 27 December 2026: failed its exam narrowly** (5 of 6 conditions, see `findings.md`). The user wants a working product, not more features: add nothing that does not lead to a trader that passes.

Tested and failed on 27 December 2026: wider economy, betting against overheated coins, two-way trend following,
expected volatility, blockchain activity, other traders' bets, one model of all 15 timing signals together, 1-hour traders, holding
less in wild markets, and collecting funding fees (closest so far: steady, but 4.7% a year against a mark of 5%). All in `findings.md`; do not repeat them with small changes.

Bitcoin fund flows were dropped: they start in 2024, after the practice period ends.

The plan for the final trader: one main brain (it may be a small team that votes and acts as one), trained only with
information that passed, with the stop loss and other safety rules outside its control.

**Option gamma (GEX), 28 December 2026:** plan published, result not known yet. Run `-m research.gamma --download` until all 1,542 files
are there (Deribit's server fails at times), then `--check`, then once without a flag. Record it, pass or fail.

**A pass needs a second opinion:** call the `skeptic` agent before believing any pass.
The live test is too short to prove skill: treat 25 January as a health check, not a verdict.

## Tools
- Quick check of new information: put a script in `backend/research/NAME.py` and push `main` to a branch `research/NAME`.
- Training: push to a branch `experiment/NAME`. Both use GitHub's free computers, and everything there is public.
- Before every upload, check that the database password, email and `C:\Users` paths are not in it.
