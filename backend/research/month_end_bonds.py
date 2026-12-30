"""Government bonds in the last three trading days of a month (Hartley and Schwarz, 2019). Plan and marks: docs/findings.md, "Bonds at the end of the month".

    python research/month_end_bonds.py look | strength | result      (needs data/bonds, see docs/data.md)
"""
import csv
import sys
from datetime import date, datetime
from pathlib import Path

import numpy as np

DATA = Path(__file__).parents[2] / "data" / "bonds"
DAYS, COST, PUBLISHED = 3, 0.001, (2019, 12)  # 0.05% to buy and 0.05% to sell
ABROAD = ("japan", "uk", "germany")
US_UNTIL = date(1989, 12, 31)  # the paper itself looked at 1990 to 2018; US days from 2000 on are a sealed exam


def number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def rows(name: str):
    with open(DATA / name, encoding="utf-8-sig", errors="replace", newline="") as f:
        yield from csv.reader(f)


def yields(country: str) -> list[tuple[date, float]]:
    """Ten-year yield in percent, day by day."""
    found = {}
    if country == "japan":
        for r in [*rows("japan_all.csv"), *rows("japan_now.csv")]:
            if len(r) > 10 and r[0][:2] in ("19", "20") and (y := number(r[10])) is not None:
                found[date(*map(int, r[0].split("/")))] = y
    elif country == "uk":
        for r in rows("uk.csv"):
            if len(r) > 1 and (y := number(r[1])) is not None:
                found[datetime.strptime(r[0], "%d %b %Y").date()] = y
    elif country == "germany":
        for r in rows("germany.csv"):
            if len(r) > 1 and r[0][:2] in ("19", "20") and (y := number(r[1])) is not None:
                found[date.fromisoformat(r[0])] = y
    else:
        head = None
        for r in rows("us.csv"):
            if r and r[0] == "Date":
                head = r.index("SVENPY10")
            elif head and len(r) > head and (y := number(r[head])) is not None and date.fromisoformat(r[0]) <= US_UNTIL:
                found[date.fromisoformat(r[0])] = y
    return sorted(found.items())


def price(coupon: float, now: float) -> float:
    """A bond with ten years to go that pays `coupon` percent a year in two halves, when the market asks for `now` percent. 1 = what it cost at `coupon`."""
    c, y = coupon / 200, now / 200
    return 1 + (c - y) * (20 if abs(y) < 1e-9 else (1 - (1 + y) ** -20) / y)


def months(country: str) -> dict[tuple[int, int], tuple[float, float]]:
    """Per month: gain in the last three trading days, and the average of all other three-day stretches of that month. Before costs, above cash."""
    by_month: dict[tuple[int, int], list[float]] = {}
    for day, y in yields(country):
        by_month.setdefault((day.year, day.month), []).append(y)
    whole = sorted(by_month)[1:-1]  # the first and the last month are cut off
    out = {}
    for m in whole:
        y = by_month[m]
        if len(y) >= 15:
            gains = [price(y[i], y[i + DAYS]) - 1 for i in range(len(y) - DAYS)]
            out[m] = (gains[-1], float(np.mean(gains[:-DAYS])))  # stretches that touch the last three days are left out
    return out


def together(countries: tuple[str, ...]) -> tuple[list[tuple[int, int]], np.ndarray]:
    each = [months(c) for c in countries]
    names = sorted(set().union(*each))
    return names, np.array([np.mean([e[m] for e in each if m in e], axis=0) for m in names])


def t(x: np.ndarray) -> float:
    return float(x.mean() / (x.std(ddof=1) / len(x) ** 0.5))


def marks(names: list[tuple[int, int]], gain: np.ndarray, usual: np.ndarray) -> dict:
    late = np.array([m >= PUBLISHED for m in names])
    net = gain - COST
    return {"each month": net.mean(), "t": t(net), "before": net[~late].mean(), "since the paper": net[late].mean(), "better than other days t": t(gain - usual),
            "passed": bool(t(net) > 3 and net[~late].mean() > 0 and net[late].mean() > 0 and t(gain - usual) > 2)}


def strength(rounds: int = 2000) -> None:
    names, x = together(ABROAD)
    luck = np.random.default_rng(1)
    flat = x - x.mean(axis=0)
    for real in (0, 0.0005, 0.001, 0.0015, 0.002, 0.0025, 0.003):
        passed = 0
        for _ in range(rounds):
            starts = luck.integers(0, len(x) - 12, len(x) // 12 + 1)
            pick = np.concatenate([np.arange(s, s + 12) for s in starts])[:len(x)]
            passed += marks(names, flat[pick, 0] + real + COST, flat[pick, 1])["passed"]
        print(f"real gain after costs {real:.2%} a month: passes in {passed / rounds:.0%}")


def show(name: str, countries: tuple[str, ...]) -> None:
    names, x = together(countries)
    print(name, len(names), "months from", names[0], {k: round(v, 5) if isinstance(v, float) else v for k, v in marks(names, x[:, 0], x[:, 1]).items() if v == v})


if __name__ == "__main__":
    if sys.argv[1] == "look":
        for c in (*ABROAD, "us"):
            y = yields(c)
            gaps = max((b[0] - a[0]).days for a, b in zip(y, y[1:]))
            counts = [sum(1 for d, _ in y if (d.year, d.month) == m) for m in sorted({(d.year, d.month) for d, _ in y})[1:-1]]
            print(c, len(y), "days", y[0], y[-1], "longest gap", gaps, "days; trading days a month", min(counts), "to", max(counts))
    elif sys.argv[1] == "strength":
        strength()
    else:
        show("all three together", ABROAD)
        for c in ABROAD:
            show(c, (c,))
        names, x = together(("us",))
        print("us, until 1989, only for information", len(names), "months from", names[0], "each month after costs", round(float(x[:, 0].mean() - COST), 5), "t", round(t(x[:, 0] - COST), 2),
              "better than other days t", round(t(x[:, 0] - x[:, 1]), 2))
