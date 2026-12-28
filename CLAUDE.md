# AI Trading School
Local web app: evolved neural-net traders, BTC/ETH 4h candles, FAKE MONEY ONLY.The user is a software engineer but new to trading: be technical about code, plain about trading.

Starting a new chat: read `docs/next-steps.md` first, and keep it up to date.

## New system (`backend/`, see README.md for the layout)
- Run from `backend/` with `.venv\Scripts\python.exe`: `-m pytest -q` · `-m alembic upgrade head` · `-m app.market_data.ingest` (`--all` = 86 training coins)
- `-m app.training.train` trains a council (~30 min, run in background) · `-m app.live.hire --brain N --name X` · `-m app.live.worker` runs 24/7
- Worker and dashboard (http://localhost:8000) run as Windows tasks "AI Trading School - worker/dashboard" (`app/service.py`, logs in `data/logs`). Restart them after code changes.
- Training is independent of live trading: `--interval 1h --coins 24` on ingest and train. `settings.interval` (4h) is for live only, do not change it.
- `-m app.training.walk_forward --score timing|safe`: train, trade the next 6 unseen months, repeat. Saved in `data/walk_forward`, resumes by itself; delete those files after changing training code.
- Heavy training runs on GitHub's free computers: push a branch named `experiment/...` (`.github/workflows/experiments.yml`), results arrive on `results/...` branches. Everything there is public.
- `app/training/evolution.py` runs on GitHub on the 1st of every month (`evolve.yml`) and keeps its record on the branch `evolution`. Never edit that branch or its pass rules; changing the engine, signals or `timing` changes its record.
- `app/training/fast.py` is a 9 times faster copy of the engine for evolution only. If the engine or `decide` changes, change it too (`test_fast.py` compares them).
- `app/analyst/`: AI traders. Local model through Ollama (free only, the user does not want paid services yet). One reads news, its twin does not, a third is shown how its own past choices turned out (`memory.py`). `-m app.live.hire --analysts MODEL`, `--learner MODEL`. Decisions must be stored before the candle closes.
- The worker also backs up the database daily to `data/backups` (no candles, keeps 14) and keeps the PC awake (`app/live/power.py`).
- `/api/health` feeds the warnings on Home; `app/live/verdict.py` judges skill or luck (|t| > 3, no opinion before 30 days).
- Changing the analysts' model, instructions or prompt ends the running news experiment: hire a new pair.
- The worker records 20 order books every 5 minutes (`app/market_data/order_book.py`). Never change its coin list or distances: it cannot be downloaded again.
- Dashboard: `frontend/`, build with `npm.cmd run build` (`C:\Program Files\nodejs` on PATH).
- `-m app.training.practice` trains group after group and shows every trader live on Home (`data/practice`). For watching only: never hire from it, the best of many groups is luck. Pauses around live decisions.
- Home is pictures and numbers only (the user asked for less text); explanations go on the Details page.
- `docs/findings.md`: every strategy tested, failures included. Read it before trying a new idea, set the pass mark first, and record the result.
- Nothing counts as passed until the `skeptic` agent (`.claude/agents/skeptic.md`) has tried to prove it wrong and answered SURVIVED. Its answer goes in `findings.md`. This includes a pass by the evolving brain or `verdict.py`.
- Calendar splits in `training/lessons.py`: practice to Mar 2023, picking to Feb 2025, exam after. Never tune on the exam.
- Live results are rebuilt by replay and compared with stored rows. Changing the engine, signals or `decide` breaks running live traders (RecordChanged): hire new ones instead.
- Tests use the `trading_school_test` database (tests/conftest.py), never the real one.
- PostgreSQL 17 service on 5432, database `trading_school`; password only in `backend/.env` (never print or commit it).
- Smart App Control is on and blocks some unsigned DLLs. Do not disable it; pick another package (why we use pg8000).
- Binance has 8 holes (16 missing 4h candles per coin, 2018 to 2020). Never assume candles are evenly spaced.

## Prototype (root files, still running until replaced)
Run `start.bat`, or preview server `trading-school` (port 8765).

- `engine.js` settings (CFG), features, `simulate`, `evolve` (no DOM) · `worker.js` runs school · `app.js` dashboard · `index.html` layout · `server.ps1` serves files, saves `data/state.json`
- Decide at candle close, fill at next open. Never let features see future candles.
- Splits: 60% practice / 20% unseen test (picks champion) / 20% exam (never tune on it).
- Live results are recomputed from saved brains + prices. Changing `simulate`, features or CFG changes past live results: start a new school after such edits.
- Real-money switch is locked behind `gate()` in app.js; no exchange is connected. Do not loosen the gate or use win rate as the goal.
- Page opens on the simple view (`drawSimple` in app.js, plain sentences). Everything technical stays in `#details`.
- New served files must be added to `$files` in server.ps1.
