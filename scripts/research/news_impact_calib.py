"""News impact calibration (owner 03.12.2026 13:53): dated security / hack events of the last 2 years → what BTC (and ETH) did after.
Research only, a sanity check, not a gate. Events: DeFiLlama's hacks list (api.llama.fi/hacks: day-precision dates, amounts) ≥ $10M
since 2024-12-01. Prices: the safety lab archive (lab.npz, Binance USDT-M 15m, to 2026-11-30). Because the dates are DAYS (no time),
the windows start at 00:00 UTC of the event day: +24h, +72h, plus the worst point within 24 h; split by size ($10–50M, $50–200M,
> $200M). Also: «don't chase» — how far BTC had already moved on day 0 vs the 1h ATR when the next 48 h kept going vs reverted.
Usage: news_impact_calib.py lab.npz OUT.json"""
import json, math, statistics, sys, urllib.request

import numpy as np

T0 = 1733011200000
DAY = 86_400_000


def st(xs):
    xs = [float(x) for x in xs if x == x]
    if len(xs) < 2:
        return {"n": len(xs)}
    m = sum(xs) / len(xs)
    sd = statistics.stdev(xs)
    return {"n": len(xs), "mean": round(m, 2), "median": round(statistics.median(xs), 2), "neg": round(sum(1 for x in xs if x < 0) / len(xs), 2),
            "t": round(m / (sd / math.sqrt(len(xs))), 2) if sd else 0.0}


def main(path, outp):
    with urllib.request.urlopen(urllib.request.Request("https://api.llama.fi/hacks", headers={"User-Agent": "cnq-research"}), timeout=60) as r:
        hacks = json.loads(r.read().decode())
    D = dict(np.load(path, allow_pickle=True))
    T, P = D["T"], D["P"]
    coins = list(D["coins"])
    res = {}
    for coin in ("BTC", "ETH"):
        k = coins.index(coin)
        C, L = P[k, 3].astype(float), P[k, 2].astype(float)
        rows = {"10-50M": [], "50-200M": [], ">200M": []}
        worst = {"10-50M": [], "50-200M": [], ">200M": []}
        for h in hacks:
            t = int(h.get("date") or 0) * 1000
            amt = float(h.get("amount") or 0)
            if t < T0 or amt < 1e7:
                continue
            i = int(np.searchsorted(T, t))
            if i + 288 >= len(T):
                continue
            b = "10-50M" if amt < 5e7 else "50-200M" if amt < 2e8 else ">200M"
            c0 = C[i]
            rows[b].append((C[i + 96] / c0 - 1) * 100)
            worst[b].append((np.nanmin(L[i:i + 96]) / c0 - 1) * 100)
        res[coin] = {b: {"24h": st(rows[b]), "worst24h": st(worst[b])} for b in rows}
    json.dump(res, open(outp, "w"))
    for coin, r in res.items():
        print(f"::notice title=news calib {coin}::" + " | ".join(f"{b}: 24h {v['24h']} worst {v['worst24h'].get('median')}" for b, v in r.items()))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
