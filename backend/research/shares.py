"""Can an AI beat the US share market after costs? The plan and pass mark are in docs/findings.md.

Run from backend: python -m research.shares            picking period only, chooses one model
                  python -m research.shares --check    is the measurement honest? useless and planted signals
                  python -m research.shares --exam NAME    one look at 2005 onward, only for the chosen model
"""
import argparse
import io
import json
import zipfile
from pathlib import Path

import httpx
import numpy as np

SITE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FOLDER = Path(__file__).parents[2] / "data" / "shares"
COST, HELD, SEEDS = 0.001, 10, 5  # per side; most industries at once; networks that vote together
PICKING, EXAM = 19900101, 20050101
RETRAIN = 60  # months


def table(name: str) -> tuple[np.ndarray, np.ndarray]:
    """First table of a file: (dates, returns as fractions). Missing values become NaN."""
    file = FOLDER / f"{name}.zip"
    if not file.exists():
        FOLDER.mkdir(parents=True, exist_ok=True)
        file.write_bytes(httpx.get(SITE + file.name, timeout=60, follow_redirects=True).raise_for_status().content)
    with zipfile.ZipFile(io.BytesIO(file.read_bytes())) as z:
        lines = z.read(z.namelist()[0]).decode("latin-1").splitlines()
    rows = []
    for line in lines:
        cells = line.split(",")
        if len(cells) > 1 and len(cells[0].strip()) == 8 and cells[0].strip().isdigit():
            rows.append([float(c) for c in cells])
        elif rows:
            break  # the second table (equal weights) starts here
    values = np.array(rows)
    returns = np.where(values[:, 1:] <= -99, np.nan, values[:, 1:] / 100)
    return values[:, 0].astype(int), returns


def load():
    dates, industries = table("49_Industry_Portfolios_daily_CSV")
    factor_dates, factors = table("F-F_Research_Data_Factors_daily_CSV")
    both, a, b = np.intersect1d(dates, factor_dates, return_indices=True)
    cash = factors[b, 3]
    return both, industries[a], factors[b, 0] + cash, cash


def build(dates, industries, market, cash):
    """Signals at each month's last close, and what followed. Trades happen one day after the signal."""
    month_end = np.flatnonzero(np.diff(dates // 100) != 0)
    month_end = month_end[month_end >= 260]
    prices = np.cumprod(1 + np.nan_to_num(industries), axis=0)
    total = np.cumprod(1 + market)
    signals, usable, target = [], [], []
    for n, i in enumerate(month_end):
        p, r = prices[i - 252:i + 1], industries[i - 251:i + 1]
        whole = np.isfinite(r).all(axis=0)
        past = lambda days: p[-1] / p[-1 - days] - 1  # noqa: B023, E731
        spread = lambda days: np.nan_to_num(r[-days:]).std(axis=0) + 1e-6  # noqa: B023, E731
        own = [past(5), past(21), past(63), past(126), past(252), p[-22] / p[0] - 1, p[-1] / p[-200:].mean(axis=0) - 1,
               p[-1] / p.max(axis=0) - 1, spread(21), spread(252), spread(21) / spread(252)]
        ranks = []
        for s in own:
            rank = np.full(len(whole), 0.0)
            rank[whole] = np.argsort(np.argsort(s[whole])) / max(1, whole.sum() - 1) - 0.5
            ranks.append(rank * 2)
        t = total[i - 252:i + 1]
        wild = market[i - 62:i + 1].std() + 1e-6
        shared = [(t[-1] / t[-22] - 1) / (wild * 21 ** 0.5), (t[-1] / t[0] - 1) / (wild * 252 ** 0.5),
                  (t[-1] / t[-200:].mean() - 1) / (wild * 10), np.log(wild / 0.01)]
        trend = [past(252) / (spread(252) * 252 ** 0.5), own[6] / (spread(63) * 10)]
        signals.append(np.clip(np.stack([*ranks, *trend, *(np.full(len(whole), s) for s in shared)], axis=1), -3, 3))
        usable.append(whole)
        if n + 1 < len(month_end):
            a, b = i + 2, min(month_end[n + 1] + 2, len(dates))
            grown = np.prod(1 + np.nan_to_num(industries[a:b]), axis=0) - np.prod(1 + cash[a:b])
            target.append(np.clip(grown / (spread(63) * 21 ** 0.5), -4, 4))
    return month_end, np.array(signals), np.array(usable), np.array(target)


def ridge(x, y, _):
    mean, wide = x.mean(axis=0), np.column_stack([x - x.mean(axis=0), np.ones(len(x))])
    weights = np.linalg.solve(wide.T @ wide + np.diag([len(x) * 0.02] * x.shape[1] + [0]), wide.T @ y)
    return lambda new: (new - mean) @ weights[:-1] + weights[-1]


def network(x, y, seed):
    """One hidden layer of 16, trained with Adam. A few vote together, because one alone depends on its start."""
    makers = []
    for number in range(SEEDS):
        random = np.random.default_rng(1000 * seed + number)
        layers = [random.normal(0, 0.1, (x.shape[1], 16)), np.zeros(16), random.normal(0, 0.1, 16), np.array(y.mean())]
        first, second, step = [np.zeros_like(w) for w in layers], [np.zeros_like(w) for w in layers], 0
        for _ in range(15):
            order = random.permutation(len(x))
            for k in range(0, len(x), 512):
                rows = order[k:k + 512]
                hidden = np.tanh(x[rows] @ layers[0] + layers[1])
                wrong = (hidden @ layers[2] + layers[3] - y[rows]) / len(rows)
                back = wrong[:, None] * layers[2] * (1 - hidden ** 2)
                slopes = [x[rows].T @ back + 1e-3 * layers[0], back.sum(axis=0), hidden.T @ wrong + 1e-3 * layers[2], wrong.sum()]
                step += 1
                for w, s, m, v in zip(range(4), slopes, range(4), range(4)):
                    first[m] = 0.9 * first[m] + 0.1 * s
                    second[v] = 0.999 * second[v] + 0.001 * s ** 2
                    layers[w] = layers[w] - 0.002 * first[m] / (1 - 0.9 ** step) / (np.sqrt(second[v] / (1 - 0.999 ** step)) + 1e-8)
        makers.append(layers)
    return lambda new: np.mean([np.tanh(new @ a + b) @ c + d for a, b, c, d in makers], axis=0)


def walk_forward(model, dates, month_end, signals, usable, target, start, end):
    """Opinion on every industry each month. Retrained every 5 years, only on months whose outcome was already known."""
    months = np.flatnonzero((dates[month_end] >= start) & (dates[month_end] < end))
    opinions = np.full(usable.shape, -np.inf)
    for part in range(0, len(months), RETRAIN):
        block = months[part:part + RETRAIN]
        seen = np.arange(block[0] - 1)  # the last month's outcome ends after this month's signal
        rows = usable[seen]
        think = model(signals[seen][rows], target[seen][rows], int(block[0]))
        for m in block:
            opinions[m, usable[m]] = think(signals[m][usable[m]])
    return months, opinions


def momentum(signals, usable):
    """The published idea without any AI: rising for a year, and above the 200-day average."""
    opinions = np.where(usable & (signals[:, :, 6 + 6] > 0), signals[:, :, 5] + 2, -np.inf)
    return opinions


def trade(opinions, months, month_end, industries, cash):
    """Daily returns after costs. Holds up to 10 industries with a good opinion, 10% each, the rest earns interest."""
    out, days, held, holding = [], [], np.zeros(industries.shape[1]), 0.0
    for m in months:
        a = month_end[m] + 2
        b = min((month_end[m + 1] if m + 1 < len(month_end) else len(industries) - 3) + 2, len(industries))
        best = np.argsort(-opinions[m])[:HELD]
        wanted = np.zeros(industries.shape[1])
        wanted[best[opinions[m][best] > 0]] = 1 / HELD
        fee, value, parts, spare = COST * np.abs(wanted - held).sum(), 1.0, wanted.copy(), 1 - wanted.sum()
        for d in range(a, b):
            parts, spare = parts * (1 + np.nan_to_num(industries[d])), spare * (1 + cash[d])
            new = parts.sum() + spare
            out.append(new / value * (1 - fee) - 1)
            days.append(d)
            value, fee = new, 0.0
        held = parts / value
        holding += wanted.sum()
    return np.array(days), np.array(out), holding / len(months)


def measure(mine, market, cash):
    years = len(mine) / 252
    yearly = lambda r: np.prod(1 + r) ** (1 / years) - 1  # noqa: E731
    sharpe = lambda r: (r - cash).mean() / (r - cash).std() * 252 ** 0.5  # noqa: E731
    line = lambda r: np.cumprod(1 + r)  # noqa: E731
    drop = lambda r: 1 - (line(r) / np.maximum.accumulate(line(r))).min()  # noqa: E731
    size = 21  # monthly blocks, so quiet and wild days do not fool the t value
    n = len(mine) // size
    m, k = ((v[: n * size] - cash[: n * size]).reshape(n, size).sum(axis=1) for v in (mine, market))
    x = np.column_stack([np.ones(n), k])
    beta = np.linalg.lstsq(x, m, rcond=None)[0]
    left = m - x @ beta
    error = (np.linalg.inv(x.T @ x)[0, 0] * left @ left / (n - 2)) ** 0.5
    return {"yearly": yearly(mine), "market": yearly(market), "sharpe": sharpe(mine), "market_sharpe": sharpe(market),
            "drop": drop(mine), "market_drop": drop(market), "extra": beta[0] * 12, "t": beta[0] / error, "beta": beta[1]}


def show(name, r):
    print(f"{name:12} {r['yearly']:+6.1%} a year (market {r['market']:+.1%}) | Sharpe {r['sharpe']:.2f} ({r['market_sharpe']:.2f}) | worst drop "
          f"{r['drop']:.0%} ({r['market_drop']:.0%}) | extra {r['extra']:+.1%} a year, t {r['t']:.2f}, beta {r['beta']:.2f}", flush=True)


MODELS = {"ridge": ridge, "network": network}


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--check", action="store_true")
    options.add_argument("--exam", choices=[*MODELS, "momentum"])
    chosen = options.parse_args()
    dates, industries, market, cash = load()
    print(f"{dates[0]} to {dates[-1]}, {industries.shape[1]} industries, {np.isfinite(industries).mean():.0%} filled", flush=True)
    month_end, signals, usable, target = build(dates, industries, market, cash)
    start, end = (EXAM, 99999999) if chosen.exam else (PICKING, EXAM)

    def result(opinions, months):
        days, mine, invested = trade(opinions, months, month_end, industries, cash)
        keep = dates[days] < end  # nothing of the exam may leak into the picking result
        return days[keep], mine[keep], invested

    def score(opinions, months):
        days, mine, _ = result(opinions, months)
        return measure(mine, market[days], cash[days])

    def of(name):
        if name == "momentum":
            return np.flatnonzero((dates[month_end] >= start) & (dates[month_end] < end)), momentum(signals, usable)
        return walk_forward(MODELS[name], dates, month_end, signals, usable, target, start, end)

    random = np.random.default_rng(0)
    if chosen.check:
        months, real = of("ridge")
        noise = [score(np.where(usable, random.normal(0.5, 1, usable.shape), -np.inf), months) for _ in range(200)]
        print("useless opinions: average t", round(np.mean([r["t"] for r in noise]), 2), "| t above 2:", np.mean([r["t"] > 2 for r in noise]),
              "| beats market yearly:", np.mean([r["yearly"] > r["market"] for r in noise]))
        for size in (0.03, 0.05, 0.1):
            found = []
            for _ in range(40):
                planted = random.normal(size=usable.shape)
                planted[:-1] = size * target[: len(planted) - 1] + (1 - size ** 2) ** 0.5 * planted[:-1]
                found.append(score(np.where(usable, planted + 0.5, -np.inf), months)["t"])
            print(f"planted link {size}: average t {np.mean(found):.2f}, above 2 in {np.mean(np.array(found) > 2):.0%}")
        return
    for name in [chosen.exam] if chosen.exam else [*MODELS, "momentum"]:
        months, opinions = of(name)
        days, mine, invested = result(opinions, months)
        r = measure(mine, market[days], cash[days])
        show(name, r)
        print(f"{'':12} invested {invested:.0%} on average, {len(months)} months")
        if chosen.exam:
            halves = [measure(mine[p], market[days][p], cash[days][p]) for p in np.array_split(np.arange(len(mine)), 2)]
            for h, half in zip(("first half", "second half"), halves):
                show(h, half)
            lucky = []
            for _ in range(1000):  # the same opinions, on the wrong months and the wrong industries
                fake = np.full(opinions.shape, -np.inf)
                fake[months] = np.roll(opinions[months], random.integers(12, len(months) - 12), axis=0)[:, random.permutation(opinions.shape[1])]
                fake[~usable] = -np.inf
                lucky.append(score(fake, months)["t"])
            as_good = float(np.mean(np.array(lucky) >= r["t"]))
            checks = {"more than the market": r["yearly"] > r["market"], "better Sharpe": r["sharpe"] > r["market_sharpe"],
                      "smaller worst drop": r["drop"] < r["market_drop"], "extra t above 2": r["t"] > 2,
                      "extra above zero in both halves": all(h["extra"] > 0 for h in halves), "at most 1% of lucky versions as good": as_good <= 0.01}
            print(json.dumps({**{k: bool(v) for k, v in checks.items()}, "lucky as good": as_good}, indent=1))
            print("PASS" if all(checks.values()) else "FAIL")


if __name__ == "__main__":
    main()
