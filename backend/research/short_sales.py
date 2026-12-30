"""Do shares that many people bet against do worse afterwards, and the ones hardly anybody bets against better?
Plan and marks: docs/findings.md, "Short sales of US shares". Data: research/short_sales_data.py. Prices, look-alikes and blind lists: research/insiders.py, checked there.

Run from backend: python -W ignore -m research.short_sales --data | --check | (nothing: stage 1)
"""
import sys

import numpy as np

from research.insiders import COST, HOLD, LAST_DAY, blind, follow, groups, t_value, world
from research.short_sales_data import FOLDER

LOOK, KNOWN = 21, 15  # trading days looked back, and at least so many with a report
BORROW = 0.02 * HOLD / 252  # 2% a year for lent shares
OTHER_BEFORE = {"JCI": "2016-09-06", "TIVO": "2016-09-08", "AGN": "2015-06-15", "TAL": "2016-10-03"}  # until then the short name belonged to another company


def plain(name: str) -> str:
    """The same share is written BRK.B, BRK/B, BRK-B or BRK_B. A small letter means another kind of share (BACpI) or a warrant: no name."""
    return "" if name != name.upper() else name.replace(".", "").replace("/", "").replace("-", "").replace("_", "").replace(" ", "")


def shares_sold(m: dict) -> tuple[np.ndarray, np.ndarray]:
    """Sold short and traded in all, company x day."""
    row = {}
    for k, n in enumerate(m["names"]):
        row.setdefault(plain(n), k)
    short, total = (np.full((len(m["names"]), len(m["days"])), np.nan, np.float32) for _ in range(2))
    for t, day in enumerate(m["days"]):
        file = FOLDER / f"{day}.npz"
        if not file.exists():
            continue
        with np.load(file) as z:
            found = [(row[p], i) for i, n in enumerate(z["names"].tolist()) if (p := plain(n)) in row and str(day) >= OTHER_BEFORE.get(p, "")]
            if found:
                k, i = np.array(found).T
                short[k, t], total[k, t] = z["short"][i], z["total"][i]
    return short, total


def bets(short: np.ndarray, total: np.ndarray, t: int) -> np.ndarray:
    """Part of the trading that was sold short in the 21 days before day t. Day t itself is not used: its file comes out in the evening."""
    a, b = short[:, t - LOOK : t], total[:, t - LOOK : t]
    ok = np.isfinite(a) & (b > 0)
    part = np.where(ok, a, 0).sum(1) / np.maximum(np.where(ok, b, 0).sum(1), 1)
    return np.where(ok.sum(1) >= KNOWN, part, np.nan)


def lists(m: dict, short: np.ndarray, total: np.ndarray, end: int) -> tuple[list, list]:
    """For every renewal the fifth with the fewest and the fifth with the most bets, taken out of every look-alike group (size and last year's result), so that neither decides."""
    few, many = [], []
    for t in range(max(m["first"], LOOK), end, HOLD):
        part, group = bets(short, total, t), groups(m, t)
        low, high = [], []
        for g in range(25):
            who = np.flatnonzero((group == g) & np.isfinite(part))
            who = who[np.argsort(part[who], kind="stable")]
            n = len(who) // 5
            low += who[:n].tolist()
            high += who[len(who) - n :].tolist()
        few.append((t, np.array(sorted(low), dtype=np.int64)))
        many.append((t, np.array(sorted(high), dtype=np.int64)))
    return few, many


def gains(few: dict, many: dict, cost: float = COST) -> dict[str, np.ndarray]:
    """Per period, after costs: A, only buying, ahead of the average company. B, buying the one side and betting against the other."""
    low = few["mine"] - cost * few["traded"]
    return {"A, buying the fifth with the fewest bets": low - few["all"], "B, and betting against the fifth with the most": low - (many["mine"] + cost * many["traded"]) - BORROW}


def judge(lead: np.ndarray, luck: np.ndarray, double: np.ndarray) -> tuple[dict[str, bool], str]:
    half, year = len(lead) // 2, 252 / HOLD
    marks = {"t": t_value(lead) > 3, "3% a year": lead.mean() * year >= 0.03, "halves": min(lead[:half].mean(), lead[half:].mean()) > 0, "double costs": double.mean() > 0, "not luck": float(np.mean(luck >= lead.mean())) <= 0.01}
    return marks, (f"{len(lead)} periods, {lead.mean() * year:+.1%} a year after costs (t {t_value(lead):+.2f}), halves {lead[:half].mean() * year:+.1%} {lead[half:].mean() * year:+.1%}, "
                   f"with double costs {double.mean() * year:+.1%}, blind lists middle {np.median(luck) * year:+.1%}, as good {np.mean(luck >= lead.mean()):.1%}")


def main(option: str) -> None:
    if option not in ("", "--data", "--check"):
        raise SystemExit(f"unknown option {option}")
    m = world(0, bosses=False)
    short, total = shares_sold(m)
    few, many = lists(m, short, total, int(np.searchsorted(m["days"], LAST_DAY, side="right")) - HOLD)
    if option == "--data":  # counts only
        t = [t for t, _ in few]
        print(len(t), "periods", m["days"][t[0]], "to", m["days"][t[-1]], "| companies that can be bought", [int(m["usable"][:, x].sum()) for x in t[::8]], "| with reports", [int((np.isfinite(bets(short, total, x)) & m["usable"][:, x]).sum()) for x in t[::8]])
        print("in each list", [len(w) for _, w in few[::8]], "| part sold short, tenths", [np.round(np.nanquantile(bets(short, total, x)[m["usable"][:, x]], [0.1, 0.5, 0.9]), 2).tolist() for x in t[::8]])
        print("days without a file", [str(d) for d in m["days"][m["first"] - LOOK : t[-1]] if not (FOLDER / f"{d}.npz").exists()], "| stays in the list of the next period", f"{np.mean([len(np.intersect1d(a, b)) / len(a) for (_, a), (_, b) in zip(many, many[1:])]):.0%}")
        print("traded value that the reports cover, middle", f"{np.nanmedian(np.nansum(total[:, t[0]:t[-1]] * m['close'][:, t[0]:t[-1]], 1)[m['usable'][:, t[5]]] / (m['money'][m['usable'][:, t[5]], t[5]] * (t[-1] - t[0]))):.0%}")
        return
    luck = np.random.default_rng(5)
    doubles = [(follow(m, blind(m, few, luck)), follow(m, blind(m, many, luck))) for _ in range(300 if option else 1000)]
    chance = [gains(a, b) for a, b in doubles]
    if option == "--check":  # blind lists with a planted lead of the few (and as much less for the many), and the real lists' larger swings
        real = gains(follow(m, few), follow(m, many))
        for name in real:
            all_ = np.array([c[name].mean() for c in chance])
            more = max(real[name].std(ddof=1) ** 2 - np.mean([c[name].std(ddof=1) ** 2 for c in chance]), 0) ** 0.5
            for skill in (0, 0.004, 0.008, 0.012, 0.016):
                ok = [all(judge(c[name] - all_.mean() + skill + luck.normal(0, more, len(few)), all_ - 1, c[name] - all_.mean() + skill)[0].values()) for c in chance]
                print(f"{name}: planted {skill * 12:.0%} a year after costs, passed {np.mean(ok):.0%} (spread of a period {real[name].std(ddof=1):.1%})")
        return
    mine, theirs = follow(m, few), follow(m, many)
    real, double = gains(mine, theirs), gains(mine, theirs, 2 * COST)
    for name, lead in real.items():
        marks, text = judge(lead, np.array([c[name].mean() for c in chance]), double[name])
        print(f"{name}: {text}\n  {'PASS' if all(marks.values()) else 'FAIL'} { {k: bool(v) for k, v in marks.items()} }")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
