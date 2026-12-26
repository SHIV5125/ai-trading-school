"""Scores headlines with a free local model, on GitHub's computers. Never looks at prices.

Run from backend: python -m research.headline_scores --part 0 --parts 12 --out FILE
The plan is in docs/findings.md ("Can the AI judge headlines?"). Only a fingerprint of each headline and its score are
saved, never the text, because everything this project publishes is public. The laptop has the texts to match them.
"""
import argparse
import hashlib
import html
import json
import math
import time
from datetime import datetime, timedelta, timezone

import httpx

START, END = datetime(2025, 10, 1, tzinfo=timezone.utc), datetime(2026, 12, 20, tzinfo=timezone.utc)
EARLIEST = timedelta(days=120)  # a story rewritten after 1 October may have been published well before
SITE = "https://cryptoslate.com/wp-json/wp/v2/posts"
MODEL = "http://127.0.0.1:11434/api/chat"
SYSTEM = ("You judge news headlines for a Bitcoin trader. Reply with exactly one word: good, bad or neutral.\n"
          "Examples:\nLarge fund adds Bitcoin to its reserves -> good\nWallet provider drained by attackers -> bad\nGame studio launches a new token -> neutral\n"
          "Regulator approves new Bitcoin product -> good\nCountry outlaws crypto trading -> bad\nInterview with an artist -> neutral")
OBVIOUS = [(1, "US government announces it will buy Bitcoin every week"), (1, "Largest US bank lets all clients buy Bitcoin"),
           (-1, "Major exchange halts withdrawals after $2 billion hack"), (-1, "China bans Bitcoin ownership"),
           (0, "Ten best crypto games of the year"), (0, "Singer launches NFT collection")]


def fingerprint(link: str, title: str) -> str:
    return hashlib.sha256(f"{link}\n{title}".encode()).hexdigest()[:24]


def headlines(client: httpx.Client, start: datetime, end: datetime) -> dict[str, str]:
    out, a = {}, start
    while a < end:
        b, page = min(a + timedelta(days=10), end), 1
        while True:
            for attempt in range(4):
                r = client.get(SITE, params={"per_page": 100, "page": page, "after": f"{a:%Y-%m-%dT%H:%M:%S}", "before": f"{b:%Y-%m-%dT%H:%M:%S}",
                                             "_fields": "title,link"})
                if r.status_code != 429 and r.status_code < 500:
                    break
                time.sleep(20 * (attempt + 1))
            r.raise_for_status()  # if the site says no, stop: do not try to get around it
            for post in r.json():
                title = html.unescape(post["title"]["rendered"])
                out[fingerprint(post["link"], title)] = title
            time.sleep(3)
            if page >= int(r.headers.get("x-wp-totalpages", 1)):
                break
            page += 1
        a = b
    return out


def score(client: httpx.Client, title: str) -> tuple[float, float]:
    """From -1 (bad for Bitcoin) to 1 (good), and how much of the answer was one of the three words."""
    reply = client.post(MODEL, json={
        "model": "qwen3:4b-instruct", "stream": False, "keep_alive": "30m", "logprobs": True, "top_logprobs": 15,
        "options": {"temperature": 0, "seed": 1, "num_ctx": 1024, "num_predict": 1},
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"{title[:300]} ->"}]})
    reply.raise_for_status()
    sure = {"good": 0.0, "bad": 0.0, "neutral": 0.0}
    for option in reply.json()["logprobs"][0]["top_logprobs"]:
        word = option["token"].strip().lower()
        for name in sure:
            if len(word) >= 3 and name.startswith(word):
                sure[name] += math.exp(option["logprob"])
    total = sum(sure.values())
    return ((sure["good"] - sure["bad"]) / total if total > 0.2 else float("nan")), total


def main() -> None:
    options = argparse.ArgumentParser()
    options.add_argument("--part", type=int, required=True)
    options.add_argument("--parts", type=int, required=True)
    options.add_argument("--out", required=True)
    chosen = options.parse_args()
    size = (END - START + EARLIEST) / chosen.parts
    start = START - EARLIEST + size * chosen.part
    with httpx.Client(timeout=300, follow_redirects=True) as client:
        right = sum((v > 0.33) - (v < -0.33) == truth for truth, title in OBVIOUS for v in [score(client, title)[0]])
        print(f"obvious headlines right: {right} of {len(OBVIOUS)}", flush=True)
        if right < 5:
            raise SystemExit("The model does not answer as it did on the laptop.")
        time.sleep(chosen.part * 5)  # so the parts do not all ask the site at once
        todo = headlines(client, start, start + size)
        print(f"{start:%Y-%m-%d}: {len(todo)} headlines", flush=True)
        began = time.time()
        with open(chosen.out, "w", encoding="utf-8") as out:
            for n, (key, title) in enumerate(todo.items(), 1):
                value, sure = score(client, title)
                out.write(json.dumps({"key": key, "score": value, "sure": sure}) + "\n")
                if n % 50 == 0:
                    print(f"{n} done, {(time.time() - began) / n:.1f} s each", flush=True)


if __name__ == "__main__":
    main()
