"""Backlog 355 (from the journal 04.12): in a BTC «downtrend», after a BTC 4h close above a level, is the same long worse on
ETH / SOL than on BTC? On 04.12 the joint BTC/ETH/SOL entry lost −1R on ETH and −0.2R on SOL. Research only; nothing trades.

PRE-REGISTERED (written before the first run; nothing changed after seeing results):
Data: the safety lab archive lab.npz (Binance USDT-M 15m, P = coins × [o,h,l,c,v] × n). Window: triggers 2024-12-01 → end − 72 h;
  halves H1 (→ 2025-12-01), H2.
Regime: BTC 4h closes (UTC 0/4/8…), EMA20 < EMA50 on the trigger bar itself (EMA seeded on the full archive).
Trigger («4h close above the level»): BTC 4h bar k closes above the highest high of the 6 bars before it (the 24 h high).
  One trigger at a time: a new one only after all three trades of the previous trigger are closed.
Trades: BTC, ETH and SOL long at the open of the first 15m bar after the trigger close (same moment for all three).
  Stop = the coin's low of the trigger 4h bar − 0.2 × ATR(1h, 14) (mean true range of the last 14 closed 1h bars).
  Half off at +1R, then the stop goes to entry and the rest trails 1.5 × ATR(1h) under the highest high since entry.
  Time exit after 72 h at the close. Intrabar order is conservative: the stop is checked before the target; a gap through the
  stop exits at the bar open. Cost 0.10 % of entry per round trip, in R.
Verdict «in a downtrend such longs BTC only» = paired mean over triggers of (mean(R_ETH, R_SOL) − R_BTC) ≤ −0.20R with n ≥ 50
  triggers, paired t ≤ −2, and the same sign in H1 and H2. Anything else = no rule. One test, no search.
Reported only (not deciding): per coin, the same setup outside the downtrend, and a 12-bar (48 h) high trigger.
Usage: reclaim355.py lab.npz OUT.json"""
from __future__ import annotations

import json
import math
import sys

import numpy as np

M15, HOUR = 900_000, 3_600_000
H4 = 4 * HOUR
START, MID = 1733011200000, 1764547200000          # 2024-12-01, 2025-12-01 UTC
COST = 0.0010
COINS = ("BTC", "ETH", "SOL")


def ema(x, n):
    a, out, e = 2 / (n + 1), np.empty_like(x), x[0]
    for i, v in enumerate(x):
        e = v if i == 0 else a * v + (1 - a) * e
        out[i] = e
    return out


def bars(T, p, span):
    """Aggregate 15m rows of one coin into complete UTC bars of `span` ms: start, o, h, l, c."""
    out = {}
    per = span // M15
    for j, t in enumerate(T):
        s = int(t) // span * span
        out.setdefault(s, []).append(j)
    rows = []
    for s in sorted(out):
        js = out[s]
        if len(js) != per:
            continue
        o, h, l, c = p[0, js[0]], p[1, js].max(), p[2, js].min(), p[3, js[-1]]
        if np.isnan([o, h, l, c]).any():
            continue
        rows.append((s, o, h, l, c))
    return np.array(rows, dtype=np.float64)


def atr_at(h1, t, n=14):
    k = np.searchsorted(h1[:, 0], t - HOUR, side="right")          # bars whose close ≤ t
    if k < n + 1:
        return None
    seg = h1[k - n - 1:k]
    tr = np.maximum(seg[1:, 2] - seg[1:, 3], np.maximum(abs(seg[1:, 2] - seg[:-1, 4]), abs(seg[1:, 3] - seg[:-1, 4])))
    return float(tr.mean())


def trade(T, p, idx, t0, low4, atr):
    j = idx.get(t0)
    if j is None or atr is None:
        return None
    e = float(p[0, j])
    stop = low4 - 0.2 * atr
    R = e - stop
    if not (R > 0) or np.isnan(e):
        return None
    left, pnl, half, hi = 1.0, 0.0, False, e
    end = t0 + 72 * HOUR
    jj = j
    while jj < len(T) and T[jj] < end:
        o, h, l, c = (float(v) for v in p[:4, jj])
        if np.isnan(c):
            jj += 1
            continue
        if l <= stop:
            px = min(o, stop)
            pnl += left * (px - e)
            return {"R": pnl / R - COST * e / R, "exit": int(T[jj]) + M15, "stop_pct": 100 * R / e}
        if not half and h >= e + R:
            pnl += 0.5 * R
            left, half = 0.5, True
            stop = max(stop, e)
        hi = max(hi, h)
        if half:
            stop = max(stop, hi - 1.5 * atr)
        jj += 1
    c = float(p[3, jj - 1])
    pnl += left * (c - e)
    return {"R": pnl / R - COST * e / R, "exit": int(T[jj - 1]) + M15, "stop_pct": 100 * R / e}


def paired_t(d):
    d = np.asarray(d)
    if len(d) < 3:
        return None
    s = d.std(ddof=1)
    return float(d.mean() / (s / math.sqrt(len(d)))) if s else None


def run(T, P, coins, idx, h4, h1s, down, look, want_down):
    rows, busy = [], 0
    bt = h4["BTC"]
    for k in range(60, len(bt)):
        s, o, h, l, c = bt[k]
        tc = int(s) + H4
        if tc < START or tc > int(T[-1]) - 72 * HOUR or tc < busy:
            continue
        if bool(down[k]) != want_down:
            continue
        if not c > bt[k - look:k, 2].max():
            continue
        res = {}
        for name in COINS:
            ci = coins.index(name)
            a4 = h4[name]
            kk = np.searchsorted(a4[:, 0], s)
            if kk >= len(a4) or a4[kk, 0] != s:
                break
            r = trade(T, P[ci], idx, tc, float(a4[kk, 3]), atr_at(h1s[name], tc))
            if r is None:
                break
            res[name] = r
        if len(res) != 3:
            continue
        busy = max(r["exit"] for r in res.values())
        rows.append({"t": tc, "half": "H1" if tc < MID else "H2", **{n: round(res[n]["R"], 4) for n in COINS},
                     "stop_pct": {n: round(res[n]["stop_pct"], 2) for n in COINS}})
    return rows


def stat(rows):
    if not rows:
        return {"n": 0}
    b = np.array([r["BTC"] for r in rows])
    e = np.array([r["ETH"] for r in rows])
    s = np.array([r["SOL"] for r in rows])
    d = (e + s) / 2 - b
    t = paired_t(d)
    return {"n": len(rows), "BTC_R": round(float(b.mean()), 3), "ETH_R": round(float(e.mean()), 3), "SOL_R": round(float(s.mean()), 3),
            "diff_R": round(float(d.mean()), 3), "t": round(t, 2) if t is not None else None,
            "ETH_minus_BTC": round(float((e - b).mean()), 3), "SOL_minus_BTC": round(float((s - b).mean()), 3),
            "win_BTC": round(float((b > 0).mean()), 2), "win_ETH": round(float((e > 0).mean()), 2), "win_SOL": round(float((s > 0).mean()), 2)}


def main(src, out):
    D = dict(np.load(src, allow_pickle=True))
    T = D["T"].astype(np.int64)
    coins = list(D["coins"])
    P = D["P"].astype(np.float64)
    idx = {int(t): i for i, t in enumerate(T)}
    h4 = {n: bars(T, P[coins.index(n)], H4) for n in COINS}
    h1s = {n: bars(T, P[coins.index(n)], HOUR) for n in COINS}
    down = ema(h4["BTC"][:, 4], 20) < ema(h4["BTC"][:, 4], 50)
    main_rows = run(T, P, coins, idx, h4, h1s, down, 6, True)
    rep = {"main_down_24h": stat(main_rows),
           "main_H1": stat([r for r in main_rows if r["half"] == "H1"]),
           "main_H2": stat([r for r in main_rows if r["half"] == "H2"]),
           "check_not_down_24h": stat(run(T, P, coins, idx, h4, h1s, down, 6, False)),
           "check_down_48h": stat(run(T, P, coins, idx, h4, h1s, down, 12, True)),
           "median_stop_pct": {n: round(float(np.median([r["stop_pct"][n] for r in main_rows])), 2) for n in COINS} if main_rows else None,
           "trades": main_rows, "data_end": int(T[-1])}
    m, h1, h2 = rep["main_down_24h"], rep["main_H1"], rep["main_H2"]
    rep["verdict"] = ("downtrend reclaim longs: BTC only" if m["n"] >= 50 and m["diff_R"] <= -0.20 and (m["t"] or 0) <= -2
                      and h1.get("diff_R", 0) < 0 and h2.get("diff_R", 0) < 0 else "no rule")
    json.dump(rep, open(out, "w"), ensure_ascii=False, indent=1)
    short = {k: v for k, v in rep.items() if k != "trades"}
    print(json.dumps(short, ensure_ascii=False))
    print(f"::notice title=reclaim355::{rep['verdict']} main {m} H1 {h1.get('diff_R')} H2 {h2.get('diff_R')}")
    print(f"::notice title=reclaim355 checks::notdown {rep['check_not_down_24h']} | down48h {rep['check_down_48h']} | stops {rep['median_stop_pct']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
