"""The school of the AI traders on a computer with graphics cards. Same program, same days and same files as on GitHub (.github/workflows/ai-school.yml), only faster.
Kaggle gives about 30 free hours a week. Start it with research/graphics_card.sh. Days that are already on the branch `school` are not lived again, unfinished ones go on. The same for days that an earlier start has already put into OUT.

    python -m research.graphics_card HOURS OUT NAME...      for example: 8 /kaggle/working/school experienced-large daily-large
    python -m research.graphics_card HOURS OUT exam NAME    only for the one version that `ai_school choose` has named, once: the exam days, with the small trader and the rule to compare
"""
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue

import httpx

from app.analyst.model import CONTEXT
from research.ai_school import EXAM, PRACTICE, VARIANTS

SAVED = "https://raw.githubusercontent.com/SHIV5125/ai-trading-school/school"
PAIRS, ROUNDS = 4, 144
PRACTICE_CLASS, EXAM_CLASS = "practice-1", "exam-1"  # as in ai-school.yml
PER_CARD = 1  # copies of the model on one card. Four copies at once took more than two minutes to load and blocked each other


def work(names: list[str], saved, parts=PRACTICE) -> list[tuple[str, int, int]]:
    """Pair after pair and part after part, so that a stop always leaves whole comparisons."""
    return [(n, p, c) for c in range(PAIRS) for p in parts for n in names if not saved(f"{n}-{p}-{c}")]


def is_saved(account: str, folder: str = PRACTICE_CLASS) -> bool:
    return httpx.head(f"{SAVED}/{folder}/{account}.json", timeout=30).status_code == 200


def start_model(card: int, port: int) -> str:
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(card), "OLLAMA_HOST": f"127.0.0.1:{port}", "OLLAMA_MODELS": "/tmp/models", "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1", "OLLAMA_LOAD_TIMEOUT": "15m"}
    subprocess.Popen(["ollama", "serve"], env=env, stdout=open(f"/tmp/ollama-{port}.log", "w"), stderr=subprocess.STDOUT)
    address = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            httpx.get(f"{address}/api/version", timeout=2).raise_for_status()
            return address
        except httpx.HTTPError:
            time.sleep(1)
    raise SystemExit(f"The language model did not start on card {card}")


def warm_up(address: str, model: str) -> str:
    """Loads the model, one card after the other, and says how fast it writes."""
    began = time.time()
    reply = httpx.post(f"{address}/api/generate", json={"model": model, "prompt": "Say in five sentences what a market is.", "stream": False, "think": False, "keep_alive": "1h",
                                                       "options": {"num_ctx": CONTEXT, "num_predict": 150}}, timeout=1200).raise_for_status().json()
    return f"{model} on {address[-5:]}: ready after {time.time() - began:.0f} seconds, writes {reply['eval_count'] / reply['eval_duration'] * 1e9:.0f} tokens a second"


def main(hours: float, out: Path, names: list[str]) -> None:
    exam = names[0] == "exam"
    if exam:
        assert len(names) == 2 and VARIANTS[names[1]].get("daily") and not VARIANTS[names[1]].get("rule"), "The exam is for one version only"
        names = [names[1], "small", "rule"]
    folder = EXAM_CLASS if exam else PRACTICE_CLASS
    end = time.time() + hours * 3600
    cards = max(1, subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).stdout.count("GPU "))
    models = [start_model(card, 11434 + PER_CARD * card + copy) for card in range(cards) for copy in range(PER_CARD)]
    for model in sorted({VARIANTS[n]["model"] for n in names if "model" in VARIANTS[n]}):
        httpx.post(f"{models[0]}/api/pull", json={"model": model, "stream": False}, timeout=3600).raise_for_status()
        for address in models:
            print(warm_up(address, model), flush=True)
    waiting = Queue()
    for account in work(names, lambda account: (out / folder / f"{account}.json").exists() or is_saved(account, folder), EXAM if exam else PRACTICE):
        waiting.put(account)
    print(cards, "cards,", len(models), "traders at the same time,", waiting.qsize(), "accounts to live", flush=True)

    def one_after_another(model: str) -> None:
        while (left := (end - time.time()) / 60) > 5:
            try:
                name, part, pair = waiting.get_nowait()
            except Empty:
                return
            file, began = f"{name}-{part}-{pair}.json", time.time()
            half = httpx.get(f"{SAVED}/{folder}-unfinished/{file}", timeout=30)
            if half.status_code == 200:
                (out / f"{folder}-unfinished").mkdir(parents=True, exist_ok=True)
                (out / f"{folder}-unfinished" / file).write_text(half.text, encoding="utf-8")
            done = subprocess.run([sys.executable, "-m", "research.ai_school", "live", name, str(part), str(pair), str(out / folder), "--rounds", str(ROUNDS), "--minutes", str(int(left)), *(["--exam"] if exam else [])],
                                  env={**os.environ, "OLLAMA_URL": model, "BINANCE_URL": "https://data-api.binance.vision", "DB_PASSWORD": "unused"}, capture_output=True, text=True)
            print(f"{(time.time() - began) / 60:.0f} min:", (done.stdout.strip().splitlines() or [""])[-1][:300], done.stderr.strip()[-300:] if done.returncode else "", flush=True)

    with ThreadPoolExecutor(len(models)) as pool:
        list(pool.map(one_after_another, models))
    print("saved in", shutil.make_archive(str(out), "zip", out), flush=True)


if __name__ == "__main__":
    main(float(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
