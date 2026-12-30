import json
from pathlib import Path

import pytest

from research import kaggle_run as k

ME = "somebody"
PASSED = 'x\nqwen3.5:9b, new form {"passed": true}\nqwen3.5:9b, old form {"passed": false}\n'


class Kaggle:
    """What Kaggle would answer. `runs`: name -> the words it says one after the other, the last one stays."""

    def __init__(self, runs, files=None):
        self.runs, self.files, self.started = {n: list(w) for n, w in runs.items()}, files or {}, {}

    def __call__(self, *command):
        name = command[2].split("/", 1)[1] if command[1] != "push" else ""
        if command[1] == "status":
            if name not in self.runs:
                raise RuntimeError("Cannot access kernel (Permission 'kernels.get' was denied). Either no notebook has this slug or your account may not see it.")
            words = self.runs[name]
            word = words.pop(0) if len(words) > 1 else words[0]
            if word == "SILENCE":
                raise RuntimeError("Connection reset")
            return f'{ME}/{name} has status "KernelWorkerStatus.{word}"\n'
        if command[1] == "push":
            about = json.loads(Path(command[3], "kernel-metadata.json").read_text())
            assert about["is_private"] is True and about["enable_gpu"] is True and command[-1] == "NvidiaTeslaT4"
            compile(code := Path(command[3], "run.py").read_text(), "run.py", "exec")
            new = about["id"].split("/")[1]
            assert len(new) <= 50
            self.started[new], self.runs[new] = code, ["QUEUED", "RUNNING", "COMPLETE"]
            return "ok"
        for file, text in self.files.get(name, {}).items():
            target = Path(command[4], file)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return ""


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A branch `school` in a folder, and uploads that are only noted."""
    monkeypatch.setenv("KAGGLE_USERNAME", ME)
    monkeypatch.setattr(k, "PAUSE", 0)
    uploads = []
    monkeypatch.setattr(k, "upload", lambda name, folder: uploads.append(name))
    monkeypatch.setattr(k, "branch", lambda folder: tmp_path)
    monkeypatch.setattr(k.school, "report", lambda folder: {})
    monkeypatch.setattr(k.school, "choose", lambda found, passed: {"careful", "daily", "weekly", "words", "experience"} if passed else (_ for _ in ()).throw(SystemExit("nobody goes")))

    def use(kaggle):
        monkeypatch.setattr(k, "kaggle", kaggle)
        return kaggle, uploads, tmp_path
    return use


def by_hand(practice=("COMPLETE",), checks=("COMPLETE",), words=PASSED):
    return Kaggle({f"{k.BY_HAND}/1": practice, f"{k.BY_HAND}/3": checks}, {f"{k.BY_HAND}/3": {"words-9b.txt": words}})


def test_the_whole_chain_waits_chooses_and_examines(world):
    kaggle, uploads, _ = world(by_hand(("RUNNING", "SILENCE", "COMPLETE"), ("QUEUED", "RUNNING", "COMPLETE")))
    assert k.main("exam", 5) == 0
    assert list(kaggle.started) == ["school-exam-0"] and "graphics_card.sh 8 /kaggle/working/school exam weekly" in kaggle.started["school-exam-0"]
    assert uploads == [f"{k.BY_HAND}/1", "school-exam-0"]


def test_who_does_not_do_what_it_says_starts_no_exam(world):
    for words in (PASSED.replace("true", "false", 1), "nothing"):
        kaggle, _, _ = world(by_hand(words=words))
        with pytest.raises(SystemExit):
            k.main("exam", 5)
        assert not kaggle.started


def test_an_exam_is_never_repeated_and_goes_on_with_the_same_trader(world):
    kaggle, uploads, saved = world(Kaggle({}))  # it asks nothing about practice
    (saved / "exam-1").mkdir()
    for name in ("mirror-6-0", "small-6-0", "rule-6-0"):
        (saved / "exam-1" / f"{name}.json").write_text("{}")
    (saved / "report-exam-1.json").write_text(json.dumps({"traders": {}}))
    assert k.main("exam", 5) == 0 and "exam mirror" in kaggle.started["school-exam-3"]
    (saved / "report-exam-1.json").write_text(json.dumps({"traders": {}, "exam": {}}))
    kaggle, _, _ = world(Kaggle({}))
    assert k.main("exam", 5) == 0 and not kaggle.started


def test_when_the_time_is_over_the_next_call_goes_on_with_the_same_run(world):
    kaggle, uploads, _ = world(Kaggle({}))
    assert k.main("practice/weekly+mirror", -1) == k.AGAIN and list(kaggle.started) == ["school-0-weekly-mirror"] and not uploads
    assert k.main("practice/weekly+mirror", 5) == 0 and len(kaggle.started) == 1 and uploads == ["school-0-weekly-mirror"]
    with pytest.raises(SystemExit, match="no such version"):
        k.main("practice/genius; rm", 5)


def test_no_answer_never_starts_anything_and_a_failure_is_loud(world):
    kaggle, _, _ = world(Kaggle({"school-0-weekly": ["SILENCE"]}))
    with pytest.raises(RuntimeError):
        k.main("practice/weekly", 5)
    assert not kaggle.started
    monkey = Kaggle({"school-0-weekly": ["RUNNING", "ERROR"]})
    world(monkey)
    with pytest.raises(SystemExit, match="failed on Kaggle"):
        k.main("practice/weekly", 5)
