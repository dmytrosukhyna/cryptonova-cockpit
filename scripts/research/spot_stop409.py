"""Backlog 409 (diary 19.12): a core spot buy of BTC / ETH / SOL placed just above the fixed spot_protect stop — is it sold on the first
pullback? (19.12: SOL bought ~1 % over the 59.40 stop, 3 rounds in one night.) Research / paper only — money is not touched.

PRE-REGISTERED (written into this file 19.12.2026 ~13:25 UTC, before the first run; nothing changed after seeing results):
Data: lab.npz (research-loop-data, Binance USDT-M 15m, o h l c v). Coins BTC, ETH, SOL. MAIN = entries with the bar close in the last
  730 days of the file; H1 = the first 365 days of MAIN, H2 = the last 365. Older bars only warm the stop level up.
A round: buy at the close of bar i (fee 0.10 %), a fixed stop S below. Exit at the first bar j in (i, i + 96] (24 h) with low ≤ S, at
  min(S, open_j) (a gap opens below the trigger), fee 0.10 % → «вынос»; otherwise sold at the close of bar i + 96 (mark, fee 0.10 %).
  Result = exit / entry · 0.999² − 1. The alternative «не покупать» = 0 (money stays in USDT — owner 03.12: no automatic buyback).
  One round at a time per coin and bucket: the next entry not before the bar after the exit.
Distance buckets d = close_i / S − 1: B01 = (0, 1 %], B13 = (1, 3 %], B35 = (3, 5 %].
Stop models:
  SW (the realistic one, as the owner places them — «под минимум последних дней»): S = the lowest low of the previous 7 days
    (bars i − 672 … i − 1) · (1 − 0.005); every 15m close whose d falls in a bucket is an entry (subject to one-round-at-a-time).
  RW (volatility baseline): an entry at every 00:00 UTC close, S = close / (1 + d) with d = 0.5 % / 2 % / 4 % for B01 / B13 / B35.
Gate (pre-registered in the backlog): if for B01 (SW model, BTC+ETH+SOL pooled) the «вынос» share ≥ 50 % AND the mean result < 0 —
  in BOTH H1 and H2 — then PASS: propose to the owner the rule «не докупать ядро ближе 3 % к стопу» (or move the level); money only with
  his «да». Otherwise «не прошло». Reported next to it: B13 / B35, per coin, t-stat of the mean, the RW baseline, and a 7-day horizon
  (672 bars, same stop) — description only.
Smoke note (before the first REAL run): on a synthetic random walk (0.4 %/15m) B01 already gives «вынос» ≈ 87 % and mean −0.18 % (the
  gate passes on noise: fees + a tight stop). So a PASS says «a buy this close to the stop is a near-certain small loss by volatility»;
  whether a 7-day low acts as SUPPORT (SW better than RW) is read from SW vs RW at the same bucket — description, not a gate.
Usage: spot_stop409.py lab.npz OUT.json"""
from __future__ import annotations

import json
import math
import sys

import numpy as np

DAY = 86_400_000
FEE = 0.001
H24, H7D, LOOK = 96, 672, 672
BUCKETS = {"B01": (0.0, 0.01, 0.005), "B13": (0.01, 0.03, 0.02), "B35": (0.03, 0.05, 0.04)}
COINS = ("BTC", "ETH", "SOL")


def roll_min_prev(lo: np.ndarray, w: int) -> np.ndarray:
    """min of lo[i-w .. i-1]; nan where fewer than w bars"""
    n = len(lo)
    out = np.full(n, np.nan)
    from collections import deque
    dq: deque = deque()
    for i in range(n):
        # window for out[i] is [i-w, i-1]
        if i >= 1:
            k = i - 1
            v = lo[k]
            if v == v:
                while dq and lo[dq[-1]] >= v:
                    dq.pop()
                dq.append(k)
        while dq and dq[0] < i - w:
            dq.popleft()
        if i >= w and dq:
            out[i] = lo[dq[0]]
    return out


def round_at(o, h, l, c, i, S, hor):
    n = len(c)
    end = min(i + hor, n - 1)
    if end <= i:
        return None
    e = c[i]
    for j in range(i + 1, end + 1):
        if l[j] <= S:
            x = min(S, o[j]) if o[j] == o[j] else S
            return j, x / e * (1 - FEE) ** 2 - 1, True
    if i + hor > n - 1:
        return None
    k = end
    while k > i and c[k] != c[k]:   # a data gap at the mark bar → the last valid close (fix after run 1: nan in H2)
        k -= 1
    if k == i:
        return None
    return end, c[k] / e * (1 - FEE) ** 2 - 1, False


def stats(rows):
    if not rows:
        return {"n": 0}
    r = np.array([x["r"] for x in rows]) * 100
    so = np.array([x["so"] for x in rows])
    sd = float(r.std(ddof=1)) if len(r) > 1 else 0.0
    return {"n": len(r), "stopout_pct": round(100 * float(so.mean()), 1), "mean_pct": round(float(r.mean()), 3),
            "median_pct": round(float(np.median(r)), 3), "t": round(float(r.mean()) / (sd / math.sqrt(len(r))), 2) if sd > 0 else None,
            "win_pct": round(100 * float((r > 0).mean()), 1)}


def main(path, out):
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"].astype(np.int64)
    coins = list(D["coins"])
    t_end = int(T[-1])
    m0, mid = t_end - 730 * DAY, t_end - 365 * DAY
    rows = []
    for coin in COINS:
        if coin not in coins:
            continue
        k = coins.index(coin)
        P = D["P"][k].astype(np.float64)
        o, h, l, c = P[0], P[1], P[2], P[3]
        smin = roll_min_prev(l, LOOK)
        i_main = int(np.searchsorted(T, m0))
        for hor, hname in ((H24, "24h"), (H7D, "7d")):
            # SW model
            for b, (lo_, hi_, _) in BUCKETS.items():
                i = max(i_main, LOOK)
                n = len(c)
                while i < n:
                    if c[i] != c[i] or smin[i] != smin[i]:
                        i += 1
                        continue
                    S = smin[i] * (1 - 0.005)
                    d = c[i] / S - 1
                    if lo_ < d <= hi_:
                        r = round_at(o, h, l, c, i, S, hor)
                        if r is None:
                            break
                        j, ret, so = r
                        rows.append({"m": "SW", "coin": coin, "b": b, "hor": hname, "half": "H1" if T[i] < mid else "H2", "r": ret, "so": so})
                        i = j + 1
                    else:
                        i += 1
            # RW model: daily 00:00 UTC entries
            for i in range(i_main, len(c)):
                if T[i] % DAY != DAY - 900_000:   # bar opening 23:45 closes at 00:00
                    continue
                if c[i] != c[i]:
                    continue
                for b, (_, _, dmid) in BUCKETS.items():
                    S = c[i] / (1 + dmid)
                    r = round_at(o, h, l, c, i, S, hor)
                    if r is None:
                        continue
                    j, ret, so = r
                    rows.append({"m": "RW", "coin": coin, "b": b, "hor": hname, "half": "H1" if T[i] < mid else "H2", "r": ret, "so": so})
    S_ = {}
    for m in ("SW", "RW"):
        for hor in ("24h", "7d"):
            for b in BUCKETS:
                for half in ("MAIN", "H1", "H2"):
                    for coin in ("ALL",) + COINS:
                        xs = [x for x in rows if x["m"] == m and x["hor"] == hor and x["b"] == b
                              and (half == "MAIN" or x["half"] == half) and (coin == "ALL" or x["coin"] == coin)]
                        S_[f"{m}:{hor}:{b}:{half}:{coin}"] = stats(xs)
    g = {h_: S_[f"SW:24h:B01:{h_}:ALL"] for h_ in ("H1", "H2")}
    passed = all(v.get("n", 0) > 0 and v["stopout_pct"] >= 50 and v["mean_pct"] < 0 for v in g.values())
    res = {"study": "409 spot stop near the core buy", "t_end": t_end, "main_from": m0, "h2_from": mid,
           "gate": {"B01_SW_24h_ALL": g, "pass": passed}, "stats": S_}
    json.dump(res, open(out, "w"), ensure_ascii=False, indent=1)
    print(f"::notice title=409 gate::{'PASS' if passed else 'не прошло'} H1 {g['H1']} H2 {g['H2']}")
    for hor in ("24h", "7d"):
        for b in BUCKETS:
            a, r_ = S_[f"SW:{hor}:{b}:MAIN:ALL"], S_[f"RW:{hor}:{b}:MAIN:ALL"]
            h1, h2 = S_[f"SW:{hor}:{b}:H1:ALL"], S_[f"SW:{hor}:{b}:H2:ALL"]
            pc = " ".join(f"{cn} n{S_[f'SW:{hor}:{b}:MAIN:{cn}'].get('n')} so{S_[f'SW:{hor}:{b}:MAIN:{cn}'].get('stopout_pct')} m{S_[f'SW:{hor}:{b}:MAIN:{cn}'].get('mean_pct')}" for cn in COINS)
            print(f"::notice title=409 {hor} {b}::SW n{a.get('n')} so{a.get('stopout_pct')}% m{a.get('mean_pct')} t{a.get('t')} | "
                  f"H1 so{h1.get('stopout_pct')} m{h1.get('mean_pct')} H2 so{h2.get('stopout_pct')} m{h2.get('mean_pct')} | "
                  f"RW n{r_.get('n')} so{r_.get('stopout_pct')}% m{r_.get('mean_pct')} | {pc}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
