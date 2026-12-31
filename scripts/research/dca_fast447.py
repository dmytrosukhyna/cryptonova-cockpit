"""Backlog 447 (from 444: in BASE the fastest quartile of entry ATR% 1h was the worst — −$0.12/bot, −2.54 ¢/bot-hour, 0.64 % liquidations).
Question: does skipping new DCA bots on the currently fastest coins of the pilot raise sleeve P/L and cut liquidations?
Research / paper only — money is not touched, nothing in the engine changes (cnq code is wrapped here, not edited).

PRE-REGISTERED (written into this file 31.12.2026 ~01:30 UTC, before the first run; nothing changed after seeing results).
Stand = 444 exactly: d3, 20 bots x $50, both sides, isolated x5, trend filter btc_coin_ema200_4h (dca_down442.trend_bars / filt),
  sleeve kill at marked equity <= $600, harness dca_safety_lab.sim (fees 0.05 %, funding 0.01 %/8h, adverse extreme first, layers off).
Speed of a coin at a bar, from CLOSED 1h candles only, compared cross-sectionally among the pilot's coins at the same bar (no look-ahead);
  «fast» = at or above the 75th percentile of that value across the pilot coins at that bar.
VARIANTS (identical to BASE except that a new bot is not opened on a «fast» coin; TP stays 1 %):
  BASE   d3 as is.
  NOR7   speed = trailing 7-day (168 h, min 96) median of the 1h range (high − low) / close  — the backlog wording.
  NOA30  speed = trailing 30-day median of ATR%(14) 1h — the 444 measure.
  NOAE   speed = ATR%(14) 1h at entry (instantaneous) — the 444 quartile table's measure.
Windows: consecutive 3-month sleeves from 2022-12-01 (fresh $1 000 each); H1 2024-12 … 2025-11, H2 2025-12 …, OLD 2022-12 … 2024-11.
GATE per variant — in H1, H2 AND OLD separately (OLD is the period the 444 quartile finding did NOT see, so it is the honest check):
  (1) sum of sleeve P/L >= BASE;  (2) liquidations < BASE;  (3) kills <= BASE.
  3 variants are tried — pass in all three periods → CANDIDATE paper variant on the DCA desk only; the real pilot — owner's yes.
  FAIL -> no change.
Usage: dca_fast447.py lab.npz OUT.json"""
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
VARS = ("BASE", "NOR7", "NOA30", "NOAE")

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
    import pandas as pd
    o, h, l, c1, v = L1._agg(P, 4)
    R7 = np.full((K, n), np.nan)
    for k in range(K):
        with np.errstate(all="ignore"):
            rg = (h[k] - l[k]) / c1[k]
        rg[~np.isfinite(c1[k])] = np.nan
        R7[k] = L1._ffill_closed(pd.Series(rg).rolling(168, min_periods=96).median().to_numpy(), n, 4)

    def fast(X):
        with np.errstate(all="ignore"):
            q75 = np.nanpercentile(X[keep], 75, axis=0)
        F = np.zeros((K, n), bool)
        for j in keep:
            F[j] = np.isfinite(X[j]) & (X[j] >= q75)
        return F
    MASK = {"NOR7": fast(R7), "NOA30": fast(M), "NOAE": fast(A)}
    for kk, F in MASK.items():
        print(f"{kk}: fast share of coin-bars {100 * F[keep].mean():.1f} %", flush=True)
    print(f"features [{time.time() - t0:.0f}s]", flush=True)
    S0 = np.stack([BT.signals(P[j].astype(np.float64), DD.VARIANTS["d3"]) for j in range(K)])
    S0f = D442.filt(S0, TR, bj)
    SIG = {"BASE": (S0f, D442.index(S0f, set(keep)))}
    for kk, F in MASK.items():
        SQ = S0f.copy()
        SQ[F] = 0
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
                                          "atr": atr_at(x["coin"], int(x["t"]))})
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
                g1 = a["pl_sum"] >= b["pl_sum"]
                g2 = a["liq"] < b["liq"]
                g3 = a["kills"] <= b["kills"]
                GT[per][v] = {"ok": bool(g1 and g2 and g3), "pl": bool(g1), "liq": bool(g2), "kills": bool(g3)}
    # BASE quartiles of entry ATR% (pooled over the 2 years)
    xs = [x for x in base_bots if x["per"] != "OLD" and x["atr"] > 0]
    quart = []
    if xs:
        qs = np.percentile([x["atr"] for x in xs], [25, 50, 75])
        for qi in range(4):
            lo = -1 if qi == 0 else qs[qi - 1]
            hi = qs[qi] if qi < 3 else 9
            g = [x for x in xs if lo < x["atr"] <= hi]
            if not g:
                continue
            hh = sum(x["hold_h"] for x in g)
            quart.append({"q": qi + 1, "atr_hi_pct": round(100 * float(hi if qi < 3 else max(x["atr"] for x in g)), 3), "n": len(g),
                          "hold_med_h": round(float(np.median([x["hold_h"] for x in g])), 2),
                          "over24_pct": round(100 * float(np.mean([x["hold_h"] > 24 for x in g])), 2),
                          "usd_mean": round(float(np.mean([x["usd"] for x in g])), 3),
                          "usd_per_bot_h": round(sum(x["usd"] for x in g) / hh, 5) if hh else None,
                          "so2_pct": round(100 * float(np.mean([x["filled"] >= 3 for x in g])), 2),
                          "liq_pct": round(100 * float(np.mean([x["liq"] for x in g])), 2)})
    coin_tab = {}
    for x in xs:
        d = coin_tab.setdefault(x["coin"], {"n": 0, "h": 0.0, "usd": 0.0, "atr": []})
        d["n"] += 1
        d["h"] += x["hold_h"]
        d["usd"] += x["usd"]
        d["atr"].append(x["atr"])
    coin_tab = {k: {"n": d["n"], "hold_mean_h": round(d["h"] / d["n"], 2), "usd_sum": round(d["usd"], 2),
                    "atr_med_pct": round(100 * float(np.median(d["atr"])), 3)} for k, d in sorted(coin_tab.items())}
    passed = [v for v in VARS[1:] if all(GT[p][v]["ok"] for p in ("H1", "H2", "OLD"))]
    verdict = {"pass": passed, "by_period": GT}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=447 verdict::PASS={passed} " + json.dumps(verdict), flush=True)
    for per in ("MAIN", "H1", "H2", "OLD"):
        print(f"::notice title=447 {per}::" + json.dumps(R[per], ensure_ascii=False), flush=True)
    print("::notice title=447 BASE quartiles::" + json.dumps(quart), flush=True)
    print("::notice title=447 BASE coins::" + json.dumps(coin_tab), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "quartiles": quart, "coin_tab": coin_tab,
                   "sleeves": sleeves}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
