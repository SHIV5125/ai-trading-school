"""The calm trader: US shares, government bonds and gold together, about the profit of shares with half the losses.

Run from backend: python -W ignore -m research.calm --data | --check | (nothing: stage 1) | --exam        plan and marks: docs/findings.md, "the calm trader"
"""
import csv
import io
import sys
import zipfile
from pathlib import Path

import numba
import numpy as np

from research.company_groups import drop, table

FOLDER = Path(__file__).parents[2] / "data" / "calm"
NEW_PRICES = FOLDER.parent / "shares_us" / "raw_new.npz"
STAGES = [(197501, 199912), (200001, 202610)]
COST, FEE = 0.001, 0.002  # of everything traded; a year for holding funds
CALM, LINE = 36, 10  # months for the swing, month ends for the average
LEAVERS = 2000


def month_ends(days: list[str], values: list[float]) -> dict[int, float]:
    """The last known value of every month. Days as 2014-05-30."""
    out = {}
    for d, v in sorted(zip(days, values)):
        if v == v and v > 0:
            out[int(d[:4]) * 100 + int(d[5:7])] = v
    return out


def number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return float("nan")


def column(file: str, name: str, value: str, inside: str = "") -> dict[int, float]:
    if inside:
        with zipfile.ZipFile(FOLDER / file) as z:
            text = z.read(inside).decode("utf-8", "replace")
    else:
        text = (FOLDER / file).read_text(encoding="utf-8")
    rows = list(csv.DictReader(io.StringIO(text)))
    return month_ends([r[name] for r in rows], [number(r[value]) for r in rows])


def fund(symbol: str) -> dict[int, float]:
    """Month ends of a fund's worth with all payments put back in, from the newest price list."""
    with np.load(NEW_PRICES) as z:
        k = z["Symbol__names"].tolist().index(symbol)
        at = np.flatnonzero(z["Symbol"] == k)
        days, close, split, paid = (z[n][at] for n in ("TradeDate", "Close", "SplitRatio", "Dividend"))
    worth = np.cumprod(np.append(1.0, (close[1:] * split[1:] + paid[1:]) / close[:-1]))
    return month_ends([str(d) for d in days.astype("datetime64[D]")], worth.tolist())


def bond(before: float, now: float) -> float:
    """A month with a new 10-year bond: bought at 100 with interest `before`, sold a month later when the market wants `now` (both as 0.05 for 5%)."""
    half, left = before / 2, 10 - 1 / 12
    payments = np.arange(20)  # every half year, the next one in five months
    times = left - payments / 2
    return float((half * (1 + now / 2) ** (-2 * times)).sum() + (1 + now / 2) ** (-2 * left)) - 1


def load() -> dict:
    """Months, and the results of shares, bonds and gold and of cash."""
    names, rows = table("F-F_Research_Data_Factors")
    months = np.array([m for m in rows if 196901 <= m <= STAGES[1][1]])
    cash = np.array([rows[m][names.index("RF")] for m in months])
    shares = np.array([rows[m][names.index("Mkt-RF")] for m in months]) + cash
    rate, old, late, last = column("DGS10.csv", "observation_date", "DGS10"), column("lbronchal.zip", "date", "price", "gold_price.csv"), \
        column("lsind18.zip", "Date", "Gold PM Fix", "londonfixes-current-clean_1990_.csv"), fund("GLD")
    previous = [m - 1 if m % 100 > 1 else m - 89 for m in months.tolist()]
    bonds = np.array([bond(rate[b] / 100, rate[m] / 100) for b, m in zip(previous, months.tolist())])
    gold = np.empty(len(months))
    for k, (b, m) in enumerate(zip(previous, months.tolist())):
        source = old if m < 202104 else late if m <= 202408 else last  # the newer copy lacks a few month ends
        gold[k] = source[m] / source[b] - 1
    return {"months": months, "cash": cash, "results": np.stack([shares, bonds, gold]), "gold": (old, late, last), "bonds": bonds}


def weights(results: np.ndarray, leave: bool) -> tuple[np.ndarray, np.ndarray]:
    """What part of the money each thing gets in every month, from the months before only, and whether it is held at all (1) or left for cash (0)."""
    n, months = results.shape
    part, stay = np.zeros((n, months)), np.ones((n, months))
    worth = np.cumprod(1 + results, axis=1)
    for t in range(CALM, months):
        calm = 1 / results[:, t - CALM : t].std(axis=1, ddof=1)
        part[:, t] = calm / calm.sum()
        if leave:
            stay[:, t] = worth[:, t - 1] >= worth[:, t - LINE : t].mean(axis=1)
    return part, stay


@numba.njit(cache=True)
def follow(results: np.ndarray, cash: np.ndarray, want: np.ndarray, cost: float) -> np.ndarray:
    """Monthly results after costs. `want`: part of the money in each thing, the rest is cash."""
    n, months = results.shape
    out, have = np.empty(months), np.zeros(n)
    for t in range(months):
        traded = np.abs(want[:, t] - have).sum()
        held = want[:, t].sum()
        out[t] = (want[:, t] * results[:, t]).sum() + (1 - held) * cash[t] - held * FEE / 12 - cost * traded
        have = want[:, t] * (1 + results[:, t]) / (1 + out[t])
    return out


def sharpe(r: np.ndarray, cash: np.ndarray) -> float:
    return float((r - cash).mean() / (r - cash).std(ddof=1) * 12**0.5)


def growth(r: np.ndarray) -> float:
    return float(np.expm1(np.log1p(r).mean() * 12))


def random_leavers(d: dict, keep: np.ndarray, part: np.ndarray, stay: np.ndarray, luck, many: int) -> np.ndarray:
    """Sharpe of traders who leave as often and as long as ours, but at other times: each thing's absences are moved by a random number of months."""
    out, length = np.empty(many), int(keep.sum())
    p, s, results, cash = part[:, keep], stay[:, keep], d["results"][:, keep], d["cash"][keep]
    for k in range(many):
        moved = np.stack([np.roll(row, luck.integers(12, length - 12)) for row in s])
        out[k] = sharpe(follow(results, cash, p * moved, COST), cash)
    return out


def judge(d: dict, which: int, leave: bool, luck, many: int = LEAVERS) -> tuple[dict, str]:
    keep = (d["months"] >= STAGES[which][0]) & (d["months"] <= STAGES[which][1])
    cash, shares = d["cash"][keep], d["results"][0][keep]
    part, stay = weights(d["results"], leave)
    run = lambda want, cost: follow(d["results"][:, keep], cash, want[:, keep], cost)
    mine, double = run(part * stay, COST), run(part * stay, 2 * COST)
    good = lambda r: {"half the drop": drop(r) <= drop(shares) / 2, "calmer profit": sharpe(r, cash) >= sharpe(shares, cash) + 0.2,
                      "more than cash": growth(r) >= growth(cash) + 0.03, "near shares": growth(r) >= growth(shares) - 0.02}
    marks = good(mine) | {"double costs": all(good(double).values())}
    text = (f"{growth(mine):+.1%} a year (shares {growth(shares):+.1%}, cash {growth(cash):+.1%}), worst drop {drop(mine):.0%} (shares {drop(shares):.0%}), "
            f"Sharpe {sharpe(mine, cash):.2f} (shares {sharpe(shares, cash):.2f}), worst year {min(np.prod(1 + mine[k : k + 12]) - 1 for k in range(0, len(mine) - 11, 12)):+.0%}")
    if leave:
        better = float(np.mean(random_leavers(d, keep, part, stay, luck, many) >= sharpe(mine, cash)))
        plain = drop(run(part, COST))
        marks |= {"smaller drop than A": drop(mine) < plain, "not luck": better <= 0.05}
        text += f", {better:.1%} of random leavers as good, away {1 - stay[:, keep].mean():.0%} of the time"
    return marks, text


def main(option: str) -> None:
    if option not in ("", "--exam", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    d = load()
    luck = np.random.default_rng(1)
    if option == "--data":  # do the sources agree with each other?
        old, late, last = d["gold"]
        both = [m for m in old if m in late]
        print(f"gold, two copies: {len(both)} months, largest difference {max(abs(old[m] / late[m] - 1) for m in both):.2%}")
        months = [m for m in sorted(last) if m in late][1:]
        print("gold price against the fund GLD, months that both have:", [f"{late[m] / late[b] - 1:+.1%} {last[m] / last[b] - 1:+.1%}" for b, m in zip(months, months[1:])][-5:])
        tlt = fund("TLT")
        at = {m: k for k, m in enumerate(d["months"].tolist())}
        pairs = np.array([(d["bonds"][at[m]], tlt[m] / tlt[b] - 1) for b, m in zip(sorted(tlt), sorted(tlt)[1:]) if m in at])
        print(f"bonds worked out from the yield against the fund TLT (20 years and more, so it swings about twice as much): {len(pairs)} months, move alike {np.corrcoef(pairs.T)[0, 1]:.3f}, swing {pairs[:, 0].std():.2%} and {pairs[:, 1].std():.2%} a month")
        print("missing:", int((~np.isfinite(d["results"])).sum()), "| months", d["months"][0], "to", d["months"][-1])
    elif option == "--check":  # months of stage 1 in random order: nothing trends any more, so leaving must not look clever
        keep = d["months"] <= STAGES[0][1]
        passed = []
        for _ in range(100):
            order = luck.permutation(int(keep.sum()))
            w = {"months": d["months"][keep], "cash": d["cash"][keep], "results": d["results"][:, keep][:, order]}
            passed.append(judge(w, 0, True, luck, 200)[0]["not luck"])
        print(f"without trends, 'not luck' passed {np.mean(passed):.0%} (should be about 5%)")
    else:
        for name, leave in (("A, spread", False), ("B, spread and leave", True)):
            for which in (0, 1) if option == "--exam" else (0,):
                marks, text = judge(d, which, leave, luck)
                print(f"{'EXAM ' if which else ''}{name}, {STAGES[which][0]} to {STAGES[which][1]}: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")
                if not leave:
                    keep = (d["months"] >= STAGES[which][0]) & (d["months"] <= STAGES[which][1])
                    r, cash = follow(d["results"][:, keep], d["cash"][keep], np.full((3, int(keep.sum())), 1 / 3), COST), d["cash"][keep]
                    print(f"  for comparison, always a third in each: {growth(r):+.1%} a year, worst drop {drop(r):.0%}, Sharpe {sharpe(r, cash):.2f}")
                if not all(marks.values()):
                    break


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
