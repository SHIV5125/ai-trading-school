"""One learner on every coin Binance ever had. Rules in docs/findings.md ("One learner on every coin Binance ever had").

Run from backend: python -m research.big_learner --check    checks only, shows no result
                  python -m research.big_learner            the test, once
Needs data/daily_all.npz (python -m research.all_coins). Days are counted from research.toolkit.FIRST.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import numba
import numpy as np

from research.all_coins import FILE
from research.past_days import strength
from research.toolkit import FIRST, day_of

WEEK, HISTORY, LEAST_DOLLARS, LEAST_COINS = 7, 90, 2e6, 30
BEGIN, LEARN_EVERY, PICKS, COST, GUESSERS, MARK, BLOCK = day_of("2021-01-01") - FIRST, 91, 20, 0.0025, 500, 4, 14
BINS, TREES, DEPTH, STEP, LEAST_ROWS = 32, 120, 4, 0.05, 1000


def before(values: np.ndarray, days: int) -> np.ndarray:
    out = np.full(values.shape, np.nan)
    out[:, days:] = values[:, :-days]
    return out


KINDS = {np.mean: 0, np.sum: 1, np.var: 2, np.std: 3, np.max: 4, np.min: 5}


def window(values: np.ndarray, days: int, how) -> np.ndarray:
    """`how` over the last `days` days, today included. Unknown when any of them is unknown."""
    return fast_window(np.ascontiguousarray(values, dtype=np.float64), days, KINDS[how])


@numba.njit(parallel=True, cache=True)
def fast_window(values: np.ndarray, days: int, kind: int) -> np.ndarray:
    out = np.full(values.shape, np.nan)
    for k in numba.prange(values.shape[0]):
        row, known = values[k], 0
        for t in range(values.shape[1]):
            known = known + 1 if row[t] == row[t] else 0
            if known < days:
                continue
            part = row[t - days + 1 : t + 1]
            if kind >= 4:
                out[k, t] = part.max() if kind == 4 else part.min()
                continue
            total = 0.0
            for v in part:
                total += v
            if kind <= 1:
                out[k, t] = total / days if kind == 0 else total
                continue
            middle, swing = total / days, 0.0
            for v in part:
                swing += (v - middle) ** 2
            out[k, t] = swing / days if kind == 2 else np.sqrt(swing / days)
    return out


def ranks(values: np.ndarray, use: np.ndarray) -> np.ndarray:
    """Place among the coins of the same day, from -0.5 to 0.5. Unknown values get the middle."""
    out = np.zeros(values.shape)
    for d in np.flatnonzero(use.any(0)):
        rows = np.flatnonzero(use[:, d] & np.isfinite(values[:, d]))
        if len(rows) > 1:
            out[rows, d] = np.argsort(np.argsort(values[rows, d], kind="stable"), kind="stable") / (len(rows) - 1) - 0.5
    return out


def signals(d: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """22 numbers per coin and day, all known at the close of that day."""
    close, dollars = np.log(d["close"]), d["dollars"]
    change, size, share = close - before(close, 1), dollars / d["trades"], d["bought"] / dollars
    out = {f"change {n}": close - before(close, n) for n in (1, 3, 7, 14, 28, 56, 90, 180)}
    out |= {f"from high {n}": close - np.log(window(d["high"], n, np.max)) for n in (28, 90)}
    out |= {f"swings {n}": window(change, n, np.std) for n in (7, 28)}
    out["best day"] = window(change, 28, np.max)
    out["range"] = window(np.log(d["high"] / d["low"]), 14, np.mean)
    out["dollars"] = window(dollars, 28, np.mean)
    for name, values in (("dollars", dollars), ("trades", d["trades"]), ("trade size", size)):
        out[f"{name} against month"] = np.log(window(values, 7, np.mean) / window(values, 28, np.mean))
    out |= {f"bought {n}": window(share, n, np.mean) for n in (7, 28)}
    out["moves per dollar"] = window(np.abs(change) / dollars, 28, np.mean)
    out["age"] = np.cumsum(np.isfinite(close), axis=1).astype(float)
    return out


def usable(d: dict[str, np.ndarray]) -> np.ndarray:
    """Coins that can be chosen at the close of a day: 90 days without a hole, and enough dollars traded."""
    rich = np.nan_to_num(window(d["dollars"], 30, np.mean)) > LEAST_DOLLARS
    ok = np.isfinite(window(d["close"], HISTORY, np.max)) & rich
    ok[:, ok.sum(0) < LEAST_COINS] = False
    return ok


def earned(d: dict[str, np.ndarray]) -> np.ndarray:
    """Change from the next open to the open 7 days later. After a day without trading the coin counts as sold at its last price.

    Unknown when the coin cannot be bought at the next open, or when the 7 days are not over yet.
    """
    opens, close = d["open"], d["close"]
    out = np.full(opens.shape, np.nan)
    for t in range(opens.shape[1] - WEEK - 1):
        price, trading = close[:, t + 1].copy(), np.isfinite(opens[:, t + 1])
        for day in range(t + 2, t + WEEK + 1):
            trading &= np.isfinite(close[:, day])
            price = np.where(trading, close[:, day], price)
        trading &= np.isfinite(opens[:, t + WEEK + 1])
        out[:, t] = np.where(trading, opens[:, t + WEEK + 1], price) / opens[:, t + 1] - 1
    return out


@numba.njit(cache=True)
def grow_trees(x: np.ndarray, y: np.ndarray, trees: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Boosted trees: each one learns from the mistakes of those before it. `x` holds bins, (rows, signals)."""
    rows, wide = x.shape
    nodes = 2 ** (DEPTH + 1) - 1
    which, cut, value = np.full((trees, nodes), -1), np.zeros((trees, nodes), np.int64), np.zeros((trees, nodes))
    left_over, place = y.copy(), np.zeros(rows, np.int64)
    for k in range(trees):
        place[:] = 0
        for level in range(DEPTH):
            first, many = 2**level - 1, 2**level
            total, count = np.zeros((many, wide, BINS)), np.zeros((many, wide, BINS))
            for i in range(rows):
                n = place[i] - first
                if n >= 0:
                    for f in range(wide):
                        total[n, f, x[i, f]] += left_over[i]
                        count[n, f, x[i, f]] += 1
            for n in range(many):
                all_, number, best = total[n, 0].sum(), count[n, 0].sum(), 0.0
                if number < 2 * LEAST_ROWS:
                    continue
                for f in range(wide):
                    a = c = 0.0
                    for b in range(BINS - 1):
                        a, c = a + total[n, f, b], c + count[n, f, b]
                        if c >= LEAST_ROWS and number - c >= LEAST_ROWS:
                            gain = a * a / c + (all_ - a) ** 2 / (number - c) - all_ * all_ / number
                            if gain > best:
                                best, which[k, first + n], cut[k, first + n] = gain, f, b
            for i in range(rows):
                n = place[i]
                if n >= first and which[k, n] >= 0:
                    place[i] = 2 * n + (1 if x[i, which[k, n]] <= cut[k, n] else 2)
        total_, count_ = np.zeros(nodes), np.zeros(nodes)
        for i in range(rows):
            total_[place[i]] += left_over[i]
            count_[place[i]] += 1
        for n in range(nodes):
            if count_[n]:
                value[k, n] = STEP * total_[n] / count_[n]
        for i in range(rows):
            left_over[i] -= value[k, place[i]]
    return which, cut, value


@numba.njit(cache=True)
def ask_trees(x: np.ndarray, which: np.ndarray, cut: np.ndarray, value: np.ndarray) -> np.ndarray:
    out = np.zeros(len(x))
    for i in range(len(x)):
        for k in range(len(which)):
            n = 0
            while which[k, n] >= 0:
                n = 2 * n + (1 if x[i, which[k, n]] <= cut[k, n] else 2)
            out[i] += value[k, n]
    return out


def bins(x: np.ndarray) -> np.ndarray:
    return np.minimum(((x + 0.5) * BINS).astype(np.int64), BINS - 1)


def learn(table: np.ndarray, use: np.ndarray, gains: np.ndarray, begin: int) -> np.ndarray:
    """The vote of both learners for every coin and day from `begin` on, always learned only from weeks that were already over."""
    target, known, votes = ranks(gains, use & np.isfinite(gains)), use & np.isfinite(gains), np.zeros(use.shape)
    for start in range(begin, use.shape[1], LEARN_EVERY):
        past, now = known.copy(), use.copy()
        past[:, max(0, start - WEEK) :] = False  # chosen at the close of day t, over at the open of day t + 8, so t + 8 <= start + 1
        now[:, :start] = now[:, start + LEARN_EVERY :] = False
        x, y, new = table[past], target[past], table[now]
        line = np.linalg.solve(x.T @ x + len(x) / 12 * np.eye(x.shape[1]), x.T @ y)
        trees = grow_trees(bins(x), y - y.mean(), TREES)
        for opinion in (new @ line, ask_trees(bins(new), *trees)):
            each = np.full(use.shape, np.nan)
            each[now] = opinion
            votes += ranks(each, now)
    return votes


def skill(votes: np.ndarray, use: np.ndarray, gains: np.ndarray, days: np.ndarray) -> np.ndarray:
    """For each day, the rank correlation between the votes and what happened."""
    out = []
    for d in days:
        rows = use[:, d] & np.isfinite(gains[:, d])
        a, b = (np.argsort(np.argsort(v[rows, d])).astype(float) for v in (votes, gains))
        out.append(np.corrcoef(a, b)[0, 1])
    return np.array(out)


def trade(votes: np.ndarray | None, use: np.ndarray, gains: np.ndarray, days: np.ndarray, cost: float = COST) -> np.ndarray:
    """Money after each week, starting from 1, in 7 parts that each trade on another day. Without votes it buys every coin."""
    rounds = len(days) // WEEK
    money = np.ones((WEEK, rounds + 1))
    for part in range(WEEK):
        had = np.zeros(len(use))
        for r in range(rounds):
            d = days[r * WEEK + part]
            rows = np.flatnonzero(use[:, d] & np.isfinite(gains[:, d]))
            chosen = rows if votes is None else rows[np.argsort(votes[rows, d], kind="stable")[-PICKS:]]
            want = np.zeros(len(use))
            want[chosen] = 1 / len(chosen)
            after = want * (1 + np.nan_to_num(gains[:, d]))
            money[part, r + 1] = money[part, r] * (1 - cost * np.abs(want - had).sum()) * after.sum()
            had = after / after.sum()
        money[part, -1] *= 1 - cost
    return money.mean(0)


def halves(days: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    middle = len(days) // 2 // WEEK * WEEK
    return days[:middle], days[middle:]


def skilled(each: np.ndarray) -> bool:
    middle = len(each) // 2
    return strength(list(each), BLOCK) > MARK and each[:middle].mean() > 0 and each[middle:].mean() > 0


def blind(use: np.ndarray, random: np.random.Generator) -> np.ndarray:
    """Knows nothing, but changes its mind slowly and has favourite coins, as a real learner does."""
    weekly = np.repeat(random.normal(size=(use.shape[0], use.shape[1] // WEEK + 1)), WEEK, axis=1)[:, : use.shape[1]]
    return weekly + random.choice([0, 1, 2]) * random.normal(size=(use.shape[0], 1))


@lru_cache(1)
def load() -> tuple[dict[str, np.ndarray], np.ndarray, np.ndarray, np.ndarray]:
    """Prices, which coins can be chosen, what they earned, and the days that count."""
    data = np.load(FILE)
    d = {k: data[k] for k in data.files}
    use, gains = usable(d), earned(d)
    days = np.array([t for t in range(BEGIN, use.shape[1]) if (use[:, t] & np.isfinite(gains[:, t])).sum() >= LEAST_COINS])
    return d, use, gains, days[: len(days) // WEEK * WEEK]


def one_blind(number: int) -> tuple[bool, float, bool | None]:
    """Does this blind learner look skilled, what does it earn, and (every tenth) is a planted skill of about 0.05 found?"""
    _, use, gains, days = load()
    random = np.random.default_rng([7, number])
    guess, found = blind(use, random), None
    if number % 10 == 0:
        truth = ranks(gains, use & np.isfinite(gains))
        found = skilled(skill(0.05 * np.sqrt(12) * truth + blind(use, random) / 1.7, use, gains, days))
    return skilled(skill(guess, use, gains, days)), trade(guess, use, gains, days)[-1] - 1, found


def main() -> None:
    d, use, gains, days = load()
    print(f"{len(days)} days from {np.datetime64(FIRST + int(days[0]), 'D')} to {np.datetime64(FIRST + int(days[-1]), 'D')}, {use[:, days].sum(0).min()} to {use[:, days].sum(0).max()} coins a day")
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(one_blind, range(GUESSERS), chunksize=25))
    lucky, luck, found = sum(r[0] for r in rows), np.array([r[1] for r in rows]), [r[2] for r in rows if r[2] is not None]
    fine = lucky <= GUESSERS / 100
    print(f"CHECK: {lucky / GUESSERS:.1%} of blind learners look skilled, a planted skill of about 0.05 is found {np.mean(found):.0%} of the time: {'fine' if fine else 'NOT FINE'}")
    print(f"Blind learners after costs: middle {np.median(luck):+.0%}, best 1% above {np.quantile(luck, 0.99):+.0%}")
    if "--check" in sys.argv or not fine:
        return
    kinds = signals(d)
    votes = learn(np.stack([ranks(v, use) for v in kinds.values()], axis=-1), use, gains, BEGIN)
    each, result = skill(votes, use, gains, days), trade(votes, use, gains, days)[-1] - 1
    btc = int(np.flatnonzero(d["names"] == "BTCUSDT")[0])
    hold = d["open"][btc, days[-1] + WEEK + 1] / d["open"][btc, days[0] + 1] * (1 - COST) ** 2 - 1
    parts = [(trade(votes, use, gains, h)[-1] - 1, trade(None, use, gains, h)[-1] - 1) for h in halves(days)]
    middle, as_good = len(each) // 2, float(np.mean(luck >= result))
    print(f"SKILL {each.mean():+.3f}, t {strength(list(each), BLOCK):+.1f}, halves {each[:middle].mean():+.3f} and {each[middle:].mean():+.3f}")
    print(f"MONEY after costs {result:+.0%}, free trading {trade(votes, use, gains, days, 0)[-1] - 1:+.0%}, all coins {trade(None, use, gains, days)[-1] - 1:+.0%}, Bitcoin {hold:+.0%}")
    print("HALVES " + ", ".join(f"{a:+.0%} against {b:+.0%} for all coins" for a, b in parts) + f"; {as_good:.1%} of blind learners earn as much")
    marks = {"skill": skilled(each), "beats all coins in both halves": all(a > b for a, b in parts), "beats Bitcoin": result > hold, "not luck": as_good <= 0.01}
    print("RESULT:", "PASS, next the exam on other coins" if all(marks.values()) else "FAIL", marks)


if __name__ == "__main__":
    main()
