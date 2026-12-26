"""One model from all weak timing signals, judged once. Data stops the day before the exam period.

Run from backend: python -m research.combined     The plan and pass mark are in docs/findings.md.
Importing the three scripts downloads their data and repeats their measurements first.
"""
import numpy as np

from research import blockchain, economy, expected_volatility

T, FIRST = blockchain.T, blockchain.FIRST
LEAST, REFIT = 730, 30


def aligned(module):
    start = module.FIRST - FIRST
    for signal in module.signals.values():
        out = np.full(T, np.nan)
        out[start : start + len(signal)] = signal
        yield out


signals = np.array([s for m in (economy, expected_volatility, blockchain) for s in aligned(m)]).T
signals[~np.isfinite(signals)] = np.nan
target = blockchain.futures[1]
known = np.isfinite(target)
print("\nsignals:", signals.shape[1], "| days:", T)


def scaled(x):
    """Each signal against its own past, cut at 3. Neutral until it has 90 days of data."""
    have = np.isfinite(x)
    n, v = np.cumsum(have, axis=0), np.nan_to_num(x)
    mean = np.cumsum(v, axis=0) / np.maximum(n, 1)
    spread = np.sqrt(np.maximum(np.cumsum(v**2, axis=0) / np.maximum(n, 1) - mean**2, 1e-18))
    return np.where(have & (n >= 90), np.clip((v - mean) / spread, -3, 3), 0)


def predict(x):
    x, out, y = scaled(x), np.full(T, np.nan), np.nan_to_num(target)
    for t in range(LEAST + 2, T, REFIT):
        past = np.flatnonzero(known[: t - 1])  # the outcome of day d is known at the end of day d + 1
        a, b = x[past], y[past] - y[past].mean()
        weights = np.linalg.solve(a.T @ a + len(past) * np.eye(x.shape[1]), a.T @ b)
        usual = (a @ weights).std()
        out[t : t + REFIT] = x[t : t + REFIT] @ weights / max(usual, 1e-12)
    return out


def link(p):
    use = np.isfinite(p) & known
    return blockchain.fair(p[use], target[use], blockchain.month[use])


real = predict(signals)
days = np.flatnonzero(np.isfinite(real) & known)
middle = days[len(days) // 2]
r, t = link(real)
halves = [link(np.where((np.arange(T) >= a) & (np.arange(T) < b), real, np.nan)) for a, b in ((0, middle), (middle, T))]
random = np.random.default_rng(0)
fake = np.array([link(predict(np.roll(signals, int(random.integers(60, T - 60)), axis=0)))[1] for _ in range(500)])
lucky = (fake >= t).mean()

simple = np.mean([np.exp(np.append(np.diff(opens), np.nan)) - 1 for opens, _ in blockchain.coins], axis=0)
move = np.nan_to_num(np.append(simple[1:], np.nan))  # decided on day t, held from open t + 1 to open t + 2


def trade(position, cost=0.0015):
    held = position[days]
    return held * move[days] - np.abs(np.diff(held, prepend=0)) * cost


def stats(v):
    value = np.cumprod(1 + v)
    return v.mean() * 365, v.mean() / v.std() * np.sqrt(365), (1 - value / np.maximum.accumulate(np.maximum(value, 1))).max()


wanted = np.where(np.isfinite(real), np.clip(0.5 + 0.5 * np.nan_to_num(real), 0, 1), 0.5)
position = np.convolve(np.concatenate([np.full(4, 0.5), wanted]), np.ones(5) / 5, "valid")
trader, half = stats(trade(position)), stats(trade(np.full(T, 0.5)))
print("predicted days", len(days), "from", np.datetime64(int(FIRST + days[0]), "D"), "to", np.datetime64(int(FIRST + days[-1]), "D"))
print(f"link with the next day: {r:+.3f} (t {t:+.1f}) | halves {halves[0][0]:+.3f} and {halves[1][0]:+.3f} | wrong dates as good {lucky:.1%}")
for name, (year, sharpe, drop) in (("trader, after costs", trader), ("always 50%", half)):
    print(f"{name:20} {year:+.1%} a year, Sharpe {sharpe:+.2f}, worst drop {drop:.0%}")
print("invested on average", f"{position[days].mean():.0%}")
print("PASS" if t > 2.5 and min(h[0] for h in halves) > 0 and lucky <= 0.01 and trader[1] > half[1] else "FAIL")
