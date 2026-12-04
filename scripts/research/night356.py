"""Backlog 356 (from the journal 04.12): in a BTC «downtrend» (closed 4h EMA20 < EMA50), is a long held through Asia
(22:00 → 08:00 UTC, the 00:00 Kyiv entry) worse than a long held through the US session (14:00 → 24:00 UTC)?
Research only; nothing here trades.

PRE-REGISTERED (written before the first run; nothing changed after seeing results):
Data: the safety lab archive lab.npz (Binance USDT-M 15m). Window: the last 2 years, 2024-12-01 → the end; halves H1 (→ 2025-12-01), H2.
Coins: BTC, ETH, SOL. Regime: the last CLOSED BTC 4h bar before the entry has EMA20 < EMA50 (closes; EMA seeded on the full archive).
Trades per UTC day d: NIGHT = open of the 22:00 bar of d → open of the 08:00 bar of d+1; US = open of the 14:00 bar of d → open of 00:00
  of d+1. Each 10 h. Cost 0.10 % round trip (taker 0.05 % × 2) subtracted from both.
Verdict «delay night entries to Europe» = pooled BTC+ETH+SOL mean(NIGHT) − mean(US) ≤ −0.30 % with Welch t ≤ −2, AND the same sign in
  H1 and H2. Anything else = no rule. One test, no search. Also reported per coin and for the non-downtrend days (a check).
Usage: night356.py lab.npz OUT.json"""
from __future__ import annotations

import json
import math
import sys

import numpy as np

M15, HOUR, DAY = 900_000, 3_600_000, 86_400_000
START, MID = 1733011200000, 1764547200000          # 2024-12-01, 2025-12-01 UTC
COST = 0.0010


def ema(x, n):
    a, out, e = 2 / (n + 1), np.empty_like(x), x[0]
    for i, v in enumerate(x):
        e = v if i == 0 else a * v + (1 - a) * e
        out[i] = e
    return out


def welch(a, b):
    a, b = np.asarray(a), np.asarray(b)
    if len(a) < 3 or len(b) < 3:
        return None
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return (a.mean() - b.mean()) / se if se else None


def main(src, out):
    D = dict(np.load(src, allow_pickle=True))
    T = D["T"].astype(np.int64)
    coins = list(D["coins"])
    P = D["P"].astype(np.float64)
    idx = {int(t): i for i, t in enumerate(T)}
    b = coins.index("BTC")
    # BTC closed 4h bars
    c15 = P[b, 3]
    t4 = sorted({int(t) // (4 * HOUR) * 4 * HOUR for t in T})
    close4, tt4 = [], []
    for s in t4:
        j = idx.get(s + 4 * HOUR - M15)
        if j is not None and not np.isnan(c15[j]):
            close4.append(c15[j]); tt4.append(s + 4 * HOUR)    # available at this close time
    close4, tt4 = np.array(close4), np.array(tt4)
    down = ema(close4, 20) < ema(close4, 50)

    def regime(t):
        k = np.searchsorted(tt4, t, side="right") - 1
        return bool(down[k]) if k >= 50 else None

    def opx(ci, t):
        j = idx.get(t)
        return None if j is None else P[ci, 0, j]

    res = {}
    day0 = START // DAY * DAY
    for name in ("BTC", "ETH", "SOL"):
        ci = coins.index(name)
        rows = []
        for d in range(day0, int(T[-1]) - DAY, DAY):
            for kind, a, z in (("NIGHT", d + 22 * HOUR, d + DAY + 8 * HOUR), ("US", d + 14 * HOUR, d + DAY)):
                pa, pz = opx(ci, a), opx(ci, z)
                rg = regime(a)
                if pa is None or pz is None or np.isnan(pa) or np.isnan(pz) or rg is None:
                    continue
                rows.append((kind, rg, "H1" if a < MID else "H2", pz / pa - 1 - COST))
        res[name] = rows

    def stat(sel):
        n_ = [r[3] for r in sel if r[0] == "NIGHT"]
        u_ = [r[3] for r in sel if r[0] == "US"]
        t = welch(n_, u_)
        return {"n_night": len(n_), "n_us": len(u_), "night_mean_pct": round(100 * float(np.mean(n_)), 3) if n_ else None,
                "us_mean_pct": round(100 * float(np.mean(u_)), 3) if u_ else None,
                "diff_pct": round(100 * (float(np.mean(n_)) - float(np.mean(u_))), 3) if n_ and u_ else None,
                "t": round(t, 2) if t is not None else None}

    allrows = [r for v in res.values() for r in v]
    rep = {"pooled_down": stat([r for r in allrows if r[1]]),
           "pooled_down_H1": stat([r for r in allrows if r[1] and r[2] == "H1"]),
           "pooled_down_H2": stat([r for r in allrows if r[1] and r[2] == "H2"]),
           "pooled_up_check": stat([r for r in allrows if not r[1]]),
           "per_coin_down": {k: stat([r for r in v if r[1]]) for k, v in res.items()},
           "data_end": int(T[-1])}
    p, h1, h2 = rep["pooled_down"], rep["pooled_down_H1"], rep["pooled_down_H2"]
    rep["verdict"] = ("delay night entries" if p["diff_pct"] is not None and p["diff_pct"] <= -0.30 and (p["t"] or 0) <= -2
                      and (h1["diff_pct"] or 0) < 0 and (h2["diff_pct"] or 0) < 0 else "no rule")
    json.dump(rep, open(out, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(rep, ensure_ascii=False))
    print(f"::notice title=night356::{rep['verdict']} pooled {p} H1 {h1['diff_pct']} H2 {h2['diff_pct']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
