"""Checks a pull request: is the plan older than the result, and are running experiments left alone?

Run: python .github/check_contribution.py BASE HEAD
"""
import subprocess
import sys

PROTECTED = ("backend/app/engine/", "backend/app/traders/", "backend/app/analyst/", "backend/app/live/paper_trader.py", "backend/app/training/evolution.py",
             "backend/app/training/evolve.py", "backend/app/training/fast.py", "backend/research/toolkit.py", "backend/research/past_days.py",
             "backend/research/second_pc.py", "second-pc/", ".github/", ".claude/", "CLAUDE.md")
git = lambda *command: subprocess.run(["git", *command], capture_output=True, text=True, encoding="utf-8", check=True).stdout


def has_result(commit: str, file: str) -> bool:
    return any(line.strip().lower().startswith("## result") for line in git("show", f"{commit}:{file}").splitlines())


def problems(base: str, head: str) -> list[str]:
    start, found = git("merge-base", base, head).strip(), []
    for line in git("diff", "--name-status", "--no-renames", start, head).splitlines():
        status, file = line.split("\t")
        if file.startswith(PROTECTED):
            found.append(f"{file}: changing this can end a running experiment. Please open an issue instead.")
        if status == "A" and file.startswith("docs/ideas/") and file.endswith(".md") and has_result(head, file):
            first = git("rev-list", "--reverse", f"{start}..{head}", "--", file).split()[0]
            if has_result(first, file):
                found.append(f"{file}: the plan and the result came in the same commit. The plan must be committed first.")
    return found


if __name__ == "__main__":
    found = problems(*sys.argv[1:3])
    print("\n".join(found) or "Fine")
    raise SystemExit(bool(found))
