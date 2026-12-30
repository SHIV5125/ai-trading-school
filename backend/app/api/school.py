"""The AI traders at school (research/ai_school.py): what each version made of $10,000 on past days, read from GitHub for the picture on Home."""
import logging
import time

import httpx

log = logging.getLogger("school")
REPORT = "https://raw.githubusercontent.com/SHIV5125/ai-trading-school/school/report-practice-1.json"
EXAM = "https://raw.githubusercontent.com/SHIV5125/ai-trading-school/school/report-exam-1.json"
NEEDED = ("weekly", "all-skills", "words-large", "mirror")  # the versions the choosing rule compares: when they are done, one goes to the exam
MARKS = {"better than the small trader, t above 2": "Beats today's live one", "better than the simple rule": "Beats a simple rule", "better than doing nothing": "Makes money",
         "fewer than 1% impossible choices": "Knows what it owns", "at most 5% blocked rounds": "Does what it says", "fewer than 2% missed rounds": "Always answers"}  # as `judge` in research/ai_school.py names them
NAMES = {"small": "Like the live one", "learns": "Learns from its past", "careful-small": "Checks what it owns", "careful-large": "Bigger AI, checks what it owns",
         "daily": "Decides once a day", "experienced": "Once a day, with experience", "daily-large": "Bigger AI, once a day", "experienced-large": "Bigger AI, once a day, experience", "words-large": "Does what it says", "all-skills": "All skills in one AI", "weekly": "All skills, once a week", "forecaster": "Only says how likely a rise is", "thinks": "Thinks before it answers", "mirror": "Learns from its own mistakes", "all-skills-news": "All skills and news", "rule": "Simple rule, no AI"}
WATCHED = ("forecaster", "thinks", "weekly", "mirror", "all-skills", "words-large", "experienced-large", "daily-large", "experienced", "daily")  # the first one that has traded is shown as a film
FRESH, RETRY = 600, 300  # seconds
_saved: dict = {"next": 0.0, "value": None}


def points(raw: list) -> list[list[float]]:
    return [[int(at), float(dollars)] for at, dollars in raw]


def film(found: dict) -> dict | None:
    """The account of the most able trader that has one: who, from when, its value, trades and thoughts."""
    lived = [key for key in WATCHED if found.get("watch", {}).get(key)]
    if not lived:
        return None
    key = next((k for k in lived if found["watch"][k]["trades"]), lived[0])  # one that never trades is a film in which nothing happens
    raw = found["watch"][key]
    return {"name": NAMES[key], "begins": int(raw["begins"]), "equity": [float(e) for e in raw["equity"]], "trades": [[int(t), str(s), "buy" if a == "buy" else "sell"] for t, s, a in raw["trades"]],
            "thoughts": [[int(t), str(words)[:160]] for t, words in raw["thoughts"]]}


def read_exam() -> dict | None:
    """The six marks, true or false. None before the exam is over."""
    reply = httpx.get(EXAM, timeout=8)
    if reply.status_code == 404:
        return None
    found = reply.raise_for_status().json()
    if not (exam := found.get("exam")):
        return None
    him, (small, rule) = found["traders"][exam["name"]], (found["traders"][n] for n in ("small", "rule"))
    return {"name": NAMES.get(exam["name"], "The chosen one"), "marks": {label: exam["marks"][mark] is True for mark, label in MARKS.items()}, "result": float(him["result"]),
            "small": float(small["result"]), "rule": float(rule["result"]), "holding": float(him["market"]), "luck": float(exam["as good on other days"])}


def read_school() -> dict | None:
    """Only what the dashboard shows, checked, because the file comes from the internet. None before the first day of school."""
    if time.time() < _saved["next"]:
        return _saved["value"]
    try:
        found = httpx.get(REPORT, timeout=8).raise_for_status().json()
        traders = [{"id": key, "name": name, "done": int(t["accounts"]) / int(t.get("of", found["accounts"])), "result": float(t["result"]), "holding": float(t["market"]), "costs": float(t["costs a year"]), "trades": float(t["trades a month"]), "line": points(found["lines"][key]),
                    "luck": None if (luck := found.get("as good on other days", {}).get(key)) is None else float(luck)}
                   for key, name in NAMES.items() if (t := found["traders"].get(key))]
        _saved.update(value={"traders": traders, "holding": points(found["lines"]["holding"]), "film": film(found), "practice": sum(t["done"] for t in traders if t["id"] in NEEDED) / len(NEEDED), "exam": read_exam(), "nobody": found.get("nobody goes to the exam") is True}, next=time.time() + FRESH)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.info("The school's report could not be read: %r", error)
        _saved["next"] = time.time() + RETRY
    return _saved["value"]
