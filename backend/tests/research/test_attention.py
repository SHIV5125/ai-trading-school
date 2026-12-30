import numpy as np

from research import attention as a


def test_the_gain_begins_a_day_after_the_week_is_over(monkeypatch, tmp_path):
    days = np.arange(a.FIRST, a.FIRST + 7 * 10)
    views, close = np.ones((2, 70)), np.ones((2, 70))
    views[:, 35:42] = np.e  # week 5 has more readers
    close[:, 49:] = 2  # the price doubles on the Monday two weeks after its first day
    np.savez(tmp_path / "a.npz", days=days, views=views, close=close)
    monkeypatch.setattr(a, "FILE", tmp_path / "a.npz")
    monday, more, gain = a.weeks()
    assert monday[1] == a.FIRST + 35 and np.allclose(more[:, 1], 1) and np.allclose(gain[:, 1], 1) and np.allclose(gain[:, 0], 0) and np.allclose(gain[:, 2], 0)


def test_always_owning_is_no_timing():
    gain = np.random.default_rng(1).normal(0.01, 0.1, (2, 300))
    assert abs(a.timing(np.ones((2, 300)), gain).mean() + a.COST / 300) < 1e-9  # only the first purchase is paid
    sees = np.where(gain > 0, 1.0, -1.0)
    assert a.t(a.timing(sees, gain)) > 10
