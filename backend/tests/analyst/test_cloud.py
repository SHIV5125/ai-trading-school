import asyncio
import json
import logging
import subprocess
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select

from app.analyst import cloud, desk, forecaster
from app.analyst.model import Reply
from app.analyst.news import save_stories
from app.database.tables import LiveCandle, LiveDecision, LiveFill, LiveTrader, NewsStory
from app.live.hire import forming_candle, hire_careful
from app.live.paper_trader import update_all
from app.market_data.ingest import save
from tests.analyst.test_analyst import candles

FOUR_HOURS, WAIT = timedelta(hours=4), {"action": "wait", "percent": 0}
NOW = datetime.now(timezone.utc)
FORMING = forming_candle(NOW)
BUY = {"BTCUSDT": {"action": "buy", "percent": 25}, "ETHUSDT": WAIT}
STORY = {"link": "https://a.example/1", "source": "A", "title": "Secret headline", "summary": "Secret summary", "published_at": NOW - timedelta(hours=1)}
pytestmark = pytest.mark.skipif(not cloud.PRIVATE_KEY.exists(), reason="the private key only exists on one PC")


@pytest.fixture
def db(empty_database, monkeypatch):
    """Two traders hired ten rounds ago. The one that reads news decided two rounds ago."""
    monkeypatch.setattr(cloud, "LEARNERS_REASONS_ARE_PUBLIC", True)
    for symbol in ("BTCUSDT", "ETHUSDT"):
        save(candles(symbol))
    save_stories([STORY])
    with empty_database.begin() as session:
        session.add(LiveTrader(id=5, name="reader", analyst={"model": "m", "reads_news": True}, first_candle=FORMING - 10 * FOUR_HOURS))
        session.add(LiveTrader(id=7, name="learner", analyst={"model": "m", "reads_news": False, "learns": True}, first_candle=FORMING - 10 * FOUR_HOURS))
        session.flush()
        for trader, reason in ((5, "Secret reason"), (7, "Prices rose")):
            session.add(LiveDecision(trader_id=trader, candle=FORMING - 2 * FOUR_HOURS, choices=BUY, reason=reason, prompt="Secret question",
                                     story_ids=[1] if trader == 5 else [], recorded_at=FORMING - FOUR_HOURS - timedelta(minutes=5)))
    return empty_database


def forget(db, *tables):
    with db.begin() as session:
        for table in tables:
            session.execute(delete(table))


def decisions(db):
    with db() as session:
        return [(d.trader_id, d.candle, d.choices, d.reason, d.prompt, len(d.story_ids), d.recorded_at) for d in
                session.scalars(select(LiveDecision).order_by(LiveDecision.candle, LiveDecision.trader_id))]


def test_a_round_survives_the_trip_and_hides_the_news(db):
    before, published = decisions(db), cloud.pack(FORMING - 2 * FOUR_HOURS)
    assert "Secret" not in json.dumps(published) and "Prices rose" in json.dumps(published) and published["traders"]["5"]["choices"] == BUY
    forget(db, LiveDecision, NewsStory)
    assert (cloud.unpack(published), cloud.unpack(published)) == (2, 0)  # the second time there is nothing new
    assert decisions(db) == before
    with db() as session:
        assert session.scalar(select(NewsStory.title)) == "Secret headline"


def test_without_the_private_key_only_the_public_part_arrives(db, monkeypatch, tmp_path):
    published = cloud.pack(FORMING - 2 * FOUR_HOURS)
    forget(db, LiveDecision)
    monkeypatch.setattr(cloud, "PRIVATE_KEY", tmp_path / "missing")
    cloud.unpack(published)
    assert [(d[0], d[3], d[4], d[5]) for d in decisions(db)] == [(5, "", "", 0), (7, "Prices rose", "", 0)]


def test_a_blocked_round_is_known_as_one_without_the_private_key(db, monkeypatch, tmp_path):
    with db.begin() as session:
        session.get(LiveDecision, (5, FORMING - 2 * FOUR_HOURS)).prompt = f"Secret question\n\n{cloud.desk.BLOCKED}"
    published = cloud.pack(FORMING - 2 * FOUR_HOURS)
    assert "Secret" not in json.dumps(published) and [t.get("blocked", False) for t in published["traders"].values()] == [True, False]
    forget(db, LiveDecision)
    monkeypatch.setattr(cloud, "PRIVATE_KEY", tmp_path / "missing")
    cloud.unpack(published)
    assert [cloud.desk.was_blocked(d[4]) for d in decisions(db)] == [True, False]


def test_a_learner_stays_home_until_its_reasons_may_be_public(db, monkeypatch):
    monkeypatch.setattr(cloud, "LEARNERS_REASONS_ARE_PUBLIC", False)
    published = cloud.pack(FORMING - 2 * FOUR_HOURS)
    assert list(published["traders"]) == ["5"] and set(cloud.unlock(published["locked"])) == {"5"}


def test_late_impossible_and_worked_out_decisions_do_not_count(db):
    published = cloud.pack(FORMING - 2 * FOUR_HOURS)
    forget(db, LiveDecision)
    late = json.loads(json.dumps(published))
    late["traders"]["5"]["decided_at"] = (FORMING - FOUR_HOURS).isoformat()
    del late["traders"]["7"]
    assert cloud.unpack(late) == 0
    late["traders"]["5"]["choices"]["BTCUSDT"]["percent"] = 90
    with pytest.raises(ValidationError):
        cloud.unpack(late)
    update_all()  # now these rounds are worked out as "did nothing"
    assert cloud.unpack(published) == 0 and decisions(db) == []


def pretend_github(monkeypatch, tmp_path):
    """A public repository in a folder, with prices and AI replaced. Returns how to call git there."""
    async def answer(*_):
        return Reply(reason="Because.", BTCUSDT={"action": "buy", "percent": 10}, ETHUSDT=WAIT)

    async def carefully(model, question, truth, rules, words):
        assert model == "large" and words and "once a day" in rules and "not owned" == truth["BTCUSDT"]
        return await answer(), 1

    async def nothing(*_):
        return 0

    async def ticker(*_):
        return SimpleNamespace(json=lambda: [{"symbol": "BTCUSDT", "price": "110"}, {"symbol": "ETHUSDT", "price": "90"}])

    for where, name, value in ((desk, "ask", answer), (desk, "ask_carefully", carefully), (desk, "collect_news", nothing), (desk, "get_with_retry", ticker), (cloud, "ingest", nothing),
                               (cloud, "REPOSITORY", str(tmp_path / "public")), (cloud, "COPY", tmp_path / "pc")):
        monkeypatch.setattr(where, name, value)
    run = lambda *command, at=tmp_path: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *command], cwd=at, check=True, capture_output=True, text=True)
    run("init", "-q", "--bare", "-b", "decisions", "public")
    run("clone", "-q", "public", "first")
    run("commit", "-q", "--allow-empty", "-m", "start", at=tmp_path / "first")
    run("push", "-q", "origin", "HEAD:decisions", at=tmp_path / "first")
    for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(name, "t")
    return run


def test_the_whole_way_from_github_to_this_pc(db, monkeypatch, tmp_path):
    """The PC publishes, GitHub decides with an empty database, and the PC catches up after days without power."""
    run = pretend_github(monkeypatch, tmp_path)
    monkeypatch.setattr(cloud, "LEARNERS_REASONS_ARE_PUBLIC", False)
    cloud.publish()
    published = lambda: json.loads(cloud.round_file(cloud.COPY, FORMING - 2 * FOUR_HOURS).read_text())["traders"]
    assert list(published()) == ["5"]
    monkeypatch.setattr(cloud, "LEARNERS_REASONS_ARE_PUBLIC", True)
    cloud.publish()  # the learner joins later and brings its earlier round
    assert list(published()) == ["5", "7"]
    commits = lambda: cloud.git(cloud.COPY, "rev-list", "--count", "HEAD")
    count = commits()
    cloud.publish()
    assert commits() == count  # nothing new, so nothing is changed

    before = decisions(db)
    forget(db, LiveDecision, LiveTrader, NewsStory)
    run("clone", "-q", "--branch", "decisions", "public", "github")
    with monkeypatch.context() as on_github:
        on_github.setattr(cloud, "PRIVATE_KEY", tmp_path / "missing")
        asyncio.run(cloud.decide(tmp_path / "github", test=True))
        with db() as session:
            assert session.scalar(select(LiveFill.cash_change)) == pytest.approx(-2500)  # it knew the earlier purchase
        forget(db, LiveFill, LiveCandle, LiveDecision)
    run("fetch", "-q", "origin", at=tmp_path / "first")
    run("push", "-q", "--force", "origin", "origin/decisions-test:decisions", at=tmp_path / "first")

    assert asyncio.run(cloud.bring()) == 4  # both traders, the old round and the new one
    after = decisions(db)
    assert after[:2] == before and [(d[0], d[1], d[3]) for d in after[2:]] == [(5, FORMING, "Because."), (7, FORMING, "Because.")]
    update_all()
    assert asyncio.run(cloud.bring()) == 0


def test_a_round_is_saved_although_something_else_arrived_first(tmp_path, monkeypatch):
    for name in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(name, "t")
    run = lambda *command, at=tmp_path: subprocess.run(["git", *command], cwd=at, check=True, capture_output=True, text=True).stdout

    def save(where, name):
        (tmp_path / where / name).write_text(name)
        run("add", ".", at=tmp_path / where)
        run("commit", "-q", "-m", name, at=tmp_path / where)

    run("init", "-q", "--bare", "-b", "decisions", "public")
    run("clone", "-q", "public", "pc")
    save("pc", "start")
    run("push", "-q", "origin", "HEAD:decisions", at=tmp_path / "pc")
    run("clone", "-q", "--depth", "1", "--branch", "decisions", (tmp_path / "public").as_uri(), "github")
    save("github", "round")
    save("pc", "new trader")
    run("push", "-q", "origin", "HEAD:decisions", at=tmp_path / "pc")
    with pytest.raises(RuntimeError):
        cloud.git(tmp_path / "github", "push", "-q", "origin", "HEAD:decisions")
    cloud.catch_up(tmp_path / "github")
    cloud.git(tmp_path / "github", "push", "-q", "origin", "HEAD:decisions")
    assert run("ls-tree", "--name-only", "decisions", at=tmp_path / "public").split() == ["new", "trader", "round", "start"]


def test_git_never_reaches_the_project_around_a_broken_copy(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "copy").mkdir()
    with pytest.raises(RuntimeError):
        cloud.git(tmp_path / "copy", "status")


def test_the_winner_of_the_school_makes_the_whole_way(empty_database, monkeypatch, tmp_path):
    """Hired with all its skills, it decides on GitHub, its reason is public only in locked form, and it is not asked again before the next midnight."""
    for symbol in ("BTCUSDT", "ETHUSDT"):
        save(candles(symbol))
    run = pretend_github(monkeypatch, tmp_path)
    hire_careful("large", daily=True, experience=True, words=True)
    cloud.publish()
    skills = json.loads((cloud.COPY / "traders.json").read_text())[0]["analyst"]
    forget(empty_database, LiveTrader)
    run("clone", "-q", "--branch", "decisions", "public", "github")
    with monkeypatch.context() as on_github:
        on_github.setattr(cloud, "PRIVATE_KEY", tmp_path / "missing")
        asyncio.run(cloud.decide(tmp_path / "github", test=True))
        assert desk.undecided(FORMING) == []
        forget(empty_database, LiveFill, LiveCandle, LiveDecision)
    run("fetch", "-q", "origin", at=tmp_path / "first")
    run("push", "-q", "--force", "origin", "origin/decisions-test:decisions", at=tmp_path / "first")
    assert "Because" not in cloud.round_file(tmp_path / "github", FORMING).read_text()
    assert skills == {"model": "large", "reads_news": False, "careful": True, "daily": True, "experience": True, "words": True}
    assert asyncio.run(cloud.bring()) == 1 and desk.undecided(FORMING) == []
    (_, candle, choices, reason, question, stories, _), = decisions(empty_database)
    assert (candle, choices["BTCUSDT"]["percent"], reason, stories) == (FORMING, 10, "Because.", 0) and "situations like this" in question


def test_the_forecaster_makes_the_whole_way_with_its_chances(empty_database, monkeypatch, tmp_path):
    """Its chances arrive here too, because it is told later how often they were right."""
    for symbol in ("BTCUSDT", "ETHUSDT"):
        save(candles(symbol))
    run, asked = pretend_github(monkeypatch, tmp_path), []

    async def chat(model, talk, *_, **__):
        asked.append(talk[-1]["content"])
        return json.dumps({"BTCUSDT": {"why": "Because it rises.", "chance": 90}, "ETHUSDT": {"why": "No idea.", "chance": 50}})

    monkeypatch.setattr(forecaster, "chat", chat)
    monkeypatch.setattr(desk, "usual_week", lambda known: {"BTCUSDT": 0.05, "ETHUSDT": 0.05})
    hire_careful("large", daily=True, experience=True, forecasts=True)
    cloud.publish()
    skills = json.loads((cloud.COPY / "traders.json").read_text())[0]
    forget(empty_database, LiveTrader)
    run("clone", "-q", "--branch", "decisions", "public", "github")
    with monkeypatch.context() as on_github:
        on_github.setattr(cloud, "PRIVATE_KEY", tmp_path / "missing")
        asyncio.run(cloud.decide(tmp_path / "github", test=True))
        assert desk.undecided(FORMING) == []
        forget(empty_database, LiveFill, LiveCandle, LiveDecision)
    run("fetch", "-q", "origin", at=tmp_path / "first")
    run("push", "-q", "--force", "origin", "origin/decisions-test:decisions", at=tmp_path / "first")
    published = cloud.round_file(tmp_path / "github", FORMING).read_text()
    assert "Because" not in published and skills["name"] == "Forecaster"
    assert skills["analyst"] == {"model": "large", "reads_news": False, "careful": True, "daily": True, "experience": True, "forecasts": True}
    assert asyncio.run(cloud.bring()) == 1 and desk.undecided(FORMING) == []
    (_, candle, choices, reason, question, stories, _), = decisions(empty_database)
    assert choices == {"BTCUSDT": {"action": "buy", "percent": forecaster.SHARE, "chance": 90}, "ETHUSDT": {"action": "wait", "percent": 0, "chance": 50}}
    assert candle == FORMING and "90% chance of a rise: Because it rises." in reason and question == asked[0] and "Your earlier forecasts" in question and "Your account" not in question
    forged = json.loads(published)
    next(iter(forged["traders"].values()))["choices"]["BTCUSDT"]["chance"] = 101
    forget(empty_database, LiveDecision)
    with pytest.raises(ValueError):
        cloud.unpack(forged)


def test_no_reason_reaches_the_public_log(monkeypatch, caplog):
    """Until 30 December every reason stood in GitHub's log, although the branch has them only locked."""
    monkeypatch.setattr("sys.argv", ["cloud", "publish"])
    monkeypatch.setattr(cloud, "publish", lambda: None)
    desk_log = logging.getLogger("analyst")
    try:
        cloud.main()
        assert not desk_log.isEnabledFor(logging.INFO) and desk_log.isEnabledFor(logging.WARNING)
        desk_log.info("AI with news: a headline")
        assert "headline" not in caplog.text
    finally:
        desk_log.setLevel(logging.NOTSET)
