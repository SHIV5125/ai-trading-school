# AI Trading School
Local web app: evolved neural-net traders, BTC/ETH 4h candles, FAKE MONEY ONLY.The user is a software engineer but new to trading: be technical about code, plain about trading.

Starting a new chat: read `docs/next-steps.md` first, and keep it up to date.

If `git remote get-url origin` is not SHIV5125's repository, you are helping a contributor in their own copy: follow `CONTRIBUTING.md` and ignore
the parts below about the live traders, the database backup and the Windows tasks.

No `backend/.env` here? Then this is not the PC that trades. Use it for research, code and GitHub work, and never start a worker or run `publish`.
When the owner says that this is another PC of theirs, follow `docs/second-pc.md`: "start" and "stop" have a fixed meaning there.

## New system (`backend/`, see README.md for the layout)
- Run from `backend/` with `.venv\Scripts\python.exe`: `-m pytest -q` · `-m alembic upgrade head` · `-m app.market_data.ingest` (`--all` = 86 training coins)
- `-m app.training.train` trains a council (~30 min, run in background) · `-m app.live.hire --brain N --name X` · `-m app.live.worker` runs 24/7
- Worker and dashboard (http://localhost:8000) run as Windows tasks "AI Trading School - worker/dashboard" (`app/service.py`, logs in `data/logs`). Restart them after code changes.
- Training is independent of live trading: `--interval 1h --coins 24` on ingest and train. `settings.interval` (4h) is for live only, do not change it.
- `-m app.training.walk_forward --score timing|safe`: train, trade the next 6 unseen months, repeat. Saved in `data/walk_forward`, resumes by itself; delete those files after changing training code.
- Heavy training runs on GitHub's free computers: push a branch named `experiment/...` (`.github/workflows/experiments.yml`), results arrive on `results/...` branches. Everything there is public.
- `app/training/evolution.py` runs on GitHub on the 1st of every month (`evolve.yml`) and keeps its record on the branch `evolution`. Never edit that branch or its pass rules; changing the engine, signals or `timing` changes its record.
- `app/training/fast.py` is a 9 times faster copy of the engine for evolution only. If the engine or `decide` changes, change it too (`test_fast.py` compares them).
- `app/analyst/`: AI traders. Free model through Ollama (the user does not want paid services yet). They decide on GitHub, not here, because the laptop is on at irregular times: `ai-traders.yml` runs `cloud.py` before every close, choices go to the branch `decisions` (never edit it), the worker brings them back. After hiring one: `-m app.analyst.cloud publish`. Headlines, prompts and reasons are public only in locked form; the key is `data/decisions-private-key.asc`. One reads news, its twin does not, a third is shown how its own past choices turned out (`memory.py`). `-m app.live.hire --analysts MODEL`, `--learner MODEL`. Decisions must be stored before the candle closes.
- `app/live/start_jobs.py`: GitHub's timer does not always fire, so the worker starts a missing job there itself (branches `start/...`). `clock.yml` is a second timer for hours when this PC is off, see `next-steps.md`.
- The worker also backs up the database daily to `data/backups` (no candles, keeps 14) and keeps the PC awake (`app/live/power.py`).
- `app/analyst/contest.py`: every day on GitHub (`contest.yml`) five ways of using an AI predict 160 coins; scores and report on the branch `contest`. Its plan is in `findings.md`. Changing a model, question or the coins ends the record. Judged only after 30 and 90 days.
- `research/past_days.py` (`past-days.yml`, branch `past-days`): asks AIs about past days that came after their files were published, so they cannot know them. The fast way to test an AI: hundreds of days in one night. It judges itself once. Never score it earlier, never edit the branch.
- **School of the AI traders** (`research/ai_school.py`, `ai-school.yml`): versions of an AI trader live through past days round by round, 24 days in about 80 minutes, saved on the branch `school`, shown on Home. Make traders better here, not live. Push `main` to
  `ai-school/practice` (all), `ai-school/quick` or `ai-school/try`. A changed version needs a new `CLASS` number. The exam days (from 6 August 2026) are used once, for one version. `research/ai_school_check.py`: differences under about 35% a year are luck.
- Everything that asks an AI runs fastest on Kaggle's free graphics cards (`research/graphics_card.sh`, 30 hours a week, how-to in `next-steps.md`); GitHub's computers have none.
- Skills of an AI trader are switches in `analyst` (`app/analyst/careful.py`): `careful` (knows what it owns), `daily`, `weekly` (decides once a week), `experience`, `words` (does what it says), `mirror` (is told its own habits), `thinks`. New traders get the switches that won at school: `-m app.live.hire --careful MODEL --daily ...`.
- `/api/health` feeds the warnings on Home (also low memory and disk space, `app/live/laptop.py`); `app/live/verdict.py` judges skill or luck (|t| > 3, no opinion before 30 days).
- Changing the analysts' model, instructions or prompt ends the running news experiment: hire a new pair.
- Dashboard: `frontend/`, build with `npm.cmd run build` (`C:\Program Files\nodejs` on PATH).
- `-m app.training.practice` trains group after group and shows every trader live on Home (`data/practice`). For watching only: never hire from it, the best of many groups is luck. Pauses around live decisions.
- Home is pictures and numbers only (the user asked for less text); explanations go on the Details page.
- `docs/data.md`: all free data we can get. `docs/tested.md`: every idea tested, one line each. Read it before trying a new idea. Details are in `docs/findings.md` (very long: open only the heading you need). Set the pass mark first, record the result in both.
- Nothing counts as passed until the `skeptic` agent (`.claude/agents/skeptic.md`) has tried to prove it wrong and answered SURVIVED. Its answer goes in `findings.md`. This includes a pass by the evolving brain or `verdict.py`.
- Calendar splits in `training/lessons.py`: practice to Mar 2023, picking to Feb 2025, exam after. Never tune on the exam.
- Live results are rebuilt by replay and compared with stored rows. Changing the engine, signals or `decide` breaks running live traders (RecordChanged): hire new ones instead.
- Tests use the `trading_school_test` database (tests/conftest.py), never the real one.
- PostgreSQL 17 service on 5432, database `trading_school`; password only in `backend/.env` (never print or commit it).
- Smart App Control is on and blocks some unsigned DLLs. Do not disable it; pick another package (why we use pg8000).
- Binance has 8 holes (16 missing 4h candles per coin, 2018 to 2020). Never assume candles are evenly spaced.
- The real-money switch on the dashboard is a locked picture; no exchange is connected. Never loosen it or use win rate as the goal.
- The first version (JavaScript prototype) was removed on 29 December 2026; its code is in Git history before that.
