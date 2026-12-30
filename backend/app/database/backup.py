"""Daily backups of everything that cannot be downloaded again: brains, live trades, decisions and news.

Candles are left out because Binance still has them.
Restore into an empty database: pg_restore --no-owner -d DATABASE FILE, then python -m app.market_data.ingest --all
Run by hand: python -m app.database.backup
"""
import asyncio
import logging
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import settings

log = logging.getLogger("backup")
FOLDER = Path(__file__).parents[3] / "data" / "backups"
TOOLS = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "PostgreSQL" / "17" / "bin"
KEEP, EVERY, CHECK_SECONDS = 14, timedelta(days=1), 600


def run_tool(name: str, *options: str) -> None:
    """The password goes through the environment, so it never shows up in a command line or a log."""
    done = subprocess.run(
        [TOOLS / f"{name}.exe", "-h", settings.db_host, "-p", str(settings.db_port), "-U", settings.db_user, "--no-password", *options],
        env={**os.environ, "PGPASSWORD": settings.db_password.get_secret_value()},
        capture_output=True, text=True, errors="replace", timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if done.returncode:
        raise RuntimeError(f"{name} failed: {done.stderr.strip()[:500]}")


def backups(folder: Path = FOLDER) -> list[Path]:
    """Finished backups, oldest first."""
    return sorted(folder.glob("trading_school-*.dump"))


def last_backup(folder: Path = FOLDER) -> datetime | None:
    files = backups(folder)
    return datetime.fromtimestamp(files[-1].stat().st_mtime, timezone.utc) if files else None


def back_up(folder: Path = FOLDER) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"trading_school-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.dump"
    unfinished = target.with_suffix(".part")  # only renamed when complete, so a broken file never counts as a backup
    for left in folder.glob("trading_school-*.part"):  # from a backup that was cut off
        left.unlink()
    try:
        run_tool("pg_dump", "--format=custom", "--no-owner", "--exclude-table-data=candles", "-f", str(unfinished), settings.db_name)
    except Exception:
        unfinished.unlink(missing_ok=True)  # a new one every ten minutes would fill the disk
        raise
    unfinished.replace(target)
    for old in backups(folder)[:-KEEP]:
        old.unlink()
    return target


async def work() -> None:
    while True:
        try:
            last = last_backup()
            if last is None or datetime.now(timezone.utc) - last >= EVERY:
                log.info("Backup saved: %s", (await asyncio.to_thread(back_up)).name)
        except Exception as error:
            log.warning("Backup failed: %s", error)
        await asyncio.sleep(CHECK_SECONDS)


if __name__ == "__main__":
    print(back_up())
