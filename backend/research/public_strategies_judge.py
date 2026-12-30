"""449 public trading strategies at once, part 2: judge the trades that part 1 (public_strategies.py) wrote down. Runs no script of a stranger, only reads numbers.
Plan and marks: docs/findings.md, "449 public trading strategies at once".

Run from backend: python -m research.public_strategies_judge FOLDER [--try]        --try: only whether everything worked, shows no result
"""
import json
import sys
from pathlib import Path

import numpy as np

COINS, COST, WEEK, YEAR = ("BTCUSDT", "ETHUSDT"), 0.0015, 42, 365 * 6
FEWEST_TRADES, BEST, STRENGTH = 30, 20, 0.60
RNG = np.random.default_rng(30122026)


def bars(trades: np.ndarray, first_open: float, close: np.ndarray, only_buys: bool = True) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per candle: the gain before costs of somebody who is fully in whenever a trade is open, the share bought and sold, and whether anything is held (+1, -1 for a bet on a fall)."""
    size = len(close)
    before = np.concatenate([[first_open], close[:-1]])
    trades = trades[trades[:, 4] > 0] if only_buys else trades
    i, j, paid, got, q = trades[:, 0].astype(int), trades[:, 1].astype(int), trades[:, 2], trades[:, 3], trades[:, 4]
    gain, held, all_in, moved = np.zeros(size), np.zeros(size + 2), np.zeros(size + 2), np.zeros(size)
    same, closed = i == j, j < size
    np.add.at(held, i[~same] + 1, q[~same]), np.add.at(held, j[~same], -q[~same])
    np.add.at(all_in, i, abs(q)), np.add.at(all_in, np.minimum(j, size) + 1, -abs(q))
    gain += np.cumsum(held)[:size] * (close - before)
    np.add.at(gain, i[~same], (q * (close[np.minimum(i, size - 1)] - paid))[~same])
    ends = ~same & closed
    np.add.at(gain, j[ends], q[ends] * (got[ends] - before[j[ends]]))
    np.add.at(gain, i[same], (q * (got - paid))[same])
    np.add.at(moved, i, abs(q) * paid), np.add.at(moved, j[closed], (abs(q) * got)[closed])
    worth = np.cumsum(all_in)[:size] * before
    inside = worth > 1e-9 * max(1.0, float(abs(q).max(initial=0)))
    share = np.where(inside, 1.0, 0.0)
    if not only_buys:
        net = np.zeros(size + 2)
        np.add.at(net, i, q), np.add.at(net, np.minimum(j, size) + 1, -q)
        share = np.sign(np.round(np.cumsum(net)[:size], 9)) * share
    return np.divide(gain, worth, out=np.zeros(size), where=inside), np.divide(moved, worth, out=np.zeros(size), where=inside), share


def same_past(whole: np.ndarray, cut: np.ndarray, end: int) -> bool:
    """Trades that ended before the cut must not depend on the candles after it."""
    a, b = (t[t[:, 1] < end - 1] for t in (whole, cut))
    order = lambda t: t[np.lexsort(t.T[::-1])]
    return a.shape == b.shape and bool(np.allclose(order(a), order(b), rtol=1e-6))


def weekly(x: np.ndarray) -> np.ndarray:
    return x[..., : x.shape[-1] // WEEK * WEEK].reshape(*x.shape[:-1], -1, WEEK).sum(-1)


def t_of(x: np.ndarray) -> np.ndarray:
    return x.mean(-1) / np.maximum(x.std(-1, ddof=1), 1e-12) * np.sqrt(x.shape[-1])


def extra(gain: np.ndarray, own: np.ndarray, market: np.ndarray) -> np.ndarray:
    """What is earned beyond holding the coin with the same average share, per week and coin. Shapes (..., coins, weeks), `own` as sums per week."""
    return gain - own.sum(-1, keepdims=True) / (own.shape[-1] * WEEK) * market


def marks(gain: np.ndarray, own: np.ndarray, market: np.ndarray, half: int) -> tuple[np.ndarray, np.ndarray]:
    """t of the extra gain over both coins, and whether it is positive in both parts and on both coins."""
    e = extra(gain, own, market)
    parts = [extra(gain[..., s], own[..., s], market[..., s]).mean((-1, -2)) > 0 for s in (slice(0, half), slice(half, None))]
    return t_of(e.mean(-2)), parts[0] & parts[1] & (e.mean(-1) > 0).all(-1)


def group(gross: np.ndarray, own: np.ndarray, members: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Many strategies as one account: only what the group as a whole buys or sells costs money."""
    share = own[members].mean(0)
    traded = np.abs(np.diff(share, axis=-1, prepend=0))
    return weekly(gross[members].mean(0) - COST * traded), weekly(share)


def best_so_far(gross, own, net_week, own_week, market, starts, pick) -> tuple[np.ndarray, np.ndarray]:
    gains, shares = [], []
    for a, b in zip(starts, [*starts[1:], market.shape[-1]]):
        members = pick(t_of(extra(net_week[..., :a], own_week[..., :a], market[..., :a]).mean(-2)))
        g, o = group(gross[..., a * WEEK:b * WEEK], own[..., a * WEEK:b * WEEK], members)
        gains.append(g), shares.append(o)
    return np.concatenate(gains, -1), np.concatenate(shares, -1)


def questions(gross, net, own, market, half, starts, random_twins: int = 0) -> dict:
    """The three questions of the plan. `gross`, `net`, `own`: (strategies, coins, candles)."""
    m, net_week, own_week = weekly(market), weekly(net), weekly(own)
    out = {}
    t, fine = marks(*group(gross, own, np.arange(len(gross))), m, half)
    out["vote"] = {"t": float(t), "passed": bool(fine and t > 3)}
    top = lambda ts: np.argsort(-ts)[:BEST]
    later = m[..., starts[0]:]
    t, fine = marks(*best_so_far(gross, own, net_week, own_week, m, starts, top), later, half - starts[0])
    out["best so far"] = {"t": float(t), "passed": bool(fine and t > 3)}
    if random_twins:
        luck = [float(marks(*best_so_far(gross, own, net_week, own_week, m, starts, lambda ts: RNG.choice(len(ts), BEST, replace=False)), later, half - starts[0])[0]) for _ in range(random_twins)]
        out["best so far"]["random groups as good"] = float(np.mean(np.array(luck) >= t))
        out["best so far"]["passed"] &= bool(out["best so far"]["random groups as good"] <= 0.05)
    t, fine = marks(net_week, own_week, m, half)
    out["single"] = {"t": float(t.max()), "passed": bool((fine & (t > 4)).any()), "which": np.flatnonzero(fine & (t > 4)).tolist()}
    return out


def on_wrong_dates(own, moved, market, half, starts, skill: bool) -> dict:
    """The same owning, moved to other dates, so that any link with the prices is luck. With `skill`: 20% a year is built in for all (vote) or 40% for one strategy in ten."""
    shift = int(RNG.integers(YEAR // 2, own.shape[-1] - YEAR // 2))
    o, c = np.roll(own, shift, -1), np.roll(moved, shift, -1)
    gross = o * market
    if not skill:
        return questions(gross, gross - COST * c, o, market, half, starts)
    all_good = gross + o * 0.20 / YEAR
    few = gross + o * np.where(RNG.permutation(len(o)) < max(1, len(o) // 10), 0.40, 0)[:, None, None] / YEAR
    first, rest = (questions(g, g - COST * c, o, market, half, starts) for g in (all_good, few))
    return {**rest, "vote": first["vote"]}


def load(folder: Path):
    prices = {c: np.loadtxt(folder / f"{c}_240.csv", delimiter=",", skiprows=1) for c in COINS}
    notes = json.loads((folder / "notes.json").read_text(encoding="utf-8"))
    kept, why = [], {}
    for name, note in notes.items():
        files = {(c, k): folder / f"{name}--{c}--{k}.npz" for c in COINS for k in ("all", "half")}
        if note["not allowed"] or note["looks ahead"]:
            why[name] = "not allowed" if note["not allowed"] else "looks ahead"
        elif not all(f.exists() for f in files.values()):
            why[name] = "did not run: " + next((str(v) for k, v in note.items() if " " in k and k[0] in "BE" and not str(v).endswith(" s")), "?")[:300]
        else:
            read = {k: np.load(f, allow_pickle=False) for k, f in files.items()}
            whole = {c: read[c, "all"]["trades"] for c in COINS}
            if sum(int((t[:, 4] > 0).sum()) for t in whole.values()) < FEWEST_TRADES:
                why[name] = "too few purchases"
            elif not all(same_past(whole[c], read[c, "half"]["trades"], int(read[c, "half"]["candles"])) for c in COINS):
                why[name] = "its past changes"
            else:
                kept.append((name, whole))
    return prices, kept, why


def main(folder: Path, only_try: bool) -> None:
    prices, kept, why = load(folder)
    reasons = {}
    for name, reason in why.items():
        reasons.setdefault(reason.split(":")[0], []).append((name, reason))
    print(f"{len(kept)} strategies can be judged. Left out: " + ", ".join(f"{len(v)} {k}" for k, v in reasons.items()))
    inside = [float(np.mean((t[:, 2] >= prices[c][t[:, 0].astype(int), 3] * 0.999) & (t[:, 2] <= prices[c][t[:, 0].astype(int), 2] * 1.001))) for _, w in kept for c, t in w.items() if len(t)]
    print(f"purchases at a price that existed in their candle: {np.mean(inside):.1%} on average, worst strategy {np.min(inside):.1%}" if inside else "no trades")
    if only_try:
        print(json.dumps({k: v[:40] for k, v in reasons.items()}, indent=1))
        print({name: {c: len(t) for c, t in w.items()} for name, w in kept})
        return
    n = min(len(p) for p in prices.values())
    n -= n % WEEK  # both coins on the same candles, whole weeks, counted from the end because ETH may start later
    own, moved, gross, both = (np.zeros((len(kept), 2, n)) for _ in range(4))
    market = np.zeros((2, n))
    for k, c in enumerate(COINS):
        first, close = prices[c][0, 1], prices[c][:, 4]
        market[k] = (close / np.concatenate([[first], close[:-1]]) - 1)[-n:]
        for s, (_, trades) in enumerate(kept):
            g, mv, o = bars(trades[c], first, close)
            gross[s, k], moved[s, k], own[s, k] = g[-n:], mv[-n:], o[-n:]
            g, mv, _ = bars(trades[c], first, close, only_buys=False)
            both[s, k] = (g - COST * mv)[-n:]
    time = prices[COINS[0]][-n:, 0]
    at = lambda year, month: int(np.searchsorted(time, np.datetime64(f"{year}-{month:02d}-01", "s").astype(float))) // WEEK
    half, starts = at(2023, 3), [at(y, m) for y in range(2019, 2026) for m in (1, 7) if (y, m) < (2025, 2)]
    print(f"{n} candles per coin, {len(starts)} half years for the best so far")

    luck = [on_wrong_dates(own, moved, market, half, starts, False) for _ in range(100)]
    good = [on_wrong_dates(own, moved, market, half, starts, True) for _ in range(100)]
    share = {q: {"luck passes": np.mean([r[q]["passed"] for r in luck]), "skill found": np.mean([r[q]["passed"] for r in good])} for q in luck[0]}
    print("STRENGTH (100 rounds on wrong dates):", json.dumps({q: {k: round(float(v), 2) for k, v in s.items()} for q, s in share.items()}))

    net = gross - COST * moved
    found = questions(gross, net, own, market, half, starts, random_twins=1000)
    names = [name for name, _ in kept]
    for q, s in share.items():
        if s["skill found"] < STRENGTH:
            print(f"{q}: TOO WEAK A TEST, not looked at")
            continue
        r = found[q]
        r["passed"] = r["passed"] and bool(s["luck passes"] <= 0.01 if q == "single" else True)
        print(f"{q}: {'PASS' if r['passed'] else 'FAIL'}", {k: ([names[i] for i in v] if k == "which" else round(v, 3)) for k, v in r.items() if k != "passed"})

    m, ow = weekly(market), weekly(own)
    e = extra(weekly(net), ow, m).mean((-1, -2)) * 365 / 7
    before = extra(weekly(gross), ow, m).mean((-1, -2)) * 365 / 7
    two = weekly(both).mean((-1, -2)) * 365 / 7
    print("\nFor information, cannot pass:")
    print(f"beat holding the same share: {np.mean(e > 0):.0%} after costs, {np.mean(before > 0):.0%} before costs; middle strategy {np.median(e):+.1%} a year after costs, {np.median(before):+.1%} before")
    print(f"after March 2023: {np.mean(extra(weekly(net)[..., half:], ow[..., half:], m[..., half:]).mean((-1, -2)) > 0):.0%} after costs; with bets on a fall: {np.mean(two > 0):.0%} earn anything, middle {np.median(two):+.1%} a year")
    print(f"middle strategy trades {np.median(moved.sum(-1).mean(-1)) / 2 / (n / YEAR):.0f} times a year and owns {np.median(own.mean((-1, -2))):.0%} of the time")
    np.savez_compressed("/tmp/results/weekly.npz", net=weekly(net).astype(np.float32), own=ow.astype(np.float32), market=m, names=np.array(names))


if __name__ == "__main__":
    main(Path(sys.argv[1]), "--try" in sys.argv)
