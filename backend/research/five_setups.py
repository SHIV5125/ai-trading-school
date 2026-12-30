"""The five buying rules of "Quant OS" (github.com/Jakeschincariol/quant-os, MIT licence), rebuilt exactly, on every company and coin instead of 15 famous ones.
Plan and marks: docs/findings.md, "The five setups of Quant OS".

Run from backend: python -m research.five_setups --data | --check | (nothing: the test)
"""
import sys

import numpy as np
from numba import njit

from research import all_coins
from research.shares_factory import STOP, load
from research.toolkit import FIRST

RULES = ("breakout", "pullback", "mean reversion", "liquidity sweep", "long term")
DAYS = np.array([20, 20, 10, 20, 252])
RISK, LARGEST = 0.01, 0.25  # of the account: lost at the stop, and most in one trade (its agents/limits.json)
NEAR, GUESSERS, MONTH = 60, 1000, 30.4


@njit(cache=True)
def plan(rule: int, o, h, l, c, v, i: int) -> tuple[float, float]:
    """Stop and target of an order at today's closing price c[i], or (0, 0). Uses days up to i only."""
    if i < 209:
        return 0.0, 0.0
    today, ma20 = c[i], c[i - 19 : i + 1].mean()
    move = 0.0
    for j in range(i - 13, i + 1):
        move += (max(h[j], c[j - 1]) - min(l[j], c[j - 1])) / 14
    if rule == 0:
        if today > h[i - 20 : i].max() and v[i] >= 1.2 * v[i - 20 : i].mean() and today >= c[i - 49 : i + 1].mean():
            return today - 2 * move, today + 4 * move
    elif rule == 1:
        if today > ma20 > c[i - 49 : i + 1].mean() > c[i - 199 : i + 1].mean() and l[i - 5 : i].min() <= ma20 and today > h[i - 1]:
            stop = l[i - 5 : i + 1].min()
            return stop, today + 2 * (today - stop)
    elif rule == 2:
        if today >= c[i - 199 : i + 1].mean() and today <= ma20 - 2 * c[i - 19 : i + 1].std():
            return today - 2.5 * move, ma20
    elif rule == 3:
        for a in range(i - 10, i - 2):
            if not l[a] < l[a - 20 : a].min() < c[a] or l[a + 1 : i + 1].min() <= l[a]:
                continue
            for j in range(a + 1, i - 1):
                bottom, top = h[j - 1], l[j + 1]
                if top > bottom and (j + 2 >= i or l[j + 2 : i].min() > top) and l[i] <= top and today > bottom:
                    return l[a], h[a - 20 : a].max()
    elif today > c[i - 199 : i + 1].mean() and c[i - 1] <= c[i - 200 : i].mean() and c[i - 59 : i + 1].min() <= 0.85 * h[max(0, i - 251) : i + 1].max():
        return today * 0.85, today * 1.45
    return 0.0, 0.0


@njit(cache=True)
def play(o, h, l, c, i: int, entry: float, stop: float, target: float, days: int) -> tuple[int, float, float]:
    """Days used, price bought, price sold. 0 days: not bought. Bought only on the next day, at the entry price or lower."""
    if i + 1 >= len(c) or l[i + 1] > entry:
        return 0, 0.0, 0.0
    fill = min(o[i + 1], entry)
    if fill <= stop:
        return 0, 0.0, 0.0
    end = min(i + days, len(c) - 1)  # shorter when the company or coin ends: sold at its last price
    for k in range(i + 1, end + 1):
        if l[k] <= stop:
            return k - i, fill, stop if k == i + 1 else min(o[k], stop)
        if k > i + 1 and h[k] >= target:
            return k - i, fill, max(o[k], target)
    return end - i, fill, c[end]


@njit(cache=True)
def gained(entry: float, stop: float, fill: float, out: float, cost: float) -> float:
    """Profit in R (1 = what is lost at the stop, 1% of the account), smaller when the largest position limits the trade."""
    risk = (entry - stop) / entry
    return (out * (1 - cost) - fill * (1 + cost)) / (entry - stop) * min(1.0, LARGEST * risk / RISK)


@njit(cache=True)
def trades(rule: int, days: int, o, h, l, c, v, may, last: int, cost: float):
    """One after the other, like its backtest: signal day, stop and target against the entry, R. No trade begins that could run past `last`."""
    out = []
    i = 209
    while i < len(c) - 1:
        used = 0
        if may[i] and i + days <= last:
            stop, target = plan(rule, o, h, l, c, v, i)
            if 0 < stop < c[i] < target:
                used, fill, price = play(o, h, l, c, i, c[i], stop, target, days)
                if used:
                    out.append((float(i), stop / c[i], target / c[i], gained(c[i], stop, fill, price, cost)))
        i += max(used, 1)
    return out


@njit(cache=True)
def blind(at, stops, targets, days: int, o, h, l, c, last: int, cost: float, seed: int, guessers: int):
    """The same company or coin and the same stop and target, but bought on a day within 60 days chosen by luck. Sum over the trades per guesser."""
    np.random.seed(seed)
    total, count = np.zeros(guessers), np.zeros(guessers)
    for g in range(guessers):
        for n in range(len(at)):
            for _ in range(20):
                i = int(at[n]) + np.random.randint(-NEAR, NEAR + 1)
                if i < 209 or i + days > last or i >= len(c) - 1:
                    continue
                used, fill, price = play(o, h, l, c, i, c[i], c[i] * stops[n], c[i] * targets[n], days)
                if used:
                    total[g] += gained(c[i], c[i] * stops[n], fill, price, cost)
                    count[g] += 1
                    break
    return total, count


def markets() -> dict[str, dict]:
    s, d = load(STOP), np.load(all_coins.FILE)
    return {"Indian companies": {"names": s.names, "days": s.days, "prices": (s.open, s.high, s.low, s.close), "money": s.rupees, "least": 1e7, "cost": 0.0025},
            "coins": {"names": d["names"], "days": (np.arange(d["close"].shape[1]) + FIRST).astype("datetime64[D]"), "prices": tuple(d[k] for k in ("open", "high", "low", "close")), "money": d["dollars"], "least": 1e6, "cost": 0.0015}}


def series(m: dict):
    """Every company or coin without its missing days: number, days, prices, trading, whether enough is traded, last day that may be used.
    After a break of more than 10 days, or a break with a price that doubled or halved (new units, 1,000 old for 1 new), a new series begins."""
    for k in range(len(m["names"])):
        ok = np.isfinite(m["prices"][3][k]) & np.isfinite(m["prices"][0][k]) & (np.nan_to_num(m["money"][k]) > 0)
        days = np.flatnonzero(ok)
        gap, jump = np.diff(days), m["prices"][0][k, days[1:]] / m["prices"][3][k, days[:-1]]
        for at in np.split(days, np.flatnonzero((gap > 10) | (gap > 1) & ((jump > 2) | (jump < 0.5))) + 1):
            if len(at) < 215:
                continue
            o, h, l, c = (np.ascontiguousarray(p[k, at], dtype=float) for p in m["prices"])
            money = m["money"][k, at].astype(float)
            usual = np.convolve(money, np.ones(20) / 20)[: len(at)]
            ended = at[-1] < len(m["days"]) - 10
            yield k, at, o, h, l, c, money / c, (usual > m["least"]) & (np.arange(len(at)) >= 19), 10**6 if ended else len(at) - 1


def run(m: dict, rule: int, cost: float, guessers: int = 0, only: set | None = None, lift: float = 0.0):
    """All trades of one rule: company, day of the signal, R. And the average R of every blind buyer."""
    rows, total, count = [], np.zeros(guessers), np.zeros(guessers)
    for k, at, o, h, l, c, v, may, last in series(m):
        if only is not None and k not in only:
            continue
        found = np.array(trades(rule, DAYS[rule], o, h, l, c, v, may, last, cost)).reshape(-1, 4)
        rows += [(k, at[int(i)], r + lift) for i, _, _, r in found]
        if guessers and len(found):
            t, n = blind(found[:, 0], found[:, 1], found[:, 2], DAYS[rule], o, h, l, c, last, cost, 1000 * rule + k, guessers)
            total, count = total + t, count + n
    return np.array(rows).reshape(-1, 3), total / np.maximum(count, 1)


def judge(m: dict, rows: np.ndarray, luck: np.ndarray) -> tuple[dict[str, bool], str]:
    day, r = m["days"][rows[:, 1].astype(int)], rows[:, 2]
    month, year = day.astype("datetime64[M]").astype(int), day.astype("datetime64[Y]").astype(int) + 1970
    sums = np.array([r[month == x].sum() for x in np.unique(month)])
    t = float(sums.mean() / sums.std(ddof=1) * len(sums) ** 0.5)
    yearly = {int(y): r[year == y].mean() for y in np.unique(year) if np.sum(year == y) >= 20}
    recent = r[day >= m["days"][-1] - np.timedelta64(3 * 365, "D")]
    lucky = float(np.mean(luck >= r.mean()))
    marks = {"t": t > 3, "years": np.mean([v > 0 for v in yearly.values()]) >= 0.75, "last three years": recent.mean() > 0, "without the best month": r.sum() > sums.max(), "not luck": lucky <= 0.001}
    return marks, (f"{len(r):6,} trades, {np.mean(r > 0):.0%} won, {r.mean():+.3f} R each (t {t:+.1f}), last three years {recent.mean():+.3f}; random days nearby {np.median(luck):+.3f}, as good {lucky:.1%}; years "
                   + " ".join(f"{y % 100}:{v:+.2f}" for y, v in yearly.items()))


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    for name, m in markets().items():
        if option == "--check":  # purchases on days chosen by luck, made better by some R
            for rule in (0, 2):
                rows, luck = run(m, rule, m["cost"], 200)
                noise = [judge(m, np.c_[rows[:, :2], np.random.default_rng(n).permutation(rows[:, 2]) - rows[:, 2].mean() + 0.0], luck)[0]["t"] for n in range(100)]
                print(name, RULES[rule], "spread of the blind averages", f"{luck.std():.4f} R", "| t above 3 by luck", f"{np.mean(noise):.0%}")
            continue
        for rule, title in enumerate(RULES):
            if option == "--data":
                rows, _ = run(m, rule, m["cost"])
                print(name, title, len(rows), "trades,", len(np.unique(rows[:, 0])), "names")
                continue
            rows, luck = run(m, rule, m["cost"], GUESSERS)
            marks, text = judge(m, rows, luck)
            print(f"{name}, {title}: {text}\n    {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }", flush=True)
        if not option:  # what its own backtest would show: only today's 15 best known names, and its own costs
            growth = np.array([(lambda x: x[-1] / x[0] if len(x) > 1000 and np.isfinite(p[-1]) else 0)(p[np.isfinite(p)]) for p in m["prices"][3]])
            best = set(np.argsort(-growth)[:15].tolist())
            print(f"{name}, only the 15 that rose most, with its own costs:", ", ".join(f"{t} {run(m, r, 0.0005, only=best)[0][:, 2].mean():+.2f} R" for r, t in enumerate(RULES)))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
