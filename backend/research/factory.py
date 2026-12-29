"""A factory of traders: builds about 31,000 of them, hires the best on their record, fires the rest. Rules in docs/findings.md ("A factory of traders").

Run from backend: python -m research.factory --check    only made-up signals: one factory without any link, one with a real link
                  python -m research.factory            stage 1: the old years, which can only stop the idea
Needs data/daily_all.npz and data/daily_futures.npz.

Day t always means: decided at the close of day t, traded at the open of day t + 1, paid until the open of day t + 2.
"""
import sys
import time
from typing import NamedTuple

import numba
import numpy as np

from research import all_futures
from research.big_learner import before, ranks, signals, window
from research.big_learner import load as load_spot
from research.both_sides import LEAST_SHARPE, MOST_LUCKY, WORST_DROP, worst_drop
from research.toolkit import DAYS, FIRST, day_of

COST, HOLDS, MOST_PICKS, LEAST, BIG = 0.0015, (3, 7, 21), 20, 20, 2e7
RECORD, HIRE, HIRE_EVERY = day_of("2020-07-01") - FIRST, day_of("2021-07-01") - FIRST, 91
TEAM, ALIKE, RANDOM_TEAMS, YEAR = 30, 0.7, 500, 365
FORMS = 4  # best against worst, worst against best, best against all, worst against all


class World(NamedTuple):
    """Everything the traders need, (days, coins), from the first day of the records on."""
    use: np.ndarray  # coins that can be chosen
    big: np.ndarray  # those with more than $20 million a day
    can: np.ndarray  # coins that can be traded at the next open
    gain: np.ndarray  # change from the next open to the one after, minus the fee a buyer pays


def more_signals(d: dict[str, np.ndarray], f: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """14 more numbers per coin and day, all known at the close of that day."""
    close, btc = np.log(d["close"]), int(np.flatnonzero(d["names"] == "BTCUSDT")[0])
    change = close - before(close, 1)
    market = np.broadcast_to(change[btc], change.shape)
    mean = lambda v, n: window(v, n, np.mean)
    both = mean(change * market, 90) - mean(change, 90) * mean(market, 90)
    swing, market_swing = (window(v, 90, np.std) for v in (change, market))
    beyond = lambda n: close - before(close, n) - both / market_swing**2 * (close[btc] - before(close, n)[btc])
    apart = np.log(f["close"]) - close
    out = {f"from low {n}": close - np.log(window(d["low"], n, np.min)) for n in (28, 90)}
    out |= {"swings 90": swing, "worst day": window(change, 28, np.min)}
    out |= {f"fees {n}": mean(f["fees"], n) for n in (1, 7, 28)}
    out["futures against spot"] = apart - np.log(1000) * np.round(apart / np.log(1000))
    out["link with bitcoin"] = both / swing / market_swing
    out |= {f"beyond bitcoin {n}": beyond(n) for n in (7, 28)}
    out["rising days"] = mean((change > 0) + 0 * change, 28)
    centre = change - mean(change, 28)
    out["lopsided"] = mean(centre**3, 28) / mean(centre**2, 28) ** 1.5
    out["change by trading"] = mean(change * d["dollars"], 7) / mean(d["dollars"], 28)
    return out


def build_world() -> tuple[World, np.ndarray, list[str]]:
    d, use, _, _ = load_spot()
    data = np.load(all_futures.FILE)
    f = {k: data[k] for k in ("open", "close", "fees")}
    use = use & np.isfinite(f["close"])
    coins = np.flatnonzero(use.any(1))
    cut = lambda v: v[coins, RECORD : DAYS - 2].T.copy()
    after = lambda v, n: np.concatenate([v[:, n:], np.full((len(v), n), np.nan)], axis=1)
    bought, last = after(f["open"], 1), after(f["close"], 1)
    sold = np.where(np.isfinite(after(f["open"], 2)), after(f["open"], 2), last)
    gain = sold / bought - 1 - np.nan_to_num(after(f["fees"], 1))
    rich = np.nan_to_num(window(d["dollars"], 30, np.mean)) > BIG
    table, names = [], []
    for source in (signals(d), more_signals(d, f)):
        for name, values in source.items():
            names.append(name)
            table.append(cut(ranks(values, use)).astype(np.float32))
    return World(cut(use), cut(use & rich), cut(np.isfinite(gain)), cut(np.nan_to_num(gain))), np.stack(table), names


def recipes(many: int) -> np.ndarray:
    """Every signal, and every pair of signals added or subtracted. The opposite of each is a form, not a recipe."""
    pairs = [(a, b, s) for a in range(many) for b in range(a + 1, many) for s in (1, -1)]
    return np.array([(a, a, 0) for a in range(many)] + pairs)


@numba.njit(parallel=True, cache=True)
def run_all(table, use, big, can, gain, recipe, holds, least, most_picks) -> tuple[np.ndarray, np.ndarray]:
    """Profit before costs, and money traded, of every trader on every day. Order: recipe, all or big coins, holding time, form."""
    days, coins = use.shape
    each = 2 * len(holds) * FORMS
    profit, traded = np.zeros((len(recipe) * each, days), np.float32), np.zeros((len(recipe) * each, days), np.float32)
    for job in numba.prange(len(recipe) * 2):
        a, b, sign = recipe[job // 2]
        allowed = use if job % 2 == 0 else big
        wish = np.zeros((3, days, coins))  # best, worst, all
        rows, score = np.zeros(coins, np.int64), np.zeros(coins)
        for t in range(days):
            n = 0
            for k in range(coins):
                if allowed[t, k]:
                    rows[n], score[n] = k, table[a, t, k] + sign * table[b, t, k]
                    n += 1
            if n < least:
                continue
            order, picks = np.argsort(score[:n], kind="mergesort"), min(most_picks, n // 4)
            for p in range(picks):
                wish[0, t, rows[order[n - 1 - p]]] = wish[1, t, rows[order[p]]] = 0.5 / picks
            for k in range(n):
                wish[2, t, rows[k]] = 0.5 / n
        for h in range(len(holds)):
            hold, total = holds[h], np.zeros((3, coins))
            had = np.zeros((FORMS, coins))
            for t in range(days):
                for k in range(coins):
                    for kind in range(3):
                        total[kind, k] += wish[kind, t, k] - (wish[kind, t - hold, k] if t >= hold else 0.0)
                    x, y, z = total[0, k] / hold, total[1, k] / hold, total[2, k] / hold
                    for form in range(FORMS):
                        want = (x - y if form == 0 else y - x if form == 1 else x - z if form == 2 else y - z) if can[t, k] else 0.0
                        if want != 0.0 or had[form, k] != 0.0:
                            row = (job * len(holds) + h) * FORMS + form
                            profit[row, t] += want * gain[t, k]
                            traded[row, t] += abs(want - had[form, k])
                            had[form, k] = want * (1 + gain[t, k])
    return profit, traded


def hire(net: np.ndarray, day: int) -> tuple[np.ndarray, np.ndarray]:
    """The team chosen at the close of `day` and its shares, from what was known then: everything decided up to two days before."""
    past = net[:, : day - 1]
    mean, swing = past.mean(1), past.std(1)
    score = np.where(swing > 0, mean / np.maximum(swing, 1e-12), -np.inf)
    team, shapes = [], np.zeros((TEAM, past.shape[1]), np.float32)
    for n in np.argsort(-score, kind="stable"):
        if score[n] <= 0 or len(team) == TEAM:
            break
        shape = (past[n] - mean[n]) / swing[n] / np.sqrt(past.shape[1])
        if not team or (shapes[: len(team)] @ shape).max() <= ALIKE:
            shapes[len(team)] = shape
            team.append(int(n))
    team = np.array(team, int)
    return team, (1 / swing[team]) / (1 / swing[team]).sum() if len(team) else np.zeros(0)


def follow(teams: list[tuple[int, np.ndarray, np.ndarray]], net: np.ndarray, cost: float) -> np.ndarray:
    """What the hired teams earned each day after being hired. Changing the team costs money on both sides."""
    out, had = [], {}
    for (day, team, share), end in zip(teams, [t[0] for t in teams[1:]] + [net.shape[1]]):
        daily, new = share @ net[team, day:end] if len(team) else np.zeros(end - day), dict(zip(team.tolist(), share))
        daily = np.array(daily, dtype=float)
        daily[0] -= cost * sum(abs(new.get(n, 0) - had.get(n, 0)) for n in new.keys() | had.keys())
        out.append(daily)
        had = new
    return np.concatenate(out)


def hire_days(days: int) -> range:
    return range(HIRE - RECORD, days, HIRE_EVERY)


def sharpe(daily: np.ndarray) -> float:
    return float(daily.mean() / daily.std(ddof=1) * np.sqrt(YEAR)) if daily.std() else 0.0


def by_period(daily: np.ndarray, letters: int) -> dict[str, float]:
    names = np.array([str(np.datetime64(FIRST + HIRE + k, "D"))[:letters] for k in range(len(daily))])
    return {str(n): float(np.expm1(np.log1p(daily[names == n]).sum())) for n in np.unique(names)}


def random_teams(net: np.ndarray, rng: np.random.Generator) -> list[tuple[int, np.ndarray, np.ndarray]]:
    teams = []
    for day in hire_days(net.shape[1]):
        team = rng.choice(len(net), TEAM, replace=False)
        swing = np.maximum(net[team, : day - 1].std(1), 1e-6)
        teams.append((day, team, (1 / swing) / (1 / swing).sum()))
    return teams


def made_up(world: World, many: int, linked: bool) -> np.ndarray:
    """Signals that know nothing: some change daily, some slowly, some have favourite coins. With `linked` the first one knows a little about the next week."""
    rng, (days, coins) = np.random.default_rng(12), world.use.shape
    out = []
    for n in range(many):
        keep, values, noise = 1 - 1 / (1 + 60 * rng.random() ** 2), np.zeros((days, coins)), rng.normal(size=(days, coins))
        for t in range(1, days):
            values[t] = keep * values[t - 1] + np.sqrt(1 - keep**2) * noise[t]
        values += rng.choice([0, 1]) * rng.normal(size=coins)
        if linked and n == 0:
            week = np.lib.stride_tricks.sliding_window_view(np.r_[world.gain, np.zeros((6, coins))], 7, axis=0).sum(-1)
            values = noise[:] + 0.06 * np.sqrt(12) * ranks(week.T, world.use.T).T
        out.append(ranks(values.T, world.use.T).T.astype(np.float32))
    return np.stack(out)


def work(world: World, table: np.ndarray) -> tuple[np.ndarray, np.ndarray, list]:
    """Builds all traders and hires. Returns results at normal costs, at double costs, and the teams."""
    profit, traded = run_all(table, *world, recipes(len(table)), np.array(HOLDS), LEAST, MOST_PICKS)
    traded *= np.float32(COST)
    net = profit - traded
    return net, net - traded, [(day, *hire(net, day)) for day in hire_days(net.shape[1])]


def describe(number: int, names: list[str]) -> str:
    a, b, sign = recipes(len(names))[number // (2 * len(HOLDS) * FORMS)]
    rest = number % (2 * len(HOLDS) * FORMS)
    group, hold, form = rest // (len(HOLDS) * FORMS), HOLDS[rest // FORMS % len(HOLDS)], rest % FORMS
    what = names[a] + (f" {'plus' if sign > 0 else 'minus'} {names[b]}" if sign else "")
    return f"{('high against low', 'low against high', 'high against all', 'low against all')[form]} [{what}], {hold} days, {('all', 'big')[group]} coins"


def main() -> None:
    begin = time.time()
    world, table, names = build_world()
    print(f"{len(names)} signals, {world.use.shape[0]} days, {world.use.sum(1).min()} to {world.use.sum(1).max()} coins a day ({time.time() - begin:.0f} s)", flush=True)
    if "--check" in sys.argv:
        for title, linked in (("made-up signals without any link", False), ("the same, but one has a real link", True)):
            net, _, teams = work(world, made_up(world, len(names), linked))
            daily = follow(teams, net, COST)
            using = np.mean([np.isin(recipes(len(names))[team // (2 * len(HOLDS) * FORMS)][:, :2], 0).any(1).mean() for _, team, _ in teams if len(team)] or [0])
            print(f"CHECK {title}: {np.prod(1 + daily) - 1:+.1%}, Sharpe {sharpe(daily):+.2f}, {using:.0%} of the hired use the first signal ({time.time() - begin:.0f} s)", flush=True)
        return
    net, double, teams = work(world, table)
    daily = follow(teams, net, COST)
    money = np.r_[1, np.cumprod(1 + daily)]
    result, twice = money[-1] - 1, np.prod(1 + follow(teams, double, 2 * COST)) - 1
    rng = np.random.default_rng(3)
    luck = np.array([np.prod(1 + follow(random_teams(net, rng), net, COST)) - 1 for _ in range(RANDOM_TEAMS)])
    years, months = by_period(daily, 4), by_period(daily, 7)
    without = money[-1] / (1 + max(months.values())) - 1
    print(f"{len(net):,} traders, {np.mean(net[:, HIRE - RECORD:].mean(1) > 0):.0%} of them earned money after 1 July 2021")
    print(f"HIRED TEAMS: {result:+.1%} after costs and fees, Sharpe {sharpe(daily):+.2f}, worst drop {worst_drop(money):.1%}, double costs {twice:+.1%}, without its best month {without:+.1%}")
    print("    years: " + ", ".join(f"{y} {v:+.1%}" for y, v in years.items()))
    print(f"    teams hired at random: middle {np.median(luck):+.1%}, best 1% above {np.quantile(luck, 1 - MOST_LUCKY):+.1%}, as good {np.mean(luck >= result):.1%}")
    print("    first in the newest team: " + "; ".join(describe(n, names) for n in teams[-1][1][:5]))
    marks = {"every year": min(v for y, v in years.items() if y != "2025") > 0, "sharpe": sharpe(daily) >= LEAST_SHARPE, "worst drop": worst_drop(money) <= WORST_DROP,
             "double costs": twice > 0, "without best month": without > 0, "not luck": np.mean(luck >= result) <= MOST_LUCKY}
    print("STAGE 1:", "MET, now the skeptic" if all(marks.values()) else "FAIL, the idea ends here", {k: bool(v) for k, v in marks.items()})


if __name__ == "__main__":
    main()
