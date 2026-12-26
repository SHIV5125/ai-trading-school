"""The fixed rules of the fake exchange. Traders cannot change these."""
from typing import NamedTuple


class Rules(NamedTuple):
    start_cash: float = 10_000.0
    cost: float = 0.0015  # 0.10% fee + 0.05% slippage, paid on every buy and sell
    max_position: float = 0.5  # largest share of the account in one coin
    min_order: float = 10.0  # smaller buys are ignored
    stop_loss: float = 0.08  # sell when a coin falls this far below what was paid
    cooldown_candles: int = 6  # no re-buying a coin this long after its stop loss
    max_drop: float = 0.15  # sell everything when the account falls this far from its peak
    pause_candles: int = 180  # break after that: 30 days of 4-hour candles
