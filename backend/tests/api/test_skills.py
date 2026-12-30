from fastapi.testclient import TestClient

from app.api import main

HEAD = "| Skill | Field | State | Now |\n|---|---|---|---|\n"


def test_the_skills_come_from_the_file_and_an_unknown_state_is_never_in(tmp_path, monkeypatch):
    file = tmp_path / "skills.md"
    monkeypatch.setattr(main, "SKILLS", file)
    ask = lambda: TestClient(main.app, base_url="http://localhost").get("/api/skills").json()
    assert ask() is None
    file.write_text(HEAD + "| Trend | markets | in | Passed |\n| News | ai | in? | Reads |\n| Coins | coins | out | Failed |\n", encoding="utf-8")
    assert [(s["name"], s["state"]) for s in ask()] == [("Trend", "in"), ("News", "searching"), ("Coins", "out")]
    file.write_text("| Skill | State |\n|---|---|\n| Trend | in |\n", encoding="utf-8")
    assert ask() is None


def test_the_real_file_can_be_read():
    assert {s["field"] for s in main.skills()} <= {"shares", "markets", "coins", "ai", "protection"}
