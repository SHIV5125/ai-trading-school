"""The final exam: the newest prices, never used for practice or for picking champions."""
import numpy as np

from app.config import settings
from app.engine.rules import Rules
from app.market_data.history import load_history
from app.traders.brain import STYLES, WEIGHTS
from app.traders.signals import build_signals
from app.training.lessons import PICKING_ENDS, Lessons
from app.training.replay import Market, replay

RANDOM_TRADERS = 200


def live_pair(interval: str = "4h") -> tuple[Market, int, int]:
    """Bitcoin and Ethereum together, exactly as traded live, with the first and last exam candle."""
    coins = load_history(settings.symbols, interval)
    market = Market(coins.open, coins.low, coins.close, build_signals(coins.high, coins.close, coins.volume))
    return market, int(np.searchsorted(coins.time, PICKING_ENDS)), len(coins.time)


def buy_and_hold(market: Market, start: int, end: int) -> float:
    """Return from splitting the money evenly between the coins and never selling."""
    keep = (1 - Rules().cost) ** 2
    return float(np.mean(market.close[:, end - 1] / market.open[:, start]) * keep - 1)


def take_exam(weights: np.ndarray, masks: np.ndarray, lessons: Lessons, pair: tuple[Market, int, int], rules: Rules = Rules()) -> dict:
    market, start, end = pair
    result = replay(weights, masks, market, start, end, rules)
    earned = float(result.account.equity[0] / Rules().start_cash - 1)

    random = np.random.default_rng(2026)
    styles = list(STYLES.values())
    lucky = sum(
        replay(random.normal(0, 0.7, WEIGHTS), styles[n % len(styles)].mask, market, start, end, rules).account.equity[0]
        >= result.account.equity[0]
        for n in range(RANDOM_TRADERS)
    )
    per_coin, holding = [], []
    for a, b in lessons.exam:
        per_coin.append(replay(weights, masks, lessons.market, a, b, rules).account.equity[0] / Rules().start_cash - 1)
        holding.append(buy_and_hold(lessons.market, a, b))
    per_coin, holding = np.array(per_coin), np.array(holding)
    return {
        "live_pair": {
            "return": earned, "worst_drop": float(result.account.worst_drop[0]), "trades": int(result.account.trades[0]),
            "buy_and_hold": buy_and_hold(market, start, end), "random_as_good": lucky / RANDOM_TRADERS,
        },
        "all_coins": {
            "coins": len(per_coin), "average_return": float(per_coin.mean()), "median_return": float(np.median(per_coin)),
            "made_money": float((per_coin > 0).mean()), "beat_holding": float((per_coin > holding).mean()),
            "average_buy_and_hold": float(holding.mean()),
        },
    }
