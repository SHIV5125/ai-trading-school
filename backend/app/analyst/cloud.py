"""The AI traders decide on GitHub's free computers, so this PC may be off.

On GitHub, shortly before every candle closes (.github/workflows/ai-traders.yml):
    python -m app.analyst.cloud decide FOLDER     rebuild the accounts, let the traders decide, add one file for the round
On this PC:
    python -m app.analyst.cloud publish           tell GitHub about newly hired AI traders
    the worker calls `bring` before it works out what the traders did

FOLDER holds the branch "decisions". Everything there is public. Anyone can read the choices and when they were made, so the record can be
checked. Questions, reasons and headlines are locked: GitHub only has the public key, the private one stays in data/ on this PC.
"""
import argparse
import asyncio
import json
import logging
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy import func, select, text

from app.analyst import desk
from app.analyst.forecaster import Forecast
from app.analyst.model import Choice
from app.analyst.news import save_stories
from app.config import settings
from app.database.connection import Session
from app.database.tables import LiveCandle, LiveDecision, LiveTrader, NewsStory
from app.live.hire import forming_candle
from app.live.paper_trader import update_all
from app.market_data.binance import INTERVALS
from app.market_data.ingest import ingest

log = logging.getLogger("cloud")
BRANCH, REPOSITORY = "decisions", "https://github.com/SHIV5125/ai-trading-school.git"
DATA = Path(__file__).parents[3] / "data"
COPY, PRIVATE_KEY, PUBLIC_KEY = DATA / "decisions", DATA / "decisions-private-key.asc", Path(__file__).with_name("public-key.asc")
SIZE = INTERVALS[settings.interval]
EARLIEST = timedelta(hours=2)  # a run that starts longer before the close was meant for the round before
LAST_PUSH = timedelta(seconds=20)  # before the close, so the choices are public before anyone knows the closing price
CHECK_SECONDS = 60
# A trader that learns is shown its own earlier reasons, so GitHub must be able to read them and they would be public.
# The user agreed to that on 30 December 2026. While this is False such a trader stays off GitHub and does not decide.
LEARNERS_REASONS_ARE_PUBLIC = True


def now() -> datetime:
    return datetime.now(timezone.utc)


def round_file(folder: Path, candle: datetime) -> Path:
    return folder / "rounds" / f"{candle.astimezone(timezone.utc):%Y-%m-%dT%H%MZ}.json"


def git(folder: Path, *command: str) -> str:
    """Runs without a window, and fails instead of asking for a password."""
    done = subprocess.run(["git", "-C", str(folder), "-c", "core.autocrlf=false", "-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=60", *command], capture_output=True, text=True, timeout=90,
                          env={**os.environ, "GIT_CEILING_DIRECTORIES": str(folder.resolve().parent)},  # a broken copy must never lead to the project around it
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise RuntimeError(f"git {command[0]} failed: {done.stderr.strip()[-300:]}")
    return done.stdout


def catch_up(folder: Path) -> None:
    """Puts this round on top of whatever arrived on the branch meanwhile, otherwise every new try to push is refused."""
    try:
        git(folder, "fetch", "-q", "origin", BRANCH)
        git(folder, "rebase", "-q", "FETCH_HEAD")
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        log.warning("%s", error)


def lock(value) -> str:
    with Session.begin() as db:
        db.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        return db.scalar(text("SELECT armor(pgp_pub_encrypt(:value, dearmor(:key), 'cipher-algo=aes256, compress-algo=1'))"),
                         {"value": json.dumps(value), "key": PUBLIC_KEY.read_text()})


def unlock(locked: str):
    with Session.begin() as db:
        db.execute(text("CREATE EXTENSION IF NOT EXISTS pgcrypto"))
        return json.loads(db.scalar(text("SELECT pgp_pub_decrypt(dearmor(:locked), dearmor(:key))"), {"locked": locked, "key": PRIVATE_KEY.read_text()}))


def may_go(trader: LiveTrader) -> bool:
    return trader.analyst is not None and (LEARNERS_REASONS_ARE_PUBLIC or not trader.analyst.get("learns"))


def pack(candle: datetime) -> dict | None:
    """One round as it is published, or None when nobody decided."""
    shown, hidden = {}, {}
    with Session() as db:
        for d, trader in db.execute(select(LiveDecision, LiveTrader).join(LiveTrader).where(LiveDecision.candle == candle).order_by(LiveTrader.id)):
            if not may_go(trader):
                continue
            shown[str(trader.id)] = {"name": trader.name, "decided_at": d.recorded_at.astimezone(timezone.utc).isoformat(), "choices": d.choices}
            if desk.was_blocked(d.prompt):
                shown[str(trader.id)]["blocked"] = True  # its next question must not call this wait a choice of its own, and there the prompt is locked
            if trader.analyst.get("learns"):
                shown[str(trader.id)]["reason"] = d.reason  # its next decision needs this, and it never sees any news
            stories = db.scalars(select(NewsStory).where(NewsStory.id.in_(d.story_ids)).order_by(NewsStory.published_at.desc(), NewsStory.id))
            hidden[str(trader.id)] = {"reason": d.reason, "prompt": d.prompt, "stories": [
                {"link": s.link, "source": s.source, "title": s.title, "summary": s.summary, "published_at": s.published_at.isoformat()} for s in stories]}
    return {"candle": candle.astimezone(timezone.utc).isoformat(), "traders": shown, "locked": lock(hidden)} if shown else None


def unpack(published: dict) -> int:
    """Stores the decisions of one round that are new here. Returns how many."""
    candle, new = datetime.fromisoformat(published["candle"]), 0
    hidden = unlock(published["locked"]) if PRIVATE_KEY.exists() else {}
    for key, shown in published["traders"].items():
        trader_id, decided_at, secret = int(key), datetime.fromisoformat(shown["decided_at"]), hidden.get(key, {})
        choices = {symbol: (Forecast if "chance" in (raw := shown["choices"][symbol]) else Choice).model_validate(raw).model_dump() for symbol in settings.symbols}
        with Session() as db:
            trader = db.get(LiveTrader, trader_id)
            if trader is None or trader.analyst is None or candle < trader.first_candle or db.get(LiveDecision, (trader_id, candle)):
                continue
            if decided_at >= candle + SIZE or db.get(LiveCandle, (trader_id, candle)):
                log.warning("%s: its decision for %s came too late and does not count", trader.name, candle)
                continue
        stories = [{**s, "published_at": datetime.fromisoformat(s["published_at"])} for s in secret.get("stories", [])]
        save_stories(stories)
        with Session.begin() as db:
            ids = dict(db.execute(select(NewsStory.link, NewsStory.id).where(NewsStory.link.in_([s["link"] for s in stories]))).all())
            db.add(LiveDecision(trader_id=trader_id, candle=candle, choices=choices, recorded_at=decided_at, reason=secret.get("reason", shown.get("reason", "")),
                                prompt=secret.get("prompt", desk.BLOCKED if shown.get("blocked") else ""), story_ids=[ids[s["link"]] for s in stories]))
        new += 1
    return new


# --- On this PC ---------------------------------------------------------------------------------------------------------------------------


def refresh_copy() -> None:
    if not (COPY / ".git").exists():
        COPY.mkdir(parents=True, exist_ok=True)
        git(COPY, "clone", "-q", "--single-branch", "--branch", BRANCH, REPOSITORY, ".")
    # An own name, not FETCH_HEAD: the trading loop and `work` may do this at the same moment.
    git(COPY, "fetch", "-q", "origin", f"+refs/heads/{BRANCH}:refs/remotes/origin/{BRANCH}")
    git(COPY, "reset", "-q", "--hard", f"refs/remotes/origin/{BRANCH}")


async def bring() -> int:
    """Store every round this PC has not worked out yet.

    Raises when GitHub cannot be reached: working out a candle without its decisions would record "did nothing" forever.
    """
    with Session() as db:
        analysts = select(LiveTrader.id).where(LiveTrader.analyst.is_not(None))
        if db.scalar(analysts.limit(1)) is None:
            return 0
        start = db.scalar(select(func.min(LiveTrader.first_candle)).where(LiveTrader.analyst.is_not(None)))
        worked_out = db.scalar(select(func.max(LiveCandle.candle)).where(LiveCandle.trader_id.in_(analysts)))
    await asyncio.to_thread(refresh_copy)
    candle, new = start if worked_out is None else worked_out + SIZE, 0
    while candle <= forming_candle(now()):
        if (file := round_file(COPY, candle)).exists():
            new += unpack(json.loads(file.read_text(encoding="utf-8")))
        candle += SIZE
    return new


async def work() -> None:
    """Runs beside the trading loop, so a decision is on the dashboard minutes after it was made."""
    while True:
        await asyncio.sleep(CHECK_SECONDS)
        try:
            candle = forming_candle(now())
            if now() >= candle + SIZE - desk.DECIDE_BEFORE_CLOSE and desk.undecided(candle) and (new := await bring()):
                log.info("%s decisions brought from GitHub", new)
        except Exception as error:
            log.warning("GitHub: %s: %s", type(error).__name__, error)


def publish() -> None:
    """Adds every AI trader, and decisions made before GitHub took over, to the public branch."""
    refresh_copy()
    with Session() as db:
        traders = [{"id": t.id, "name": t.name, "analyst": t.analyst, "first_candle": t.first_candle.astimezone(timezone.utc).isoformat()}
                   for t in db.scalars(select(LiveTrader).where(LiveTrader.analyst.is_not(None)).order_by(LiveTrader.id)) if may_go(t)]
        candles = db.scalars(select(LiveDecision.candle).distinct().order_by(LiveDecision.candle)).all()
    (COPY / "rounds").mkdir(exist_ok=True)
    write(COPY / "traders.json", traders)
    for candle in candles:
        file, here = round_file(COPY, candle), pack(candle)
        old = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {"traders": {}}
        # A trader that joins later brings its earlier rounds, and the accounts here are built from the choices here.
        if here and set(here["traders"]) >= set(old["traders"]) and here["traders"] != old["traders"]:
            write(file, {**old, **here})
    git(COPY, "add", ".")
    if git(COPY, "status", "--porcelain"):
        me = [part for name in ("user.name", "user.email") for part in ("-c", f"{name}={git(DATA.parent, 'config', name).strip()}")]
        git(COPY, *me, "commit", "-q", "-m", f"{len(traders)} AI traders")
        git(COPY, "push", "-q", "origin", f"HEAD:{BRANCH}")
    print(f"{len(traders)} AI traders and {len(candles)} rounds are on the branch {BRANCH}")


# --- On GitHub ----------------------------------------------------------------------------------------------------------------------------


def write(file: Path, value) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)  # a new branch has no rounds yet
    file.write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8", newline="\n")


def rebuild(folder: Path) -> None:
    """Fill the empty database with the traders and everything they decided before."""
    with Session.begin() as db:
        for t in json.loads((folder / "traders.json").read_text(encoding="utf-8")):
            db.add(LiveTrader(**{**t, "first_candle": datetime.fromisoformat(t["first_candle"])}))
    for file in sorted((folder / "rounds").glob("*.json")):
        unpack(json.loads(file.read_text(encoding="utf-8")))


async def let_them_decide(candle: datetime, end: datetime) -> None:
    """Tries again after a problem, such as a price that is not there yet, until time is up."""
    while traders := desk.undecided(candle):
        others_done = all(t.analyst.get("careful") for t in traders)
        if others_done and now() >= candle + SIZE - desk.CAREFUL_ENDS:
            return log.warning("The careful one took too long and misses this round")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                for symbol in settings.symbols:
                    await ingest(client, symbol, settings.interval)
            update_all()
            await desk.decide(candle, traders)
        except Exception as error:
            log.warning("%s: %s. Trying again", type(error).__name__, error)
            await asyncio.sleep(60 if others_done else 10)  # each try loads prices and news again
        if now() >= end:
            return


async def decide(folder: Path, test: bool) -> None:
    """`test` decides at once and saves on another branch."""
    started, candle = now(), forming_candle(now())
    end, file = candle + SIZE - LAST_PUSH, round_file(folder, candle)
    log.info("Round closing at %s UTC", f"{candle + SIZE:%d %b %H:%M}")
    if file.exists():
        return log.info("Already decided")
    if not test and end - started > EARLIEST:
        return log.info("Started too late for its own round")
    rebuild(folder)
    if not test:
        await asyncio.sleep(max(0, (candle + SIZE - desk.DECIDE_BEFORE_CLOSE - now()).total_seconds()))
    try:
        await asyncio.wait_for(let_them_decide(candle, end), max(1, (end - now()).total_seconds() - 5))
    except TimeoutError:
        log.warning("Out of time")
    if (published := pack(candle)) is None:
        raise SystemExit("Nobody decided")
    write(file, {**published, "started_at": started.isoformat()})
    git(folder, "add", ".")
    git(folder, "commit", "-q", "-m", f"Round closing {candle + SIZE:%d %b %Y %H:%M} UTC")
    while now() < end:
        try:
            git(folder, "push", "-q", "origin", *(("--force", f"HEAD:{BRANCH}-test") if test else (f"HEAD:{BRANCH}",)))
            return log.info("Saved %s decisions, %.0f minutes before the close", len(published["traders"]), (candle + SIZE - now()).total_seconds() / 60)
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            log.warning("%s", error)
            await asyncio.sleep(3)
            catch_up(folder)
    raise SystemExit("Too late, nothing was saved")


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("job", choices=["decide", "publish"])
    options.add_argument("folder", type=Path, nargs="?")
    options.add_argument("--test", action="store_true")
    chosen = options.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("analyst").setLevel(logging.WARNING)  # it logs every reason, and GitHub's logs are public. Reasons may repeat headlines and are published only in locked form
    if chosen.job == "publish":
        publish()
    elif chosen.folder:
        asyncio.run(decide(chosen.folder, chosen.test))
    else:
        options.error("decide needs a folder")


if __name__ == "__main__":
    main()
