"""Puts a trained brain to work on live prices, starting with the candle forming now.

Run: python -m app.live.hire --brain 1 --name "Council"
     python -m app.live.hire --analysts qwen3.5:4b (two AI traders: one reads news, one does not)
     python -m app.live.hire --learner qwen3.5:4b  (an AI trader shown how its own past choices turned out)
    python -m app.live.hire --careful qwen3.5:9b  (an AI trader that must know its own account before it may trade)
"""
import argparse
from datetime import datetime, timezone

from app.config import settings
from app.database.connection import Session
from app.database.tables import Brain, LiveTrader
from app.market_data.binance import INTERVALS


def forming_candle(now: datetime) -> datetime:
    """Open time of the candle that has not finished yet, so its close is still unknown to everyone."""
    size = INTERVALS[settings.interval].total_seconds()
    return datetime.fromtimestamp(now.timestamp() // size * size, timezone.utc)


def hire(brain_id: int, name: str) -> None:
    with Session.begin() as db:
        brain = db.get(Brain, brain_id)
        if brain is None:
            raise SystemExit(f"There is no brain {brain_id}")
        if brain.settings.get("interval", "4h") != settings.interval:
            raise SystemExit(f"Brain {brain_id} was trained on {brain.settings['interval']} candles, but live trading uses {settings.interval}")
        db.add(LiveTrader(name=name, brain_id=brain_id, first_candle=forming_candle(datetime.now(timezone.utc))))


def hire_analysts(model: str) -> None:
    """The same model twice. The one without news shows whether the news helps."""
    first = forming_candle(datetime.now(timezone.utc))
    with Session.begin() as db:
        for name, reads_news in (("AI with news", True), ("AI without news", False)):
            db.add(LiveTrader(name=name, analyst={"model": model, "reads_news": reads_news}, first_candle=first))


def hire_learner(model: str) -> None:
    """Sees what "AI without news" sees, plus how its own past choices turned out. Comparing the two shows whether learning helps."""
    with Session.begin() as db:
        db.add(LiveTrader(name="AI that learns", analyst={"model": model, "reads_news": False, "learns": True},
                          first_candle=forming_candle(datetime.now(timezone.utc))))


def hire_careful(model: str, news: bool = False, daily: bool = False, experience: bool = False, words: bool = False, weekly: bool = False, thinks: bool = False, mirror: bool = False, forecasts: bool = False) -> None:
    """Sees prices and the results of its own past choices, and may only trade after it has said correctly what it owns (app/analyst/careful.py).
    Give it exactly the skills of the version that did best at school (research/ai_school.py).
    `forecasts`: another kind of trader, which only says how likely a rise is (app/analyst/forecaster.py). It counts as careful too, because it uses the larger model after the others."""
    skills = {"careful": True} | {k: True for k, v in (("daily", daily or weekly), ("weekly", weekly), ("experience", experience), ("words", words), ("thinks", thinks), ("mirror", mirror), ("forecasts", forecasts)) if v}
    with Session.begin() as db:
        db.add(LiveTrader(name="Forecaster" if forecasts else "Careful AI", analyst={"model": model, "reads_news": news, **skills}, first_candle=forming_candle(datetime.now(timezone.utc))))


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--brain", type=int)
    options.add_argument("--name")
    options.add_argument("--analysts", metavar="MODEL")
    options.add_argument("--learner", metavar="MODEL")
    options.add_argument("--careful", metavar="MODEL")
    options.add_argument("--news", action="store_true", help="the careful one reads news")
    options.add_argument("--daily", action="store_true", help="the careful one decides once a day")
    options.add_argument("--weekly", action="store_true", help="the careful one decides once a week")
    options.add_argument("--experience", action="store_true", help="the careful one knows what happened after situations like today's")
    options.add_argument("--words", action="store_true", help="the careful one may only do what its own reason says")
    options.add_argument("--thinks", action="store_true", help="the careful one thinks before it answers, which takes minutes")
    options.add_argument("--mirror", action="store_true", help="the careful one is told its own habits")
    options.add_argument("--forecasts", action="store_true", help="the careful one only says how likely a rise is, a fixed rule trades (at school: with --daily --experience)")
    chosen = options.parse_args()
    if chosen.analysts:
        hire_analysts(chosen.analysts)
    elif chosen.learner:
        hire_learner(chosen.learner)
    elif chosen.careful:
        hire_careful(chosen.careful, chosen.news, chosen.daily, chosen.experience, chosen.words, chosen.weekly, chosen.thinks, chosen.mirror, chosen.forecasts)
    elif chosen.brain and chosen.name:
        hire(chosen.brain, chosen.name)
    else:
        options.error("give --analysts, --learner, --careful, or both --brain and --name")
    print("Hired")
