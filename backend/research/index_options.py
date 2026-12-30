"""Do the option strategies of the "Options Strategy Radar" video earn anything on Nifty and Bank Nifty? Real option prices, 2001 to June 2023.
Plan and marks: docs/findings.md, "Option strategies on Nifty and Bank Nifty". July 2023 onwards stays unread.

Run from backend: python -m research.index_options --data | --check | (nothing: the test)
"""
import sys

import numpy as np

FOLDER = "../data/options_india"
STOP = np.datetime64("2023-07-01")
STARTS = (20, 15, 10, 5)  # trading days before the expiry; the result of a month is the average of the four
LEAST = 10  # contracts traded that day in every option used
PREMIUM_COST, INDEX_COST, EXERCISE_TAX = 0.01, 0.00005, 0.00125  # per option: 1% of its price and 0.005% of the index; tax on bought options that end with a value

# (call?, strike as index + x times the price of the straddle, +1 bought / -1 sold)
STRATEGIES = {
    "short straddle": [(1, 0, -1), (0, 0, -1)],
    "short strangle": [(1, 1, -1), (0, -1, -1)],
    "iron condor": [(1, 1, -1), (0, -1, -1), (1, 2, 1), (0, -2, 1)],
    "iron butterfly": [(1, 0, -1), (0, 0, -1), (1, 1, 1), (0, -1, 1)],
    "bull put spread": [(0, 0, -1), (0, -1, 1)],
    "bear call spread": [(1, 0, -1), (1, 1, 1)],
    "bull call spread": [(1, 0, 1), (1, 1, -1)],
    "bear put spread": [(0, 0, 1), (0, -1, -1)],
    "long call": [(1, 0, 1)],
    "long put": [(0, 0, 1)],
    "long straddle": [(1, 0, 1), (0, 0, 1)],
    "long strangle": [(1, 1, 1), (0, -1, 1)],
}


class Options:
    """All options of one index up to `stop`, found by day and expiry."""

    def __init__(self, name: str, stop: np.datetime64 = STOP):
        d = np.load(f"{FOLDER}/{name}.npz")
        n = int(np.searchsorted(d["day"], stop))
        self.day, self.expiry, self.strike, self.call, self.close, self.volume, self.settle = (d[k][:n] for k in ("day", "expiry", "strike", "call", "close", "volume", "settle"))
        self.expiry = np.where(self.expiry == np.datetime64("2023-06-29"), np.datetime64("2023-06-28"), self.expiry)  # the exchange moved it, the files use both dates
        self.days = np.unique(self.day)
        key = self.day.astype(int) * 100_000 + self.expiry.astype(int)
        keys, first = np.unique(key, return_index=True)
        self.parts = {int(k): slice(a, b) for k, a, b in zip(keys, first, np.append(first[1:], n))}
        self.last = {}  # the last day each expiry was traded: a holiday or a closed exchange (November 2008) moves it by a day or two
        for k in self.parts:
            self.last[k % 100_000] = max(self.last.get(k % 100_000, 0), k // 100_000)

    def table(self, day, expiry) -> tuple[dict, dict] | None:
        """Closing prices of the puts and calls that were really traded: strike to price."""
        part = self.parts.get(int(day.astype(int)) * 100_000 + int(expiry.astype(int)))
        if part is None:
            return None
        good = (self.volume[part] >= LEAST) & (self.close[part] > 0)
        k, c, p = self.strike[part][good], self.call[part][good], self.close[part][good]
        return {float(a): float(b) for a, b in zip(k[~c], p[~c])}, {float(a): float(b) for a, b in zip(k[c], p[c])}

    def end(self, expiry) -> float | None:
        """The index at the expiry: the exchange's settlement price, the same for all options that end that day. The files have it only from 2020."""
        s = self.settle[self.parts[int(self.last_day(expiry).astype(int)) * 100_000 + int(expiry.astype(int))]]
        s = s[s > 0]
        return float(np.median(s)) if len(s) and np.mean(np.abs(s / np.median(s) - 1) < 1e-4) > 0.9 else self.read(expiry)

    def read(self, expiry) -> float | None:
        """The same from the last prices of the last day: strike + call - put, the middle of the three strikes where both are nearest."""
        t = self.table(self.last_day(expiry), expiry)
        near = sorted((abs(t[1][k] - t[0][k]), k + t[1][k] - t[0][k]) for k in set(t[0]) & set(t[1])) if t else []
        return float(np.median([x for _, x in near[:3]])) if near else None

    def last_day(self, expiry) -> np.datetime64:
        return np.datetime64(self.last[int(expiry.astype(int))], "D")

    def months(self) -> list:
        """The last expiry of every calendar month that was traded up to its end."""
        ended = np.array([e for e in np.unique(self.expiry) if abs(int((self.last_day(e) - e).astype(int))) <= 2])
        month = ended.astype("datetime64[M]")
        return [ended[month == m].max() for m in np.unique(month) if m < STOP.astype("datetime64[M]")]


def middle(puts: dict, calls: dict) -> tuple[float, float, float] | None:
    """The strike where put and call cost most nearly the same, the index they imply, and the price of both together."""
    both = sorted(set(puts) & set(calls))
    if not both:
        return None
    k = min(both, key=lambda x: abs(calls[x] - puts[x]))
    index, price = k + calls[k] - puts[k], calls[k] + puts[k]
    return (k, index, price) if abs(calls[k] - puts[k]) < 0.5 * price else None


def trade(legs, puts: dict, calls: dict, end: float, costs: float = 1.0, harsh: bool = False) -> float | None:
    """Profit of one strategy held to the expiry, as a part of the index at the start. None when an option was not traded.
    `harsh`: when no strike was far enough away, mostly in a crash, a whole straddle price is lost instead of leaving the month out."""
    m = middle(puts, calls)
    if m is None:
        return None
    centre, index, price = m
    total, used = 0.0, set()
    for call, away, side in legs:
        table = calls if call else puts
        wanted = centre + away * price
        k = centre if away == 0 else min(table, key=lambda x: abs(x - wanted))
        if harsh and away != 0 and (max(table) < wanted - 0.25 * price if away > 0 else min(table) > wanted + 0.25 * price):
            return -price / index
        if abs(k - wanted) > 0.25 * price or (call, k) in used or (away != 0 and (k - centre) * away <= 0):
            return None
        used.add((call, k))
        worth = max(end - k, 0.0) if call else max(k - end, 0.0)
        total += side * (worth - table[k]) - costs * (PREMIUM_COST * table[k] + INDEX_COST * index + (EXERCISE_TAX * worth if side > 0 else 0))
    return total / index


def levels(o: Options) -> np.ndarray:
    """The index on every day, from the nearest expiry that is at least 3 days away."""
    out = np.full(len(o.days), np.nan)
    for i, day in enumerate(o.days):
        for e in sorted(int(k) % 100_000 for k in o.near[int(day.astype(int))]):
            if e - int(day.astype(int)) >= 3 and (t := o.table(day, np.datetime64(e, "D"))) and (m := middle(*t)):
                out[i] = m[1]
                break
    return out


def smooth(x: np.ndarray, n: int) -> np.ndarray:
    out, now = np.full(len(x), np.nan), np.nan
    for i, v in enumerate(x):
        if np.isfinite(v):
            now = v if not np.isfinite(now) else now + (v - now) * 2 / (n + 1)
        out[i] = now
    return out


def radar(level: float, short: float, long: float, rich: bool) -> str:
    """Our reading of the tool's screen: trend from the 20 and 50 day averages, dear options are sold, cheap ones bought."""
    if level > short > long:
        return "bull put spread" if rich else "bull call spread"
    if level < short < long:
        return "bear call spread" if rich else "bear put spread"
    return "iron condor" if rich else "long straddle"


def results(o: Options, costs: float = 1.0, harsh: bool = False) -> tuple[list, dict, dict]:
    """Per month: the average of the four starts for every strategy and for the radar, and what the index did from the same starts. Before 2010 costs are double."""
    o.near = {}
    for k in o.parts:
        o.near.setdefault(k // 100_000, []).append(k)
    level = levels(o)
    short, long = smooth(level, 20), smooth(level, 50)
    months, rows, index, dear = o.months(), {s: [] for s in [*STRATEGIES, "radar"]}, {s: [] for s in [*STRATEGIES, "radar"]}, []
    for e in months:
        end, at = o.end(e), int(np.searchsorted(o.days, o.last_day(e)))
        got, now = {s: [] for s in rows}, costs * (2 if e < np.datetime64("2010-01-01") else 1)
        for start in STARTS:
            t = o.table(o.days[at - start], e) if at >= start and end else None
            m = middle(*t) if t else None
            if m is None or (o.last_day(e) - o.days[at - start]).astype(int) > 1.4 * start + 7:  # days missing in the files, as in November 2020
                continue
            fear = m[2] / m[1] / start**0.5  # price of the straddle for one day of moving
            before = [x for s, x in dear if s == start][-12:]
            for s, legs in STRATEGIES.items():
                got[s].append((trade(legs, *t, end, now, harsh), end / m[1] - 1))
            if len(before) == 12 and at - start >= 60:
                i = at - start
                got["radar"].append(got[radar(level[i], short[i], long[i], fear > np.median(before))][-1])
            dear.append((start, fear))
        for s, x in got.items():
            x = [v for v in x if v[0] is not None]
            rows[s].append(np.mean([v for v, _ in x]) if len(x) >= 2 else np.nan)
            index[s].append(np.mean([v for _, v in x]) if len(x) >= 2 else np.nan)
    return months, {s: np.array(x) for s, x in rows.items()}, {s: np.array(x) for s, x in index.items()}


def alone(x: np.ndarray, index: np.ndarray) -> float:
    """t of the profit that is left when the strategy's share in the index's own rise and fall is taken out."""
    a = np.c_[np.ones(len(x)), index]
    b, *_ = np.linalg.lstsq(a, x, rcond=None)
    rest = x - a @ b
    return float(b[0] / np.sqrt(rest @ rest / (len(x) - 2) * np.linalg.inv(a.T @ a)[0, 0]))


def judge(months: list, x: np.ndarray, index: np.ndarray) -> tuple[dict[str, bool], str]:
    ok = np.isfinite(x) & np.isfinite(index)
    day, x, index = np.array(months)[ok], x[ok], index[ok]
    year = day.astype("datetime64[Y]").astype(int) + 1970
    t, own = float(x.mean() / x.std(ddof=1) * len(x) ** 0.5), alone(x, index)
    yearly = {int(y): x[year == y].sum() for y in np.unique(year) if np.sum(year == y) >= 6}
    total = np.r_[0, np.cumsum(x)]
    fall = float((np.maximum.accumulate(total) - total).max())
    recent = x[day >= np.datetime64("2020-07-01")]
    marks = {"t": t > 3, "without the index": own > 3, "years": np.mean([v > 0 for v in yearly.values()]) >= 0.75, "last three years": len(recent) > 20 and recent.mean() > 0, "worst fall": fall < 3 * 12 * x.mean()}
    return marks, f"{len(x):3} months, {12 * x.mean():+6.1%} of the index a year (t {t:+.1f}, without the index {own:+.1f}), {np.mean(x > 0):.0%} of months won, worst month {x.min():+.1%}, worst fall {fall:.0%}, last three years {12 * recent.mean():+.1%}, years above zero {np.mean([v > 0 for v in yearly.values()]):.0%}"


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    if option == "--check":  # made-up months: options cost x% more than the moves are worth, with rare big moves
        luck = np.random.default_rng(1)
        months = [np.datetime64("2001-07-26") + np.timedelta64(int(30.44 * i), "D") for i in range(264)]
        for extra in (0, 0.05, 0.1, 0.15, 0.2, 0.3):
            passed = 0
            for _ in range(500):
                z = luck.standard_t(4, 264) / 2**0.5
                size = 0.05 * np.exp(luck.normal(0, 0.35, 264))
                fair = 0.7071 * size  # the average of |z|
                passed += all(judge(months, fair * (1 + extra) * 0.98 - size * np.abs(z) - 0.0001, size * z)[0].values())
            print(f"options {extra:.0%} dearer than the moves: passed {passed / 500:.0%}")
        return
    for name in ("NIFTY", "BANKNIFTY"):
        o = Options(name)
        months, rows, index = results(o)
        if option == "--data":  # counts only, no profit
            near, both = [o.end(e) for e in months], [o.read(e) / o.end(e) - 1 for e in months if e >= np.datetime64("2020-02-01") and o.read(e)]
            print(name, len(o.day), "rows,", len(months), "months", months[0], "to", months[-1], "| without a settlement price", sum(x is None for x in near), f"| read from prices against settlement: usual {np.mean(np.abs(both)):.3%}, largest {np.max(np.abs(both)):.2%}, {len(both)} months", "| months per strategy", {s: int(np.isfinite(x).sum()) for s, x in rows.items()})
            print("   largest daily steps of the index:", sorted(((round(float(v), 3), str(o.days[i + 1])) for i, v in enumerate(np.diff(np.log(levels(o)))) if np.isfinite(v)), key=lambda x: -abs(x[0]))[:12])
            continue
        double, (_, hard, hard_index) = results(o, 2.0)[1], results(o, 1.0, True)
        for s, x in rows.items():
            marks, text = judge(months, x, index[s])
            h = hard[s][np.isfinite(hard[s])]
            t = float(h.mean() / h.std(ddof=1) * len(h) ** 0.5)
            marks |= {"double costs": np.nanmean(double[s]) > 0, "refused crash months as losses": t > 3}
            print(f"{name}, {s}: {text}; with double costs {12 * np.nanmean(double[s]):+.1%}; with refused months as losses {12 * h.mean():+.1%} (t {t:+.1f}, {len(h)} months)\n    {'PASS' if all(marks.values()) else 'FAIL'} missed: {[k for k, v in marks.items() if not v]}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
