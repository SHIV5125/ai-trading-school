"""A backup only counts if it can be restored, so this restores one into a second test database."""
import pytest
from sqlalchemy import create_engine, text

from app.config import settings
from app.database import backup
from app.database.tables import Brain, LiveTrader, NewsStory
from app.market_data.ingest import save

COPY = "trading_school_test_restored"


@pytest.fixture
def second_database(empty_database):
    admin = create_engine(settings.database_url("postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as db:
        db.execute(text(f"DROP DATABASE IF EXISTS {COPY}"))
        db.execute(text(f"CREATE DATABASE {COPY}"))
    copy = create_engine(settings.database_url(COPY))
    yield copy
    copy.dispose()
    with admin.connect() as db:
        db.execute(text(f"DROP DATABASE {COPY}"))
    admin.dispose()


@pytest.mark.skipif(not backup.TOOLS.exists(), reason="needs the PostgreSQL programs of the PC that makes the backups")
def test_backup_can_be_restored(empty_database, second_database, tmp_path):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    save([{"symbol": "BTCUSDT", "interval": "4h", "open_time": now, "open": "1", "high": "1", "low": "1", "close": "1", "volume": "1"}])
    with empty_database.begin() as db:
        db.add(Brain(id=1, name="b", members=[{"weights": [0.1]}], settings={}, exam={}))
        db.add(NewsStory(link="https://a.example", source="A", title="Größe ✓", summary="", published_at=now))
        db.flush()
        db.add(LiveTrader(id=1, name="t", brain_id=1, first_candle=now))
    file = backup.back_up(tmp_path)
    backup.run_tool("pg_restore", "--no-owner", "--exit-on-error", "-d", COPY, str(file))
    with second_database.connect() as db:
        assert db.execute(text("SELECT name, brain_id FROM live_traders")).all() == [("t", 1)]
        assert db.scalar(text("SELECT members->0->'weights'->0 FROM brains")) == 0.1
        assert db.scalar(text("SELECT title FROM news_stories")) == "Größe ✓"
        assert db.scalar(text("SELECT count(*) FROM candles")) == 0  # downloaded again instead
    assert backup.last_backup(tmp_path) is not None


def test_only_the_newest_backups_are_kept(monkeypatch, tmp_path):
    from pathlib import Path

    monkeypatch.setattr(backup, "run_tool", lambda *options: Path(options[options.index("-f") + 1]).write_text("x"))
    for day in range(1, 21):
        (tmp_path / f"trading_school-202001{day:02}-000000.dump").write_text("x")
    (tmp_path / "my-notes.txt").write_text("keep")
    newest = backup.back_up(tmp_path)
    left = backup.backups(tmp_path)
    assert len(left) == backup.KEEP and left[-1] == newest and (tmp_path / "my-notes.txt").exists()


def test_failed_backup_leaves_nothing_that_looks_finished(monkeypatch, tmp_path):
    def fail(*options):
        raise RuntimeError("disk full")

    monkeypatch.setattr(backup, "run_tool", fail)
    with pytest.raises(RuntimeError):
        backup.back_up(tmp_path)
    assert backup.last_backup(tmp_path) is None


def test_a_failed_backup_leaves_nothing_behind(monkeypatch, tmp_path):
    def cut_off(*options):
        (tmp_path / options[options.index("-f") + 1]).write_bytes(b"half")
        raise RuntimeError("disk full")

    (tmp_path / "trading_school-20260101-000000.part").write_bytes(b"older half")
    finished = tmp_path / "trading_school-20260101-000000.dump"
    finished.write_bytes(b"good")
    monkeypatch.setattr(backup, "run_tool", cut_off)
    with pytest.raises(RuntimeError):
        backup.back_up(tmp_path)
    assert list(tmp_path.iterdir()) == [finished]
