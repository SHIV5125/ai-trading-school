"""Runs the school of the AI traders on Kaggle's free graphics cards without a browser and without our PC. Started on GitHub by .github/workflows/kaggle.yml.
Kaggle's own program does the work (https://github.com/Kaggle/kaggle-cli). It needs two secrets that only the owner can set: KAGGLE_API_TOKEN and KAGGLE_USERNAME.

    python -m research.kaggle_run WORK MINUTES      starts it if nobody has, waits, brings the results to the branch `school`. Exit code 3: not finished yet, call again

WORK is one of
    practice/NAME+NAME    versions of the traders live through the practice days (names in ai_school.py)
    checks                what has to be known before the exam (checks_on_card.sh)
    exam                  chooses the one trader by the written rule and sends it to the exam. Nobody can bend the rule here, and an exam that exists is never repeated
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from research import ai_school as school

OUT = "/kaggle/working"
GET_READY = "cd /tmp && rm -rf work && git clone -q --depth 1 https://github.com/SHIV5125/ai-trading-school work && cd work/backend && "
FINISHED, STARTED, FAILED = "COMPLETE", ("QUEUED", "RUNNING", "NEW_SCRIPT"), ("ERROR", "CANCEL_REQUESTED", "CANCEL_ACKNOWLEDGED")
BY_HAND = "notebookdfa2691b45"  # the notebook that was started in the browser on 30 December. Version 1: practice, version 3: checks
AGAIN = 3
PAUSE = 60  # seconds between two looks


def kaggle(*command: str) -> str:
    done = subprocess.run(["kaggle", *command], capture_output=True, text=True, encoding="utf-8", timeout=1800)
    if done.returncode:
        raise RuntimeError(f"kaggle {command[0]} {command[1]}: {(done.stdout + done.stderr).strip()[-400:]}")
    return done.stdout


def address(name: str) -> str:
    return f"{os.environ['KAGGLE_USERNAME']}/{name}"


def state(name: str) -> str | None:
    """None when there is no such run. A question without an answer is an error and never means "start it"."""
    try:
        said = kaggle("kernels", "status", address(name))
    except RuntimeError as error:
        if re.search(r"no notebook has this slug|\b404\b", str(error), re.IGNORECASE):
            return None
        raise
    if not (found := re.search(r'has status "(?:KernelWorkerStatus\.)?(\w+)"', said)):
        raise RuntimeError(f"kaggle said something new: {said.strip()[:200]}")
    return found[1].upper()


def start(name: str, command: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "run.py").write_text(f"import subprocess\nsubprocess.run(['bash', '-c', {GET_READY + command!r}], check=True)\n", encoding="utf-8")
        Path(folder, "kernel-metadata.json").write_text(json.dumps({
            "id": address(name), "title": name, "code_file": "run.py", "language": "python", "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
            "machine_shape": "NvidiaTeslaT4", "dataset_sources": [], "competition_sources": [], "kernel_sources": [], "model_sources": []}), encoding="utf-8")
        print(kaggle("kernels", "push", "-p", folder, "--accelerator", "NvidiaTeslaT4").strip())


def wait(name: str, until: float, now: str | None = None) -> str | None:
    """How it stands when it is over, or when the time is."""
    now = now or state(name)
    while now in STARTED and time.monotonic() < until:
        time.sleep(PAUSE)
        try:
            now = state(name) or now  # a new one is not known everywhere at once
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            print(error)  # Kaggle does not answer for a moment
    print(f"{name}: {now}", flush=True)
    return now


def finished(name: str, command: str, until: float) -> bool:
    """Starts it when it does not exist yet or has failed, and waits. False: still running when the time was over."""
    now = state(name)
    if now is None or now in FAILED:
        start(name, command)
        now = "QUEUED"
    if (now := wait(name, until, now)) in FAILED:
        raise SystemExit(f"{name} failed on Kaggle")
    return now == FINISHED


def fetch(name: str, folder: Path, wanted: str) -> list[Path]:
    kaggle("kernels", "output", address(name), "-p", str(folder), "-o", "--file-pattern", wanted)
    return sorted(p for p in folder.rglob("*") if p.is_file() and re.search(wanted, p.name))


def upload(name: str, folder: Path) -> None:
    if not (files := fetch(name, folder, r"school\.zip$")):
        raise SystemExit(f"{name} left no accounts")
    for file in files:
        subprocess.run([sys.executable, "-W", "ignore", "-m", "research.school_results", str(file), "--upload"], check=True)


def says_what_it_does(text: str) -> bool:
    """The last word of the test "Do the AI traders do what they say?" about the large model."""
    lines = [line for line in text.splitlines() if line.startswith("qwen3.5:9b, new form {")]
    if not lines:
        raise SystemExit("The words test has no result for the large model, so nothing is chosen")
    return json.loads(lines[-1].split("new form ", 1)[1])["passed"]


def branch(folder: Path) -> Path:
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "school", "https://github.com/SHIV5125/ai-trading-school", str(folder)], check=True)
    return folder


def saved_in(folder: Path, names: list[str] | None = None) -> list[str]:
    """The versions of all accounts in a folder, one entry for each account."""
    found = [f.stem.rsplit("-", 2)[0] for f in folder.glob("*.json")]
    return [n for n in found if names is None or n in names]


def practice(names: list[str], saved: Path, place: Path, until: float) -> int:
    if unknown := [n for n in names if n not in school.VARIANTS]:
        raise SystemExit(f"no such version: {unknown}")
    have = len(saved_in(saved / "practice-1", names))
    if have == len(names) * len(school.PRACTICE) * len(school.PAIRS):
        print("all of these accounts are finished")
        return 0
    run = f"school-{have}-{'-'.join(names)}"[:50]  # the number: what a run that was cut off has left goes on under a new name
    if not finished(run, f"bash research/graphics_card.sh 8 {OUT}/school {' '.join(names)}", until):
        return AGAIN
    upload(run, place)
    return 0


def exam(saved: Path, place: Path, until: float) -> int:
    report = saved / "report-exam-1.json"
    if report.exists() and "exam" in json.loads(report.read_text(encoding="utf-8")):
        print("The exam has taken place. It is never repeated")
        return 0
    lived = saved_in(saved / "exam-1")
    if begun := set(lived) - {"small", "rule"}:  # it was cut off. It goes on with the same trader, whatever practice says by now
        (name,) = begun
    else:
        if wait(f"{BY_HAND}/1", until) in STARTED or (checks := wait(f"{BY_HAND}/3", until)) in STARTED:
            return AGAIN
        upload(f"{BY_HAND}/1", place / "practice")
        source = f"{BY_HAND}/3" if checks == FINISHED else "school-checks"
        words = fetch(source, place / "words", r"words-9b\.txt$")
        name = school.version(school.choose(school.report(branch(place / "after") / "practice-1"), says_what_it_does(words[0].read_text(encoding="utf-8") if words else "")))
        print("goes to the exam:", name, flush=True)
    run = f"school-exam-{len(lived)}"
    if not finished(run, f"bash research/graphics_card.sh 8 {OUT}/school exam {name}", until):
        return AGAIN
    upload(run, place / "exam")
    return 0


def checks(place: Path, until: float) -> int:
    if not finished("school-checks", f"bash research/checks_on_card.sh {OUT}", until):
        return AGAIN
    for file in fetch("school-checks", place, r"(think|words-\w+)\.txt$"):
        print(f"--- {file.name}\n{file.read_text(encoding='utf-8')[-3000:]}")
    return 0


def main(work: str, minutes: float) -> int:
    until = time.monotonic() + minutes * 60
    what, _, names = work.partition("/")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        place = Path(folder)
        if what == "practice":
            return practice(names.split("+"), branch(place / "before"), place / "new", until)
        if what == "exam":
            return exam(branch(place / "before"), place, until)
        if what == "checks":
            return checks(place, until)
    raise SystemExit(f"unknown work: {work}")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], float(sys.argv[2])))
