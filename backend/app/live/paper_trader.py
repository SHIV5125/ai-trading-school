"""Works out what each live trader did and stores it. Fake money only.

A trader's account is always rebuilt by replaying its candles from the start, with the same engine used
in training. That makes restarts and catching up after downtime safe. Rows already stored are compared
with the rebuilt ones, and any difference stops the worker instead of rewriting the past.
"""
from datetime import datetime, timezone
from functools import partial

import numpy as np
from sqlalchemy import func, select

from app.config import settings
from app.database.connection import Session
from app.database.tables import Brain, LiveCandle, LiveDecision, LiveFill, LiveTrader
from app.engine.exchange import Reason
from app.market_data.history import History, load_history
from app.traders.brain import STYLES
from app.traders.signals import build_signals
from app.training.replay import Market, Replay, follow, replay


class RecordChanged(RuntimeError):
    """The rebuilt history no longer matches what was stored."""


def moment(ms: int) -> datetime:
    return datetime.fromtimestamp(int(ms) / 1000, timezone.utc)


def council(brain: Brain) -> tuple[np.ndarray, np.ndarray]:
    return (np.array([m["weights"] for m in brain.members], dtype=float),
            np.array([STYLES[m["style"]].mask for m in brain.members]))


def analyst_orders(decisions: list[LiveDecision], history: History) -> np.ndarray:
    """An analyst's stored choices as engine orders. A candle without a decision has no order."""
    orders = np.zeros((len(settings.symbols), len(history.time)))
    column = {int(t): i for i, t in enumerate(history.time)}
    for decision in decisions:
        i = column.get(round(decision.candle.timestamp() * 1000))
        if i is None:
            continue  # its candle is not stored yet
        for k, symbol in enumerate(settings.symbols):
            choice = decision.choices[symbol]
            orders[k, i] = {"buy": choice["percent"] / 100, "sell": -1.0, "wait": 0.0}[choice["action"]]
    return orders


def account_row(trader_id: int, candle: datetime, result: Replay) -> dict:
    account = result.account
    return {
        "trader_id": trader_id, "candle": candle,
        "equity": float(account.equity[0]), "cash": float(account.cash[0]),
        "positions": {s: {"quantity": float(account.quantity[k]), "paid_price": float(account.paid_price[k])}
                      for k, s in enumerate(settings.symbols) if account.quantity[k] > 0},
        "orders": {s: float(account.order[k]) for k, s in enumerate(settings.symbols) if account.order[k] != 0},
    }


def fill_rows(trader_id: int, history: History, result: Replay) -> list[dict]:
    f = result.fills
    return [
        {"trader_id": trader_id, "number": n, "candle": moment(history.time[f.candle[n]]),
         "symbol": settings.symbols[f.coin[n]], "reason": Reason(int(f.reason[n])).name.lower(),
         "price": float(f.price[n]), "quantity": float(f.quantity[n]), "cash_change": float(f.cash_change[n])}
        for n in range(len(f.candle))
    ]


def check_unchanged(name: str, stored: LiveCandle | None, fills: list[LiveFill], rebuilt: dict, rows: list[dict]) -> None:
    same = stored is None or np.isclose(stored.equity, rebuilt["equity"], rtol=1e-9)
    same = same and len(fills) <= len(rows) and all(
        old.candle == new["candle"] and old.symbol == new["symbol"] and old.reason == new["reason"]
        and np.isclose(old.price, new["price"], rtol=1e-9) and np.isclose(old.quantity, new["quantity"], rtol=1e-9)
        for old, new in zip(fills, rows)
    )
    if not same:
        raise RecordChanged(f"{name}: rebuilt trades differ from the stored record. Nothing was overwritten.")


def update_all() -> list[str]:
    """Store everything that happened since the last update. Returns one line per trader that moved."""
    history = load_history(settings.symbols)
    market = Market(history.open, history.low, history.close, build_signals(history.high, history.close, history.volume))
    news = []
    with Session.begin() as db:
        for trader, brain in db.execute(select(LiveTrader, Brain).outerjoin(Brain, Brain.id == LiveTrader.brain_id)).all():
            if brain:
                play = partial(replay, *council(brain), market)
            else:
                decisions = db.scalars(select(LiveDecision).filter_by(trader_id=trader.id)).all()
                play = partial(follow, analyst_orders(decisions, history), market)
            start = int(np.searchsorted(history.time, trader.first_candle.timestamp() * 1000))
            last = db.scalar(select(func.max(LiveCandle.candle)).filter_by(trader_id=trader.id))
            next_new = start if last is None else int(np.searchsorted(history.time, last.timestamp() * 1000)) + 1
            if next_new >= len(history.time):
                continue
            stored_fills = db.scalars(select(LiveFill).filter_by(trader_id=trader.id).order_by(LiveFill.number)).all()
            if last is not None:
                before = play(start, next_new, record=True)
                check_unchanged(trader.name, db.get(LiveCandle, (trader.id, last)), stored_fills,
                                account_row(trader.id, last, before), fill_rows(trader.id, history, before))
            for end in range(next_new + 1, len(history.time) + 1):
                result = play(start, end, record=end == len(history.time))
                db.add(LiveCandle(**account_row(trader.id, moment(history.time[end - 1]), result)))
            for row in fill_rows(trader.id, history, result)[len(stored_fills):]:
                db.add(LiveFill(**row))
            news.append(f"{trader.name}: ${result.account.equity[0]:,.2f}, {len(history.time) - next_new} new candle(s)")
    return news
