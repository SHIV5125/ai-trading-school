"""The practice school shows its training and keeps out of the live traders' way."""
import json

import numpy as np

from app.api.practice import read_practice
from app.training import practice
from app.training.practice import reason_to_wait

FOUR_HOURS = 4 * 3600


def test_it_waits_around_decisions_and_without_power():
    middle = 100 * FOUR_HOURS + 3600
    assert reason_to_wait(middle, True, 80) is None
    assert reason_to_wait(middle, True, None) is None
    assert reason_to_wait(100 * FOUR_HOURS + 60, True, 80) == "decision"
    assert reason_to_wait(101 * FOUR_HOURS - 15 * 60, True, 80) == "decision"
    assert reason_to_wait(middle, False, 80) == "charger"
    assert reason_to_wait(middle, True, 30) == "battery"


def test_the_dashboard_sees_every_generation_and_the_result(tmp_path, monkeypatch):
    monkeypatch.setattr(practice, "wait_until_free", lambda *_: None)

    def school(style, seed, lessons, settings, score, watch):
        watch(1, np.array([0.1, -0.2]), None)
        watch(2, np.array([0.2, -0.1]), -0.05)

    monkeypatch.setattr(practice, "run_school", school)
    assert read_practice(tmp_path) is None
    practice.train_group("trend", 7, None, practice.SchoolSettings(generations=2, traders=2), tmp_path)
    seen = read_practice(tmp_path)
    assert [g["scores"] for g in seen["history"]] == [[0.1, -0.2], [0.2, -0.1]]
    assert seen["running"] and seen["finished_count"] == 1
    assert seen["finished"][0]["practice"] == 0.2 and seen["finished"][0]["unseen"] == -0.05


def test_an_old_file_means_it_is_not_running(tmp_path):
    (tmp_path / "now.json").write_text(json.dumps({"updated": "2026-01-01T00:00:00+00:00", "history": []}))
    assert read_practice(tmp_path)["running"] is False
