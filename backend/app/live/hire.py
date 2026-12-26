"""Puts a trained brain to work on live prices, starting with the candle forming now.

Run: python -m app.live.hire --brain 1 --name "Council"
     python -m app.live.hire --analysts qwen3:4b   (two AI traders: one reads news, one does not)
     python -m app.live.hire --learner qwen3:4b    (an AI trader shown how its own past choices turned out)
     python -m app.live.hire --prototype ..\\data\\state.json   (brings over the first four traders)
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app.config import settings
from app.database.connection import Session
from app.database.tables import Brain, LiveTrader
from app.live.paper_trader import moment
from app.market_data.binance import INTERVALS
from app.traders.brain import STYLES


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


def hire_prototype(path: Path) -> None:
    """Copy the prototype's champions with their original live start, so their record continues."""
    state = json.loads(path.read_text(encoding="utf-8"))
    with Session.begin() as db:
        for champion in state["champions"]:
            name = f"{STYLES[champion['fam']].name} (prototype)"
            if db.scalar(select(LiveTrader).filter_by(name=name)):
                continue
            brain = Brain(name=name, members=[{"style": champion["fam"], "weights": champion["genome"]}],
                          settings={"source": "prototype", "school": state["schools"]}, exam={"prototype": champion["exam"]})
            db.add(brain)
            db.flush()
            db.add(LiveTrader(name=name, brain_id=brain.id, first_candle=moment(state["liveFrom"])))


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--prototype", type=Path)
    options.add_argument("--brain", type=int)
    options.add_argument("--name")
    options.add_argument("--analysts", metavar="MODEL")
    options.add_argument("--learner", metavar="MODEL")
    chosen = options.parse_args()
    if chosen.prototype:
        hire_prototype(chosen.prototype)
    elif chosen.analysts:
        hire_analysts(chosen.analysts)
    elif chosen.learner:
        hire_learner(chosen.learner)
    elif chosen.brain and chosen.name:
        hire(chosen.brain, chosen.name)
    else:
        options.error("give --prototype, --analysts, --learner, or both --brain and --name")
    print("Hired")
