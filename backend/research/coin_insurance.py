"""Selling insurance (a straddle) on Bitcoin and Ethereum once a month. Plan and marks: docs/findings.md, "Selling insurance on Bitcoin and Ethereum".

Run from backend: python -m research.coin_insurance load | strength | run
Option trades of the first day of every month, free without a key, are saved in data/options_coins. Candles come from the database.
"""
import csv
import gzip
import sys
from concurrent.futures import ThreadPoolExecutor
from math import erf, log, sqrt

import httpx
import numpy as np

from research import all_coins, all_fees

FOLDER = all_coins.FILE.parent / "options_coins"
URL = "https://datasets.tardis.dev/v1/deribit/trades/{}/OPTIONS.csv.gz"
COINS, HOUR, DAY, YEAR = ("BTC", "ETH"), 3600, 86_400, 365 * 86_400
NEAR, LEAST, HEDGE, FEE, AT_THE_END, MOST = 0.10, 2, 0.0015, 0.0003, 0.00015, 0.125
MONTHS = [f"{y}-{m:02}" for y in range(2019, 2026) for m in range(1, 13) if (2019, 4) <= (y, m) <= (2025, 1)]


def normal(x: float) -> float:
    return 0.5 * (1 + erf(x / sqrt(2)))


def value(price: float, strike: float, spread: float, call: bool) -> float:
    """Black and Scholes without interest. `spread` is the expected movement until the end: volatility times the root of the years left."""
    d = log(price / strike) / spread + spread / 2
    return price * normal(d) - strike * normal(d - spread) if call else strike * normal(spread - d) - price * normal(-d)


def volatility(paid: float, price: float, strike: float, years: float, call: bool) -> float:
    """The yearly movement that explains this price. Not a number when none does."""
    low, high = 0.05, 5.0
    if not value(price, strike, low * sqrt(years), call) < paid < value(price, strike, high * sqrt(years), call):
        return float("nan")
    for _ in range(50):
        middle = (low + high) / 2
        low, high = (middle, high) if value(price, strike, middle * sqrt(years), call) < paid else (low, middle)
    return (low + high) / 2


def last_friday(month: str) -> int:
    """08:00 UTC on it, in seconds. Weekday of a day number: 1 January 1970 was a Thursday."""
    end = int((np.datetime64(month, "M") + 1).astype("datetime64[D]").astype(int)) - 1
    return (end - (end - 1) % 7) * DAY + 8 * HOUR


def load() -> None:
    FOLDER.mkdir(exist_ok=True)

    def one(month: str) -> None:
        file = FOLDER / f"{month}-01.csv.gz"
        if not file.exists():
            file.write_bytes(httpx.get(URL.format(f"{month}-01".replace("-", "/")), timeout=60, follow_redirects=True).raise_for_status().content)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, MONTHS))


def prices(coin: str) -> dict[int, float]:
    """First price of every 4-hour candle, by its second."""
    from sqlalchemy import select

    from app.database.connection import Session
    from app.database.tables import Candle
    with Session() as db:
        return {int(t.timestamp()): float(p) for t, p in db.execute(select(Candle.open_time, Candle.open).filter_by(symbol=f"{coin}USDT", interval="4h")).all()}


def at(known: dict[int, float], second: float) -> float:
    before = int(second // (4 * HOUR) * 4 * HOUR)
    a, b = known.get(before, np.nan), known.get(before + 4 * HOUR, np.nan)
    return a + (b - a) * (second - before) / (4 * HOUR)


def sold_at(month: str, coin: str, known: dict[int, float], trades: list[dict]) -> float:
    """The volatility that sellers got on the first day of the month for options that end on its last Friday."""
    end, found = last_friday(month), {"C": [], "P": []}
    day = np.datetime64(end // DAY, "D").astype(object)
    name = f"{coin}-{day.day}{day.strftime('%b%y').upper()}-"
    for trade in trades:
        if trade["side"] == "sell" and trade["symbol"].startswith(name):
            _, _, strike, kind = trade["symbol"].split("-")
            second = int(trade["timestamp"]) / 1e6
            price = at(known, second)
            if kind in found and abs(float(strike) / price - 1) <= NEAR:
                found[kind].append(volatility(float(trade["price"]) * price, price, float(strike), (end - second) / YEAR, kind == "C"))
    calls, puts = (np.array(v)[np.isfinite(v)] if v else np.array([]) for v in found.values())
    return float((np.median(calls) + np.median(puts)) / 2) if min(len(calls), len(puts)) >= LEAST else float("nan")


def bet(path: list[float], left: list[float], moves: float, costs: float = 1.0) -> tuple[float, float]:
    """Profit and premium of a sold straddle, both as a part of the coin's value. `path` are the prices at every hedge and at the end, `left` the years to the end at every hedge."""
    strike, held, cash = path[0], 0.0, 0.0
    premium = 2 * value(strike, strike, moves * sqrt(left[0]), True)
    for now, following, years in zip(path, path[1:], left):
        d = log(now / strike) / (moves * sqrt(years)) + moves * sqrt(years) / 2
        wanted = 2 * normal(d) - 1  # coins to own so that a small move changes nothing
        cash += wanted * (following - now) - costs * HEDGE * abs(wanted - held) * now
        held = wanted
    end = path[-1]
    damage = abs(end - strike)
    fees = 2 * min(FEE * strike, MOST * premium / 2) + min(AT_THE_END * end, MOST * damage) + HEDGE * abs(held) * end
    return (premium + cash - damage - costs * fees) / strike, premium / strike


def bets(coin: str, costs: float = 1.0) -> dict[str, tuple[float, float]]:
    known, out = prices(coin), {}
    for month in MONTHS:
        with gzip.open(FOLDER / f"{month}-01.csv.gz", "rt") as file:
            moves = sold_at(month, coin, known, list(csv.DictReader(file)))
        begin, end = (int(np.datetime64(f"{month}-01", "D").astype(int)) + 1) * DAY, last_friday(month)
        times = [*range(begin, end, DAY), end]
        path = [known.get(t, np.nan) for t in times]
        if np.isfinite(moves) and np.isfinite(path).all():
            out[month] = bet(path, [(end - t) / YEAR for t in times[:-1]], moves, costs)
    return out


def together(parts: list[dict[str, tuple[float, float]]]) -> tuple[list[str], np.ndarray, np.ndarray]:
    """Months, profit as a part of the premium and as a part of the coin's value, the average of the coins that could be sold."""
    months = sorted(set().union(*parts))
    return months, np.array([np.mean([p[m][0] / p[m][1] for p in parts if m in p]) for m in months]), np.array([np.mean([p[m][0] for p in parts if m in p]) for m in months])


def t_of(values: np.ndarray) -> float:
    return float(values.mean() / values.std(ddof=1) * sqrt(len(values)))


def main(what: str) -> None:
    if what == "load":
        return load()
    parts = [bets(c) for c in COINS]
    months, share, money = together(parts)
    if what == "strength":  # never shows the average
        rest, luck = share - share.mean(), np.random.default_rng(5)
        draws = luck.choice(rest, (4000, len(rest)))
        print(f"{len(months)} months ({', '.join(f'{c} {len(p)}' for c, p in zip(COINS, parts))}), first {months[0]}, last {months[-1]}; results scatter by {rest.std(ddof=1):.0%} of the premium")
        for lift in (0.0, 0.05, 0.10, 0.15):
            print(f"  a profit of {lift:.0%} of the premium is found in {np.mean([t_of(d + lift) > 3 for d in draws]):.0%} of cases")
    elif what == "run":
        double, half, interest = together([bets(c, 2.0) for c in COINS])[1], len(months) // 2, all_fees.bills()
        own = [np.mean([a / b for a, b in p.values()]) for p in parts]
        bills = sum(interest[m] for m in months)
        marks = {"t": share.mean() > 0 and t_of(share) > 3, "both halves": share[:half].mean() > 0 and share[half:].mean() > 0, "without 3 best months": np.sort(share)[:-3].mean() > 0, "each coin": min(own) > 0,
                 "double costs": double.mean() > 0, "money": money.sum() > bills and money.min() >= -0.20}
        worst = np.argsort(money)[:3]
        print(f"{len(months)} months: {share.mean():+.1%} of the premium a month (t {t_of(share):+.1f}), {np.mean(share > 0):.0%} of the months won, halves {share[:half].mean():+.1%} and {share[half:].mean():+.1%}")
        print(f"  {', '.join(f'{c} alone {o:+.1%}' for c, o in zip(COINS, own))}, double costs {double.mean():+.1%}, without the three best months {np.sort(share)[:-3].mean():+.1%}")
        print(f"  on the coin's value: {money.mean() * 12:+.1%} a year (bonds {bills / len(months) * 12:+.1%}), worst months " + ", ".join(f"{months[k]} {money[k]:+.1%}" for k in worst))
        print("  years: " + ", ".join(f"{y} {np.mean([v for m, v in zip(months, share) if m.startswith(y)]):+.0%}" for y in sorted({m[:4] for m in months})))
        print(f"  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
