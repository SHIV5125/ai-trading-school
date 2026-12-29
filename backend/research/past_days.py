"""Does a bigger AI predict better? Asks AIs about past days that came after their files were published, so they cannot know the answers.

The plan and the pass marks are in docs/findings.md ("Test on past days no AI can know"). FOLDER is a copy of the public branch "past-days".

Run from backend: python -m research.past_days prepare FOLDER             the questions, and separately the answers
                  python -m research.past_days week FOLDER                the answers when held for a week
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
WEEK, BLOCK = 7, 14  # days held in the second question, and days per block, because weeks that begin one day apart overlap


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


def outcome(coins: list[str], prices: dict[str, np.ndarray], begins: int, hours: int = 24) -> dict[str, float]:
    """The change over 24 hours, or longer. A coin that stopped trading counts with its last price."""
    changes = {}
    for coin in coins:
        day = prices[coin][begins : begins + hours + 1]
        before = prices[coin][begins - 1, 1]
        start = day[0, 0] if np.isfinite(day[0, 0]) else before
        closes = day[:hours, 1][np.isfinite(day[:hours, 1])]
        end = day[hours, 0] if len(day) == hours + 1 and np.isfinite(day[hours, 0]) else closes[-1] if len(closes) else start
        changes[coin] = round(float(end / start - 1), 6)
    return changes


def write(folder: Path, name: str, rows: list[dict]) -> None:
    (folder / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8", newline="\n")


def hour(moment: datetime) -> int:
    return int(moment.timestamp()) // 3600


def prepare(folder: Path) -> None:
    first, last = hour(FIRST - timedelta(days=32)), hour(LAST + timedelta(days=1)) + BEGINS_AT + 1
    prices = asyncio.run(download(first, last))
    questions, answers = [], []
    for k, date in enumerate(dates()):
        midnight = hour(FIRST) + 24 * k - first
        questions.append(question(date, prices, midnight + KNOWN_AT))
        answers.append({"date": date, "changes": outcome([c for g in questions[-1]["groups"] for c in g], prices, midnight + BEGINS_AT)})
    write(folder, "questions", questions)
    write(folder, "answers", answers)
    print(f"::notice::{len(prices)} coins, {len(questions)} days, {len({c for q in questions for c in q['facts']})} coins used")


def prepare_week(folder: Path) -> None:
    """The results of the same questions when held for a week. The one-day results are calculated again and must be the saved ones."""
    first, last = hour(FIRST), hour(LAST + timedelta(days=1)) + BEGINS_AT + 1
    prices, weeks, different = asyncio.run(download(first, last)), [], 0
    for k, (q, saved) in enumerate(zip(read(folder, "questions"), read(folder, "answers"))):
        coins, begins = [c for g in q["groups"] for c in g], 24 * k + BEGINS_AT
        different += sum(abs(v - saved["changes"][c]) > 1e-6 for c, v in outcome(coins, prices, begins).items())
        if k + WEEK < len(dates()):
            weeks.append({"date": q["date"], "changes": outcome(coins, prices, begins, 24 * WEEK)})
    if different:
        raise SystemExit(f"{different} one-day results are not the saved ones. Nothing was written.")
    write(folder, "answers_week", weeks)
    print(f"{len(weeks)} weeks, from {weeks[0]['date']} to {weeks[-1]['date']}. All one-day results are the saved ones.")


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


def strength(skills: list[float], block: int) -> float:
    """t over the days, or over blocks of days when the results of neighbouring days overlap."""
    whole = len(skills) // block * block
    return t_value(list(np.reshape(skills[:whole], (-1, block)).mean(axis=1)))


def passes(skills: list[float], block: int = 1) -> bool:
    half = len(skills) // 2
    return strength(skills, block) > 3 and np.mean(skills[:half]) > 0 and np.mean(skills[half:]) > 0


def check(changes: np.ndarray, coins: np.ndarray, block: int = 1) -> tuple[float, float, float]:
    """How many blind guessers pass, and the smallest planted skill that is found at least 90% of the time, with how often it is found.

    `coins` holds the number of each coin. Every second guesser likes the same coins every day.
    """
    rng, truth = np.random.default_rng(0), standard(np.argsort(np.argsort(changes)).astype(float))

    def picks(liking: np.ndarray) -> np.ndarray:
        order, out = np.argsort(liking), np.zeros(liking.shape)
        np.put_along_axis(out, order[..., -PICKS:], 1.0, -1)
        np.put_along_axis(out, order[..., :PICKS], -1.0, -1)
        return out

    blind = [passes(list(fast_scores(picks(rng.normal(size=changes.shape) + (k % 2) * 2 * rng.normal(size=coins.max() + 1)[coins]), truth)), block) for k in range(TRIES)]
    for planted in np.arange(0.01, 0.3, 0.01):
        tries = [fast_scores(picks(planted * truth + rng.normal(size=changes.shape)), truth) for _ in range(TRIES // 5)]
        if (found := float(np.mean([passes(list(t), block) for t in tries]))) >= 0.9:
            break
    return float(np.mean(blind)), float(np.mean(tries)), found


def judge_one(title: str, questions: list[dict], answers: dict[str, dict], results: dict[str, list[dict]], block: int, needed: float) -> dict[str, dict]:
    """One question: did each AI have skill? Returns the verdicts, and prints everything the plan asks for."""
    questions = [q for q in questions if q["date"] in answers]
    changes = np.array([[[answers[q["date"]][c] for c in g] for g in q["groups"]] for q in questions])
    numbers = {c: k for k, c in enumerate(sorted({c for q in questions for c in q["facts"]}))}
    blind, size, found = check(changes, np.array([[[numbers[c] for c in g] for g in q["groups"]] for q in questions]), block)
    fine = blind <= 0.01 and size <= needed
    print(f"\n{title}, {len(questions)} days\nCHECK: {blind:.1%} of blind guessers pass (at most 1%), a planted skill of {size:.3f} is found {found:.0%} of the time "
          f"(at most {needed} allowed): {'fine' if fine else 'NOT FINE, so nothing below counts'}")
    score = lambda name, picks: {q["date"]: s["it"] for q, p in zip(questions, picks) if (s := score_day({"picks": {"it": p}, "groups": q["groups"]}, answers[q["date"]]))}
    verdicts, skills = {}, {}
    for model, days in results.items():
        scored = score(model, [d["picks"] for d in days])
        own, half = [s["skill"] for s in scored.values()], len(scored) // 2
        left_out = sum(d["left_out"] for d in days[: len(questions)]) / (len(questions) * COINS / GROUP)
        valid = fine and left_out <= MOST_LEFT_OUT
        passed = bool(valid and passes(own, block))
        skills[model] = {d: s["skill"] for d, s in scored.items()}
        verdicts[MODELS[model]] = {"skill": round(float(np.mean(own)), 5), "t": round(strength(own, block), 2), "passed": passed}
        print(f"{model}: skill {np.mean(own):+.4f}, t {strength(own, block):+.1f}, halves {np.mean(own[:half]):+.4f} and {np.mean(own[half:]):+.4f}, "
              f"left out {left_out:.1%}: {'PASS' if passed else 'FAIL' if valid else 'DOES NOT COUNT'}")
        if passed:
            profit = [s["profit"] - COST_THERE_AND_BACK for s in scored.values()]
            print(f"   best picks against the average coin after costs: {np.mean(profit):+.2%} each time, t {strength(profit, block):+.1f}")
    if block == 1:
        for small, big in zip(list(MODELS), list(MODELS)[1:]):
            gap = [skills[big][d] - skills[small][d] for d in skills[big] if d in skills[small]]
            print(f"{big} against {small}: {np.mean(gap):+.4f}, t {t_value(gap):+.1f}: {('PASS' if passes(gap) else 'FAIL') if fine else 'DOES NOT COUNT'}")
    else:
        for name in contest.SIMPLE:
            own = [s["skill"] for s in score(name, [{c: v for g in q["groups"] for c, v in contest.simple_picks(g, q["facts"], name).items()} for q in questions]).values()]
            print(f"for comparison, no AI, {name.lower()}: skill {np.mean(own):+.4f}, t {strength(own, block):+.1f}")
    return verdicts


def judge(folder: Path) -> None:
    questions, results = read(folder, "questions"), {}
    for model, name in MODELS.items():
        files = [folder / "picks" / name / f"{q['date']}.json" for q in questions]
        if missing := sum(not f.exists() for f in files):
            print(f"{model}: {missing} of {len(files)} days are not answered yet")
        else:
            results[model] = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    if len(results) < len(MODELS):
        raise SystemExit("Too early to judge.")
    changes = lambda name: {a["date"]: a["changes"] for a in read(folder, name)}
    day = judge_one("Held for a day", questions, changes("answers"), results, 1, 0.03)
    week = judge_one("Held for a week", questions, changes("answers_week"), results, BLOCK, 1.0)
    verdicts = {name: {**day[name], "week": week[name]} for name in day}
    (folder / "result.json").write_text(json.dumps(verdicts, indent=1) + "\n", encoding="utf-8", newline="\n")  # shown on the dashboard once uploaded


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("what", choices=["prepare", "week", "ask", "try", "judge"])
    options.add_argument("model", nargs="?", choices=list(MODELS))
    options.add_argument("folder", type=Path)
    options.add_argument("--part", default="0/1")
    options.add_argument("--minutes", type=float, default=1e9)
    options.add_argument("--address", default=OLLAMA, help="where the AI program listens")
    o = options.parse_args()
    if o.what in ("ask", "try") and not o.model:
        options.error("name a model")
    contest.OLLAMA = OLLAMA = o.address
    {"prepare": lambda: prepare(o.folder), "week": lambda: prepare_week(o.folder), "ask": lambda: ask_all(o.model, o.folder, o.part, o.minutes),
     "try": lambda: asyncio.run(try_one(o.model, o.folder)), "judge": lambda: judge(o.folder)}[o.what]()
