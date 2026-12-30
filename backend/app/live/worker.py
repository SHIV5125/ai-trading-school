"""The paper trader. After every candle: save prices, let traders decide, store the results.

It may be off for hours: it catches up. The AI traders decide on GitHub (app/analyst/cloud.py) and only their choices are brought here.

Run: python -m app.live.worker          keep running
     python -m app.live.worker --once   catch up and stop
"""
import asyncio
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from app.analyst import cloud
from app.config import settings
from app.database import backup
from app.database.connection import engine
from app.live import start_jobs
from app.live.hire import forming_candle
from app.live.paper_trader import RecordChanged, update_all
from app.live.power import stay_awake
from app.market_data.binance import INTERVALS
from app.market_data.ingest import ingest

log = logging.getLogger("worker")
ONLY_ONE_WORKER = 8_765_001  # any fixed number; PostgreSQL lets one session hold it
AFTER_CLOSE = timedelta(seconds=5)
RETRY_SECONDS = 30


async def bring_decisions() -> None:
    """Without them nothing is worked out for any trader, so a copy broken by a power cut must repair itself."""
    try:
        await cloud.bring()
    except RuntimeError as error:
        if not (cloud.COPY / ".git").exists():
            raise
        await asyncio.to_thread(cloud.git, cloud.COPY.parent, "ls-remote", "-q", cloud.REPOSITORY, cloud.BRANCH)  # fails when GitHub is the problem
        aside = cloud.COPY.with_name(f"{cloud.COPY.name}-broken-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}")
        log.warning("The copy of the decisions is broken (%s). Making a new one, the old one is now %s", error, aside.name)
        cloud.COPY.rename(aside)
        await cloud.bring()


async def catch_up() -> None:
    # Git looks for a repository in the folders above when the copy is broken. That is this project, and `reset --hard` would wipe it.
    os.environ["GIT_CEILING_DIRECTORIES"] = str(cloud.COPY.parent)
    async with httpx.AsyncClient(timeout=30) as client:
        for symbol in settings.symbols:
            await ingest(client, symbol, settings.interval)
    await bring_decisions()
    for line in update_all():
        log.info(line)


async def work(once: bool) -> None:
    while True:
        try:
            # Taken before the update: a candle that closes while it runs is next, not the one four hours later.
            wake = forming_candle(datetime.now(timezone.utc)) + INTERVALS[settings.interval] + AFTER_CLOSE
            await catch_up()
            if once:
                return
            log.info("Up to date. Next decision at %s", wake.astimezone().strftime("%d %b %H:%M"))
            # Short sleeps, so waking the PC from sleep mode is noticed quickly.
            while datetime.now(timezone.utc) < wake:
                await asyncio.sleep(min(RETRY_SECONDS, max(0.1, (wake - datetime.now(timezone.utc)).total_seconds())))
        except RecordChanged:
            raise
        except Exception:
            if once:
                raise
            log.exception("Update failed, trying again in %s seconds", RETRY_SECONDS)
            await asyncio.sleep(RETRY_SECONDS)


async def run(once: bool) -> None:
    beside = [] if once else [asyncio.create_task(job()) for job in (cloud.work, start_jobs.work, backup.work)]
    if not once:
        stay_awake()
    try:
        await work(once)
    finally:
        for task in beside:
            task.cancel()


def connect() -> Connection:
    """Waits for PostgreSQL, which may still be starting when this PC was just switched on."""
    while True:
        try:
            return engine.connect()
        except DBAPIError as error:
            log.warning("The database does not answer (%s), trying again in %s seconds", type(error).__name__, RETRY_SECONDS)
            time.sleep(RETRY_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    with connect() as guard:
        if not guard.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": ONLY_ONE_WORKER}):
            raise SystemExit("Another worker is already running")
        guard.commit()  # the lock belongs to the session, so it stays held
        asyncio.run(run("--once" in sys.argv))


if __name__ == "__main__":
    main()
