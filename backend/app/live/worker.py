"""The paper trader. After every candle: save prices, let traders decide, store the results.

It may be off for hours: it catches up. The AI traders decide on GitHub (app/analyst/cloud.py) and only their choices are brought here.

Run: python -m app.live.worker          keep running
     python -m app.live.worker --once   catch up and stop
"""
import asyncio
import logging
import sys
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text

from app.analyst import cloud
from app.config import settings
from app.database import backup
from app.database.connection import engine
from app.live.hire import forming_candle
from app.live.paper_trader import RecordChanged, update_all
from app.live.power import stay_awake
from app.market_data.binance import INTERVALS
from app.market_data.ingest import ingest

log = logging.getLogger("worker")
ONLY_ONE_WORKER = 8_765_001  # any fixed number; PostgreSQL lets one session hold it
AFTER_CLOSE = timedelta(seconds=5)
RETRY_SECONDS = 30


async def catch_up() -> None:
    async with httpx.AsyncClient(timeout=30) as client:
        for symbol in settings.symbols:
            await ingest(client, symbol, settings.interval)
    await cloud.bring()
    for line in update_all():
        log.info(line)


async def work(once: bool) -> None:
    while True:
        try:
            await catch_up()
            if once:
                return
            wake = forming_candle(datetime.now(timezone.utc)) + INTERVALS[settings.interval] + AFTER_CLOSE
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
    beside = [] if once else [asyncio.create_task(job()) for job in (cloud.work, backup.work)]
    if not once:
        stay_awake()
    try:
        await work(once)
    finally:
        for task in beside:
            task.cancel()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    with engine.connect() as guard:
        if not guard.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": ONLY_ONE_WORKER}):
            raise SystemExit("Another worker is already running")
        guard.commit()  # the lock belongs to the session, so it stays held
        asyncio.run(run("--once" in sys.argv))


if __name__ == "__main__":
    main()
