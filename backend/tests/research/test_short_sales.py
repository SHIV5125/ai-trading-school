import numpy as np
import pytest

from research import short_sales as s


def test_only_days_before_the_purchase_count():
    short, total = np.full((3, 60), 30.0), np.full((3, 60), 100.0)
    short[1, 40:] = 100.0  # from day 40 on everybody bets against it
    short[2, 25:35] = np.nan  # ten days without a report
    assert s.bets(short, total, 40)[:2] == pytest.approx([0.3, 0.3])
    assert s.bets(short, total, 41)[1] == pytest.approx(0.3 + 0.7 / 21)
    assert np.isnan(s.bets(short, total, 40)[2])


def test_costs_and_directions():
    few = {"mine": np.array([0.05]), "traded": np.array([0.5]), "all": np.array([0.02])}
    many = {"mine": np.array([0.01]), "traded": np.array([1.0]), "all": np.array([0.02])}
    a, b = s.gains(few, many, 0.002).values()
    assert a[0] == pytest.approx(0.05 - 0.001 - 0.02) and b[0] == pytest.approx(0.049 - 0.012 - s.BORROW)


def test_marks():
    luck = np.random.default_rng(0)
    good = 0.01 + luck.normal(0, 0.01, 43)
    assert all(s.judge(good, luck.normal(0, 0.001, 1000), good - 0.002)[0].values())
    assert not s.judge(good - 0.01, luck.normal(0, 0.001, 1000), good - 0.012)[0]["t"]


def test_a_preferred_share_is_not_another_company(monkeypatch, tmp_path):
    monkeypatch.setattr(s, "FOLDER", tmp_path)
    np.savez(tmp_path / "2016-01-04.npz", names=["BRK/B", "CPN", "CpN", "JCI"], short=[1.0, 2.0, 99.0, 3.0], total=[10.0, 20.0, 100.0, 30.0])
    np.savez(tmp_path / "2016-10-04.npz", names=["JCI"], short=[4.0], total=[40.0])
    short, total = s.shares_sold({"names": ["BRK_B", "CPN", "JCI"], "days": np.array(["2016-01-04", "2016-10-04"], "datetime64[D]")})
    assert short[:2, 0].tolist() == [1, 2] and total[1, 0] == 20
    assert np.isnan(short[2, 0]) and short[2, 1] == 4  # Johnson Controls took over this name in September 2016
