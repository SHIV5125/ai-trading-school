"""Is a live trader skilled, or did it just get lucky?

Each account's return per candle is split into the part explained by the market moving (half Bitcoin, half
Ethereum) and the rest. Only the rest can be skill. The bar is high (t of 3, not the usual 2) because there are
several traders and the dashboard is looked at every day, and both make a lucky streak easier to find.
"""
import numpy as np
from sqlalchemy import select

from app.config import settings
from app.database.connection import Session
from app.database.tables import Candle, LiveCandle, LiveTrader
from app.engine.rules import Rules

ENOUGH_CANDLES = 180  # 30 days
CONVINCING = 3.0
CANDLES_PER_YEAR = 365 * 6


def extra_return(returns: np.ndarray, market: np.ndarray) -> tuple[float, float]:
    """Average return per candle not explained by the market, and its t value (allowing for calm and wild times)."""
    x = np.column_stack([np.ones(len(market)), market])
    inverse = np.linalg.pinv(x.T @ x)
    weights = inverse @ x.T @ returns
    left = (returns - x @ weights)[:, None] * x
    error = np.sqrt((inverse @ (left.T @ left) @ inverse)[0, 0])
    return float(weights[0]), float(weights[0] / error) if error > 1e-12 else 0.0


def judge(returns: np.ndarray, market: np.ndarray) -> dict:
    if len(returns) < ENOUGH_CANDLES:
        return {"verdict": "too_early", "days": len(returns) // 6, "days_needed": ENOUGH_CANDLES // 6}
    if not returns.any():
        return {"verdict": "never_traded", "days": len(returns) // 6}
    extra, t = extra_return(returns, market)
    verdict = "skill" if t > CONVINCING else "harmful" if t < -CONVINCING else "cannot_tell"
    return {"verdict": verdict, "days": len(returns) // 6, "extra_per_year": extra * CANDLES_PER_YEAR, "t": t}


def verdicts() -> dict:
    """One verdict per trader, and one each for whether news and learning helped the AI."""
    with Session() as db:
        traders = db.scalars(select(LiveTrader).order_by(LiveTrader.id)).all()
        if not traders:
            return {"traders": {}, "news": None, "learning": None}
        closes: dict = {}
        first = min(t.first_candle for t in traders)
        for time, symbol, opened, close in db.execute(select(Candle.open_time, Candle.symbol, Candle.open, Candle.close).where(
                Candle.interval == settings.interval, Candle.symbol.in_(settings.symbols), Candle.open_time >= first)):
            closes.setdefault(time, {})[symbol] = float(close) / float(opened) - 1
        market = {time: np.mean(list(moves.values())) for time, moves in closes.items() if len(moves) == len(settings.symbols)}
        returns: dict[int, dict] = {t.id: {} for t in traders}
        before = {t.id: Rules().start_cash for t in traders}
        for trader_id, candle, equity in db.execute(select(LiveCandle.trader_id, LiveCandle.candle, LiveCandle.equity).order_by(LiveCandle.candle)):
            returns[trader_id][candle] = equity / before[trader_id] - 1
            before[trader_id] = equity
    result = {}
    for t in traders:
        times = [c for c in returns[t.id] if c in market]
        result[t.id] = judge(np.array([returns[t.id][c] for c in times]), np.array([market[c] for c in times]))
    analysts = {(t.analyst["reads_news"], t.analyst.get("learns", False)): t.id
                for t in traders if t.analyst and not t.analyst.get("careful")}  # that one has another model, so it is no fair comparison
    plain = analysts.get((False, False))

    def helps(other: int | None) -> dict | None:
        """Judges the difference between an analyst with something extra and the plain one."""
        if other is None or plain is None:
            return None
        extra, base = returns[other], returns[plain]
        times = [c for c in extra if c in base and c in market]
        return judge(np.array([extra[c] - base[c] for c in times]), np.array([market[c] for c in times]))

    return {"traders": result, "news": helps(analysts.get((True, False))), "learning": helps(analysts.get((False, True)))}
