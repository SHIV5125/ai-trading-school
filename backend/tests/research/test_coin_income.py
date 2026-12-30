import numpy as np
import pytest

from research import coin_income as c
from research.toolkit import FIRST


def test_income_counts_only_after_it_was_public_and_two_days_late(tmp_path, monkeypatch):
    day = np.arange(FIRST - 10, FIRST + 300).astype("datetime64[D]")
    fees = np.full((3, len(day)), 1000.0)
    fees[1, 160] = np.nan  # day 150 is missing
    np.savez(tmp_path / "i.npz", names=np.array(["AUSDT", "BUSDT", "CUSDT"]), day=day, fees=fees, public_from=np.array([FIRST + 200, FIRST, np.datetime64("NaT", "D").astype(int)]).astype("datetime64[D]"))
    monkeypatch.setattr(c, "FILE", tmp_path / "i.npz")
    found = c.income(np.array(["BUSDT", "AUSDT", "CUSDT", "XUSDT"]), 300)
    assert np.flatnonzero(np.isfinite(found[1]))[0] == 202 and found[1, 250] == pytest.approx(365_000)
    assert np.isfinite(found[0, 91:152]).all() and np.isnan(found[0, 152:242]).all() and np.isfinite(found[0, 242:]).all()
    assert np.isnan(found[2:]).all()


def test_cheap_coins_are_bought_and_dear_ones_bet_against():
    price = np.arange(20.0)[:, None] * np.ones((20, 3))
    can = np.ones((20, 3), bool)
    can[:, 1] = np.arange(20) < 14  # a third of 14 is fewer than 5: no trade
    can[0, 2] = False
    down, up = c.wanted({"can": can, "price": price})
    assert np.flatnonzero(up[:, 0]).tolist() == list(range(6)) and np.flatnonzero(down[:, 0]).tolist() == list(range(14, 20))
    assert not up[:, 1].any() and not down[:, 1].any()
    assert np.flatnonzero(up[:, 2]).tolist() == list(range(1, 7)) and up[:, 2].max() == pytest.approx(0.05)
    blind = c.wanted({"can": can, "price": price}, np.random.default_rng(0).random(20))
    assert (blind[0] > 0).sum(0).tolist() == [6, 0, 6] and not ((blind[0] > 0) & (blind[1] > 0)).any()
