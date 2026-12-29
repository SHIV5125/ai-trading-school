"""Does option traders' gamma (GEX) predict Bitcoin and Ethereum? The plan and pass mark are in docs/findings.md.

Run from backend: python -m research.gamma --download   fetch every option trade (resumes by itself)
                  python -m research.gamma --check      test the measurement only, shows no result
                  python -m research.gamma              the result
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
from sqlalchemy import select

DAY, HOUR = 86_400_000, 3_600_000
day_of = lambda s: int(np.datetime64(s, "D").astype(int))
FIRST, STOP = day_of("2024-11-16"), day_of("2026-12-27")
FOLDER = Path(__file__).parents[2] / "data" / "gamma"
URL = "https://history.deribit.com/api/v2/public/get_last_trades_by_currency_and_time"
PAGE, SKIP, COST = 10_000, 90, 0.0015
YEAR = 365 * DAY


def contract(name: str) -> tuple[float, float, float]:
    _, expiry, strike, kind = name.split("-")
    date = np.datetime64(time.strftime("%Y-%m-%d", time.strptime(expiry, "%d%b%y")), "D")
    return int(date.astype(int)) * DAY + 8 * HOUR, float(strike), 1.0 if kind == "C" else 0.0


def fetch(job: tuple[str, int]) -> None:
    currency, day = job
    file = FOLDER / f"{currency}-{np.datetime64(day, 'D')}.npy"
    if file.exists():
        return
    found, start, end = {}, day * DAY, (day + 1) * DAY - 1
    with httpx.Client(timeout=60) as client:
        while True:
            for attempt in range(400):  # waits out long breakdowns on their side
                try:
                    page = client.get(URL, params=dict(currency=currency, kind="option", start_timestamp=start, end_timestamp=end,
                                                       count=PAGE, sorting="asc")).raise_for_status().json()["result"]
                    break
                except (httpx.HTTPError, ValueError, KeyError) as error:
                    if attempt % 10 == 0:
                        print("waiting", job, type(error).__name__, flush=True)
                    time.sleep(min(120, 2 ** min(attempt, 7)))
            else:
                raise SystemExit(f"could not download {job}")
            before = len(found)
            for t in page["trades"]:
                found[t["trade_id"]] = (t["timestamp"], *contract(t["instrument_name"]), t["amount"] * (1 if t["direction"] == "buy" else -1),
                                        t["iv"], t["index_price"])
            if not page["has_more"]:
                break
            if len(found) == before:
                raise SystemExit(f"stuck on {job}")
            start = page["trades"][-1]["timestamp"]
    table = np.array(sorted(found.values()), dtype=float).reshape(-1, 7)
    part = file.with_suffix(".part")
    with part.open("wb") as out:
        np.save(out, table)
    part.replace(file)


def gamma_dollars(price, strike, years, iv):
    """Black-Scholes gamma of one coin of options, as dollars to trade per 1% move."""
    spread = iv / 100 * np.sqrt(years)
    d1 = (np.log(price / strike) + spread**2 / 2) / spread
    return np.exp(-d1**2 / 2) / np.sqrt(2 * np.pi) / spread * price * 0.01


def signals(currency: str) -> tuple[np.ndarray, np.ndarray]:
    """Direction and calm signals at the end of each day, from that day's trades and earlier ones only."""
    tilt, calm = np.full(STOP - FIRST, np.nan), np.full(STOP - FIRST, np.nan)
    book: dict = {}  # contract -> [what the active side holds, last expected movement]
    began = None
    for i in range(STOP - FIRST):
        trades = np.load(FOLDER / f"{currency}-{np.datetime64(FIRST + i, 'D')}.npy")
        if not len(trades):
            if began is not None:
                print("no trades on", np.datetime64(FIRST + i, "D"), currency)
            continue
        began = i if began is None else began
        now, price = (FIRST + i + 1) * DAY, trades[-1, 6]
        for _, expiry, strike, call, amount, iv, _ in trades:
            held = book.setdefault((expiry, strike, call), [0.0, iv])
            held[0] += amount
            held[1] = iv or held[1]
        left = trades[:, 1] - now
        near = trades[(left > 0) & (left <= 7 * DAY) & (trades[:, 5] > 0)]
        size = np.abs(near[:, 4]) * gamma_dollars(price, near[:, 2], (near[:, 1] - now) / YEAR, near[:, 5])
        calls, puts = size[near[:, 3] == 1].sum(), size[near[:, 3] == 0].sum()
        tilt[i] = (calls - puts) / (calls + puts)
        book = {k: v for k, v in book.items() if k[0] > now}
        if i - began >= SKIP:
            live = np.array([(k[0], k[1], *v) for k, v in book.items() if v[1] > 0])
            dealers = -live[:, 2] * gamma_dollars(price, live[:, 1], (live[:, 0] - now) / YEAR, live[:, 3])
            calm[i] = dealers.sum() / np.abs(dealers).sum()
    return tilt, calm


def prices(symbol: str) -> tuple[np.ndarray, np.ndarray]:
    """Log price at 04:00 UTC after each signal, and at the signal itself."""
    from app.database.connection import Session
    from app.database.tables import Candle
    with Session() as db:
        rows = dict(db.execute(select(Candle.open_time, Candle.open).filter_by(symbol=symbol, interval="4h")).all())
    opens = {int(t.timestamp() * 1000): float(p) for t, p in rows.items()}
    at = lambda hours: np.log([opens.get((d + 1) * DAY + hours * HOUR, np.nan) for d in range(FIRST - 40, STOP)])
    return at(4), at(0)


rank = lambda v: np.argsort(np.argsort(v)).astype(float)
unit = lambda v: (v - v.mean()) / v.std()


def link(xs, ys, extras, a, b) -> tuple[float, float]:
    """Rank correlation over both coins, t from whole months, with what `extras` already explain taken out."""
    products, months = [], []
    for x, y, extra in zip(xs, ys, extras):
        use = np.isfinite(x) & np.isfinite(y) & np.all(np.isfinite(extra), axis=0)
        use[:a] = use[b:] = False
        base = np.column_stack([np.ones(use.sum()), *(unit(rank(e[use])) for e in extra)])
        clean = lambda v: unit(v - base @ np.linalg.lstsq(base, v, rcond=None)[0])
        products.append(clean(unit(rank(x[use]))) * clean(unit(rank(y[use]))))
        months.append(np.array([str(np.datetime64(FIRST + int(d), "D"))[:7] for d in np.flatnonzero(use)]))
    p, m = np.concatenate(products), np.concatenate(months)
    sums = np.bincount(np.unique(m, return_inverse=True)[1], p)
    return p.mean(), sums.sum() / np.sqrt((sums**2).sum())


def judge(xs, ys, extras, sign):
    start = max(int(np.flatnonzero(np.isfinite(x))[0]) for x in xs)
    n = STOP - FIRST
    middle = (start + n) // 2
    whole, one, two = (link(xs, ys, extras, *part) for part in ((start, n), (start, middle), (middle, n)))
    return (whole, one, two), sign * whole[1] > 3 and sign * one[0] > 0 and sign * two[0] > 0


def trade(tilts, returns) -> None:
    good = np.all(np.isfinite(tilts), axis=0) & np.all(np.isfinite(returns), axis=0)
    print(f"\nTRADING {good.sum()} days, half the money per coin, after costs")
    held = np.array([np.where(t[good] > 0, 1.0, 0.0) for t in tilts])
    moves = np.exp(np.array([r[good] for r in returns])) - 1
    for name, h in (("Hold while calls lead", held), ("Simply holding", np.ones_like(held))):
        cost = np.abs(np.diff(h, axis=1, prepend=0)) * COST
        daily = (h * moves - cost).mean(axis=0)
        money = np.cumprod(1 + daily)
        drop = 1 - (money / np.maximum.accumulate(np.r_[1, money])[1:]).min()
        print(f"{name:24} total {money[-1] - 1:+7.1%}  Sharpe {daily.mean() / daily.std() * np.sqrt(365):+.2f}  worst drop {drop:.0%}  held {h.mean():.0%} of days")


def main() -> None:
    if "--download" in sys.argv:
        FOLDER.mkdir(parents=True, exist_ok=True)
        jobs = [(c, d) for d in range(FIRST, STOP) for c in ("BTC", "ETH")]
        began = time.time()
        with ThreadPoolExecutor(3) as pool:
            for n, _ in enumerate(pool.map(fetch, jobs), 1):
                if n % 100 == 0:
                    print(f"{n} of {len(jobs)} files, {(time.time() - began) / 60:.1f} minutes", flush=True)
        return
    with ThreadPoolExecutor(2) as pool:
        tilts, calms = zip(*pool.map(signals, ("BTC", "ETH")))
    returns, moves, extras = [], [], []
    for symbol in ("BTCUSDT", "ETHUSDT"):
        later, now = prices(symbol)
        ahead = np.append(np.diff(later), np.nan)
        daily = np.diff(now, prepend=np.nan)
        past = [np.array([daily[i - n + 1 : i + 1].std() for i in range(40, len(daily))]) for n in (7, 30)]
        returns.append(ahead[40:])
        moves.append(np.abs(ahead[40:]))
        extras.append(past)
    none = [[], []]
    claims = {"1 Direction": (tilts, returns, none, 1), "2 Calm": (calms, moves, extras, -1)}
    random = np.random.default_rng(0)
    for name, (xs, ys, more, sign) in claims.items():
        a = max(int(np.flatnonzero(np.isfinite(x))[0]) for x in xs)
        print(f"{name}: {np.datetime64(FIRST + a, 'D')} on, missing after that: {[int(np.isnan(x[a:]).sum()) for x in xs]}")
        passed, ts, planted = 0, [], 0
        for _ in range(300):
            shift = int(random.integers(45, STOP - FIRST - a - 45))
            wrong = [np.r_[x[:a], np.roll(x[a:], shift)] for x in xs]
            parts, ok = judge(wrong, ys, more, sign)
            passed, ts = passed + ok, ts + [parts[0][1]]
            fill = [np.where(np.isfinite(y), y, 0) for y in ys]
            known = [np.r_[x[:a], (unit(random.standard_normal(len(x) - a)) + sign * 0.15 * unit(rank(y[a:])))] for x, y in zip(xs, fill)]
            planted += judge(known, ys, more, sign)[1]
        print(f"  CHECK wrong dates: {passed} of 300 passed, t spread {np.std(ts):.2f} | planted link of 0.15 found {planted / 3:.0f}%")
        if "--check" not in sys.argv:
            parts, ok = judge(xs, ys, more, sign)
            print(f"  RESULT {'PASS' if ok else 'no'}: " + ", ".join(f"{n} {r:+.3f} (t {t:+.1f})" for n, (r, t) in zip(("whole", "first half", "second half"), parts)))
    if "--check" not in sys.argv:
        trade(tilts, returns)


if __name__ == "__main__":
    main()
