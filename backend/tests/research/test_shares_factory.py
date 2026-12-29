import numpy as np
import pytest

from research import shares_factory as f
from research.factory import recipes


@pytest.fixture(scope="module")
def small():
    rng, shape = np.random.default_rng(1), (150, 130)
    use = rng.random(shape) < 0.95
    state = rng.choice([f.GONE, f.OPEN, f.LOCKED], shape, p=[0.02, 0.93, 0.05])
    return f.Market(use, use & (rng.random(shape) < 0.93), state, rng.normal(0, 0.03, shape)), rng.uniform(-0.5, 0.5, (3, *shape)).astype(np.float32)


def slow(m, table, recipe, group, hold, way):
    """The same trader written the simple way."""
    (a, b, sign), days, many = recipe, *m.use.shape
    allowed, wishes, had, profit, traded = (m.use, m.big)[group], [], np.zeros(many), [], []
    for t in range(days):
        wish, rows = np.zeros(many), np.flatnonzero(allowed[t])
        if len(rows) >= 100:
            order = rows[np.argsort(table[a, t, rows].astype(float) + sign * table[b, t, rows].astype(float), kind="stable")]
            wish[order[-20:] if way == 0 else order[:20]] = 1 / 20
        wishes.append(wish)
        want, locked = np.sum(wishes[-hold:], axis=0) / hold, m.state[t] == f.LOCKED
        want[m.state[t] == f.GONE] = 0
        want[locked] = had[locked]
        if want.sum() > 1:
            want[~locked] *= (1 - want[locked].sum()) / want[~locked].sum()
        profit.append((want * m.gain[t]).sum())
        traded.append(np.abs(want - had).sum())
        had = want * (1 + m.gain[t]) / (1 + profit[-1])
    return np.array(profit), np.array(traded)


def test_the_fast_way_equals_the_simple_way(small):
    m, table = small
    recipe = recipes(3)
    profit, traded = f.run_all(table, *m, recipe, np.array(f.HOLDS), 100, 20)
    n = 0
    for r in recipe:
        for group in (0, 1):
            for hold in f.HOLDS:
                for way in (0, 1):
                    p, t = slow(m, table, r, group, hold, way)
                    assert np.allclose(profit[n], p, atol=1e-5) and np.allclose(traded[n], t, atol=1e-5)
                    n += 1
    assert n == len(profit)


@pytest.fixture(scope="module")
def shares():
    rng, shape = np.random.default_rng(5), (120, 700)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, shape), axis=1))
    opens = np.concatenate([np.full((120, 1), 100.0), close[:, :-1]], axis=1) * np.exp(rng.normal(0, 0.005, shape))
    days = np.arange(np.datetime64("2017-08-01"), np.datetime64("2017-08-01") + 700)
    return f.Shares(np.array([f"C{k}" for k in range(120)]), days, opens, np.maximum(opens, close) * 1.01, np.minimum(opens, close) * 0.99, close, close, rng.uniform(1e8, 9e8, shape))


def test_31_signals_and_11532_traders(shares):
    assert len(f.signals(shares, f.usable(shares)[0])) == 31
    assert len(recipes(31)) * 4 * len(f.HOLDS) == 11532


def test_the_future_never_changes_a_signal(shares):
    today, rng = 500, np.random.default_rng(2)
    other = shares._replace(**{n: np.where(np.arange(700) > today, getattr(shares, n) * rng.uniform(0.5, 2, (120, 700)), getattr(shares, n)) for n in ("open", "high", "low", "close", "price", "rupees")})
    a, b = (f.signals(s, f.usable(s)[0]) for s in (shares, other))
    assert all(np.allclose(a[n][:, : today + 1], b[n][:, : today + 1], equal_nan=True) for n in a)


def table(*rows):
    """Companies whose open, high, low and close are the same number; nan means no trading."""
    prices = np.array(rows, dtype=float)
    return {n: prices.copy() for n in ("Open", "High", "Low", "Close")} | {"Volume": np.where(np.isfinite(prices), 1000.0, np.nan)}


def test_splits_crashes_and_holes():
    gone = [np.nan]
    v = table([100, 50, 51] + [51] * 11, [100, 80, 81] + [81] * 11, [100] + gone * 10 + [40, 40, 40], [100] + gone * 7 + [30] * 6, [100] + gone * 7 + [30] * 6)
    split = f.holes(np.array(["A", "B", "C", "D", "EXCEL"]), v)
    assert split[0, 1] == 0.5 and split[1, 1] == 1  # a real crash of 20% stays a loss
    assert split[2, 11] == 0.4 and split[3, 8] == 1 and split[4, 8] == pytest.approx(1 / 3)
    assert (v["Close"][3, 1:8] == 100).all() and (v["Volume"][3, 1:8] == 0).all()


def test_a_new_name_is_the_same_company():
    gone = [np.nan]
    v = table([10, 11, 12] + gone * 3, gone * 3 + [12.5, 13, 14], gone * 3 + [30, 31, 32], [5] * 6)
    assert f.join_new_names(np.array(["OLD", "NEW", "OTHER", "SAME"]), v) == 1
    assert v["Close"][1].tolist() == [10, 11, 12, 12.5, 13, 14] and np.isnan(v["Close"][0]).all()


def test_the_exam_is_thrown_away():
    assert f.load.__defaults__ == (np.datetime64("2023-07-01"),)


def test_funds_are_no_companies():
    assert all(f.FUNDS.search(n) for n in ("NIFTYBEES", "LIQUIDBEES", "HDFCGOLD", "SETFNIF50", "LIQUIDCASE", "ICICILIQ", "MON100")) and not any(f.FUNDS.search(n) for n in ("GOLDIAM", "RELIANCE", "SETCO", "PNBGILTS", "HDFC", "ICICIBANK", "JETFREIGHT"))
