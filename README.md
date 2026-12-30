# AI Trading School

AI traders learn from price history, then practise on live prices with **fake money only**.

Want to join in? See [CONTRIBUTING.md](CONTRIBUTING.md). Nothing has to be installed to test an idea.

## Folder structure

```
D:\Claude
├── backend\                  Python: everything that runs without a screen
│   ├── app\
│   │   ├── market_data\      Gets candles from Binance and stores them
│   │   ├── engine\           Fake exchange: orders, fees, stop loss, risk rules
│   │   ├── traders\          The AI traders: signals in, decision out
│   │   ├── training\         Evolves traders on history and runs the exam
│   │   ├── live\             Runs traders on live prices, 24/7
│   │   ├── analyst\          AI traders that read news and explain their choices, and the daily AI contest (both on GitHub)
│   │   ├── api\              Web API used by the dashboard
│   │   └── database\         Tables and database connection
│   ├── research\             One script per idea: does this information predict prices? And the school where AI traders practise on past days
│   ├── migrations\           Database changes, in order
│   └── tests\                Automated checks, same folder names as app\
├── frontend\                 React + TypeScript dashboard
│   └── src\
│       ├── pages\            One file per screen
│       ├── components\       Reusable UI pieces
│       └── api\              Calls to the backend
├── notebooks\                Jupyter: the school of the AI traders on a free graphics card, one click (Kaggle or Google Colab)
├── docs\                     next-steps.md (start here), findings.md (every test, failures included) and ideas\ (tests by others)
└── .github\workflows\        Runs training and research on GitHub's free computers
```

## How data flows

```
Binance -> market_data -> PostgreSQL -> traders -> engine -> PostgreSQL -> api -> dashboard
                              |
                              +-> training -> new traders (saved with their exam results)
```

## How a trader earns its place

```
new information -> research test -> trading test with costs -> training -> unseen years -> live, fake money -> real money
                   (pass mark written before every step; most ideas stop early)                               (locked)
```
## Rules

- `engine` never knows which trader is calling it, and `traders` never touch the database.
- Training and live use the same `engine`, so results are comparable.
- Passwords live in `backend\.env`, which is never committed to Git.

The dashboard is at http://localhost:8000. Commands are listed in `CLAUDE.md`.
