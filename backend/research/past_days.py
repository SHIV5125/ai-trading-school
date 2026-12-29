"""Does a bigger AI predict better? Asks AIs about past days that came after their files were published, so they cannot know the answers.

The plan and the pass marks are in docs/findings.md ("Test on past days no AI can know"). FOLDER is a copy of the public branch "past-days".

Run from backend: python -m research.past_days prepare FOLDER             the questions, and separately the answers
                  python -m research.past_days ask MODEL FOLDER           continues where it stopped; --part 0/8 for one of 8 computers
                  python -m research.past_days try MODEL FOLDER           one question only, nothing is saved
                  python -m research.past_days judge FOLDER               refuses until every day is answered
"""
import argparse
import asyncio
import json
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np

from app.analyst import contest
from app.analyst.cloud import git
from app.analyst.contest import COINS, COST_THERE_AND_BACK, GROUP, PICKS, TASK, describe, score_day, t_value
from app.analyst.model import OLLAMA
from app.live.power import stay_awake
from app.market_data.binance import BASE_URL, get_with_retry

MODELS = {"qwen3.5:4b": "qwen-4b", "qwen3.5:9b": "qwen-9b", "gpt-oss:20b": "gpt-oss-20b"}  # smallest first
THINKS = {"gpt-oss:20b"}
FIRST, LAST = datetime(2026, 3, 15, tzinfo=timezone.utc), datetime(2026, 12, 28, tzinfo=timezone.utc)
KNOWN_AT, BEGINS_AT = 8, 9  # hours of the day, UTC
HOUR_MS, NEEDED = 3_600_000, 181 * 4  # a coin needs 181 candles of 4 hours, as in the contest
MOST_LEFT_OUT, TRIES = 0.05, 500


def dates() -> list[str]:
    return [f"{FIRST + timedelta(days=d):%Y-%m-%d}" for d in range((LAST - FIRST).days + 1)]


# --- Questions and answers ----------------------------------------------------------------------------------------------------------------


async def download(first: int, last: int) -> dict[str, np.ndarray]:
    """Opening price, closing price and traded dollars of every hour, for all coins ever traded against USDT. Rows are hours, NaN is no trading."""
    wanted, found = asyncio.Semaphore(8), {}

    async def one(client: httpx.AsyncClient, symbol: str) -> None:
        table, start = np.full((last - first, 3), np.nan), first
        while start < last:
            async with wanted:
                rows = (await get_with_retry(client, f"{BASE_URL}/api/v3/klines", {"symbol": symbol, "interval": "1h", "startTime": start * HOUR_MS,
                                                                                    "endTime": last * HOUR_MS - 1, "limit": 1000})).json()
            for r in rows:
                table[r[0] // HOUR_MS - first] = float(r[1]), float(r[4]), float(r[7])
            if len(rows) < 1000:
                break
            start = rows[-1][0] // HOUR_MS + 1
        if np.isfinite(table).any():
            found[symbol.removesuffix("USDT")] = table

    async with httpx.AsyncClient(timeout=60) as client:
        symbols = (await get_with_retry(client, f"{BASE_URL}/api/v3/exchangeInfo", {})).json()["symbols"]
        await asyncio.gather(*(one(client, s["symbol"]) for s in symbols if s["quoteAsset"] == "USDT" and s["symbol"].isascii()))
    return found


def question(date: str, prices: dict[str, np.ndarray], known: int) -> dict:
    """The table of one day. `known` is the row of the hour that begins when the decision is made, so only rows before it may be used."""
    traded = {c: float(np.nansum(p[known - 24 : known, 2])) for c, p in prices.items() if np.isfinite(p[known - 1, 1])}
    facts = {}
    for coin in sorted(traded, key=lambda c: -traded[c]):
        hours = prices[coin][known - NEEDED : known]
        if len(hours) == NEEDED and np.isfinite(hours).all():
            blocks = hours.reshape(-1, 4, 3)
            if row := contest.numbers([[0, 0, 0, 0, b[-1, 1], 0, 0, b[:, 2].sum()] for b in blocks]):
                facts[coin] = {k: round(v, 5) for k, v in row.items()}
        if len(facts) == COINS:
            break
    else:
        raise RuntimeError(f"only {len(facts)} coins on {date}")
    coins = sorted(facts)
    random.Random(date).shuffle(coins)
    return {"date": date, "groups": [coins[i : i + GROUP] for i in range(0, COINS, GROUP)], "facts": facts}


def outcome(coins: list[str], prices: dict[str, np.ndarray], begins: int) -> dict[str, float]:
    """The change over 24 hours. A coin that stopped trading counts with its last price."""
    changes = {}
    for coin in coins:
        day = prices[coin][begins : begins + 25]
        before = prices[coin][begins - 1, 1]
        start = day[0, 0] if np.isfinite(day[0, 0]) else before
        closes = day[:24, 1][np.isfinite(day[:24, 1])]
        end = day[24, 0] if len(day) == 25 and np.isfinite(day[24, 0]) else closes[-1] if len(closes) else start
        changes[coin] = round(float(end / start - 1), 6)
    return changes


def prepare(folder: Path) -> None:
    hour = lambda moment: int(moment.timestamp()) // 3600
    first, last = hour(FIRST - timedelta(days=32)), hour(LAST + timedelta(days=1)) + BEGINS_AT + 1
    prices = asyncio.run(download(first, last))
    questions, answers = [], []
    for k, date in enumerate(dates()):
        midnight = hour(FIRST) + 24 * k - first
        questions.append(question(date, prices, midnight + KNOWN_AT))
        answers.append({"date": date, "changes": outcome([c for g in questions[-1]["groups"] for c in g], prices, midnight + BEGINS_AT)})
    for name, rows in (("questions", questions), ("answers", answers)):
        (folder / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8", newline="\n")
    print(f"::notice::{len(prices)} coins, {len(questions)} days, {len({c for q in questions for c in q['facts']})} coins used")


def read(folder: Path, name: str) -> list[dict]:
    return [json.loads(line) for line in (folder / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]


# --- Asking -------------------------------------------------------------------------------------------------------------------------------


def understand(text: str, coins: list[str]) -> dict[str, float]:
    """The picks in the last JSON object of an answer. Raises ValueError when there are not 5 known coins on each side."""
    begin, end = text.rfind('{', 0, text.rfind('"best"') + 1), text.rfind("}")
    if begin < 0 or end < begin:
        raise ValueError(f"no picks in: {text[-200:]!r}")
    answer = json.loads(text[begin : end + 1])
    best, worst = ({c for c in answer[side] if c in coins} for side in ("best", "worst"))
    if len(best) != PICKS or len(worst) != PICKS or best & worst:
        raise ValueError(f"unclear picks: {answer}")
    return {c: float((c in best) - (c in worst)) for c in coins}


async def ask(model: str, table: str, coins: list[str], again: bool = False) -> dict[str, float]:
    if model not in THINKS:
        return await contest.pick(model, TASK + ("\nKeep the reason to one sentence." if again else ""), table, coins)
    form = f'\nAnswer only with JSON: {{"reason": "at most three short sentences", "best": [{PICKS} coins], "worst": [{PICKS} coins]}}'
    async with httpx.AsyncClient(timeout=httpx.Timeout(3600, connect=5)) as client:
        reply = await client.post(f"{OLLAMA}/api/chat", json={
            "model": model, "stream": False, "think": "medium", "keep_alive": "10m",
            "messages": [{"role": "system", "content": TASK + form}, {"role": "user", "content": table}],
            "options": {"temperature": 0, "seed": 2 if again else 1, "num_ctx": 8192, "num_predict": 6000},
        })
    return understand(reply.raise_for_status().json()["message"]["content"], coins)


async def ask_day(model: str, day: dict) -> dict:
    began, picks, left_out = time.monotonic(), {}, 0
    for coins in day["groups"]:
        for again in (False, True):
            try:
                picks |= await ask(model, describe(coins, day["facts"]), coins, again)
                break
            except (ValueError, KeyError, TypeError) as error:  # an unreadable answer; a broken connection must stop the program instead
                print(f"{day['date']}: {type(error).__name__}: {str(error)[:200]}", flush=True)
        else:
            left_out += 1
            picks |= dict.fromkeys(coins, 0.0)
    return {"picks": picks, "left_out": left_out, "seconds": round(time.monotonic() - began)}


def save(folder: Path, message: str) -> None:
    """Several computers write to the same branch, each its own files, so a refused upload only needs the others' work first."""
    git(folder, "add", "picks")
    if not git(folder, "status", "--porcelain", "picks"):
        return
    git(folder, "commit", "-q", "-m", message)
    for attempt in range(8):
        try:
            git(folder, "pull", "-q", "--rebase", "origin", "past-days")
            git(folder, "push", "-q", "origin", "HEAD:past-days")
            return
        except RuntimeError as error:
            print(f"upload again: {error}", flush=True)
            time.sleep(random.uniform(2, 15))
    print("The upload did not work. The answers are kept in this folder and go up next time.", flush=True)


def ask_all(model: str, folder: Path, part: str, minutes: float) -> None:
    index, parts = map(int, part.split("/"))
    out = folder / "picks" / MODELS[model]
    out.mkdir(parents=True, exist_ok=True)
    stay_awake()
    todo = [d for k, d in enumerate(read(folder, "questions")) if k % parts == index and not (out / f"{d['date']}.json").exists()]
    began = saved = time.monotonic()
    print(f"{model}: {len(todo)} days to go. Stop at any time, it continues where it was.", flush=True)
    try:
        for k, day in enumerate(todo, 1):
            result = asyncio.run(ask_day(model, day))
            (out / f"{day['date']}.json").write_text(json.dumps(result) + "\n", encoding="utf-8", newline="\n")
            spent = (time.monotonic() - began) / 60
            print(f"{day['date']} done in {result['seconds']} s. {len(todo) - k} days to go, about {spent / k * (len(todo) - k) / 60:.1f} hours.", flush=True)
            if time.monotonic() - saved > 1200:
                save(folder, f"{model}: {k} days")
                saved = time.monotonic()
            if spent + spent / k > minutes:
                break
    except KeyboardInterrupt:
        print("Stopping. Saving what is done.", flush=True)
    except httpx.TransportError:
        print("The AI program was stopped. Saving what is done.", flush=True)
        raise SystemExit(1) from None
    finally:
        save(folder, f"{model}: part {part}")


async def try_one(model: str, folder: Path) -> None:
    day, began = read(folder, "questions")[0], time.monotonic()
    coins = day["groups"][0]
    picks = await ask(model, describe(coins, day["facts"]), coins)
    named = lambda side: ", ".join(c for c, s in picks.items() if s == side)
    print(f"::notice::{model} answered in {time.monotonic() - began:.0f} s. Best: {named(1)}. Worst: {named(-1)}.")


# --- Judging ------------------------------------------------------------------------------------------------------------------------------


def standard(values: np.ndarray) -> np.ndarray:
    return (values - values.mean(-1, keepdims=True)) / values.std(-1, keepdims=True)


def fast_scores(picks: np.ndarray, truth: np.ndarray) -> np.ndarray:
    """The skill of each day for arrays (days, groups, coins); the same numbers as `contest.score_day`. `truth` is the standardized ranking."""
    return (standard(picks) * truth).mean((-1, -2))


def passes(skills: list[float]) -> bool:
    half = len(skills) // 2
    return t_value(skills) > 3 and np.mean(skills[:half]) > 0 and np.mean(skills[half:]) > 0


def check(changes: np.ndarray) -> tuple[float, float, float]:
    """How many blind guessers pass, and how often a planted skill of 0.03 is found. Half of the guessers like the same places every day."""
    rng, truth = np.random.default_rng(0), standard(np.argsort(np.argsort(changes)).astype(float))

    def picks(liking: np.ndarray) -> np.ndarray:
        order, out = np.argsort(liking), np.zeros(liking.shape)
        np.put_along_axis(out, order[..., -PICKS:], 1.0, -1)
        np.put_along_axis(out, order[..., :PICKS], -1.0, -1)
        return out

    blind = [passes(list(fast_scores(picks(rng.normal(size=changes.shape) + (k % 2) * 2 * rng.normal(size=changes.shape[1:])), truth))) for k in range(TRIES)]
    planted = [fast_scores(picks(0.034 * truth + rng.normal(size=changes.shape)), truth) for _ in range(TRIES)]
    return float(np.mean(blind)), float(np.mean([passes(list(p)) for p in planted])), float(np.mean(planted))


def judge(folder: Path) -> None:
    questions, answers = read(folder, "questions"), {a["date"]: a["changes"] for a in read(folder, "answers")}
    groups = np.array([[[answers[q["date"]][c] for c in g] for g in q["groups"]] for q in questions])
    blind, found, size = check(groups)
    fine = blind <= 0.01 and found >= 0.9
    print(f"CHECK: {blind:.1%} of blind guessers pass (at most 1%), a planted skill of {size:.3f} is found {found:.0%} of the time (at least 90%): {'fine' if fine else 'NOT FINE'}")
    results, left_out = {}, {}
    for model, name in MODELS.items():
        files = [folder / "picks" / name / f"{q['date']}.json" for q in questions]
        if missing := sum(not f.exists() for f in files):
            print(f"{model}: {missing} of {len(files)} days are not answered yet")
            continue
        results[model] = [json.loads(f.read_text(encoding="utf-8")) for f in files]
        left_out[model] = sum(r["left_out"] for r in results[model]) / (len(files) * COINS / GROUP)
    if len(results) < len(MODELS) or not fine:
        raise SystemExit("Too early to judge." if fine else "The test itself does not work, so it says nothing.")
    skills, verdicts = {}, {}
    for model, days in results.items():
        scored = [score_day({"picks": {"it": r["picks"]}, "groups": q["groups"]}, answers[q["date"]]).get("it") for q, r in zip(questions, days)]
        skills[model] = {q["date"]: s["skill"] for q, s in zip(questions, scored) if s}
        own = list(skills[model].values())
        valid = left_out[model] <= MOST_LEFT_OUT
        passed = bool(valid and passes(own))
        verdicts[MODELS[model]] = {"skill": round(float(np.mean(own)), 5), "t": round(t_value(own), 2), "passed": passed}
        print(f"{model}: skill {np.mean(own):+.4f}, t {t_value(own):+.1f}, halves {np.mean(own[:len(own) // 2]):+.4f} and {np.mean(own[len(own) // 2:]):+.4f}, "
              f"left out {left_out[model]:.1%}: {'PASS' if passed else 'FAIL' if valid else 'DOES NOT COUNT'}")
        if passed:
            profit = [s["profit"] - COST_THERE_AND_BACK for s in scored if s]
            print(f"   best picks against the average coin after costs: {np.mean(profit):+.2%} a day, t {t_value(profit):+.1f}")
    for small, big in zip(list(MODELS), list(MODELS)[1:]):
        gap = [skills[big][d] - skills[small][d] for d in skills[big] if d in skills[small]]
        print(f"{big} against {small}: {np.mean(gap):+.4f}, t {t_value(gap):+.1f}: {'PASS' if passes(gap) else 'FAIL'}")
    (folder / "result.json").write_text(json.dumps(verdicts, indent=1) + "\n", encoding="utf-8", newline="\n")  # shown on the dashboard once uploaded


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("what", choices=["prepare", "ask", "try", "judge"])
    options.add_argument("model", nargs="?", choices=list(MODELS))
    options.add_argument("folder", type=Path)
    options.add_argument("--part", default="0/1")
    options.add_argument("--minutes", type=float, default=1e9)
    options.add_argument("--address", default=OLLAMA, help="where the AI program listens")
    o = options.parse_args()
    if o.what in ("ask", "try") and not o.model:
        options.error("name a model")
    contest.OLLAMA = OLLAMA = o.address
    {"prepare": lambda: prepare(o.folder), "ask": lambda: ask_all(o.model, o.folder, o.part, o.minutes),
     "try": lambda: asyncio.run(try_one(o.model, o.folder)), "judge": lambda: judge(o.folder)}[o.what]()
