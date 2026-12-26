"""What a trader can see about each coin. Candle i only uses candles up to and including i."""
import numpy as np
from numba import njit

WARMUP = 200  # candles needed before the first signal
MARKET_SIGNALS = (
    "Last candle move", "1-day move", "1-week move", "1-month move", "Price vs 50-candle average",
    "Price vs 200-candle average", "RSI (overbought/oversold)", "Drop from 1-month high",
    "Volatility change", "Volume change",
)
ACCOUNT_SIGNALS = ("Already holding", "Open profit/loss", "Memory of recent results")
SIGNALS = MARKET_SIGNALS + ACCOUNT_SIGNALS


@njit(cache=True)
def _mean(values, end, size):
    total = 0.0
    for k in range(end - size + 1, end + 1):
        total += values[k]
    return total / size


@njit(cache=True)
def _spread(moves, end, size):
    """Standard deviation, never exactly zero."""
    mean, total = _mean(moves, end, size), 0.0
    for k in range(end - size + 1, end + 1):
        total += (moves[k] - mean) ** 2
    return np.sqrt(total / size) + 1e-6


@njit(cache=True)
def coin_signals(high, close, volume):
    """Signals for one coin, shape (candles, 10). Rows before WARMUP stay zero."""
    count = len(close)
    out = np.zeros((count, 10))
    moves = np.zeros(count)
    for i in range(1, count):
        moves[i] = np.log(close[i] / close[i - 1])
    for i in range(WARMUP, count):
        volatility = _spread(moves, i, 100)
        for slot, size in enumerate((1, 6, 42, 180)):
            out[i, slot] = np.log(close[i] / close[i - size]) / (volatility * np.sqrt(size))
        out[i, 4] = (close[i] / _mean(close, i, 50) - 1) / (volatility * 7)
        out[i, 5] = (close[i] / _mean(close, i, 200) - 1) / (volatility * 14)
        ups, downs, top = 0.0, 0.0, 0.0
        for k in range(i - 13, i + 1):
            if moves[k] > 0:
                ups += moves[k]
            else:
                downs -= moves[k]
        for k in range(i - 179, i + 1):
            top = max(top, high[k])
        out[i, 6] = (ups / (ups + downs + 1e-9) - 0.5) * 4
        out[i, 7] = (close[i] / top - 1) * 5
        out[i, 8] = np.log(_spread(moves, i, 20) / volatility) * 2
        out[i, 9] = np.log((_mean(volume, i, 6) + 1e-9) / (_mean(volume, i, 100) + 1e-9))
        for slot in range(10):
            out[i, slot] = max(-3.0, min(3.0, out[i, slot]))
    return out


def build_signals(high: np.ndarray, close: np.ndarray, volume: np.ndarray) -> np.ndarray:
    """Signals for all coins. Inputs are (coins, candles); output is (coins, candles, 10)."""
    return np.stack([coin_signals(high[k], close[k], volume[k]) for k in range(len(close))])
