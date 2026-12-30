"""Web API for the dashboard. It can only read; nothing here can change a trader or place an order.

Run: python -m app.api.main   then open http://localhost:8000
"""
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.analyst.desk import blocked, missed_this_week, undecided
from app.api import github_jobs
from app.api.brain import read_brain
from app.api.choices import what_came_after
from app.api.contest import read_contest
from app.api.evolution import read_report
from app.api.past_days import read_progress
from app.api.practice import read_practice
from app.api.school import read_school
from app.api.work import read_work
from app.config import settings
from app.database.backup import last_backup
from app.database.connection import Session
from app.database.tables import Brain, Candle, LiveCandle, LiveDecision, LiveFill, LiveTrader, NewsStory
from app.engine.rules import Rules
from app.live import laptop
from app.live.hire import forming_candle
from app.live.verdict import verdicts
from app.market_data.binance import BASE_URL, INTERVALS

DASHBOARD = Path(__file__).parents[3] / "frontend" / "dist"
TESTED = Path(__file__).parents[3] / "docs" / "tested.md"
SKILLS = TESTED.with_name("skills.md")
PRICE_SECONDS = 5
MOST_LOST = 6  # rounds a week without any decision of an AI, before Home warns
GRACE = timedelta(minutes=5)

app = FastAPI(title="AI Trading School")
# Refuses requests that reach this PC under another name (DNS rebinding).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
_prices: dict = {"at": 0.0, "values": None}


@app.get("/api/prices")
def prices() -> dict[str, float]:
    """Latest prices from Binance, asked for at most once every few seconds."""
    if time.monotonic() - _prices["at"] > PRICE_SECONDS or _prices["values"] is None:
        try:
            symbols = "[" + ",".join(f'"{s}"' for s in settings.symbols) + "]"
            reply = httpx.get(f"{BASE_URL}/api/v3/ticker/price", params={"symbols": symbols}, timeout=10)
            reply.raise_for_status()
        except httpx.HTTPError as error:
            raise HTTPException(503, "Binance prices are unavailable right now") from error
        _prices.update(at=time.monotonic(), values={row["symbol"]: float(row["price"]) for row in reply.json()})
    return _prices["values"]


def _holding(db, first_candle: datetime) -> dict[str, float] | None:
    """Coins you would own by splitting the start money evenly when this trader started."""
    opens = dict(db.execute(select(Candle.symbol, Candle.open).filter_by(interval=settings.interval, open_time=first_candle)
                            .where(Candle.symbol.in_(settings.symbols))).all())
    if len(opens) < len(settings.symbols):
        return None
    rules = Rules()
    each = rules.start_cash / len(settings.symbols) * (1 - rules.cost)
    return {symbol: each / float(price) for symbol, price in opens.items()}


def after_orders(last: LiveCandle, closes: dict[str, float]) -> dict:
    """The account once the last orders are carried out, which happens as soon as the round is over. The books show it only when the next
    candle closes, four hours later. Same steps as the engine (`exchange.open_candle`); a candle opens where the one before it closed."""
    rules, cash, positions = Rules(), last.cash, dict(last.positions)
    for symbol in settings.symbols:
        order, price = last.orders.get(symbol, 0), closes.get(symbol)
        if price is None:
            continue
        if order < 0 and symbol in positions:
            cash += positions.pop(symbol)["quantity"] * price * (1 - rules.cost)
        elif order > 0 and symbol not in positions:
            spend = min(cash, last.equity * min(order, rules.max_position))
            if spend > rules.min_order:
                positions[symbol] = {"quantity": spend * (1 - rules.cost) / price, "paid_price": price / (1 - rules.cost)}
                cash -= spend
    return {"cash": cash, "positions": positions}


def _due(now: datetime) -> datetime:
    """The newest candle that must be stored by now. A candle that has just closed gets a moment to be processed."""
    forming = forming_candle(now)
    return forming - INTERVALS[settings.interval] * (2 if now - forming < GRACE else 1)


def _breaks(db, now: datetime) -> dict[int, datetime]:
    """When each trader stopped by the drop limit may decide again.

    The limit orders the sale of every coin, held or not, which nothing else does. The sale itself follows one candle later.
    """
    size, pause = INTERVALS[settings.interval], Rules().pause_candles
    since = now - size * (pause + 2)
    ends = [(row.trader_id, row.candle + size * (pause + 2)) for row in db.scalars(select(LiveCandle).where(LiveCandle.candle >= since, LiveCandle.orders != {}))
            if any(order < 0 and symbol not in row.positions for symbol, order in row.orders.items())]
    ends += [(trader_id, candle + size * (pause + 1)) for trader_id, candle in
             db.execute(select(LiveFill.trader_id, LiveFill.candle).where(LiveFill.candle >= since, LiveFill.reason == "drop_limit"))]
    result: dict[int, datetime] = {}
    for trader_id, end in ends:
        if end > now:
            result[trader_id] = max(end, result.get(trader_id, end))
    return result


@app.get("/api/overview")
def overview() -> dict:
    """Every live trader as of its last finished candle, plus whether the worker is keeping up."""
    now = datetime.now(timezone.utc)
    forming, size, due = forming_candle(now), INTERVALS[settings.interval], _due(now)
    traders = []
    with Session() as db:
        decided = dict(db.execute(select(LiveDecision.trader_id, func.max(LiveDecision.candle)).group_by(LiveDecision.trader_id)).all())
        breaks = _breaks(db, now)
        sales = dict(db.execute(select(LiveFill.trader_id, func.count()).where(LiveFill.quantity < 0).group_by(LiveFill.trader_id)).all())
        for trader in db.scalars(select(LiveTrader).order_by(LiveTrader.id)):
            last = db.scalar(select(LiveCandle).filter_by(trader_id=trader.id).order_by(LiveCandle.candle.desc()).limit(1))
            members = db.get(Brain, trader.brain_id).members if trader.brain_id else []
            closes = {s: float(p) for s, p in db.execute(select(Candle.symbol, Candle.close).filter_by(interval=settings.interval, open_time=last.candle)
                                                         .where(Candle.symbol.in_(last.orders)))} if last and last.orders else {}
            traders.append({
                "id": trader.id, "name": trader.name, "brain_id": trader.brain_id, "analyst": trader.analyst,
                "style": members[0]["style"] if len(members) == 1 else None, "first_candle": trader.first_candle,
                "last_candle": last.candle if last else None,
                "equity": last.equity if last else Rules().start_cash, "cash": last.cash if last else Rules().start_cash,
                "positions": last.positions if last else {}, "orders": last.orders if last else {},
                "now": after_orders(last, closes) if last else {"cash": Rules().start_cash, "positions": {}},
                "trades": sales.get(trader.id, 0), "holding": _holding(db, trader.first_candle),
                "last_decision": decided.get(trader.id), "break_until": breaks.get(trader.id),
                "up_to_date": trader.first_candle > due or (last is not None and last.candle >= due),
            })
    return {"traders": traders, "next_decision": forming + size, "start_cash": Rules().start_cash, "cost": Rules().cost}


@app.get("/api/equity")
def equity() -> dict[int, list[tuple[datetime, float]]]:
    """Account value after every candle, per trader."""
    lines: dict[int, list] = {}
    with Session() as db:
        for trader_id, candle, value in db.execute(select(LiveCandle.trader_id, LiveCandle.candle, LiveCandle.equity).order_by(LiveCandle.candle)):
            lines.setdefault(trader_id, []).append((candle, value))
    return lines


@app.get("/api/fills")
def fills(limit: int = 100) -> list[dict]:
    """Newest purchases and sales. A sale includes what was made or lost, costs included."""
    result, spent = [], {}
    with Session() as db:
        for f in db.scalars(select(LiveFill).order_by(LiveFill.trader_id, LiveFill.number)):
            key, profit = (f.trader_id, f.symbol), None
            if f.quantity > 0:
                spent[key] = f.cash_change
            else:
                profit = f.cash_change + spent.pop(key)
            result.append({"trader_id": f.trader_id, "candle": f.candle, "symbol": f.symbol, "reason": f.reason,
                           "price": f.price, "quantity": f.quantity, "profit": profit, "recorded_at": f.recorded_at})
    return sorted(result, key=lambda f: f["candle"], reverse=True)[: max(1, min(limit, 1000))]


@app.get("/api/brains")
def brains() -> list[dict]:
    """Every trained brain with its exam results, newest first. Weights are left out."""
    with Session() as db:
        return [
            {"id": b.id, "name": b.name, "created_at": b.created_at, "exam": b.exam,
             "members": [{k: v for k, v in m.items() if k != "weights"} for m in b.members]}
            for b in db.scalars(select(Brain).order_by(Brain.id.desc()))
        ]


@app.get("/api/contest")
def contest() -> dict:
    """Standings of the daily contest between several kinds of AI, from GitHub."""
    return read_contest()


@app.get("/api/school")
def school() -> dict | None:
    """What each version of the AI traders made of $10,000 on past days, from GitHub. The prices of the film are our own."""
    if not (found := read_school()):
        return None
    with Session() as db:
        hired = db.scalars(select(LiveTrader.analyst).where(LiveTrader.analyst.is_not(None))).all()
    found = {**found, "live": any(a.get("careful") or a.get("forecasts") for a in hired)}  # only somebody from school has these skills
    if not found["film"]:
        return found
    begins = datetime.fromtimestamp(found["film"]["begins"] / 1000, timezone.utc)
    prices: dict[str, list[float]] = {s: [] for s in settings.symbols}
    with Session() as db:
        for symbol, close in db.execute(select(Candle.symbol, Candle.close).where(Candle.interval == settings.interval, Candle.symbol.in_(settings.symbols), Candle.open_time >= begins,
                                                                                 Candle.open_time < begins + len(found["film"]["equity"]) * INTERVALS[settings.interval]).order_by(Candle.open_time)):
            prices[symbol].append(float(close))
    whole = all(len(p) == len(found["film"]["equity"]) for p in prices.values())
    return {**found, "film": {**found["film"], "prices": prices} if whole else None}


@app.get("/api/work")
def work() -> list[dict]:
    """What runs right now on GitHub's free computers."""
    return read_work()


@app.get("/api/past-days")
def past_days() -> dict | None:
    """How far three AIs are with the test on past days, from GitHub."""
    return read_progress()


def _idea_status(result: str, nothing_passed: bool) -> str:
    """Failed unless the words clearly say something else. Passed also needs the skeptic's SURVIVED."""
    text = result.lower()
    if re.match(r"(running|being tested|waiting)\b", text):
        return "now"
    if re.match(r"(not run|no verdict|too weak)\b", text):
        return "unknown"
    if re.match(r"pass(ed)?\b", text) and not re.search(r"fail|reject|narrow|\bnot?\b", text):
        return "passed" if re.search(r"\bsurvived\b", text) and not nothing_passed else "now"
    return "close" if re.search(r"narrow|ranks well", text) else "failed"


def _table(file: Path, head: list[str]) -> tuple[str, list[list[str]]]:
    """The whole text and the rows of the only table in it. No rows when the file is missing or its table looks different."""
    try:
        text = file.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return "", []
    table = [[re.sub(r"[*`]", "", cell).strip() for cell in row.strip()[1:-1].split("|")] for row in text.splitlines() if row.startswith("|")]
    if len(table) < 3 or table[0] != head or any(len(row) != len(head) or not all(row) for row in table):
        return text, []
    return text, table[2:]


@app.get("/api/skills")
def skills() -> list[dict] | None:
    """The skills of the one trader and how far each is, from docs/skills.md. A state nobody knows counts as searching, never as in."""
    _, rows = _table(SKILLS, ["Skill", "Field", "State", "Now"])
    return [{"name": name, "field": field, "state": state if state in ("testing", "in", "out") else "searching", "now": now} for name, field, state, now in rows] or None


@app.get("/api/ideas")
def ideas() -> list[dict] | None:
    """Every idea tested so far, from the table in docs/tested.md. Nothing when the file is missing or its table looks different."""
    text, rows = _table(TESTED, ["Idea", "Market", "Result"])
    if not rows:
        return None
    found = []
    for idea, market, result in rows:
        names, results = idea.split("; "), result.split("; ")  # "one idea; another" with "its result; the other result"
        for name, said in zip(names, results) if len(names) == len(results) else [(idea, result)]:
            found.append({"name": name[0].upper() + name[1:], "market": market, "result": said, "status": _idea_status(said, "passed: nothing" in text.lower())})
    return found


@app.get("/api/evolution")
def evolution() -> dict | None:
    """How the brain that trains itself on GitHub is doing."""
    return read_report()


@app.get("/api/brain")
def brain() -> dict | None:
    """The evolving brain's connections and what it thinks of each coin now."""
    return read_brain()


@app.get("/api/practice")
def practice() -> dict | None:
    """The training going on right now, every trader's score included."""
    return read_practice()


@app.get("/api/health")
def health() -> list[dict]:
    """Is every part doing its job? Each check says what is wrong in plain words."""
    now = datetime.now(timezone.utc)
    size, due = INTERVALS[settings.interval], _due(now)
    with Session() as db:
        # One coin at a time, so the index answers at once instead of a scan over every candle.
        newest = [db.scalar(select(Candle.open_time).filter_by(symbol=s, interval=settings.interval).order_by(Candle.open_time.desc()).limit(1))
                  for s in settings.symbols]
        candle = min(newest) if all(newest) else None
        story = db.scalar(select(func.max(NewsStory.first_seen)))
        analysts = db.scalar(select(func.count()).where(LiveTrader.analyst.is_not(None), LiveTrader.first_candle <= due))
        decided = db.scalar(select(func.max(LiveDecision.candle)))
        moved = select(LiveCandle.trader_id).where(LiveCandle.candle >= due)
        standing_still = db.scalar(select(LiveTrader.id).where(LiveTrader.first_candle <= due, LiveTrader.id.not_in(moved)).limit(1)) is not None
    missing = [t.name for t in undecided(due)]
    saved, arriving = last_backup(), candle is not None and candle >= due
    checks = [
        ("Prices and trading", arriving and not standing_still, candle and candle + size,
         "prices arrive, but the traders do not move on. GitHub may be unreachable, or see data/logs/worker.log." if arriving else
         "no new prices are arriving. The worker may have stopped."),
        ("News", story is not None and now - story < timedelta(hours=12), story, "no new headlines for 12 hours."),
        ("Backups", saved is not None and now - saved < timedelta(days=2), saved, "no backup in the last two days."),
    ]
    full = laptop.problem()
    checks.append(("Laptop", not full, now, full))
    asleep = github_jobs.problem(now)
    checks.append(("Jobs on GitHub", not asleep, now, asleep))
    if analysts:
        useless, lost = blocked(), missed_this_week(due)
        names = lambda who: " and ".join([", ".join(who[:-1])] * (len(who) > 1) + who[-1:])
        checks.append(("AI traders", not missing and not useless and lost <= MOST_LOST, decided and decided + size,
                       f"{names(missing)} missed the last decision." if missing else f"{names(useless)} only waits because its last two answers could not be used." if useless else
                       f"in the last 7 days, {lost} rounds passed without any decision."))
    return [{"name": name, "ok": ok, "last": last, "problem": "" if ok else problem} for name, ok, last, problem in checks]


@app.get("/api/verdicts")
def skill_or_luck() -> dict:
    """Whether each live trader's record shows skill, or could be luck."""
    return verdicts()


@app.get("/api/decisions")
def decisions(limit: int = 120) -> list[dict]:
    """What the AI analysts chose and why, newest first, with the headlines each one was shown and what the prices did after it."""
    with Session() as db:
        rows = db.scalars(select(LiveDecision).order_by(LiveDecision.candle.desc(), LiveDecision.trader_id).limit(max(1, min(limit, 200)))).all()
        ids = {i for d in rows for i in d.story_ids}
        stories = {s.id: {"source": s.source, "title": s.title, "link": s.link} for s in db.scalars(select(NewsStory).where(NewsStory.id.in_(ids)))}
        after = what_came_after(db, rows)
        return [{"trader_id": d.trader_id, "candle": d.candle, "after": after[d.trader_id, d.candle], "choices": d.choices, "reason": d.reason, "recorded_at": d.recorded_at,
                 "stories": [stories[i] for i in d.story_ids if i in stories]} for d in rows]


@app.get("/api/news")
def news(limit: int = 30) -> list[dict]:
    """Newest headlines."""
    with Session() as db:
        return [{"id": s.id, "source": s.source, "title": s.title, "link": s.link, "published_at": s.published_at}
                for s in db.scalars(select(NewsStory).order_by(NewsStory.published_at.desc()).limit(max(1, min(limit, 200))))]


if DASHBOARD.is_dir():
    app.mount("/", StaticFiles(directory=DASHBOARD, html=True))

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
