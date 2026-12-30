"""Very big single orders ("bubbles"): do they say where the price goes? Plan and marks: docs/findings.md, "Very big single orders". Stops before the exam period.

    python -m research.big_trades collect PART PARTS OUT     downloads every trade of its share of the days (GitHub, .github/workflows/big-trades.yml), keeps the biggest orders and the price of every minute
    python -m research.big_trades strength|result FOLDER     FOLDER holds the files of all parts
"""
import io
import sys
import time as clock
import zipfile
from pathlib import Path

import httpx
import numpy as np

COINS, FIRST, STOP = ("BTCUSDT", "ETHUSDT"), np.datetime64("2019-01-01"), np.datetime64("2025-02-11")
KEEP, BEFORE, WAIT, HOLDS, COST = 50, 30, 15, {"4 hours": 240, "a day": 1440}, 0.003
SECOND = np.datetime64("2023-01-01")  # the second period
ROW = np.dtype([("price", "f8"), ("amount", "f8"), ("time", "i8"), ("seller_started", "S5")])


def biggest(price: np.ndarray, dollars: np.ndarray, time: np.ndarray, side: np.ndarray) -> np.ndarray:
    """One order that eats several offers is written down as several trades at the same millisecond: put them together. Rows of (time, side, dollars), the biggest KEEP of the day."""
    new = np.r_[True, (np.diff(time) != 0) | (np.diff(side) != 0)]
    start = np.flatnonzero(new)
    total = np.add.reduceat(dollars, start)
    top = np.sort(np.argsort(total)[-KEEP:])
    return np.column_stack([time[start][top], side[start][top], total[top]]).astype(float)


def minutes(price: np.ndarray, time: np.ndarray, midnight: int) -> np.ndarray:
    """The last price of every minute of the day; a minute without a trade keeps the price before it."""
    last = np.searchsorted(time, midnight + 60_000 * np.arange(1, 1441)) - 1
    return np.where(last >= 0, price[np.maximum(last, 0)], np.nan)


def get(url: str) -> httpx.Response | None:
    for attempt in range(7):
        try:
            reply = httpx.get(url, timeout=120)
            return None if reply.status_code == 404 else reply.raise_for_status()
        except httpx.HTTPError:
            clock.sleep(2**attempt)
    raise SystemExit(f"could not download {url}")


def day(coin: str, when: np.datetime64) -> tuple[np.ndarray, np.ndarray] | None:
    reply = get(f"https://data.binance.vision/data/spot/daily/aggTrades/{coin}/{coin}-aggTrades-{when}.zip")
    if reply is None:
        return None
    archive = zipfile.ZipFile(io.BytesIO(reply.content))
    with archive.open(archive.namelist()[0]) as f:
        x = np.loadtxt(io.TextIOWrapper(f), delimiter=",", usecols=(1, 2, 5, 6), dtype=ROW)
    time = x["time"] // (1000 if x["time"][0] > 10**14 else 1)  # microseconds since 2025
    side = np.where(np.char.lower(x["seller_started"]) == b"true", -1, 1)
    return biggest(x["price"], x["price"] * x["amount"], time, side), minutes(x["price"], time, int(when.astype("datetime64[ms]").astype(np.int64)))


def collect(part: int, parts: int, out: Path, stop=STOP) -> None:
    days = np.arange(FIRST, stop)[part::parts]
    orders, prices = np.full((len(COINS), len(days), KEEP, 3), np.nan), np.full((len(COINS), len(days), 1440), np.nan)
    for i, when in enumerate(days):
        for c, coin in enumerate(COINS):
            if (found := day(coin, when)) is not None:
                orders[c, i, :len(found[0])], prices[c, i] = found
        if i % 20 == 0:
            print(when, "done", flush=True)
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / f"part-{part}.npz", days=days, orders=orders, prices=prices)


def load(folder: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    files = [np.load(f) for f in sorted(folder.glob("**/part-*.npz"))]
    days = np.concatenate([f["days"] for f in files])
    order = np.argsort(days)
    assert np.array_equal(days[order], np.arange(days.min(), days.max() + 1)), "days are missing"
    return days[order], np.concatenate([f["orders"] for f in files], axis=1)[:, order], np.concatenate([f["prices"] for f in files], axis=1)[:, order]


def events(days: np.ndarray, orders: np.ndarray, price: np.ndarray) -> list[tuple[int, int, bool]]:
    """(minute, side, did the price follow) of every very big order of one coin: bigger than usual for the biggest order of a day, measured on the 30 days before."""
    largest, begin, found = np.nanmax(np.nan_to_num(orders[:, :, 2]), axis=1), days[0].astype("datetime64[ms]").astype(np.int64), []
    for d in range(BEFORE, len(days)):
        limit = np.median(largest[d - BEFORE:d])
        for time, side, dollars in orders[d]:
            if dollars >= limit > 0:
                m = int((time - begin) // 60_000)
                if m + WAIT < len(price) and price[m - 1] > 0 and price[m + WAIT] > 0:
                    found.append((m, int(side), bool((price[m + WAIT] / price[m - 1] - 1) * side > 0)))
    return found


RULES = {"big buy, price follows": (1, True), "big sale, price does not follow": (-1, False)}


def trades(days: np.ndarray, orders: np.ndarray, prices: np.ndarray, rule: tuple[int, bool], hold: int) -> np.ndarray:
    """Rows of (day, coin, gain before costs, usual gain of that length in the same month). Bought one minute after the 15 minutes are over; never two at the same time in one coin."""
    out = []
    for c in range(len(COINS)):
        price, free = prices[c].reshape(-1), 0
        price = price[np.maximum.accumulate(np.where(np.isnan(price), 0, np.arange(len(price))))]  # hours without trading keep the last price
        every = np.full(len(price), np.nan)
        every[:-hold] = price[hold:] / price[:-hold] - 1
        month = np.repeat(days.astype("datetime64[M]").astype(int), 1440)
        good = np.isfinite(every)
        usual = np.bincount(month[good] - month[0], every[good]) / np.maximum(np.bincount(month[good] - month[0]), 1)
        for m, side, follows in events(days, orders[c], price):
            buy = m + WAIT + 1
            if (side, follows) == rule and buy >= free and buy + hold < len(price):
                out.append((buy // 1440, c, every[buy], usual[month[buy] - month[0]]))
                free = buy + hold
    return np.array(out)


def by_day(day_of: np.ndarray, x: np.ndarray) -> np.ndarray:
    total, count = np.bincount(day_of, x), np.bincount(day_of)
    return total[count > 0] / count[count > 0]


def t(x: np.ndarray) -> float:
    return float(x.mean() / (x.std(ddof=1) / len(x) ** 0.5))


def marks(days: np.ndarray, x: np.ndarray) -> dict:
    d, net = x[:, 0].astype(int), x[:, 2] - COST
    late = days[d] >= SECOND
    parts = {"before 2023": net[~late].mean(), "from 2023": net[late].mean(), **{COINS[c]: net[x[:, 1] == c].mean() for c in range(len(COINS))}}
    values = {"trades": len(x), "each": net.mean(), "t": t(by_day(d, net)), "better than usual t": t(by_day(d, x[:, 2] - x[:, 3])), **parts}
    return {**values, "passed": bool(values["t"] > 3 and values["better than usual t"] > 2 and min(parts.values()) > 0)}


def main(command: str, folder: Path) -> None:
    days, orders, prices = load(folder)
    luck = np.random.default_rng(1)
    for name, rule in RULES.items():
        for length, hold in HOLDS.items():
            x = trades(days, orders, prices, rule, hold)
            if command == "result":
                print(name, length, {k: round(float(v), 5) if not isinstance(v, bool) else v for k, v in marks(days, x).items()}, flush=True)
                continue
            shares = {}
            for real in (0, 0.001, 0.002, 0.003, 0.005):
                passed = 0
                for _ in range(500):
                    y = x[luck.integers(0, len(x), len(x))]
                    y[:, 2] += real + COST - x[:, 2].mean()
                    y[:, 3] -= x[:, 3].mean()
                    passed += marks(days, y)["passed"]
                shares[f"{real:.1%}"] = f"{passed / 500:.0%}"
            print(name, length, len(x), "trades, passes with a real gain after costs of", shares, flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        collect(int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4]), *([FIRST + int(sys.argv[5])] if len(sys.argv) > 5 else []))
    else:
        main(sys.argv[1], Path(sys.argv[2]))
