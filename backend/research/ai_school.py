"""The school of the AI traders: they live through past days round by round, with real prices, the live question and the live rules.

Live trading gives a first opinion after 30 days. Here a night is enough for months. The models were published before the first of these days, so they
cannot know them. Plan and marks: docs/findings.md, "The school of the AI traders". Headlines exist for the first 72 days (research/past_news.py), and only the pair with
its real names can use them.
More coins than live, so that small differences can be seen: their prices are scaled and called Bitcoin and Ethereum.

On GitHub (.github/workflows/ai-school.yml, branch ai-school/...): python -m research.ai_school live VARIANT PART PAIR FOLDER, then: python -m research.ai_school report FOLDER
"""
import argparse
import asyncio
import json
import logging
import sys
import time
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np

from app.analyst import careful, desk, forecaster
from app.analyst.careful import ask_carefully, states
from app.analyst.experience import describe_experience
from app.analyst.memory import describe_habits, describe_memory
from app.analyst.model import ask
from app.config import settings
from app.engine.rules import Rules
from app.live.paper_trader import account_row, analyst_orders, fill_rows, moment
from app.live.verdict import CANDLES_PER_YEAR, extra_return
from app.market_data.binance import BASE_URL, get_with_retry
from app.market_data.history import History
from app.traders.signals import build_signals
from app.training.replay import Market, follow
from research import past_news

log = logging.getLogger("school")
SMALL, LARGE = "qwen3.5:4b", "qwen3.5:9b"  # both published by 2 March 2026
VARIANTS = {
    "small": {"model": SMALL},  # as "AI without news" live
    "learns": {"model": SMALL, "learns": True},  # as "AI that learns" live
    "careful-small": {"model": SMALL, "careful": True},
    "careful-large": {"model": LARGE, "careful": True},
    "daily": {"model": SMALL, "careful": True, "daily": True},  # one decision a day, because costs ate the live traders
    "experienced": {"model": SMALL, "careful": True, "daily": True, "experience": True},
    "daily-large": {"model": LARGE, "careful": True, "daily": True},  # added after the entrance exam: only the larger model knows what it owns
    "experienced-large": {"model": LARGE, "careful": True, "daily": True, "experience": True},
    "words-large": {"model": LARGE, "careful": True, "daily": True, "words": True},  # must do what it says
    "all-skills": {"model": LARGE, "careful": True, "daily": True, "words": True, "experience": True},
    "weekly": {"model": LARGE, "careful": True, "daily": True, "weekly": True, "words": True, "experience": True},  # all skills, but it decides once a week. "patient" was the same, judged by the next day
    "thinks": {"model": LARGE, "careful": True, "daily": True, "weekly": True, "words": True, "experience": True, "thinks": True},  # the weekly one, but it thinks before it answers
    "mirror": {"model": LARGE, "careful": True, "daily": True, "words": True, "experience": True, "mirror": True},  # all skills, and it is told its own habits
    "all-skills-news": {"model": LARGE, "careful": True, "daily": True, "words": True, "experience": True, "news": True},
    "forecaster": {"model": LARGE, "daily": True, "forecasts": True, "experience": True},  # only says how likely a rise is, a fixed rule trades (app/analyst/forecaster.py)
    "rule": {"rule": True, "daily": True},  # no AI, only for comparison: owns a coin while it is above its average of the last 33 days
}
SKILLS = ("weekly", "experience", "mirror", "thinks")  # what the choosing rule may add to or take from "words-large"


def version(skills: set[str]) -> str:
    """The name of the version of the larger model with exactly these skills."""
    listed = [n for n, v in VARIANTS.items() if v.get("model") == LARGE and not v.get("news") and {k for k in v if k != "model"} == skills]
    return listed[0] if listed else "chosen-" + "-".join(k for k in SKILLS if k in skills)


# Practice compares skills one by one, so the rule can choose a mix that has not lived itself. Each mix is a version too, or the exam could not begin.
for _mix in (set(m) for size in range(len(SKILLS) + 1) for m in combinations(SKILLS, size)):
    VARIANTS.setdefault(version({"careful", "daily", "words"} | _mix), {"model": LARGE, "careful": True, "daily": True, "words": True, **{k: True for k in SKILLS if k in _mix}})
FIRST, ROUNDS, PRACTICE, EXAM = datetime(2026, 3, 15, tzinfo=timezone.utc), 144, range(6), range(6, 12)  # parts of 24 days; the exam ends on 27 December 2026
WITH_NEWS = range(3)  # parts whose headlines were kept, 15 March to 25 May 2026
PAIRS = (("BTCUSDT", "ETHUSDT"), ("SOLUSDT", "XRPUSDT"), ("BNBUSDT", "DOGEUSDT"), ("ADAUSDT", "LINKUSDT"))
LEVEL = (50_000.0, 1_600.0)  # a disguised coin starts here, so that the name on it is believable
BEFORE = 210  # candles a trader must be able to look back on
CONVINCING = 3.0
MOST_MISSED = 0.05  # with more, something was broken, and the account says nothing about the trader
MIDNIGHT = 20  # the candle that opens at this hour closes at midnight UTC
STEP = timedelta(hours=4)


async def load(part: int, pair: int = 0) -> tuple[History, int]:
    """Prices from well before the part to its end, and the candle at which it begins. The first pair is real, the others are disguised."""
    begins, rows = FIRST + part * ROUNDS * STEP, []
    async with httpx.AsyncClient(timeout=30) as client:
        for symbol in PAIRS[pair]:
            reply = await get_with_retry(client, f"{BASE_URL}/api/v3/klines", {"symbol": symbol, "interval": "4h", "limit": BEFORE + ROUNDS, "startTime": int((begins - BEFORE * STEP).timestamp() * 1000)})
            rows.append(np.array(reply.json(), dtype=float))
    opened = rows[0][:, 0].astype(np.int64)
    if any(len(r) != BEFORE + ROUNDS or (r[:, 0] != opened).any() for r in rows) or (np.diff(opened) != STEP.total_seconds() * 1000).any():
        raise RuntimeError("prices are missing")
    if pair:
        for r, level in zip(rows, LEVEL):
            r[:, 1:5] *= level / r[0, 1]
    columns = [np.stack([r[:, c] for r in rows]) for c in range(1, 6)]
    return History(opened, *columns), BEFORE


def market_of(history: History) -> Market:
    return Market(history.open, history.low, history.close, build_signals(history.high, history.close, history.volume))


def headlines(day: datetime) -> str:
    """What the live AI would have read shortly before midnight UTC, from copies made on that day. The same choice of stories as live."""
    now = day + past_news.ASKED
    kept = json.loads((past_news.FOLDER / f"{day:%Y-%m-%d}.json").read_text(encoding="utf-8"))["stories"]
    stories = {s["link"]: SimpleNamespace(**{**s, "published_at": datetime.fromisoformat(s["published_at"])}) for s in kept}
    recent = sorted((s for s in stories.values() if now - timedelta(hours=24) < s.published_at <= now), key=lambda s: s.published_at, reverse=True)[:25]
    return desk.describe_news(desk.that_fit(recent), now)


def question(kind: dict, history: History, i: int, last, fills: list, decisions: list, held: dict) -> tuple[str, dict[str, float]]:
    """What the trader would be asked live shortly before candle `i` closes. Prices after that are cut off before anything is written."""
    known, prices = History(*(column[..., :i] for column in history)), {s: float(history.close[k, i]) for k, s in enumerate(settings.symbols)}
    if kind.get("forecasts"):
        return "\n\n".join([desk.describe_market(known, prices), describe_experience(known, prices), forecaster.describe_forecasts(decisions, known)]), prices
    parts = [desk.describe_market(known, prices), desk.describe_account(last, fills, prices)]
    if kind.get("news"):
        parts.append(headlines(moment(history.time[i]).replace(hour=0)))
    if kind.get("learns") or kind.get("careful"):
        parts.append(describe_memory([d for d in decisions if not getattr(d, "blocked", False)], held, known, reasons=bool(kind.get("learns")), weekly=bool(kind.get("weekly"))))
    if kind.get("mirror"):
        parts.append(describe_habits(fills, moment(history.time[i])))
    if kind.get("experience"):
        parts.insert(1, describe_experience(known, prices))
    return "\n\n".join(parts), prices


def follow_rule(known: History, prices: dict[str, float], owned: dict) -> dict:
    """The comparison without AI. Buys 40% of the account per coin, a usual amount of the AI traders."""
    above = {s: prices[s] > known.close[k, -200:].mean() for k, s in enumerate(settings.symbols)}
    choices = {s: {"action": "buy" if above[s] and s not in owned else "sell" if not above[s] and s in owned else "wait", "percent": 40 if above[s] and s not in owned else 0} for s in settings.symbols}
    return {"owned": sorted(owned), "choices": choices, "reason": "", "tries": 1, "seconds": 0.0}


class Broken(Exception):
    """The language model does not answer at all. That is no missed round, the account has to go on later."""


async def decide(kind: dict, text: str, prices: dict[str, float], owned: dict, moves: dict[str, float] | None = None) -> dict:
    """One round: what it chose, why, and how it went. `moves`: only for the forecaster, how far each coin usually moves in a week."""
    began, tries, reply, problems, chances = time.monotonic(), 1, None, [], None
    try:
        if kind.get("forecasts"):
            reply, tries, chances = await forecaster.ask_chances(kind["model"], text, set(owned), moves, problems, bool(kind.get("thinks")))
        elif kind.get("careful"):
            reply, tries = await ask_carefully(kind["model"], text, states(owned, prices), careful.rules_for(kind), bool(kind.get("words")), **({"think": True} if kind.get("thinks") else {}), problems=problems)
        else:
            reply = await ask(kind["model"], desk.INSTRUCTIONS, text)
    except (ValueError, httpx.TimeoutException) as error:  # live, this round would be missed too
        log.warning("missed: %s", type(error).__name__)
    except httpx.HTTPError as error:
        raise Broken(type(error).__name__) from error
    return {"owned": sorted(owned), "choices": {s: getattr(reply, s).model_dump() for s in settings.symbols} if reply else None, "reason": reply.reason.strip() if reply else "",
            "tries": tries if reply else None, "seconds": round(time.monotonic() - began, 1), **({"chances": chances} if chances else {}), **({"problems": problems} if problems else {})}


async def patiently(*asked) -> dict:
    """Ollama starts a model that has crashed again by itself, so ask three times before giving up."""
    for pause in (20, 60):
        try:
            return await decide(*asked)
        except Broken:
            await asyncio.sleep(pause)
    return await decide(*asked)


def is_asked(kind: dict, at: datetime, newest: datetime | None, asked_before: bool) -> bool:
    """The same days as live (desk.undecided). One that decides once a week is asked again 4 hours later when it was blocked or missed its round."""
    if not kind.get("weekly"):
        return not kind.get("daily") or at.hour == MIDNIGHT
    if newest is None:
        return asked_before or at.hour == MIDNIGHT
    return newest < desk.midnight_round(at) - timedelta(days=6)


async def live(kind: dict, history: History, start: int, earlier: list[dict] = (), until: float = float("inf")) -> dict:
    """One trader through one part: decide, let the engine fill it at the next open, look at the account, decide again.
    `earlier` are the rounds of a computer that had to stop, they are not asked again. After `until` only the rounds so far come back."""
    before = {n["candle"]: n for n in earlier}
    market, orders = market_of(history), np.zeros((len(settings.symbols), len(history.time)))
    decisions, held, notes, last, fills, newest = [], {}, [], None, [], None
    for i in range(start, len(history.time)):
        at = moment(history.time[i])
        if is_asked(kind, at, newest, bool(notes)):
            note = before.get(at.isoformat())
            if not note:
                if time.monotonic() > until:
                    return {"rounds": notes}
                text, prices = question(kind, history, i, last, fills, decisions, held)
                owned = desk.owned_now(last)
                try:
                    note = {"candle": at.isoformat(), **(follow_rule(History(*(c[..., :i] for c in history)), prices, owned) if kind.get("rule") else await patiently(kind, text, prices, owned, *([forecaster.usual_week(History(*(c[..., :i] for c in history)))] if kind.get("forecasts") else [])))}
                except Broken as error:
                    log.warning("stopped: %s", error)
                    return {"rounds": notes}
            notes.append(note)
            if note["choices"] and (note["tries"] or not kind.get("weekly")):
                newest = at
                decisions.append(SimpleNamespace(candle=at, choices=note["choices"], reason=note["reason"], chances=note.get("chances"), blocked=note["tries"] == 0))
                orders[:, i] = analyst_orders(decisions[-1:], history)[:, i]
        result = follow(orders, market, start, i + 1, record=True)
        last = SimpleNamespace(**account_row(0, moment(history.time[i]), result))
        fills = [SimpleNamespace(**row) for row in fill_rows(0, history, result)]
        held[last.candle] = set(last.positions)
        if (i - start) % 24 == 23:
            log.info("%s rounds, $%.0f, %s trades", i - start + 1, last.equity, len(fills))
    return {"equity": [round(float(e), 4) for e in result.equity], "market": [round(float(np.mean(history.close[:, i] / history.open[:, i] - 1)), 8) for i in range(start, len(history.time))],
            "rounds": notes, "fills": [{**vars(f), "candle": f.candle.isoformat()} for f in fills]}


# --- Report -------------------------------------------------------------------------------------------------------------------------------


def returns_of(part: dict) -> np.ndarray:
    return np.diff(part["equity"], prepend=Rules().start_cash) / np.concatenate([[Rules().start_cash], part["equity"][:-1]])


def impossible(note: dict) -> int:
    return sum((s in note["owned"] and c["action"] == "buy") or (s not in note["owned"] and c["action"] == "sell") for s, c in (note["choices"] or {}).items())


def in_a_row(parts: dict[tuple[int, int], np.ndarray]) -> np.ndarray:
    """One line through the days. Pairs of the same days are averaged first, because they rise and fall together and are no separate proof."""
    days = sorted({part for part, _ in parts})
    return np.concatenate([np.mean([v for (part, _), v in sorted(parts.items()) if part == d], axis=0) for d in days])


def measure(found: dict[tuple[int, int], dict]) -> dict:
    """Everything about one trader. `extra`: what its own choices earned a year beyond simply moving with the market."""
    mine, market = in_a_row({k: returns_of(p) for k, p in found.items()}), in_a_row({k: np.array(p["market"]) for k, p in found.items()})
    parts, accounts = list(found.values()), sum(len(p["equity"]) for p in found.values()) / 6  # days of all accounts together
    notes, days = [n for p in parts for n in p["rounds"]], len(mine) / 6
    extra, t = extra_return(mine, market) if mine.any() else (0.0, 0.0)
    paid = sum(abs(f["quantity"]) * f["price"] * Rules().cost for p in parts for f in p["fills"])
    return {"days": round(days), "result": round(float(np.prod(1 + mine) - 1), 4), "market": round(float(np.prod(1 + market) - 1), 4),
            "extra a year": round(extra * CANDLES_PER_YEAR, 3), "t": round(t, 2), "trades a month": round(sum(len(p["fills"]) for p in parts) / accounts * 30, 1),
            "costs a year": round(paid / Rules().start_cash / accounts * 365, 3), "rounds with coins": round(float(np.mean([bool(n["owned"]) for n in notes])), 3),
            "impossible choices": sum(map(impossible, notes)), "rounds": len(notes), "missed": sum(n["choices"] is None for n in notes), "blocked": sum(n["tries"] == 0 for n in notes), "wrong account at first": round(float(np.mean([n["tries"] != 1 for n in notes])), 3),
            "seconds": round(float(np.median([n["seconds"] for n in notes])), 1)}


def forecast_skill(found: dict[tuple[int, int], dict]) -> dict | None:
    """Were the chances right? The average chance of both coins against what they did together in the 7 days after it. Only weeks that end within the part.
    `skill` is the correlation: 0 is guessing. Neighbouring days share most of their week and the pairs move together, so `weeks` says how many separate cases there really are at most."""
    said, came, weeks = [], [], set()
    for (part, _), account in found.items():
        begins = FIRST + part * ROUNDS * STEP
        growth = np.concatenate([[0.0], np.cumsum(np.log1p(np.array(account["market"])))])
        for note in account["rounds"]:
            after = round((datetime.fromisoformat(note["candle"]) - begins) / STEP) + 1  # its candle is over when the week begins
            if note.get("chances") and after + forecaster.WEEK < len(growth):
                said.append(np.mean(list(note["chances"].values())))
                came.append(np.expm1(growth[after + forecaster.WEEK] - growth[after]))
                weeks.add((part, after // forecaster.WEEK))
    if len(said) < 2:
        return None
    said, came = np.array(said), np.array(came)
    clear = said != 50
    return {"forecasts": len(said), "weeks": len(weeks), "average chance": round(float(said.mean()), 1), "really rose": round(float(np.mean(came > 0)), 3),
            "right": round(float(np.mean((said > 50)[clear] == (came > 0)[clear])), 3) if clear.any() else None,
            "skill": round(float(np.corrcoef(said, came)[0, 1]), 3) if said.std() and came.std() else 0.0}


def compare(better: dict[tuple[int, int], dict], than: dict[tuple[int, int], dict]) -> dict:
    """Only days and coins that both went through, so the market falls out and small differences can be seen."""
    both = better.keys() & than.keys()
    gap = in_a_row({k: returns_of(better[k]) - returns_of(than[k]) for k in both})
    extra, t = extra_return(gap, in_a_row({k: np.array(better[k]["market"]) for k in both})) if gap.any() else (0.0, 0.0)
    return {"a year": round(extra * CANDLES_PER_YEAR, 3), "t": round(t, 2), "clearly better": t > CONVINCING}


def line(found: dict[tuple[int, int], np.ndarray]) -> list[list[float]]:
    """What $10,000 became, one point a day: time and dollars. For the picture on the dashboard."""
    value, points = float(Rules().start_cash), []
    for part in sorted({p for p, _ in found}):
        begins = FIRST + part * ROUNDS * STEP
        returns = np.mean([v for (p, _), v in found.items() if p == part], axis=0)
        points.append([int(begins.timestamp() * 1000), round(value)])
        for n, r in enumerate(returns, 1):
            value *= 1 + float(r)
            if n % 6 == 0:
                points.append([int((begins + n * STEP).timestamp() * 1000), round(value)])
    return points


def to_watch(part: int, account: dict) -> dict:
    """One account as a small film for the dashboard: its value after every candle, what it bought and sold, and what it thought."""
    time_of = lambda text: int(datetime.fromisoformat(text).timestamp() * 1000)
    return {"begins": int((FIRST + part * ROUNDS * STEP).timestamp() * 1000), "equity": [round(e) for e in account["equity"]],
            "trades": [[time_of(f["candle"]), f["symbol"], "buy" if f["quantity"] > 0 else "sell"] for f in account["fills"]],
            "thoughts": [[time_of(n["candle"]), n["reason"][:160]] for n in account["rounds"]]}


NOBODY = {"practice-1"}  # classes in which nobody was good enough for the exam, by the rule written before (docs/findings.md)


def report(folder: Path) -> dict:
    found: dict[str, dict[tuple[int, int], dict]] = {}
    for file in sorted(folder.glob("*.json")):
        name, *place = file.stem.rsplit("-", 2)
        if name in VARIANTS and len(place) == 2:
            found.setdefault(name, {})[int(place[0]), int(place[1])] = json.loads(file.read_text(encoding="utf-8"))
        else:
            print(f"{file.stem}: this program does not know this version, so the report leaves it out", file=sys.stderr)  # the report itself goes to stdout
    whole = len(PRACTICE) * len(PAIRS)
    result = {"accounts": whole, "traders": {n: {"accounts": len(p), "of": len(WITH_NEWS) if VARIANTS[n].get("news") else whole, **measure(p), **({"forecasts": skill} if (skill := forecast_skill(p)) else {}),
                                                     "result per pair": {pair: measure({k: a for k, a in p.items() if k[1] == pair})["result"] for pair in sorted({c for _, c in p})}} for n, p in found.items()}, "compared": {}}
    for better, than in (("learns", "small"), ("careful-small", "small"), ("careful-large", "small"), ("careful-large", "careful-small"), ("daily", "small"), ("daily", "careful-small"), ("experienced", "daily"), ("daily-large", "daily"), ("daily-large", "careful-large"),
                         ("experienced-large", "daily-large"), ("daily-large", "small"), ("experienced-large", "small"), ("daily-large", "rule"), ("experienced-large", "rule"),
                         ("words-large", "daily-large"), ("all-skills", "words-large"), ("all-skills", "experienced-large"), ("weekly", "all-skills"), ("weekly", "experienced-large"), ("weekly", "small"), ("weekly", "rule"), ("thinks", "weekly"), ("mirror", "all-skills"), ("mirror", "small"), ("words-large", "small"), ("thinks", "small"), ("mirror", "weekly"), ("forecaster", "weekly"), ("forecaster", "experienced-large"), ("forecaster", "small"), ("forecaster", "rule"), ("all-skills", "small"), ("all-skills", "rule"), ("all-skills-news", "all-skills"), *((n, than) for n in found if n.startswith("chosen-") for than in ("small", "rule"))):
        if both := found.get(better, {}).keys() & found.get(than, {}).keys():
            result["compared"][f"{better} against {than}"] = {"accounts": len(both), **compare(found[better], found[than])}
    if found:
        most = max(found.values(), key=len)
        # Only the real pair, whose prices the dashboard has, and nobody who read news: those texts are not ours.
        result["watch"] = {n: to_watch(max(real), p[max(real), 0]) for n, p in found.items() if VARIANTS[n].get("daily") and not VARIANTS[n].get("news") and (real := [part for part, pair in p if not pair])}
        result["lines"] = {n: line({k: returns_of(x) for k, x in p.items()}) for n, p in found.items()} | {"holding": line({k: np.array(x["market"]) for k, x in most.items()})}
    if folder.name in NOBODY:
        result["nobody goes to the exam"] = True
    return result


def choose(found: dict, does_what_it_says: bool) -> set[str]:
    """The skills of the one trader that goes to the exam, by the rule in docs/findings.md ("The choosing rule, made complete"), so that nobody can bend it afterwards. `does_what_it_says`: did that skill pass its own exam?
    Start with the weekly one. A skill leaves only when the version without it is better with t above 2; "mirror" and "thinks" come in only when they are better with t above 2.
    "words" always stays: the form without it bought a coin it did not own 120 of 120 times, so it does not decide at all. When "words" fails its own exam, nobody goes."""
    if not does_what_it_says:
        raise SystemExit("It does not do what it says, so nobody goes to the exam")

    def t(better: str, than: str) -> float:
        if min(found["traders"].get(n, {}).get("accounts", 0) for n in (better, than)) < found["accounts"]:
            raise SystemExit(f"{better} or {than} has not lived all its days, so nothing is chosen yet")
        if any(found["traders"][n].get("blocked", 0) > 0.05 * found["traders"][n].get("rounds", 1) for n in (better, than)):
            raise SystemExit(f"{better} or {than} was blocked in more than 5% of its rounds. Look for a fault first")
        return found["compared"][f"{better} against {than}"]["t"]

    if "forecaster" in found["traders"] and t("forecaster", "weekly") > 2:  # another kind of trader, not a skill of this one
        return {"daily", "forecasts", "experience"}
    skills = {"careful", "daily", "weekly", "words", "experience"}
    if t("weekly", "all-skills") < -2:
        skills.remove("weekly")
    if t("all-skills", "words-large") < -2:
        skills.remove("experience")
    if t("mirror", "all-skills") > 2:
        skills.add("mirror")
    if "thinks" in found["traders"] and t("thinks", "weekly") > 2:  # it only lives there if a decision is fast enough
        skills.add("thinks")
    return skills


def judge(found: dict, name: str) -> dict[str, bool]:
    """The marks of the exam, fixed on 30 December 2026 before any practice result of the large model (docs/findings.md). A pass means: this one may
    trade live with pretend money. It makes nobody ready for real money."""
    him, rounds = found["traders"][name], found["traders"][name]["rounds"]
    if any(found["traders"].get(n, {}).get("accounts") != found["accounts"] for n in (name, "small", "rule")):
        raise SystemExit("Not all accounts are finished, so nothing is judged yet")
    return {"better than the small trader, t above 2": found["compared"][f"{name} against small"]["t"] > 2,
            "fewer than 1% impossible choices": him["impossible choices"] < 0.01 * rounds * len(settings.symbols),
            "fewer than 2% missed rounds": him["missed"] < 0.02 * rounds,
            "at most 5% blocked rounds": him["blocked"] <= 0.05 * rounds,
            "better than the simple rule": him["result"] > found["traders"]["rule"]["result"],
            "better than doing nothing": him["result"] > 0}


async def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("what", choices=["live", "report", "choose", "judge"])
    options.add_argument("where", nargs="+")
    options.add_argument("--exam", action="store_true", help="only for the one version chosen in practice, once")
    options.add_argument("--rounds", type=int, default=ROUNDS, help="fewer, for a try")
    options.add_argument("--minutes", type=float, default=float("inf"), help="stop then, and continue next time from FOLDER-unfinished")
    chosen = options.parse_args()
    if chosen.what == "report":
        return print(json.dumps(report(Path(chosen.where[0]))))
    if chosen.what == "choose":  # FOLDER yes|no: did "does what it says" pass its own exam?
        skills = choose(report(Path(chosen.where[0])), {"yes": True, "no": False}[chosen.where[1]])
        return print("skills:", ", ".join(sorted(skills)), "\nversion:", version(skills))
    if chosen.what == "judge":  # FOLDER NAME, only for the exam
        marks = judge(report(Path(chosen.where[0])), chosen.where[1])
        return print("\n".join(f"{'yes' if ok else 'NO '} {mark}" for mark, ok in marks.items()), "\nPASSED" if all(marks.values()) else "\nFAILED")
    name, part, pair, folder = chosen.where[0], int(chosen.where[1]), int(chosen.where[2]), Path(chosen.where[3])
    if VARIANTS[name].get("news") and (pair or part not in WITH_NEWS):
        raise SystemExit("No headlines for these days or coins")
    if part not in (EXAM if chosen.exam else PRACTICE):
        raise SystemExit("These days belong to the exam" if part in EXAM else "No such part")
    history, start = await load(part, pair)
    history = History(*(column[..., : start + chosen.rounds] for column in history))
    file, unfinished = folder / f"{name}-{part}-{pair}.json", folder.with_name(f"{folder.name}-unfinished") / f"{name}-{part}-{pair}.json"
    earlier = json.loads(unfinished.read_text(encoding="utf-8"))["rounds"] if unfinished.exists() else []
    done = await live(VARIANTS[name], history, start, earlier, time.monotonic() + chosen.minutes * 60)
    if VARIANTS[name].get("news"):
        for note in done["rounds"]:
            note.pop("problems", None)
            note["reason"] = ""  # it may repeat headlines, which are not ours, and this file becomes public
    if "equity" not in done:
        file = unfinished
    elif (missed := sum(n["choices"] is None for n in done["rounds"])) > max(1, MOST_MISSED * len(done["rounds"])):
        raise SystemExit(f"{name} {part} {pair}: {missed} of {len(done['rounds'])} rounds missed, not saved")
    elif (useless := sum(n["tries"] == 0 for n in done["rounds"])) > len(done["rounds"]) / 2:
        raise SystemExit(f"{name} {part} {pair}: {useless} of {len(done['rounds'])} answers could not be used, not saved. Look for a fault first")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(done, indent=1), encoding="utf-8")
    if file is unfinished:
        return print(name, part, pair, "stopped after", len(done["rounds"]), "rounds")
    print(name, part, pair, json.dumps(measure({(part, pair): done})))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
