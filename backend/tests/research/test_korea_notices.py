import json
from datetime import datetime, timedelta, timezone

import numpy as np

from research import korea_notices as k
from research import panic

HOURS, DAYS = 1200, 2800
HERE = k.BEFORE


def world(jump_at: int | None = None) -> panic.World:
    close = np.full((3, HOURS), 100.0)
    if jump_at:
        close[0, jump_at:] = 80.0  # the coin falls by 20% in this hour
    opened = np.concatenate([close[:, :1], close[:, :-1]], axis=1)
    none = np.zeros((3, HOURS))
    return panic.World(np.array(["BTCUSDT", "ABCUSDT", "1000XYZUSDT"])[[1, 0, 2]], opened, close, none, none, none, np.ones((3, HOURS), bool), np.zeros((3, DAYS)))


def test_reads_what_a_notice_says_and_about_which_coins():
    assert k.kind("인젝티브(INJ) KRW, USDT 마켓 디지털 자산 추가") == "added" and k.coins("인젝티브(INJ) KRW, USDT 마켓 디지털 자산 추가") == ["INJ"]
    assert k.kind("원화 마켓 신규 상장 (아이콘 ICX)") == "added" and k.coins("원화 마켓 신규 상장 (아이콘 ICX)") == ["ICX"]
    assert k.kind("다드(DAD), 비트코인골드(BTG) 거래 유의 종목 지정 안내") == "warned"
    assert k.kind("리니어파이낸스(LINA) 거래지원 종료 안내 (10/20 16:00)") == "removed" and k.coins("리니어파이낸스(LINA) 거래지원 종료 안내 (10/20 16:00)") == ["LINA"]
    for quiet in ("무비블록(MBL) 유의 종목 지정 해제 안내", "카바(KAVA) 유의 종목 지정 기간 연장 안내", "아더(Ardor) 거래 재개 안내 (BTC, KRW 마켓)", "거래 전체 오픈 안내"):
        assert k.kind(quiet) is None


def test_sells_only_after_the_notice(monkeypatch):
    """The notice comes at 10:20. The first full hour that begins at least one hour later is 12:00."""
    hour = HERE + panic.first_hour() + 34
    when = datetime.fromtimestamp(hour * 3600 + 1200, timezone.utc)
    monkeypatch.setattr(k, "events", lambda known: [("added", "ABC", when, True), ("warned", "XYZ", when, True), ("added", "XYZ", when.replace(minute=0), True)])
    made = k.trades(world(), "added, 3 days")
    assert [(int(c), int(t) + 1 + HERE - hour) for c, t in made] == [(2, 1), (0, 2)]  # coin and hours from the full hour of the notice to the order


def test_earns_the_fall_that_comes_after_the_order_and_not_the_one_before():
    made = np.array([[0, 800]])
    assert np.isclose(k.earned(world(850), made, 72)[0], 0.2 - k.COST) and np.isclose(k.earned(world(790), made, 72)[0], -k.COST)
    assert np.isclose(k.earned(world(801), made, 72)[0], 0.2 - k.COST)  # opens at 100 and falls in its first hour


def test_sellers_receive_what_buyers_pay():
    w = world()
    w.fees[0] = 0.01  # 1% a day
    assert np.isclose(k.earned(w, np.array([[0, 800]]), 72)[0], 0.03 - k.COST)


def test_the_second_exchange_counts_only_new_events(monkeypatch, tmp_path):
    hour, day = datetime(2022, 5, 1, 9, tzinfo=timezone.utc), timedelta(days=1)
    (tmp_path / "bithumb.json").write_text(json.dumps({"ABC": hour.isoformat(), "XYZ": hour.isoformat(), "OLD": "earlier", "NEW": None, "FAR": hour.isoformat()}))
    (tmp_path / "coinbase.json").write_text(json.dumps({"XYZ": (hour + 10 * day).isoformat(), "FAR": (hour + 40 * day).isoformat()}))
    monkeypatch.setattr(k, "NOTICES", tmp_path / "upbit.json")
    monkeypatch.setattr(k, "events", lambda known, quiet_days: [("added", "ABC", hour - 20 * day, True), ("warned", "XYZ", hour, True), ("added", "FAR", hour - 31 * day, True)])
    known = {"ABC", "XYZ", "OLD", "NEW", "FAR"}
    assert [(e[1], e[2] - hour) for e in k.first_trades("bithumb", known)] == [("XYZ", timedelta(hours=1)), ("FAR", timedelta(hours=1))]
    assert [e[1] for e in k.first_trades("coinbase", known)] == ["FAR"]  # XYZ had begun at Bithumb ten days before
