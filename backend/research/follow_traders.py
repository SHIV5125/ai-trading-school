"""Does following traders with a proven record work? Every public Hyperliquid vault, the closed ones included.

Run from backend: python -m research.follow_traders     The plan and pass mark are in docs/findings.md. Takes over an hour,
because the exchange allows about one record a second. `--sample N` tries the program on N vaults and shows no result.
"""
import sys
import time

import httpx
import numpy as np

DAY = 86_400_000
MONTHS = np.arange(np.datetime64("2024-01"), np.datetime64("2027-01"))
STARTS = MONTHS.astype("datetime64[D]").astype(int) * DAY
SAMPLE = int(sys.argv[sys.argv.index("--sample") + 1]) if "--sample" in sys.argv else None
TOP, SHARE = 10, 0.10
client = httpx.Client(timeout=60)


def ask(method, url, **more):
    for attempt in range(9):
        try:
            return client.request(method, url, **more).raise_for_status().json()
        except (httpx.HTTPError, ValueError):
            time.sleep(min(60, 2**attempt))
    raise SystemExit(f"could not read {url} {more}")


def records():
    vaults = ask("GET", "https://stats-data.hyperliquid.xyz/Mainnet/vaults")
    kept = [v["summary"] for v in vaults if v["summary"]["relationship"]["type"] != "child"
            and max((abs(float(p)) for p in dict(map(tuple, v["pnls"]))["allTime"]), default=0) > 500]
    print(f"{len(vaults)} vaults, {len(kept)} moved more than $500, {sum(v['isClosed'] for v in kept)} of those are closed", flush=True)
    found = []
    for n, v in enumerate(kept[:SAMPLE]):
        began = time.time()
        reply = ask("POST", "https://api.hyperliquid.xyz/info", json={"type": "vaultDetails", "vaultAddress": v["vaultAddress"]})
        whole = dict(map(tuple, reply["portfolio"]))["allTime"] if reply else {"pnlHistory": []}
        if len(whole["pnlHistory"]) > 2:
            when = np.array([p[0] for p in whole["pnlHistory"]], dtype=float)
            pnl, value = (np.array([float(p[1]) for p in whole[k]]) for k in ("pnlHistory", "accountValueHistory"))
            if len(value) == len(pnl):
                found.append((v["createTimeMillis"], when, pnl, value))
        if n % 500 == 0:
            print(n, "read", flush=True)
        time.sleep(max(0, 1.05 - (time.time() - began)))
    return found


def monthly(found):
    """Score known at each month start, and the return until the next one. NaN when the vault may not be chosen."""
    score, ahead = (np.full((len(found), len(STARTS) - 1), np.nan) for _ in range(2))
    for i, (created, when, pnl, value) in enumerate(found):
        base = np.maximum(value[:-1], (value[:-1] + value[1:]) / 2)
        step = np.where(base > 0, np.diff(pnl) / np.where(base > 0, base, 1), 0).clip(-1)
        for m in range(len(STARTS) - 1):
            a, b = (int(np.searchsorted(when, s, side="right")) - 1 for s in STARTS[m : m + 2])
            if a < 6 or b <= a or STARTS[m] - created < 90 * DAY or value[a] < 10_000 or STARTS[m] - when[a] > 31 * DAY:
                continue
            past = step[:a]
            if past.std() > 0:
                score[i, m] = past.mean() / past.std() * np.sqrt(a)
                ahead[i, m] = np.prod(1 + step[a:b]) - 1
    return score, ahead


rank = lambda v: (lambda r: (r - r.mean()) / r.std())(np.argsort(np.argsort(v)).astype(float))
tvalue = lambda v: v.mean() / v.std(ddof=1) * np.sqrt(len(v))


def judge(score, ahead):
    links, gains = [], []
    for m in range(score.shape[1]):
        ok = np.flatnonzero(np.isfinite(score[:, m]))
        links.append((rank(score[ok, m]) * rank(ahead[ok, m])).mean())
        best = ok[np.argsort(score[ok, m])[-TOP:]]
        gains.append(ahead[best, m])
    gains = np.array([np.where(g > 0, g * (1 - SHARE), g).mean() for g in gains])
    return np.array(links), gains


def describe(name, gain):
    money = np.r_[1, np.cumprod(1 + gain)]
    drop = 1 - (money / np.maximum.accumulate(money)).min()
    sharpe = gain.mean() / gain.std(ddof=1) * np.sqrt(12)
    print(f"  {name:28} total {money[-1] - 1:+8.1%}  Sharpe {sharpe:+.2f}  worst monthly drop {drop:.0%}  winning months {(gain > 0).mean():.0%}  worst month {gain.min():+.0%}")
    return money[-1] - 1, sharpe, drop


def verdict(score, ahead, bitcoin, show=False):
    links, gain = judge(score, ahead)
    half = len(links) // 2
    x = np.column_stack([np.ones(len(gain)), bitcoin])
    fit = np.linalg.lstsq(x, gain, rcond=None)[0]
    left = gain - x @ fit
    extra = fit[0] / np.sqrt((left @ left) / (len(gain) - 2) * np.linalg.inv(x.T @ x)[0, 0])
    linked = tvalue(links) > 3 and links[:half].mean() > 0 and links[half:].mean() > 0
    money = np.cumprod(1 + gain)
    drop = 1 - (np.r_[1, money] / np.maximum.accumulate(np.r_[1, money])).min()
    ratio = lambda g: g.mean() / g.std(ddof=1)
    ok = linked and money[-1] > 1 and ratio(gain) > ratio(bitcoin) and drop < 0.5 and extra > 2
    if show:
        print(f"\nLINK {links.mean():+.3f} (t {tvalue(links):+.1f}), halves {links[:half].mean():+.3f} and {links[half:].mean():+.3f}")
        describe("Following the 10 best", gain)
        everyone = np.array([np.nanmean(np.where(np.isfinite(score[:, m]), ahead[:, m], np.nan)) for m in range(score.shape[1])])
        describe("All vaults equally", everyone)
        describe("Holding Bitcoin", bitcoin)
        print(f"  extra return beyond Bitcoin {fit[0]:+.2%} a month (t {extra:+.1f}), moves {fit[1]:.2f} times with Bitcoin")
        print("RESULT", "PASS" if ok else "no")
    return ok


found = records()
score, ahead = monthly(found)
able = np.isfinite(score).sum(axis=0)
print("vaults to choose from per month:", able.tolist())
if SAMPLE:
    raise SystemExit
rows = ask("GET", "https://data-api.binance.vision/api/v3/klines", params=dict(symbol="BTCUSDT", interval="1M", startTime=int(STARTS[0]), limit=len(STARTS)))
price = np.array([float(r[1]) for r in rows])
bitcoin = price[1:] / price[:-1] - 1
begin = int(np.flatnonzero(able < 20)[-1]) + 1 if (able < 20).any() else 0
score, ahead, bitcoin = score[:, begin:], ahead[:, begin:], bitcoin[begin:]
print('measured from', MONTHS[begin], 'on,', len(bitcoin), 'months')
random, wrong, planted = np.random.default_rng(0), 0, 0
for _ in range(300):
    mixed, known = score.copy(), score.copy()
    for m in range(score.shape[1]):
        ok = np.flatnonzero(np.isfinite(score[:, m]))
        mixed[ok, m] = random.permutation(score[ok, m])
        known[ok, m] = random.standard_normal(len(ok)) + 0.15 * rank(ahead[ok, m])
    wrong += verdict(mixed, ahead, bitcoin)
    links = judge(known, ahead)[0]
    planted += tvalue(links) > 3
print(f"CHECK: shuffled scores {wrong} of 300 passed, planted link of 0.15 noticed {planted / 3:.0f}%")
verdict(score, ahead, bitcoin, show=True)
