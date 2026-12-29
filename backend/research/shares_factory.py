"""The factory of traders on company shares, with slow trades. Rules in docs/findings.md ("The factory on company shares, slow trades").

Run from backend: python -m research.shares_factory --check    only made-up signals
                  python -m research.shares_factory            stage 1, up to 30 June 2023
Needs data/shares_nse/raw.npz. Everything after STOP is the sealed exam: it is thrown away while loading.

Day t always means: decided at the close of trading day t, traded at the open of day t + 1, paid until the open of day t + 2.
"""
import re
import sys
import time
from pathlib import Path
from typing import NamedTuple

import numba
import numpy as np

from research.big_learner import before, ranks, window
from research.both_sides import worst_drop
from research.factory import ALIKE, TEAM, World as MadeUp, follow, hire, made_up, recipes

FILE = Path(__file__).parents[2] / "data" / "shares_nse" / "raw.npz"
RECORD, HIRE, STOP = (np.datetime64(d, "D") for d in ("2018-07-01", "2019-07-01", "2023-07-01"))
COST, HOLDS, PICKS, LEAST, HIRE_EVERY = 0.0025, (21, 63, 126), 20, 100, 63
YEAR_OF_DAYS, LEAST_RUPEES, BIG_RUPEES, LEAST_PRICE, FALL = 252, 5e7, 5e8, 20, 0.795
DEMERGER = 11  # shares are not traded for 10 days when a company is divided, and come back on the 11th
HIDDEN_SPLITS = {"TIDEWATER": 1 / 5, "EXCEL": 1 / 3, "XPROINDIA": 2 / 3, "SSWL": 1 / 2}  # inside a hole, confirmed or remembered by hand
LEAST_SHARPE, MOST_LUCKY, RANDOM_TEAMS = 0.7, 0.01, 500
FUNDS = re.compile(
    r"BEES$|ETF(?!REIGHT)|IWIN$|^ICICI(?!BANK$|GI$|PRULI$)|^HDFC(?!$|BANK$|LIFE$|AMC$)|^KOTAK(?!BANK$)|^AXIS(?!BANK$|CADES$)|^ABSL(?!AMC$)|^UTI(?!AMC$)|^SETF"
    r"|^MO(M\d+|MENTUM|MOMENTUM|HEALTH|LOWVOL|QUALITY|VALUE|GSEC)$|^MON(100|Q50)$|^M(50|100)$|^N100$|^BSL(NIFTY|GOLD|SEN)|^LICN|SDL2\d|^GILT\d|^GOLDSHARE$|^IDBIGOLD$"
    r"|^IVZIN|^QGOLDHALF$|^QNIFTY$|^MAFANG$|^MAHKTECH$|^MASILVER$|^MASPTOP50$|^MAN(XT50|V30F)$|^REL(DIVOPP|CONS|CNX100|NV20)$|^IDFNIFTYET$|^IPRU\d|NIFTY|^AXSENSEX$"
    r"|^NPBET$|^PSUBANKICI$|^SILVER$|^TECH$|^HEALTHY$|^LIQUID")
GONE, OPEN, LOCKED = 0, 1, 2


class Shares(NamedTuple):
    """Prices, (companies, days). `open`, `high`, `low` and `close` are corrected for splits, `price` is what was really paid."""
    names: np.ndarray
    days: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    price: np.ndarray
    rupees: np.ndarray


class Market(NamedTuple):
    """What the traders need, (days, companies), from the first day of the records on."""
    use: np.ndarray
    big: np.ndarray
    state: np.ndarray  # at the next open: gone, open for trading, or locked at one price
    gain: np.ndarray  # change from the next open to the one after


def join_new_names(names: np.ndarray, values: dict[str, np.ndarray]) -> int:
    """A name that begins on the day after another one ended, at nearly the same price and with similar trading, is the same company."""
    close, known = values["Close"], np.isfinite(values["Close"])
    first, last = known.argmax(1), known.shape[1] - 1 - known[:, ::-1].argmax(1)
    rupees = lambda k, a, b: np.nanmean(close[k, a:b] * values["Volume"][k, a:b])
    pairs, joined = [], 0
    for old in np.flatnonzero(last < known.shape[1] - 1):
        for new in np.flatnonzero(first == last[old] + 1):
            apart = abs(np.log(values["Open"][new, first[new]] / close[old, last[old]]))
            trading = abs(np.log(rupees(new, first[new], first[new] + 10) / rupees(old, max(0, last[old] - 9), last[old] + 1)))
            if apart < np.log(1.1) and trading < np.log(5):
                pairs.append((apart, old, new))
    taken = set()
    chosen = [(last[old], old, new) for apart, old, new in sorted(pairs) if not {(old, "old"), (new, "new")} & taken and not taken.update({(old, "old"), (new, "new")})]
    for _, old, new in sorted(chosen):
        for table in values.values():
            table[new] = np.where(np.isfinite(table[new]), table[new], table[old])
            table[old] = np.nan
        joined += 1
    return joined


def holes(names: np.ndarray, values: dict[str, np.ndarray]) -> np.ndarray:
    """Fills days without trading in the middle of a history with one single price, so that nobody can trade on them. Returns what splits do to the price of each night."""
    opens, close = values["Open"], values["Close"]
    split = np.ones(close.shape)
    for k in range(len(close)):
        at = np.flatnonzero(np.isfinite(close[k]))
        for a, b in zip(at, at[1:]):
            night = opens[k, b] / close[k, a]
            if (b - a == 1 and night < FALL) or b - a == DEMERGER:
                split[k, b] = night
            elif b - a > 5 and names[k] in HIDDEN_SPLITS and night < 0.8:
                split[k, b] = HIDDEN_SPLITS[names[k]]
            if b - a > 1:
                for n in ("Open", "High", "Low", "Close"):
                    values[n][k, a + 1 : b] = close[k, a]
                values["Volume"][k, a + 1 : b] = 0
    return split


def load(stop: np.datetime64 = STOP) -> Shares:
    data = np.load(FILE, allow_pickle=False)
    day = data["TradeDate"].astype("datetime64[D]")
    names = data["Symbol__names"]
    keep = (day < stop) & ~np.array([bool(FUNDS.search(n)) for n in names])[data["Symbol"]]
    company, k = np.unique(data["Symbol"][keep], return_inverse=True)
    days, t = np.unique(day[keep], return_inverse=True)
    values = {n: np.full((len(company), len(days)), np.nan) for n in ("Open", "High", "Low", "Close", "Volume")}
    for n, table in values.items():
        table[k, t] = data[n][keep]
    join_new_names(names[company], values)
    by = np.cumprod(holes(names[company], values), axis=1)
    return Shares(names[company], days, *(values[n] / by for n in ("Open", "High", "Low", "Close")), values["Close"], values["Volume"] * values["Close"])


def usable(s: Shares) -> tuple[np.ndarray, np.ndarray]:
    traded = np.nan_to_num(window(s.rupees, 63, np.mean))
    ok = np.isfinite(window(s.close, YEAR_OF_DAYS, np.max)) & (traded > LEAST_RUPEES) & (np.nan_to_num(s.price) > LEAST_PRICE)
    return ok, ok & (traded > BIG_RUPEES)


def signals(s: Shares, use: np.ndarray) -> dict[str, np.ndarray]:
    """31 numbers per company and day, all known at the close of that day."""
    close, mean, high = np.log(s.close), lambda v, n: window(v, n, np.mean), lambda n: window(s.high, n, np.max)
    change = close - before(close, 1)
    night = np.log(s.open) - before(close, 1)
    yesterday = np.concatenate([np.zeros((len(use), 1), bool), use[:, :-1]], axis=1) & np.isfinite(change)
    market = np.broadcast_to(np.where(yesterday, change, 0).sum(0) / np.maximum(yesterday.sum(0), 1), change.shape)
    beta = (mean(change * market, 126) - mean(change, 126) * mean(market, 126)) / window(market, 126, np.var)
    out = {f"change {n}": close - before(close, n) for n in (1, 5, 10, 21, 63, 126, 252)}
    out["year before the last month"] = before(close, 21) - before(close, 252)
    out |= {f"from high {n}": close - np.log(high(n)) for n in (63, 252)}
    out |= {f"from low {n}": close - np.log(window(s.low, n, np.min)) for n in (63, 252)}
    out |= {f"swings {n}": window(change, n, np.std) for n in (21, 63, 252)}
    out |= {"best day": window(change, 21, np.max), "worst day": window(change, 21, np.min), "range": mean(np.log(s.high / s.low), 21)}
    out["rupees"] = mean(s.rupees, 63)
    out["rupees, week against quarter"] = mean(s.rupees, 5) / mean(s.rupees, 63)
    out["rupees, month against year"] = mean(s.rupees, 21) / mean(s.rupees, 252)
    out["moves per rupee"] = mean(np.abs(change), 63) / mean(s.rupees, 63)
    out["price"] = s.price
    out["link with the market"] = beta * window(market, 126, np.std) / window(change, 126, np.std)
    out |= {f"beyond the market {n}": close - before(close, n) - beta * window(market, n, np.sum) for n in (21, 126)}
    out["rising days"] = mean((change > 0) + 0 * change, 63)
    centre = change - mean(change, 126)
    out["lopsided"] = mean(centre**3, 126) / mean(centre**2, 126) ** 1.5
    out["change by trading"] = mean(change * s.rupees, 10) / mean(s.rupees, 63)
    out |= {f"nights {n}": window(night, n, np.sum) for n in (21, 63)}
    return out


def build(s: Shares, vanish: float = 0, at_close: bool = False) -> tuple[Market, np.ndarray, list[str], np.ndarray]:
    """`vanish`: what a holder loses when a company disappears. `at_close`: trade at the close of the next day instead of its open."""
    use, big = usable(s)
    companies = np.flatnonzero(use.any(1))
    start = int(np.searchsorted(s.days, RECORD))
    cut = lambda v: v[companies, start : len(s.days) - 2].T.copy()
    after = lambda v, n: np.concatenate([v[:, n:], np.full((len(v), n), np.nan)], axis=1)
    bought, last, sold = after(s.open, 1), after(s.close, 1), after(s.open, 2)
    if at_close:
        bought, sold = last, after(s.close, 2)
    gain = np.where(np.isfinite(sold), sold, last * (1 - vanish)) / bought - 1
    state = np.where(~np.isfinite(gain), GONE, np.where(after(s.high, 1) > after(s.low, 1), OPEN, LOCKED))
    table, names = [], []
    for name, values in signals(s, use).items():
        names.append(name)
        table.append(cut(ranks(values, use)).astype(np.float32))
    return Market(cut(use), cut(big), cut(state), cut(np.nan_to_num(gain))), np.stack(table), names, s.days[start : len(s.days) - 2]


@numba.njit(parallel=True, cache=True)
def run_all(table, use, big, state, gain, recipe, holds, least, picks) -> tuple[np.ndarray, np.ndarray]:
    """Profit before costs, and money traded, of every trader on every day. Order: recipe, all or big, holding time, highest or lowest."""
    days, many = use.shape
    each = 2 * len(holds) * 2
    profit, traded = np.zeros((len(recipe) * each, days), np.float32), np.zeros((len(recipe) * each, days), np.float32)
    for job in numba.prange(len(recipe) * 2):
        a, b, sign = recipe[job // 2]
        allowed = use if job % 2 == 0 else big
        chosen = np.full((2, days, picks), -1)
        rows, score = np.zeros(many, np.int64), np.zeros(many)
        for t in range(days):
            n = 0
            for k in range(many):
                if allowed[t, k]:
                    rows[n], score[n] = k, table[a, t, k] + sign * table[b, t, k]
                    n += 1
            if n >= least:
                order = np.argsort(score[:n], kind="mergesort")
                for p in range(picks):
                    chosen[0, t, p], chosen[1, t, p] = rows[order[n - 1 - p]], rows[order[p]]
        for h in range(len(holds)):
            for way in range(2):
                hold, row = holds[h], (job * len(holds) + h) * 2 + way
                wish, had, want = np.zeros(many), np.zeros(many), np.zeros(many)
                for t in range(days):
                    for p in range(picks):
                        if chosen[way, t, p] >= 0:
                            wish[chosen[way, t, p]] += 1
                        if t >= hold and chosen[way, t - hold, p] >= 0:
                            wish[chosen[way, t - hold, p]] -= 1
                    stuck = free = 0.0
                    for k in range(many):
                        want[k] = had[k] if state[t, k] == LOCKED else wish[k] / (picks * hold) if state[t, k] == OPEN else 0.0
                        if state[t, k] == LOCKED:
                            stuck += want[k]
                        else:
                            free += want[k]
                    smaller = min(1.0, (1 - stuck) / free) if free > 0 else 1.0
                    won = 0.0
                    for k in range(many):
                        if state[t, k] != LOCKED:
                            want[k] *= smaller
                        if want[k] != 0.0 or had[k] != 0.0:
                            traded[row, t] += abs(want[k] - had[k])
                            won += want[k] * gain[t, k]
                    profit[row, t] = won
                    for k in range(many):
                        had[k] = want[k] * (1 + gain[t, k]) / (1 + won)
    return profit, traded


def knows_a_little(m: Market, strength: float) -> np.ndarray:
    """A made-up signal that changes slowly and has about this rank correlation with the next 63 days."""
    rng, (days, many) = np.random.default_rng(21), m.use.shape
    noise, keep = rng.normal(size=(days, many)), 0.97
    for t in range(1, days):
        noise[t] = keep * noise[t - 1] + np.sqrt(1 - keep**2) * noise[t]
    log = np.r_[np.zeros((1, many)), np.cumsum(np.log1p(m.gain), axis=0), np.zeros((62, many))]
    log[days + 1 :] = log[days]
    return ranks((noise + strength * np.sqrt(12) * ranks((log[63:] - log[:days]).T, m.use.T).T).T, m.use.T).T.astype(np.float32)


def average(m: Market) -> np.ndarray:
    """The hard opponent: every usable company in equal parts, every day, without any costs."""
    rows = m.use & (m.state == OPEN)
    return np.where(rows, m.gain, 0).sum(1) / np.maximum(rows.sum(1), 1)


def hire_days(days: np.ndarray) -> range:
    return range(int(np.searchsorted(days, HIRE)), len(days), HIRE_EVERY)


def yearly_sharpe(daily: np.ndarray) -> float:
    return float(daily.mean() / daily.std(ddof=1) * np.sqrt(YEAR_OF_DAYS)) if daily.std() else 0.0


def total(daily: np.ndarray) -> float:
    return float(np.prod(1 + daily) - 1)


def ahead(team: np.ndarray, market: np.ndarray, names: np.ndarray) -> dict[str, float]:
    """How far the team is ahead of the average in each period, as a ratio of the money."""
    return {str(n): (1 + total(team[names == n])) / (1 + total(market[names == n])) - 1 for n in np.unique(names)}


def work(m: Market, table: np.ndarray, days: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, list]:
    """Builds all traders and hires by their lead. Returns results at normal and at double costs, the average, and the teams."""
    profit, traded = run_all(table, *m, recipes(len(table)), np.array(HOLDS), LEAST, PICKS)
    traded *= np.float32(COST)
    net, market = profit - traded, average(m)
    lead = net - market.astype(np.float32)
    return net, net - traded, market, [(day, *hire(lead, day)) for day in hire_days(days)]


def again(m: Market, table: np.ndarray, days: np.ndarray, teams: list) -> float:
    """How far the same teams are ahead of the average in another world, for example when vanished companies cost more."""
    kinds, numbers = recipes(len(table)), np.unique(np.concatenate([team for _, team, _ in teams]))
    size, net = 4 * len(HOLDS), np.zeros((len(kinds) * 4 * len(HOLDS), len(days)), np.float32)
    rows = np.unique(numbers // size)
    profit, traded = run_all(table, *m, kinds[rows], np.array(HOLDS), LEAST, PICKS)
    net[(rows[:, None] * size + np.arange(size)).ravel()] = profit - traded * np.float32(COST)
    first = teams[0][0]
    return (1 + total(follow(teams, net, COST))) / (1 + total(average(m)[first:])) - 1


def random_teams(net: np.ndarray, days: np.ndarray, rng: np.random.Generator) -> list:
    teams = []
    for day in hire_days(days):
        team = rng.choice(len(net), TEAM, replace=False)
        swing = np.maximum(net[team, : day - 1].std(1), 1e-6)
        teams.append((day, team, (1 / swing) / (1 / swing).sum()))
    return teams


def describe(number: int, names: list[str]) -> str:
    a, b, sign = recipes(len(names))[number // (4 * len(HOLDS))]
    rest = number % (4 * len(HOLDS))
    what = names[a] + (f" {'plus' if sign > 0 else 'minus'} {names[b]}" if sign else "")
    return f"{('highest', 'lowest')[rest % 2]} [{what}], {HOLDS[rest // 2 % len(HOLDS)]} days, {('all', 'big')[rest // (2 * len(HOLDS))]}"


def main() -> None:
    begin = time.time()
    shares = load()
    m, table, names, days = build(shares)
    first = hire_days(days)[0]
    print(f"{len(names)} signals, {len(days)} days from {days[0]} to {days[-1]}, {m.use[first:].sum(1).min()} to {m.use[first:].sum(1).max()} companies a day, "
          f"{m.big[first:].sum(1).min()} to {m.big[first:].sum(1).max()} big ones, {np.mean(m.state[m.use] == LOCKED):.2%} locked ({time.time() - begin:.0f} s)", flush=True)
    if "--check" in sys.argv:
        fake = MadeUp(m.use, m.big, m.state == OPEN, m.gain)
        table = made_up(fake, len(names), False)
        for strength in (0, 0.05, 0.1):
            if strength:
                table[0] = knows_a_little(m, strength)
            net, _, market, teams = work(m, table, days)
            daily = follow(teams, net, COST)
            using = np.mean([np.isin(recipes(len(names))[team // (4 * len(HOLDS))][:, :2], 0).any(1).mean() for _, team, _ in teams if len(team)] or [0])
            print(f"CHECK made-up signals, the first one with a skill of {strength}: Sharpe of the lead {yearly_sharpe(daily - market[first:]):+.2f}, ahead "
                  f"{(1 + total(daily)) / (1 + total(market[first:])) - 1:+.0%}, {using:.0%} of the hired use it ({time.time() - begin:.0f} s)", flush=True)
        return
    net, double, market, teams = work(m, table, days)
    daily, market, when = follow(teams, net, COST), market[first:], days[first:]
    years, months = ahead(daily, market, (when - np.timedelta64(181, "D")).astype("datetime64[Y]")), ahead(daily, market, when.astype("datetime64[M]"))
    lead = (1 + total(daily)) / (1 + total(market)) - 1
    twice = (1 + total(follow(teams, double, 2 * COST))) / (1 + total(market)) - 1
    without = (1 + lead) / (1 + max(months.values())) - 1
    rng = np.random.default_rng(3)
    luck = np.array([total(follow(random_teams(net, days, rng), net, COST)) for _ in range(RANDOM_TEAMS)])
    drops = [worst_drop(np.r_[1, np.cumprod(1 + d)]) for d in (daily, market)]
    as_good, score = float(np.mean(luck >= total(daily))), yearly_sharpe(daily - market)
    print(f"{len(net):,} traders, {np.mean([total(n) > total(market) for n in net[:, first:]]):.0%} of them beat the average after {when[0]}")
    print(f"HIRED TEAMS: {total(daily):+.1%} after costs, the average {total(market):+.1%} without costs, ahead {lead:+.1%}, Sharpe of the lead {score:+.2f}")
    print("    ahead in each year from July: " + ", ".join(f"{y} {v:+.1%}" for y, v in years.items()))
    print(f"    worst drop {drops[0]:.0%} against {drops[1]:.0%}, ahead with double costs {twice:+.1%}, without its best month {without:+.1%}")
    print(f"    teams hired at random: middle {np.median(luck):+.1%}, best 1% above {np.quantile(luck, 1 - MOST_LUCKY):+.1%}, as good {as_good:.1%}")
    vanished, at_close = (again(build(shares, *how)[0], table, days, teams) for how in ((0.5, False), (0, True)))
    print(f"    ahead when vanished companies lose half {vanished:+.1%}, when trading at the close {at_close:+.1%}")
    print("    first in the newest team: " + "; ".join(describe(n, names) for n in teams[-1][1][:5]))
    marks = {"ahead": lead > 0 and sum(v > 0 for v in years.values()) >= 3, "sharpe of the lead": score >= LEAST_SHARPE, "profit and drop": total(daily) > 0 and drops[0] <= drops[1],
             "double costs and best month": twice > 0 and without > 0, "not luck": as_good <= MOST_LUCKY,
             "vanished companies": vanished > 0, "trading at the close": at_close > 0}
    print("STAGE 1:", "MET, now the skeptic" if all(marks.values()) else "FAIL, the idea ends here", {k: bool(v) for k, v in marks.items()})


if __name__ == "__main__":
    main()
