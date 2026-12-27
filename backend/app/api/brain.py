"""The evolving brain as a picture: its real connections, and what it thinks of each coin right now."""
import logging
import math
import re
import time

import httpx
import numpy as np
from sqlalchemy import select

from app.api.evolution import FRESH, REPORT, RETRY
from app.config import settings
from app.database.connection import Session
from app.database.tables import Candle
from app.traders.brain import BUY_ABOVE, HIDDEN, STYLES, WEIGHTS, think
from app.traders.signals import ACCOUNT_SIGNALS, SIGNALS, WARMUP, build_signals

log = logging.getLogger("brain")
LIST = "https://api.github.com/repos/SHIV5125/ai-trading-school/contents/councils?ref=evolution"
FILE = re.compile(r"\d{4}-\d{2}-\d{2}\.json")
_saved: dict = {"next": 0.0, "value": None}


def clean(council: dict) -> dict:
    """Checked, because the file comes from the internet."""
    members = [{"style": m["style"], "weights": [float(w) for w in m["weights"]]} for m in council["members"]]
    if not members or any(m["style"] not in STYLES or len(m["weights"]) != WEIGHTS or not all(map(math.isfinite, m["weights"])) for m in members):
        raise ValueError("not a council this version understands")
    return {"name": str(council["name"])[:20], "generations": int(council["generations"]), "members": members}


def newest_council() -> dict | None:
    if time.time() < _saved["next"]:
        return _saved["value"]
    try:
        with httpx.Client(timeout=8) as client:
            names = [f["name"] for f in client.get(LIST).raise_for_status().json() if FILE.fullmatch(f["name"])]
            _saved["value"] = clean(client.get(f"{REPORT}/councils/{max(names)}").raise_for_status().json())
        _saved["next"] = time.time() + FRESH
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        log.warning("The evolving brain could not be read: %r", error)
        _saved["next"] = time.time() + RETRY
    return _saved["value"]


def thoughts(member: dict, market: np.ndarray) -> dict:
    """Every step of one network for a trader without coins. `wires` is how hard each signal pushes: above 0 to buy."""
    weights, mask = np.array(member["weights"]), STYLES[member["style"]].mask
    table = weights[: HIDDEN * (len(SIGNALS) + 1)].reshape(HIDDEN, -1)
    out = weights[-HIDDEN - 1:-1]
    signals = np.concatenate([market, np.zeros(len(ACCOUNT_SIGNALS))])
    parts = table[:, :-1] * signals * mask
    total = parts.sum(axis=1) + table[:, -1]
    neurons = out * total / (1 + np.abs(total))
    vote = float(think(weights, mask, market, 0.0, 0.0, 0.0))
    return {"style": member["style"], "vote": round(vote, 4), "neurons": neurons.round(4).tolist(), "wires": (parts * out[:, None]).round(4).tolist()}


def last_signals(symbol: str) -> tuple[np.ndarray, object]:
    """The newest finished candle. No signal looks further back than the warm-up."""
    with Session() as db:
        rows = db.execute(select(Candle.open_time, Candle.high, Candle.close, Candle.volume).filter_by(symbol=symbol, interval=settings.interval)
                          .order_by(Candle.open_time.desc()).limit(WARMUP + 60)).all()[::-1]
    if len(rows) <= WARMUP:
        raise ValueError(f"not enough candles for {symbol}")
    high, close, volume = (np.array([[float(r[k]) for r in rows]]) for k in (1, 2, 3))
    return build_signals(high, close, volume)[0, -1], rows[-1][0]


def read_brain() -> dict | None:
    council = newest_council()
    if council is None:
        return None
    coins = {}
    for symbol in settings.symbols:
        try:
            market, candle = last_signals(symbol)
        except ValueError:
            continue
        members = [thoughts(m, market) for m in council["members"]]
        vote = sum(m["vote"] for m in members) / len(members)
        coins[symbol] = {"candle": candle, "signals": market.round(3).tolist(), "members": members, "vote": round(vote, 4), "buy": vote > BUY_ABOVE}
    return {"name": council["name"], "generations": council["generations"], "signals": SIGNALS, "buy_above": BUY_ABOVE,
            "sees": {name: STYLES[name].mask.tolist() for name in {m["style"] for m in council["members"]}}, "coins": coins}
