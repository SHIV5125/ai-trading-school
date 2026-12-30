import numpy as np
import pytest

from research import five_setups as f


def bars(n=400, seed=1):
    luck = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(luck.normal(0.0008, 0.02, n)))
    o = c * np.exp(luck.normal(0, 0.008, n))
    h, l = np.maximum(o, c) * np.exp(np.abs(luck.normal(0, 0.008, n))), np.minimum(o, c) * np.exp(-np.abs(luck.normal(0, 0.008, n)))
    return o, h, l, c, luck.uniform(0.5, 2, n)


def slow(rule, o, h, l, c, v, i):
    """The same rules written a second time from their description, day by day with plain lists."""
    mean = lambda x: sum(x) / len(x)
    ma = lambda n, end=i: mean([c[k] for k in range(end - n + 1, end + 1)])
    move = mean([max(h[k], c[k - 1]) - min(l[k], c[k - 1]) for k in range(i - 13, i + 1)])
    if rule == 0 and c[i] > max(h[i - 20 : i]) and v[i] >= 1.2 * mean(v[i - 20 : i]) and c[i] >= ma(50):
        return c[i] - 2 * move, c[i] + 4 * move
    if rule == 1 and c[i] > ma(20) > ma(50) > ma(200) and min(l[i - 5 : i]) <= ma(20) and c[i] > h[i - 1]:
        return min(l[i - 5 : i + 1]), 3 * c[i] - 2 * min(l[i - 5 : i + 1])
    if rule == 2 and c[i] >= ma(200) and c[i] <= ma(20) - 2 * mean([(c[k] - ma(20)) ** 2 for k in range(i - 19, i + 1)]) ** 0.5:
        return c[i] - 2.5 * move, ma(20)
    if rule == 3:
        for a in range(i - 10, i - 2):
            low = min(l[a - 20 : a])
            if l[a] < low < c[a] and min(l[a + 1 : i + 1]) > l[a]:
                for j in range(a + 1, i - 1):
                    if l[j + 1] > h[j - 1] and all(l[k] > l[j + 1] for k in range(j + 2, i)) and l[i] <= l[j + 1] and c[i] > h[j - 1]:
                        return l[a], max(h[a - 20 : a])
    if rule == 4 and c[i] > ma(200) and c[i - 1] <= ma(200, i - 1) and min(c[i - 59 : i + 1]) <= 0.85 * max(h[max(0, i - 251) : i + 1]):
        return c[i] * 0.85, c[i] * 1.45
    return 0, 0


@pytest.mark.parametrize("rule", range(5))
def test_the_rules_equal_a_second_version(rule):
    hits = 0
    for seed in range(12):
        b = bars(seed=seed)
        for i in range(209, 400):
            want = slow(rule, *b, i)
            assert f.plan(rule, *b, i) == pytest.approx(want)
            hits += want[0] > 0
    assert hits > 3


def test_an_order_is_filled_next_day_and_the_stop_comes_first():
    o, h, l, c = (np.array(x, float) for x in ([10, 10, 10, 9, 9], [10, 11, 13, 9, 9], [10, 9.5, 9.6, 8, 9], [10, 10.5, 12, 8.5, 9]))
    assert f.play(o, h, l, c, 0, 10.0, 9.0, 12.5, 4) == (2, 10.0, 12.5)
    assert f.play(o, h, l, c, 0, 10.0, 9.0, 20.0, 4) == (3, 10.0, 9.0)
    assert f.play(o, h, l, c, 0, 10.0, 9.55, 10.5, 4) == (1, 10.0, 9.55)  # on the first day only the stop counts
    assert f.play(o, h, l, c, 0, 9.0, 8.0, 20.0, 4)[0] == 0  # never came down to the order
    assert f.play(o, h, l, c, 0, 10.0, 5.0, 20.0, 252) == (4, 10.0, 9.0)  # the company ends: last price
    assert f.gained(10.0, 9.0, 10.0, 12.0, 0.0) == pytest.approx(2.0) and f.gained(10.0, 9.9, 10.0, 10.2, 0.0) == pytest.approx(0.5)  # at most a quarter of the account


def test_new_units_after_a_break_begin_a_new_series():
    price = np.full((1, 700), 10.0)
    price[0, 300:303] = np.nan
    price[0, 303:] = 0.01  # 1,000 new for 1 old
    m = {"names": ["X"], "days": np.arange(700).astype("datetime64[D]"), "prices": (price,) * 4, "money": np.full((1, 700), 1e9), "least": 1.0}
    found = list(f.series(m))
    assert [(x[1][0], x[1][-1], x[8]) for x in found] == [(0, 299, 10**6), (303, 699, 396)]
