"""What came after each choice of the AI traders: the prices before and after it, and whether it was right. The same judgement the traders that learn are given."""
from datetime import datetime

from sqlalchemy import select

from app.analyst.memory import AHEAD, was_right, what_it_did
from app.config import settings
from app.database.tables import Candle, LiveCandle, LiveDecision
from app.market_data.binance import INTERVALS

BEFORE = 18  # candles shown before a choice: 3 days
SIZE = INTERVALS[settings.interval]


def what_came_after(db, rows: list[LiveDecision]) -> dict[tuple[int, datetime], dict[str, dict]]:
    """Trader and candle -> coin -> what it did, how the price moved until 24 hours later (or until now) and if that was right (None: not known yet).
    `path` are prices as a difference to the price at the choice, which is number `at`."""
    if not rows:
        return {}
    prices: dict[str, dict[datetime, tuple[float, float]]] = {s: {} for s in settings.symbols}
    first, last = min(d.candle for d in rows), max(d.candle for d in rows)
    for symbol, at, opened, close in db.execute(select(Candle.symbol, Candle.open_time, Candle.open, Candle.close).where(
            Candle.interval == settings.interval, Candle.symbol.in_(settings.symbols), Candle.open_time >= first - BEFORE * SIZE, Candle.open_time <= last + AHEAD * SIZE)):
        prices[symbol][at] = float(opened), float(close)
    owned = {(a.trader_id, a.candle): set(a.positions) for a in db.scalars(select(LiveCandle).where(LiveCandle.candle >= first, LiveCandle.candle <= last))}
    return {(d.trader_id, d.candle): {s: one_coin(d, s, prices[s], s in owned.get((d.trader_id, d.candle), ())) for s in settings.symbols} for d in rows}


def one_coin(d: LiveDecision, symbol: str, price: dict[datetime, tuple[float, float]], held: bool) -> dict:
    choice = d.choices[symbol]
    did = what_it_did("wait" if choice["action"] == "buy" and not choice["percent"] else choice["action"], held)  # a buy of 0% places no order
    times = [d.candle + n * SIZE for n in range(-BEFORE, AHEAD + 1)]
    known = [t for t in times if t in price]
    here = price.get(d.candle, (0, 0))[1]
    after = [t for t in known if t > d.candle]
    move = price[after[-1]][1] / price[after[0]][0] - 1 if after else None
    over = bool(after) and after[-1] == times[-1]
    return {"did": did, "move": move, "right": bool(was_right(did, move)) if over else None,
            "path": [round(price[t][1] / here - 1, 5) for t in known] if here else [], "at": sum(t < d.candle for t in known)}
