"""What an analyst that learns is told about its own past choices, and how each one turned out.

The program does the arithmetic and says what was right, not the model. Only results that are already known are
included: a choice is judged by the price from the next open (when it would be filled) to 24 hours later.
"""
from datetime import datetime

import numpy as np

from app.config import settings
from app.database.tables import LiveDecision
from app.engine.rules import Rules
from app.market_data.history import History

NAMES = {"BTCUSDT": "Bitcoin", "ETHUSDT": "Ethereum"}
AHEAD = 6  # candles, so 24 hours
LATEST, REASON_LENGTH = 6, 120  # keeps this part short enough for the model
THERE_AND_BACK = 2 * Rules().cost  # a rise smaller than this is not worth buying for
DID = ("bought", "kept", "sold", "stayed in cash")


def outcomes(decisions: list[LiveDecision], history: History) -> list[tuple[LiveDecision, dict[str, float]]]:
    """Each choice whose next 24 hours are over, with the price move of every coin in that time."""
    known = []
    for d in decisions:
        opened = int(d.candle.timestamp() * 1000)
        i = int(np.searchsorted(history.time, opened))
        if i + AHEAD < len(history.time) and history.time[i] == opened:
            known.append((d, {s: history.close[k, i + AHEAD] / history.open[k, i + 1] - 1 for k, s in enumerate(settings.symbols)}))
    return known


def what_it_did(action: str, held: bool) -> str:
    """The same word can mean different things: waiting keeps a coin you own, and keeps you in cash otherwise."""
    if held:
        return "sold" if action == "sell" else "kept"
    return "bought" if action == "buy" else "stayed in cash"


def was_right(did: str, move: float) -> bool:
    return move > THERE_AND_BACK if did == "bought" else move > 0 if did == "kept" else move <= THERE_AND_BACK


def meaning(did: str, move: float) -> str:
    if did in ("bought", "kept"):
        return "right" if was_right(did, move) else "wrong, it lost money" if move <= 0 else "wrong, the rise was smaller than the costs"
    return "right, avoided a fall" if move < 0 else "right, nothing worth buying" if was_right(did, move) else "wrong, missed a rise"


def describe_memory(decisions: list[LiveDecision], held: dict[datetime, set[str]], history: History, reasons: bool = True) -> str:
    """`held` says which coins were owned when each choice was made. Without reasons nothing that comes from the news is repeated."""
    known = outcomes(decisions, history)
    if not known:
        return "Your past choices\n- None has a known result yet."
    done = [(d, {s: (what_it_did(d.choices[s]["action"], s in held.get(d.candle, ())), move[s]) for s in settings.symbols}) for d, move in known]
    lines = ["Each choice is judged by the price 24 hours later, costs included."]
    for symbol in settings.symbols:
        for did in DID:
            moves = [did_what[symbol][1] for _, did_what in done if did_what[symbol][0] == did]
            if moves:
                lines.append(f"- {NAMES.get(symbol, symbol)}, {did}: right {sum(was_right(did, m) for m in moves)} of {len(moves)} times. "
                             f"The price then moved {np.mean(moves):+.1%} on average.")
    lines.append("Your latest judged choices, oldest first:")
    for d, did_what in done[-LATEST:]:
        result = "; ".join(f"{NAMES.get(s, s)}: {did}, price then {move:+.1%} ({meaning(did, move)})" for s, (did, move) in did_what.items())
        reason = " ".join(d.reason.split())
        lines.append(f"- {result}." + (f" Your reason: {reason[:REASON_LENGTH]}{'...' if len(reason) > REASON_LENGTH else ''}" if reasons else ""))
    lines.append("If you keep making the same mistake, change what you do. One or two results can be luck.")
    return "Your past choices\n" + "\n".join(lines)
