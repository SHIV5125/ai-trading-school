"""Brings the accounts that lived on a graphics card (school.zip from Kaggle) to the branch `school`, from where Home shows them.

Every account is worked out again from its own decisions and the real prices, without asking an AI. Only when the same money comes out it is taken. An account that is already there is never replaced.

    python -m research.school_results school.zip            checks and shows the new report, changes nothing on GitHub
    python -m research.school_results school.zip --upload   also uploads the accounts and the report
"""
import argparse
import asyncio
import json
import subprocess
import tempfile
import zipfile
from pathlib import Path

import numpy as np

from research.ai_school import EXAM, PAIRS, PRACTICE, ROUNDS, VARIANTS, judge, live, load, report
from research.right_days import judge_folder

REPOSITORY = "https://github.com/SHIV5125/ai-trading-school.git"
FOLDERS = {"practice-1": PRACTICE, "exam-1": EXAM}


def accounts_in(file: Path) -> dict[str, dict[str, dict]]:
    """Folder -> name of the account -> account. Reads numbers and texts only, unpacks nothing."""
    found = {folder: {} for folder in FOLDERS}
    with zipfile.ZipFile(file) as packed:
        for path in packed.namelist():
            *_, folder, name = ["", *path.split("/")]
            if folder in FOLDERS and name.endswith(".json"):
                found[folder][name[:-5]] = json.loads(packed.read(path))
    return found


async def problem(name: str, account: dict, parts, prices: dict) -> str:
    """Empty when the account is right."""
    version, *place = name.rsplit("-", 2)
    if version not in VARIANTS or len(place) != 2 or not all(p.isdigit() for p in place) or int(place[0]) not in parts or int(place[1]) >= len(PAIRS):
        return "no such version or days"
    if len(account.get("equity", [])) != ROUNDS:
        return "not finished"
    where = int(place[0]), int(place[1])
    if where not in prices:
        prices[where] = await load(*where)
    again = await live(VARIANTS[version] | {"rule": True}, *prices[where], account["rounds"])  # a round that is missing would be decided by the rule, never by an AI, and then the money differs
    same = len(again["rounds"]) == len(account["rounds"]) and all(np.allclose(again[k], account[k], rtol=1e-6) for k in ("equity", "market"))
    return "" if same else "its decisions give another result"


def exam_marks(found: dict) -> dict | None:
    """The six marks for Home, only when every account of the exam is there."""
    chosen = [n for n in found["traders"] if n not in ("small", "rule")]
    if len(chosen) != 1 or any(found["traders"].get(n, {}).get("accounts") != found["accounts"] for n in (chosen[0], "small", "rule")):
        return None
    return {"name": chosen[0], "marks": judge(found, chosen[0])}


def git(folder: Path, *command: str) -> str:
    return subprocess.run(["git", *command], cwd=folder, check=True, capture_output=True, text=True, encoding="utf-8", timeout=120).stdout.strip()


async def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("file", type=Path)
    options.add_argument("--upload", action="store_true")
    chosen = options.parse_args()
    found, prices, here = accounts_in(chosen.file), {}, Path(__file__).parent
    with tempfile.TemporaryDirectory() as place:
        branch = Path(place) / "school"
        git(here, "clone", "-q", "--depth", "1", "--branch", "school", REPOSITORY, str(branch))
        for folder, accounts in found.items():
            new = []
            for name, account in sorted(accounts.items()):
                file = branch / folder / f"{name}.json"
                if file.exists():
                    continue
                if wrong := await problem(name, account, FOLDERS[folder], prices):
                    print(f"{name}: left out, {wrong}")
                    continue
                file.parent.mkdir(exist_ok=True)
                file.write_text(json.dumps(account, indent=1), encoding="utf-8", newline="\n")
                new.append(name)
            print(folder, len(accounts), "accounts in the file,", len(new), "new")
            if not new:
                continue
            result = report(branch / folder)
            result["as good on other days"] = {name: timing["as good on other days"] for name, timing in (await judge_folder(branch / folder, FOLDERS[folder])).items() if timing}
            if FOLDERS[folder] is EXAM and (marks := exam_marks(result)):
                result["exam"] = {**marks, "as good on other days": result["as good on other days"][marks["name"]]}
                print(f"  the same trades are as good on other days in {result['exam']['as good on other days']:.0%} of the orders")
                print("\n".join(f"  {'yes' if ok else 'NO '} {mark}" for mark, ok in marks["marks"].items()))
            (branch / f"report-{folder}.json").write_text(json.dumps(result), encoding="utf-8", newline="\n")
            for name, t in result["traders"].items():
                print(f"  {name:18} {t['accounts']:2} of {t['of']} accounts {t['result']:+7.1%}, doing nothing {t['market']:+7.1%}, {t['trades a month']} trades a month, costs {t['costs a year']:.0%} a year {t.get('forecasts', '')}")
            for names, c in result["compared"].items():
                print(f"  {names:34} {c['accounts']:2} accounts {c['a year']:+7.1%} a year, t {c['t']:+.1f}")
            if chosen.upload:
                for key in ("user.name", "user.email"):
                    git(branch, "config", key, git(here, "config", key))
                git(branch, "add", ".")
                git(branch, "commit", "-q", "-m", f"{folder}: {len(new)} accounts from a graphics card")
                git(branch, "push", "-q", "origin", "HEAD:school")
                print("  uploaded")


if __name__ == "__main__":
    asyncio.run(main())
