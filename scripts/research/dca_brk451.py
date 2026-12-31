"""Backlog 451 (diary 31.12: shorts BTC/BNB/ETH opened as BTC left the 47 650–49 300 box upward, 48 168 → 51 724, all filled safety orders).
Question: are new DCA shorts in the 24 h after BTC breaks a multi-day range UP worse than other shorts — and does «no new shorts
for 24 h after the break» (mirror: no new longs 24 h after a break DOWN) raise the sleeve P/L and cut liquidations?
Research / paper only — money is not touched, nothing in the engine changes.

PRE-REGISTERED (written into this file 31.12.2026 ~13:30 UTC, before the first run; nothing changed after seeing results).
Stand = 444/447 exactly: d3, 20 bots x $50, both sides, isolated x5, trend filter btc_coin_ema200_4h, sleeve kill at marked
  equity <= $600, harness dca_safety_lab.sim (fees 0.05 %, funding 0.01 %/8h, adverse extreme first, layers off).
BREAK UP  at a 4h candle (UTC-aligned, BTC, closed): close > max HIGH of the previous 42 closed 4h candles (7 days).
BREAK DN  mirror: close < min LOW of the previous 42 closed 4h candles.
Window: the 24 h (96 x 15m bars) that start at that 4h candle's close; it is known only after the close (no look-ahead).
VARIANTS (identical to BASE except for the blocked side, all coins of the pilot, TP unchanged):
  BASE  d3 as is.
  NOS24 no NEW shorts in the 24 h after a BREAK UP.
  NOL24 no NEW longs in the 24 h after a BREAK DN.
  BOTH  both blocks.
Diagnostic (BASE, H1+H2): shorts opened inside a BREAK-UP window vs other shorts (and longs inside BREAK-DN vs other longs):
  n, share with >= 2 safety orders, median hold, share > 24 h, liquidation %, mean $ per bot.
Windows: consecutive 3-month sleeves from 2022-12-01 (fresh $1 000 each); H1 2024-12 … 2025-11, H2 2025-12 …, OLD 2022-12 … 2024-11.
GATE per variant — in H1, H2 AND OLD separately: (1) sum of sleeve P/L > BASE;  (2) liquidations < BASE;  (3) kills <= BASE.
  3 variants are tried — pass in all three periods → CANDIDATE paper variant on the DCA desk only; the real pilot — owner's yes.
  FAIL -> no change.
Usage: dca_brk451.py lab.npz OUT.json"""
from __future__ import annotations

import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
from cnq.agents import dca_desk as DD  # noqa: E402
from cnq.execution import okx_dca as OD  # noqa: E402
import dca_safety_lab as L1  # noqa: E402
import dca_backtest as BT  # noqa: E402
import dca_down442 as D442  # noqa: E402

DAY = 86_400_000
BAR = 900_000
HOUR = 3_600_000
DD.VARIANTS["p20"] = dict(DD.VARIANTS["d3"], n=20, budget=50.0, name="pilot now d3 20 × $50")
START, KILL_EQ = 1000.0, 600.0
VARS = ("BASE", "NOS24", "NOL24", "BOTH")

# ── a per-bot take profit, research-only wrapper around the engine's bot (the engine itself is not changed) ──────────────────
_open, _step = DD.open_bot, DD.step_bot
TP_FN = {"fn": None}


def open_bot(cfg, coin, side, px, t):
    b = _open(cfg, coin, side, px, t)
    fn = TP_FN["fn"]
    if fn is not None:
        b["tp_pct"] = fn(coin, t)
    return b


def step_bot(b, cfg, bar, t, ctx=None):
    if "tp_pct" in b:
        cfg = dict(cfg, tp=b["tp_pct"])
    return _step(b, cfg, bar, t, ctx)


DD.open_bot, DD.step_bot = open_bot, step_bot


def atr_pct_1h(P, n):
    """→ (coins × bars) ATR%(14) of the last CLOSED 1h candle at each 15m bar's close, and its trailing 30-day median"""
    import pandas as pd
    o, h, l, c, v = L1._agg(P, 4)
    K = P.shape[0]
    A = np.full((K, n), np.nan)
    M = np.full((K, n), np.nan)
    for k in range(K):
        a = L1._atr(h[k], l[k], c[k]) / c[k]
        a[~np.isfinite(c[k])] = np.nan
        med = pd.Series(a).rolling(720, min_periods=240).median().to_numpy()
        A[k] = L1._ffill_closed(a, n, 4)
        M[k] = L1._ffill_closed(med, n, 4)
    return A, M


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    end_day = time.strftime("%Y-%m-%d", time.gmtime(int(T[-1]) / 1000))
    bj = coins.index("BTC")
    print(f"data {len(coins)} coins, {n} bars, end {end_day}", flush=True)
    f = L1.features(D)
    use = [c for c in OD.COINS if c in coins]
    keep = sorted(coins.index(c) for c in use)
    P = D["P"]
    TR = np.stack([D442.trend_bars(T, P[j, 3, :]) for j in range(K)])
    A, M = atr_pct_1h(P, n)
    o4, h4, l4, c4, v4 = L1._agg(P, 16)
    hb, lb, cb = h4[bj], l4[bj], c4[bj]
    m = len(cb)
    up4 = np.zeros(m, bool)
    dn4 = np.zeros(m, bool)
    for g in range(42, m):
        ph, pl_ = hb[g - 42:g], lb[g - 42:g]
        if not (np.isfinite(cb[g]) and np.isfinite(ph).all() and np.isfinite(pl_).all()):
            continue
        up4[g] = cb[g] > ph.max()
        dn4[g] = cb[g] < pl_.min()
    WU = np.zeros(n, bool)
    WD = np.zeros(n, bool)
    for g in np.nonzero(up4)[0]:
        i = g * 16 + 15  # bar whose close is the 4h close; window = next 96 bars
        WU[i + 1:i + 97] = True
    for g in np.nonzero(dn4)[0]:
        i = g * 16 + 15
        WD[i + 1:i + 97] = True
    WU, WD = WU[:n], WD[:n]
    print(f"breaks up {int(up4.sum())}, down {int(dn4.sum())}; window share up {100 * WU.mean():.1f} %, down {100 * WD.mean():.1f} %", flush=True)
    print(f"features [{time.time() - t0:.0f}s]", flush=True)
    S0 = np.stack([BT.signals(P[j].astype(np.float64), DD.VARIANTS["d3"]) for j in range(K)])
    S0f = D442.filt(S0, TR, bj)
    SIG = {"BASE": (S0f, D442.index(S0f, set(keep)))}
    for kk in ("NOS24", "NOL24", "BOTH"):
        SQ = S0f.copy()
        if kk in ("NOS24", "BOTH"):
            SQ[:, WU] = np.where(SQ[:, WU] < 0, 0, SQ[:, WU])
        if kk in ("NOL24", "BOTH"):
            SQ[:, WD] = np.where(SQ[:, WD] > 0, 0, SQ[:, WD])
        SIG[kk] = (SQ, D442.index(SQ, set(keep)))
    ci = {cc: k for k, cc in enumerate(coins)}

    def atr_at(coin, t):
        i = int(np.searchsorted(T, t - BAR))
        a = A[ci[coin], min(i, n - 1)]
        return float(a) if a == a else 0.0

    c = {k: v[0] for k, v in L1.LAYERS.items()}
    c["S2h"] = 0
    c = dict(c, base="p20", S6="off")
    G = L1.gates(c, f, n, K)
    sleeves, base_bots = [], []
    s_ms = L1.ms("2022-12-01")
    while s_ms + 60 * DAY < int(T[-1]):
        s = L1.day(s_ms)
        i0 = max(100, int(np.searchsorted(T, s_ms)))
        i1 = min(n, int(np.searchsorted(T, s_ms + 91 * DAY)))
        per = "OLD" if s < "2024-12-01" else ("H1" if s < "2025-12-01" else "H2")
        if i1 - i0 >= 1000:
            row = {"start": s, "per": per}
            for name in VARS:
                st, eq, ex = L1.sim(D, f, c, SIG[name], i0, i1, G)
                fin = np.where(np.isfinite(eq))[0]
                dead = np.where(eq[fin] <= KILL_EQ)[0] if len(fin) else []
                kb = int(fin[dead[0]]) if len(dead) else (int(fin[-1]) if len(fin) else 0)
                cut_t = int(T[i0 + kb]) + BAR
                pl = float(eq[kb]) - START
                mine = float(np.nanmin(eq[:kb + 1])) if len(fin) else START
                cl = [x for x in st["closed"] if int(x["closed_t"]) <= cut_t]
                hours = sum((int(x["closed_t"]) - int(x["t"])) / HOUR for x in cl)
                hours += sum(max(0, cut_t - int(b["t"])) / HOUR for b in st["open"])
                hours += sum(max(0, cut_t - int(x["t"])) / HOUR for x in st["closed"] if int(x["closed_t"]) > cut_t)
                tps = [x for x in cl]
                row[name] = {"pl": round(pl, 2), "killed": bool(len(dead)), "min_eq": round(mine, 2), "bots": len(cl),
                             "liq": sum(x["why"] == "ликвидация" for x in cl), "bot_h": round(hours, 1),
                             "usd_per_bot_h": round(pl / hours, 5) if hours > 0 else None,
                             "hold_med_h": round(float(np.median([(int(x["closed_t"]) - int(x["t"])) / HOUR for x in tps])), 2) if tps else None,
                             "over24_pct": round(100 * float(np.mean([(int(x["closed_t"]) - int(x["t"])) > 24 * HOUR for x in tps])), 2) if tps else None}
                if name == "BASE":
                    for x in cl:
                        base_bots.append({"per": per, "coin": x["coin"], "usd": float(x["usd"]), "filled": int(x["filled"]),
                                          "liq": x["why"] == "ликвидация", "hold_h": (int(x["closed_t"]) - int(x["t"])) / HOUR,
                                          "atr": atr_at(x["coin"], int(x["t"])), "side": x["side"],
                                          "wu": bool(WU[min(n - 1, int(np.searchsorted(T, int(x["t"]) - BAR)))]),
                                          "wd": bool(WD[min(n - 1, int(np.searchsorted(T, int(x["t"]) - BAR)))])})
            sleeves.append(row)
            print(f"{s} {per} " + " | ".join(f"{v} {json.dumps(row[v])}" for v in VARS) + f" [{time.time() - t0:.0f}s]", flush=True)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        s_ms = L1.ms(f"{y:04d}-{m:02d}-01")

    R, GT = {}, {}
    for per in ("H1", "H2", "OLD", "MAIN"):
        rows = [r for r in sleeves if (r["per"] == per or (per == "MAIN" and r["per"] != "OLD"))]
        agg = {}
        for v in VARS:
            pl = sum(r[v]["pl"] for r in rows)
            bh = sum(r[v]["bot_h"] for r in rows)
            agg[v] = {"sleeves": len(rows), "pl_sum": round(pl, 2), "kills": sum(r[v]["killed"] for r in rows),
                      "min_eq": round(min((r[v]["min_eq"] for r in rows), default=START), 2), "bots": sum(r[v]["bots"] for r in rows),
                      "liq": sum(r[v]["liq"] for r in rows), "bot_h": round(bh, 1), "usd_per_bot_h": round(pl / bh, 5) if bh else None}
        R[per] = {"agg": agg}
        if per in ("H1", "H2", "OLD"):
            b = agg["BASE"]
            GT[per] = {}
            for v in VARS[1:]:
                a = agg[v]
                g1 = a["pl_sum"] > b["pl_sum"]
                g2 = a["liq"] < b["liq"]
                g3 = a["kills"] <= b["kills"]
                GT[per][v] = {"ok": bool(g1 and g2 and g3), "pl": bool(g1), "liq": bool(g2), "kills": bool(g3)}
    xs = [x for x in base_bots if x["per"] != "OLD"]

    def grp(g):
        if not g:
            return {"n": 0}
        return {"n": len(g), "so2_pct": round(100 * float(np.mean([x["filled"] >= 3 for x in g])), 2),
                "hold_med_h": round(float(np.median([x["hold_h"] for x in g])), 2),
                "over24_pct": round(100 * float(np.mean([x["hold_h"] > 24 for x in g])), 2),
                "liq_pct": round(100 * float(np.mean([x["liq"] for x in g])), 2),
                "usd_mean": round(float(np.mean([x["usd"] for x in g])), 3)}
    diag = {"short_in_up": grp([x for x in xs if x["side"] == "S" and x["wu"]]),
            "short_other": grp([x for x in xs if x["side"] == "S" and not x["wu"]]),
            "long_in_dn": grp([x for x in xs if x["side"] == "L" and x["wd"]]),
            "long_other": grp([x for x in xs if x["side"] == "L" and not x["wd"]])}
    xo = [x for x in base_bots if x["per"] == "OLD"]
    diag_old = {"short_in_up": grp([x for x in xo if x["side"] == "S" and x["wu"]]),
                "short_other": grp([x for x in xo if x["side"] == "S" and not x["wu"]])}
    passed = [v for v in VARS[1:] if all(GT[p][v]["ok"] for p in ("H1", "H2", "OLD"))]
    verdict = {"pass": passed, "by_period": GT}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=451 verdict::PASS={passed} " + json.dumps(verdict), flush=True)
    for per in ("MAIN", "H1", "H2", "OLD"):
        print(f"::notice title=451 {per}::" + json.dumps(R[per], ensure_ascii=False), flush=True)
    print("::notice title=451 diag H1+H2::" + json.dumps(diag), flush=True)
    print("::notice title=451 diag OLD::" + json.dumps(diag_old), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "diag": diag, "diag_old": diag_old,
                   "sleeves": sleeves}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
