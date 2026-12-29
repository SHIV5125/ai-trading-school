"""Does the price gap between the US, Korea and Binance predict Bitcoin and Ethereum? Stops before the exam period.

Run from backend: python -m research.price_gaps --download   (about 5 minutes, resumes by itself)
                  python -m research.price_gaps --check      (tests the measurement only, shows no result)
                  python -m research.price_gaps              (the result)
The plan and pass mark are in docs/findings.md.
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np

HOUR, DAY = 3600, 86_400
day_of = lambda s: int(np.datetime64(s, "D").astype(int))
FIRST, STOP = day_of("2017-08-17"), day_of("2025-02-11")
DAYS, COST = STOP - FIRST, 0.0015
FOLDER = Path(__file__).parents[2] / "data" / "price_gaps"
COINS = ("BTC", "ETH")
iso = lambda second: str(np.datetime64(int(second), "s")) + "Z"
client = httpx.Client(timeout=30, follow_redirects=True)


def get(url, **params):
    for attempt in range(9):
        try:
            reply = client.get(url, params=params)
            if reply.status_code != 429:
                return reply.raise_for_status().json()
        except httpx.HTTPError:
            pass
        time.sleep(min(30, 2**attempt / 2))
    raise SystemExit(f"could not download {url} {params}")


def us_part(job):
    coin, start = job
    rows = get(f"https://api.exchange.coinbase.com/products/{coin}-USD/candles", granularity=HOUR, start=iso(start), end=iso(start + 299 * HOUR))
    return [(r[0], float(r[4])) for r in rows]


def korea_part(job):
    coin, start = job
    rows = get("https://api.upbit.com/v1/candles/minutes/60", market=f"KRW-{coin}", to=iso(start + 200 * HOUR), count=200)
    time.sleep(0.25)
    return [(int(np.datetime64(r["candle_date_time_utc"], "s").astype(int)), float(r["trade_price"])) for r in rows]


def download():
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, part, step in (("us", us_part, 300), ("korea", korea_part, 200)):
        for coin in COINS:
            file = FOLDER / f"{name}-{coin}.npy"
            if file.exists():
                continue
            prices = np.full(DAYS * 24, np.nan)
            with ThreadPoolExecutor(3) as pool:
                for rows in pool.map(part, [(coin, FIRST * DAY + h * HOUR) for h in range(0, DAYS * 24, step)]):
                    for second, price in rows:
                        h = (second - FIRST * DAY) // HOUR
                        if 0 <= h < len(prices):
                            prices[h] = price
            np.save(file, prices)
            print(name, coin, f"{np.isfinite(prices).mean():.1%} of hours known, first {iso(FIRST * DAY + np.flatnonzero(np.isfinite(prices))[0] * HOUR)}", flush=True)
    file, won = FOLDER / "won.npy", np.full(DAYS + 10, np.nan)
    for year in range(2017, 2026):
        a, b = max(day_of(f"{year}-01-01"), FIRST - 10), min(day_of(f"{year}-12-31"), STOP - 1)
        for date, rates in get(f"https://api.frankfurter.dev/v1/{np.datetime64(a, 'D')}..{np.datetime64(b, 'D')}", base="USD", symbols="KRW")["rates"].items():
            if a <= day_of(date) <= b:
                won[day_of(date) - FIRST + 10] = rates["KRW"]
    np.save(file, won)
    print("won per dollar:", int(np.isfinite(won).sum()), "days")


def binance(coin):
    """Opens and closes of every hour, not a number where Binance has none."""
    from app.market_data.history import load_history
    history = load_history((f"{coin}USDT",), "1h")
    hour = history.time // 1000 // HOUR - FIRST * 24
    use = (hour >= 0) & (hour < DAYS * 24)
    opens, closes = np.full(DAYS * 24, np.nan), np.full(DAYS * 24, np.nan)
    opens[hour[use]], closes[hour[use]] = history.open[0, use], history.close[0, use]
    return opens, closes


def unusual(gap):
    """One number per finished day: its middle gap against the 30 days before."""
    days = gap.reshape(DAYS, 24)
    middle = np.array([np.median(d[np.isfinite(d)]) if np.isfinite(d).sum() >= 12 else np.nan for d in days])
    out = np.full(DAYS, np.nan)
    for d in range(DAYS):
        before = middle[max(d - 30, 0) : d]
        if np.isfinite(before).sum() >= 15:
            out[d] = middle[d] - np.nanmean(before)
    return out


unit = lambda v: (v - v.mean()) / v.std()
rank = lambda v: unit(np.argsort(np.argsort(v)).astype(float))
month = np.array([str(np.datetime64(FIRST + d, "D"))[:7] for d in range(DAYS)])


def link(xs, ys, a, b):
    products, months = [], []
    for x, y in zip(xs, ys):
        use = np.isfinite(x) & np.isfinite(y)
        use[:a] = use[b:] = False
        products.append(rank(x[use]) * rank(y[use]))
        months.append(month[use])
    p = np.concatenate(products)
    sums = np.bincount(np.unique(np.concatenate(months), return_inverse=True)[1], p)
    return p.mean(), sums.sum() / np.sqrt((sums**2).sum())


def judge(xs, ys, sign):
    first = min(int(np.flatnonzero(np.isfinite(x))[0]) for x in xs)
    middle = (first + DAYS) // 2
    parts = [link(xs, ys, *p) for p in ((first, DAYS), (first, middle), (middle, DAYS))]
    return parts, sign * parts[0][1] > 3 and sign * parts[1][0] > 0 and sign * parts[2][0] > 0


def trade(xs, ys, sign):
    good = np.all(np.isfinite(xs), axis=0) & np.all(np.isfinite(ys), axis=0)
    moves = np.exp(np.array([y[good] for y in ys])) - 1
    held = np.array([(sign * x[good] > 0).astype(float) for x in xs])
    kept = []
    for name, h in (("signal", held), ("holding", np.ones_like(held))):
        gain = (h * moves - np.abs(np.diff(h, axis=1, prepend=0)) * COST).mean(axis=0)
        free = (h * moves).mean(axis=0)
        money = np.r_[1, np.cumprod(1 + gain)]
        sharpe = lambda g: g.mean() / g.std() * np.sqrt(365)
        kept.append((money[-1], sharpe(gain)))
        print(f"    {name:8} {money[-1] - 1:+9.1%}  Sharpe {sharpe(gain):+.2f}  worst drop {1 - (money / np.maximum.accumulate(money)).min():.0%}  held {h.mean():.0%} of days  without costs Sharpe {sharpe(free):+.2f}")
    return kept[0][0] > max(1, kept[1][0]) and kept[0][1] > kept[1][1]


def main():
    if "--download" in sys.argv:
        return download()
    won = np.load(FOLDER / "won.npy")
    for d in range(1, len(won)):  # weekends keep the last known rate
        won[d] = won[d - 1] if np.isnan(won[d]) else won[d]
    rate = np.repeat(won[9 : 9 + DAYS], 24)  # position 10 is the first day, so this is the day before
    signals, ys = {"us": [], "korea": []}, []
    for coin in COINS:
        opens, closes = binance(coin)
        for name in signals:
            other = np.load(FOLDER / f"{name}-{coin}.npy") / (rate if name == "korea" else 1)
            gap = np.log(other / closes)
            signals[name].append(unusual(gap))
            print(f"{name:5} {coin}: usual gap {np.nanmedian(gap):+.2%}, middle half {np.nanpercentile(gap, 25):+.2%} to {np.nanpercentile(gap, 75):+.2%}, days with a signal {np.isfinite(signals[name][-1]).sum()}")
        start = np.log(np.append(opens, np.full(48, np.nan)))[25 :: 24][:DAYS]  # 01:00 on the day after each signal day
        ys.append(np.append(start[1:] - start[:-1], np.nan))
    random = np.random.default_rng(0)
    for title, name, sign in (("1 US gap high, price rises", "us", 1), ("2 Korean gap high, price falls", "korea", -1)):
        xs, wrong, planted = signals[name], 0, 0
        for _ in range(300):
            shift = int(random.integers(60, DAYS - 60))
            wrong += judge([np.roll(x, shift) for x in xs], ys, sign)[1]
            noise = random.standard_normal(DAYS)  # one for both coins, because their real gaps move together too
            planted += judge([noise + sign * 0.1 * np.nan_to_num(y) / np.nanstd(y) for y in ys], ys, sign)[1]
        print(f"\nCLAIM {title}. CHECK: wrong dates {wrong} of 300 passed, planted link of 0.1 found {planted / 3:.0f}%")
        if "--check" in sys.argv:
            continue
        parts, linked = judge(xs, ys, sign)
        print("  " + ", ".join(f"{n} {r:+.3f} (t {t:+.1f})" for n, (r, t) in zip(("whole", "first half", "second half"), parts)))
        paid = trade(xs, ys, sign)
        print("  RESULT", "PASS" if linked and paid else "no", f"(link: {'yes' if linked else 'no'}, beats holding after costs: {'yes' if paid else 'no'})")


if __name__ == "__main__":
    main()
