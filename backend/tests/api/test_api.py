from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.api import main
from app.api.main import app
from app.database.tables import Brain, LiveCandle, LiveDecision, LiveFill, LiveTrader
from app.engine.exchange import close_candle, new_account, new_fills, open_candle
from app.engine.rules import Rules
from app.live.hire import forming_candle
from app.market_data.ingest import save

FOUR_HOURS = timedelta(hours=4)
NOW = forming_candle(datetime.now(timezone.utc))


@pytest.fixture
def client(empty_database):
    """One trader that began two candles ago: bought, then sold at a loss."""
    first, second = NOW - 2 * FOUR_HOURS, NOW - FOUR_HOURS
    for symbol, price in (("BTCUSDT", "100"), ("ETHUSDT", "10")):
        save([{"symbol": symbol, "interval": "4h", "open_time": first, "open": price, "high": price, "low": price, "close": price, "volume": "1"}])
    with empty_database.begin() as db:
        db.add(Brain(id=1, name="b", members=[{"style": "trend", "weights": [1.0]}], settings={}, exam={"x": 1}))
        db.flush()
        db.add(LiveTrader(id=1, name="t", brain_id=1, first_candle=first))
        db.add(LiveTrader(id=2, name="new", brain_id=1, first_candle=NOW))
        db.flush()
        db.add(LiveCandle(trader_id=1, candle=first, equity=9990.0, cash=5000.0, positions={"BTCUSDT": {"quantity": 49.9, "paid_price": 100.2}}, orders={}))
        db.add(LiveCandle(trader_id=1, candle=second, equity=9900.0, cash=9900.0, positions={}, orders={}))
        common = {"trader_id": 1, "symbol": "BTCUSDT"}
        db.add(LiveFill(**common, number=0, candle=first, reason="trader_buy", price=100, quantity=49.9, cash_change=-5000))
        db.add(LiveFill(**common, number=1, candle=second, reason="trader_sell", price=98, quantity=-49.9, cash_change=4900))
    return TestClient(app, base_url="http://localhost")


def test_overview_shows_the_latest_account(client):
    old, new = client.get("/api/overview").json()["traders"]
    assert (old["equity"], old["trades"], old["up_to_date"]) == (9900, 1, True)
    assert old["holding"]["ETHUSDT"] == pytest.approx(499.25)  # $5,000 minus 0.15%, at $10
    assert (new["equity"], new["last_candle"], new["holding"], new["up_to_date"]) == (10000, None, None, True)


def test_waiting_orders_are_carried_out_as_the_engine_does_it():
    rules, account = Rules(), new_account(2, Rules())
    closes = {"BTCUSDT": 100.0, "ETHUSDT": 10.0}
    fills, prices = new_fills(9), np.array([100.0, 10.0])
    for orders in ({"BTCUSDT": 0.4, "ETHUSDT": 0.9}, {"BTCUSDT": -1.0}):
        names = ["BTCUSDT", "ETHUSDT"]
        last = LiveCandle(equity=account.equity[0], cash=account.cash[0], orders=orders,
                          positions={s: {"quantity": account.quantity[k], "paid_price": account.paid_price[k]} for k, s in enumerate(names) if account.quantity[k] > 0})
        shown = main.after_orders(last, closes)
        for k, s in enumerate(names):
            account.order[k] = orders.get(s, 0.0)
        open_candle(account, rules, fills, 0, prices, prices)
        close_candle(account, rules, 0, prices)
        assert shown["cash"] == pytest.approx(account.cash[0])
        assert {s: p["quantity"] for s, p in shown["positions"].items()} == pytest.approx({s: account.quantity[k] for k, s in enumerate(names) if account.quantity[k] > 0})
        assert all(p["paid_price"] == pytest.approx(account.paid_price[names.index(s)]) for s, p in shown["positions"].items())
    assert main.after_orders(last, {})["positions"] == last.positions  # no price yet: nothing is guessed


def test_overview_shows_orders_as_carried_out(client, empty_database):
    with empty_database.begin() as db:
        row = db.get(LiveCandle, (1, NOW - FOUR_HOURS))
        row.orders = {"ETHUSDT": 0.5}
        db.query(main.Candle).filter_by(symbol="ETHUSDT").update({"open_time": NOW - FOUR_HOURS})
    now = client.get("/api/overview").json()["traders"][0]["now"]
    assert now["cash"] == pytest.approx(4950) and now["positions"]["ETHUSDT"]["quantity"] == pytest.approx(4950 * 0.9985 / 10)


def test_trader_that_missed_a_candle_is_not_up_to_date(client, empty_database, monkeypatch):
    monkeypatch.setattr(main, "GRACE", FOUR_HOURS * 0)  # otherwise it fails in the first minutes after a round
    with empty_database.begin() as db:
        db.query(LiveCandle).filter_by(candle=NOW - FOUR_HOURS).delete()
    assert client.get("/api/overview").json()["traders"][0]["up_to_date"] is False


def test_sales_show_profit_after_costs(client):
    sale, purchase = client.get("/api/fills").json()
    assert (sale["profit"], purchase["profit"]) == (-100, None)


def test_brains_leave_out_weights(client):
    assert client.get("/api/brains").json()[0]["members"] == [{"style": "trend"}]


def test_equity_is_in_time_order(client):
    assert [value for _, value in client.get("/api/equity").json()["1"]] == [9990, 9900]


def test_other_host_names_are_refused(client):
    assert client.get("/api/overview", headers={"Host": "evil.example"}).status_code == 400


def test_api_is_read_only():
    methods = {m for route in app.routes for m in getattr(route, "methods", None) or ()}
    assert methods <= {"GET", "HEAD"}


def row(candle, positions={}, orders={}):
    return LiveCandle(trader_id=1, candle=candle, equity=8000.0, cash=8000.0, positions=positions, orders=orders)


def test_a_sale_is_not_a_break(client, empty_database):
    assert client.get("/api/overview").json()["traders"][0]["break_until"] is None
    with empty_database.begin() as db:
        db.get(LiveCandle, (1, NOW - 2 * FOUR_HOURS)).orders = {"BTCUSDT": -1}  # this coin is held
    assert client.get("/api/overview").json()["traders"][0]["break_until"] is None


def test_the_drop_limit_starts_a_break_of_180_candles(client, empty_database):
    hit = NOW - 2 * FOUR_HOURS
    end = hit + 182 * FOUR_HOURS  # the first close at which it may decide again
    until = lambda trader: trader["break_until"] and datetime.fromisoformat(trader["break_until"])
    with empty_database.begin() as db:  # seen in the orders at once...
        db.get(LiveCandle, (1, hit)).orders = {"BTCUSDT": -1, "ETHUSDT": -1}
    assert until(client.get("/api/overview").json()["traders"][0]) == end
    with empty_database.begin() as db:  # ...and in the sale one candle later
        db.get(LiveCandle, (1, hit)).orders = {}
        db.get(LiveFill, (1, 1)).reason = "drop_limit"
    old, new = client.get("/api/overview").json()["traders"]
    assert (until(old), until(new)) == (end, None)


def test_a_break_ends(client, empty_database):
    with empty_database.begin() as db:
        db.add(row(NOW - 182 * FOUR_HOURS, orders={"BTCUSDT": -1, "ETHUSDT": -1}))
    assert client.get("/api/overview").json()["traders"][0]["break_until"] is None


def test_overview_says_when_an_ai_last_decided(client, empty_database):
    with empty_database.begin() as db:
        for candle in (NOW - 2 * FOUR_HOURS, NOW - FOUR_HOURS):
            db.add(LiveDecision(trader_id=1, candle=candle, choices={}, reason="r", story_ids=[], prompt="p"))
    old, new = client.get("/api/overview").json()["traders"]
    assert datetime.fromisoformat(old["last_decision"]) == NOW - FOUR_HOURS and new["last_decision"] is None


@pytest.mark.parametrize(("minutes", "due"), [(1, 2), (6, 1)])
def test_a_new_candle_gets_five_minutes_to_be_processed(minutes, due):
    assert main._due(NOW + timedelta(minutes=minutes)) == NOW - due * FOUR_HOURS
