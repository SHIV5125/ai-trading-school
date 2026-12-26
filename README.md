# AI Trading School

AI traders learn from price history, then practise on live prices with **fake money only**.

## Folder structure (target layout; folders appear as each part is built)

```
D:\Claude
├── backend\                  Python: everything that runs without a screen
│   ├── app\
│   │   ├── market_data\      Gets candles from Binance and stores them
│   │   ├── engine\           Fake exchange: orders, fees, stop loss, risk rules
│   │   ├── traders\          The AI traders: signals in, decision out
│   │   ├── training\         Evolves traders on history and runs the exam
│   │   ├── live\             Runs traders on live prices, 24/7
│   │   ├── analyst\          AI traders that read news and explain their choices
│   │   ├── api\              Web API used by the dashboard
│   │   └── database\         Tables and database connection
│   ├── migrations\           Database changes, in order
│   └── tests\                Automated checks, same folder names as app\
├── frontend\                 React + TypeScript dashboard
│   └── src\
│       ├── pages\            One file per screen
│       ├── components\       Reusable UI pieces
│       └── api\              Calls to the backend
├── docs\                     Architecture notes and decisions
└── prototype\                The first version (moves here once it is replaced)
```

## How data flows

```
Binance -> market_data -> PostgreSQL -> traders -> engine -> PostgreSQL -> api -> dashboard
                              |
                              +-> training -> new traders (saved with their exam results)
```

## Rules

- `engine` never knows which trader is calling it, and `traders` never touch the database.
- Training and live use the same `engine`, so results are comparable.
- Passwords live in `backend\.env`, which is never committed to Git.

Until the new system is ready, `start.bat` runs the prototype.
