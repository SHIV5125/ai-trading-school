import numpy as np
import pytest

from research import all_coins, all_fees, all_futures
from research import two_exchanges as w
from research.toolkit import DAYS


def test_a_contract_on_many_pieces_belongs_to_its_coin():
    names = {"1000PEPEUSDT": "PEPEUSDT", "SHIB1000USDT": "SHIBUSDT", "1000000MOGUSDT": "MOGUSDT", "10000SATSUSDT": "SATSUSDT", "BTCUSDT": "BTCUSDT", "1INCHUSDT": "1INCHUSDT", "LUNA2USDT": "LUNA2USDT"}
    assert {n: w.coin_of(n) for n in names} == names


def test_the_same_name_with_another_price_is_another_coin():
    ours = np.array([[1.0, 1.1, 1.2], [1.0, 1.1, 1.2], [1.0, 1.1, np.nan]])
    assert w.other_coins(ours, ours * np.array([[1000.0], [3.3], [1.001]])).tolist() == [False, True, False]


@pytest.fixture
def small(tmp_path, monkeypatch):
    """One coin, the same price everywhere, that doubles slowly. Bybit asks 0.1% a day more than Binance."""
    price = np.exp(np.linspace(0, np.log(2), DAYS))[None]
    files = {all_coins: tmp_path / "a.npz", all_futures: tmp_path / "f.npz", w: tmp_path / "y.npz"}
    same = {"names": np.array(["AUSDT"]), "open": price, "high": price, "close": price, "dollars": np.full((1, DAYS), 1e8)}
    np.savez(files[all_coins], **same)
    np.savez(files[all_futures], names=same["names"], open=price, close=price, fees=np.full((1, DAYS), 0.0002))
    np.savez(files[w], **{**same, "open": price * 1000, "high": price * 1000, "close": price * 1000}, fees=np.full((1, DAYS), 0.0012))
    for module, file in files.items():
        monkeypatch.setattr(module, "FILE", file)
    return w.load()


def test_the_difference_is_earned_and_the_price_is_not(small):
    usual, may = all_fees.signal(small)
    assert may[:, 100].all() and usual[0, 100] == pytest.approx(0.365) and usual[1, 100] == pytest.approx(-0.365)
    account = all_fees.trade(small, usual, may, 100, 465, cost=0.0)
    assert account["starts"] == 1 and account["earned"][1] == 0
    assert account["path"][-1] - 1 == pytest.approx(0.001 * 365 / all_fees.MOST / all_fees.MONEY, rel=0.15)  # one of 20 places, half of its money is at work
    assert all_fees.trade(small, usual, may, 100, 465)["path"][-1] < account["path"][-1]
