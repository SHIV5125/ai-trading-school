"""What a trader with years behind them would remember: how often the price was higher a week after a situation like today's.

Counted from Bitcoin and Ethereum, 2018 to February 2026, so before the first day of the school (research/ai_school.py). A new count: python -m app.analyst.experience
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.config import settings
from app.market_data.history import History

FILE = Path(__file__).with_name("experience.json")
UNTIL = datetime(2026, 3, 1, tzinfo=timezone.utc)
WEEK, MONTH, AVERAGE = 42, 180, 200  # candles of 4 hours
NAMES = {"BTCUSDT": "Bitcoin", "ETHUSDT": "Ethereum"}
WEEKS = ("a week with a clear fall", "a quiet week", "a week with a clear rise")


def situation(close: np.ndarray) -> str:
    """Above or below its average of 33 days, and the last week measured against how much this coin usually moves."""
    usual = float(np.std(np.diff(np.log(close[-MONTH - 1 :])))) * WEEK**0.5
    week = float(np.log(close[-1] / close[-1 - WEEK])) / usual if usual else 0.0
    return f"{'above' if close[-1] > close[-AVERAGE:].mean() else 'below'} its average of the last 33 days after {WEEKS[(week > -0.5) + (week > 0.5)]}"


def count(history: History) -> dict[str, dict[str, float]]:
    """Once a day at midnight UTC, only when the week after it was over before UNTIL and no candle is missing around it."""
    found, limit = {}, int(UNTIL.timestamp() * 1000)
    for i in range(AVERAGE, len(history.time) - WEEK):
        whole = history.time[i + WEEK] - history.time[i - AVERAGE] == (AVERAGE + WEEK) * 14_400_000
        if whole and datetime.fromtimestamp(history.time[i] / 1000, timezone.utc).hour == 20 and history.time[i + WEEK] + 14_400_000 <= limit:
            for close in history.close:
                move = close[i + WEEK] / close[i] - 1
                for key in (situation(close[: i + 1]), "all"):
                    found.setdefault(key, []).append(move)
    return {key: {"weeks": round(len(m) / 7), "higher": round(float(np.mean(np.array(m) > 0)), 3), "average": round(float(np.mean(m)), 4)} for key, m in found.items()}


def describe_experience(history: History, prices: dict[str, float]) -> str:
    table = json.loads(FILE.read_text(encoding="utf-8"))
    lines = ["What happened after situations like this (Bitcoin and Ethereum, 2018 to February 2026)"]
    for k, symbol in enumerate(settings.symbols):
        now = situation(np.append(history.close[k], prices[symbol]))
        if past := table.get(now):
            lines.append(f"- {NAMES.get(symbol, symbol)} is {now}. {past['weeks']} weeks began like that: the price was higher a week later in {past['higher']:.0%} of them, {past['average']:+.1%} on average.")
    usual = table["all"]
    lines.append(f"- Any week: higher in {usual['higher']:.0%}, {usual['average']:+.1%} on average. The past is a hint, not a promise.")
    return "\n".join(lines)


if __name__ == "__main__":
    from app.market_data.history import load_history

    FILE.write_text(json.dumps(count(load_history()), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(FILE.read_text(encoding="utf-8"))
