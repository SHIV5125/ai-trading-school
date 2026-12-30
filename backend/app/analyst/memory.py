"""What an analyst that learns is told about its own past choices, and how each one turned out.

The program does the arithmetic and says what was right, not the model. Only results that are already known are
included: a choice is judged by the price from the next open (when it would be filled) to 24 hours later. A trader that decides once a week
is judged by the whole week: the next day says little about its choice, and would teach it to be impatient.
"""
from datetime import datetime, timedelta

import numpy as np

from app.config import settings
from app.database.tables import LiveDecision, LiveFill
from app.engine.rules import Rules
from app.market_data.history import History

NAMES = {"BTCUSDT": "Bitcoin", "ETHUSDT": "Ethereum"}
AHEAD = 6  # candles, so 24 hours
WEEK = 41  # candles, to the last price it can know when it decides again 7 days later
LATEST, REASON_LENGTH = 6, 120  # keeps this part short enough for the model
THERE_AND_BACK = 2 * Rules().cost  # a rise smaller than this is not worth buying for
SOON = timedelta(days=2)  # a coin bought back this soon should not have been sold
DID = ("bought", "kept", "sold", "stayed in cash")


def outcomes(decisions: list[LiveDecision], history: History, ahead: int = AHEAD) -> list[tuple[LiveDecision, dict[str, float]]]:
    """Each choice whose next 24 hours (or `ahead` candles) are over, with the price move of every coin in that time."""
    known = []
    for d in decisions:
        opened = int(d.candle.timestamp() * 1000)
        i = int(np.searchsorted(history.time, opened))
        if i + ahead < len(history.time) and history.time[i] == opened:
            known.append((d, {s: history.close[k, i + ahead] / history.open[k, i + 1] - 1 for k, s in enumerate(settings.symbols)}))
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


def describe_memory(decisions: list[LiveDecision], held: dict[datetime, set[str]], history: History, reasons: bool = True, weekly: bool = False) -> str:
    """`held` says which coins were owned when each choice was made. Without reasons nothing that comes from the news is repeated."""
    known = outcomes(decisions, history, WEEK if weekly else AHEAD)
    if not known:
        return "Your past choices\n- None has a known result yet."
    done = [(d, {s: (what_it_did(d.choices[s]["action"], s in held.get(d.candle, ())), move[s]) for s in settings.symbols}) for d, move in known]
    lines = [f"Each choice is judged by the price {'at the end of its week' if weekly else '24 hours later'}, costs included."]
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


def describe_habits(fills: list[LiveFill], now: datetime) -> str:
    """A mirror: what the trader's own purchases and sales have in common, counted by the program. At school the small trader sold nearly every
    small loss and bought the same coin back a day later, and never noticed (docs/findings.md, "The school of the AI traders")."""
    if not fills:
        return "Your habits\n- You have not traded yet."
    bought, sold, finished, back = {}, {}, [], []
    for f in fills:
        if f.quantity > 0:
            if f.symbol in sold and f.candle - sold[f.symbol].candle <= SOON:
                back.append(f.price / sold[f.symbol].price - 1)
            bought[f.symbol] = f
        elif first := bought.pop(f.symbol, None):
            finished.append((f.cash_change / -first.cash_change - 1, (f.candle - first.candle) / timedelta(days=1)))
            sold[f.symbol] = f
    costs, days = sum(abs(f.quantity) * f.price * Rules().cost for f in fills), max(1, round((now - fills[0].candle) / timedelta(days=1)))
    lines = [f"- {len(fills)} purchases and sales in {days} days. They cost you ${costs:,.0f}."]
    for name, some in (("lost", [d for r, d in finished if r <= 0]), ("earned", [d for r, d in finished if r > 0])):
        if some:
            lines.append(f"- {len(some)} of {len(finished)} finished trades {name} money, after {np.mean(some):.0f} days on average.")
    if back:
        lines.append(f"- {len(back)} time{'s' if len(back) > 1 else ''} you bought a coin back within {SOON.days} days after selling it, at a price {abs(np.mean(back)):.1%} {'higher' if np.mean(back) > 0 else 'lower'} on average, "
                     f"and paid {THERE_AND_BACK:.2%} in costs each time.")
    return "Your habits, counted by the program\n" + "\n".join(lines) + "\nIf a habit costs you money, change it."
