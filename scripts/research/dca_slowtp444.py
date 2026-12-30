"""Backlog 444 (diary 30.12: the real pilot's TRX short has been open ~35 h waiting for its take — TRX moves ~0.2 % an hour,
the take of the pilot's rules d3 is 1 % from the average, so a slow coin ties a $50 slot up for a day or more).
Question: do bots on slow coins (low hourly range at entry) earn less per bot-hour, and would a take scaled to the coin's own
hourly range, or skipping the slowest coins, make the sleeve more money?
Research / paper only — money is not touched, nothing in the engine changes.

PRE-REGISTERED (written into this file 30.12.2026 ~14:25 UTC, before the first run; nothing changed after seeing results).
Pilot as it trades now: rules d3 (DD.VARIANTS d3: TP 1 %, 7 SOs 2 % x1.3), 20 bots x $50, both sides, isolated x5,
  trend filter btc_coin_ema200_4h (same code as backlog 442, trend_bars/filt imported from dca_down442.py),
  sleeve kill at marked equity <= $600. Harness = dca_safety_lab.sim (fees 0.05 %, funding 0.01 %/8h, adverse extreme first),
  same as 430/432/435/441/442. Coins = okx_dca.COINS present in the data.
Speed of a coin at a 15m bar i: R1h[i] = (max high − min low of bars i-3..i) / close[i] (a rolling one-hour range);
  SPEED[i] = median of R1h over the 672 bars (7 days) BEFORE bar i (past only; < 300 finite values -> nan).
  Quartile at entry: rank of the coin's SPEED among the pilot coins with a finite SPEED on that bar; Q1 = slowest 25 %.
Variants (signals identical, only the take or the coin list differ):
  BASE  : d3 as is (TP 1 %).
  K10   : TP of a new bot = clip(1.0 × SPEED, 0.3 %, 1.0 %), fixed at the bot's open (as the real engine stores tp_pct on the bot).
  K15   : TP = clip(1.5 × SPEED, 0.3 %, 1.0 %).
  NOQ1  : TP 1 %, but no new bot on a coin in Q1 at that bar (nan SPEED -> allowed).
Windows: consecutive 3-month sleeves from 2024-12-01 (fresh $1 000 each), H1 < 2025-12-01, H2 later; OLD 2022-12 … 2024-11 described only.
Descriptive (BASE bots, by quartile at entry): n, median hours to close, share > 24 h, $ per bot, $ per bot-hour, share >= 2 SOs, liquidations.
GATE for each variant, in H1 and in H2 separately (a variant passes only if all hold in both halves):
  (1) sum of sleeve P/L >= BASE;  (2) $ per bot-hour (sum $ of closed bots / sum of their open hours) > BASE;
  (3) liquidations <= BASE and the lowest sleeve min-equity >= BASE's lowest − $50.
  PASS -> only a CANDIDATE paper variant on the DCA desk, tested forward; the real pilot — owner's yes only.  FAIL -> no change.
Usage: dca_slowtp444.py lab.npz OUT.json"""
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
from dca_down442 import trend_bars, filt, index, BAR, DAY, START, KILL_EQ  # noqa: E402

DD.VARIANTS["p20"] = dict(DD.VARIANTS["d3"], n=20, budget=50.0, name="pilot now d3 20 × $50")
VARS = ("BASE", "K10", "K15", "NOQ1")

_open, _step = DD.open_bot, DD.step_bot
CUR = {"tpf": None}          # callable (coin, t) -> tp or None for the running variant


def open_bot(cfg, coin, side, px, t):
    b = _open(cfg, coin, side, px, t)
    if CUR["tpf"] is not None:
        tp = CUR["tpf"](coin, t)
        if tp is not None:
            b["tp_pct"] = tp
    return b


def step_bot(b, cfg, bar, t, ctx=None):
    if "tp_pct" in b:
        cfg = dict(cfg, tp=b["tp_pct"])
    return _step(b, cfg, bar, t, ctx)


DD.open_bot, DD.step_bot = open_bot, step_bot


def speed(P):
    import pandas as pd
    K = P.shape[0]
    out = np.full((K, P.shape[2]), np.nan)
    for k in range(K):
        h = pd.Series(P[k, 1].astype(np.float64)).rolling(4).max()
        lo = pd.Series(P[k, 2].astype(np.float64)).rolling(4).min()
        r = (h - lo) / pd.Series(P[k, 3].astype(np.float64))
        out[k] = r.rolling(672, min_periods=300).median().shift(1).to_numpy()
    return out


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    end_day = time.strftime("%Y-%m-%d", time.gmtime(int(T[-1]) / 1000))
    bj = coins.index("BTC")
    f = L1.features(D)
    use = [c for c in OD.COINS if c in coins]
    keep = {coins.index(c) for c in use}
    P = D["P"]
    SP = speed(P)
    kk = sorted(keep)
    sub = SP[kk]
    # quartile per (coin, bar): 1 = slowest 25 % among pilot coins with a finite speed
    rank = np.full((K, n), np.nan)
    fin = np.isfinite(sub)
    cnt = fin.sum(0)
    order = np.where(fin, sub, np.inf).argsort(0).argsort(0)
    for a, j in enumerate(kk):
        rr = np.where(fin[a] & (cnt >= 4), order[a] / np.maximum(cnt, 1), np.nan)
        rank[j] = np.floor(rr * 4) + 1
    print(f"data {len(coins)} coins, {n} bars, end {end_day}; speed median "
          + json.dumps({c: round(100 * float(np.nanmedian(SP[coins.index(c)])), 3) for c in use}) + f" [{time.time() - t0:.0f}s]", flush=True)
    TR = np.stack([trend_bars(T, P[j, 3, :]) for j in range(K)])
    S0 = np.stack([BT.signals(P[j].astype(np.float64), DD.VARIANTS["d3"]) for j in range(K)])
    S0f = filt(S0, TR, bj)
    SQ = S0f.copy()
    SQ[rank == 1] = 0
    ci = {c: k for k, c in enumerate(coins)}

    def bi(t):
        return int(np.searchsorted(T, int(t) - BAR))

    def tpk(kf):
        def g(coin, t):
            s = SP[ci[coin], bi(t)]
            return None if not np.isfinite(s) else float(min(max(kf * s, 0.003), 0.01))
        return g
    spec = {"BASE": (S0f, None), "K10": (S0f, tpk(1.0)), "K15": (S0f, tpk(1.5)), "NOQ1": (SQ, None)}
    sigs = {k: ((v[0], index(v[0], keep)), v[1]) for k, v in spec.items()}
    c = {k: v[0] for k, v in L1.LAYERS.items()}
    c["S2h"] = 0
    c = dict(c, base="p20", S6="off")
    G = L1.gates(c, f, n, K)
    sleeves, bots_all = [], []
    s_ms = L1.ms("2022-12-01")
    while s_ms + 60 * DAY < int(T[-1]):
        s = L1.day(s_ms)
        i0 = max(100, int(np.searchsorted(T, s_ms)))
        i1 = min(n, int(np.searchsorted(T, s_ms + 91 * DAY)))
        per = "OLD" if s < "2024-12-01" else ("H1" if s < "2025-12-01" else "H2")
        if i1 - i0 >= 1000:
            row = {"start": s, "per": per}
            for name, (sg, tpf) in sigs.items():
                CUR["tpf"] = tpf
                st, eq, ex = L1.sim(D, f, c, sg, i0, i1, G)
                CUR["tpf"] = None
                fn = np.where(np.isfinite(eq))[0]
                dead = np.where(eq[fn] <= KILL_EQ)[0] if len(fn) else []
                kb = int(fn[dead[0]]) if len(dead) else (int(fn[-1]) if len(fn) else 0)
                cut_t = int(T[i0 + kb]) + BAR
                cl = [x for x in st["closed"] if int(x["closed_t"]) <= cut_t]
                hrs = sum((int(x["closed_t"]) - int(x["t"])) / 3.6e6 for x in cl)
                usd = sum(float(x["usd"]) for x in cl)
                row[name] = {"pl": round(float(eq[kb]) - START, 2), "killed": bool(len(dead)),
                             "min_eq": round(float(np.nanmin(eq[:kb + 1])) if len(fn) else START, 2),
                             "bots": len(cl), "usd": round(usd, 2), "bot_h": round(hrs, 1),
                             "liq": sum(x["why"] == "ликвидация" for x in cl), "open_end": len(st["open"])}
                if name == "BASE":
                    for x in cl:
                        i = bi(x["t"])
                        q = rank[ci[x["coin"]], i]
                        bots_all.append({"per": per, "coin": x["coin"], "q": int(q) if np.isfinite(q) else 0, "usd": float(x["usd"]),
                                         "h": (int(x["closed_t"]) - int(x["t"])) / 3.6e6, "filled": int(x["filled"]),
                                         "liq": x["why"] == "ликвидация"})
            sleeves.append(row)
            print(f"{s} {per} " + " | ".join(f"{v} {json.dumps(row[v])}" for v in VARS) + f" [{time.time() - t0:.0f}s]", flush=True)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        s_ms = L1.ms(f"{y:04d}-{m:02d}-01")

    def qsum(xs):
        if not xs:
            return {"n": 0}
        N = len(xs)
        H = sum(x["h"] for x in xs)
        return {"n": N, "hold_med_h": round(float(np.median([x["h"] for x in xs])), 2),
                "over24_pct": round(100 * sum(x["h"] > 24 for x in xs) / N, 1),
                "usd_mean": round(float(np.mean([x["usd"] for x in xs])), 3),
                "usd_per_bot_h": round(sum(x["usd"] for x in xs) / H, 4) if H else None,
                "so2_pct": round(100 * sum(x["filled"] >= 3 for x in xs) / N, 1), "liq": sum(x["liq"] for x in xs)}

    R, GT = {}, {}
    for per in ("H1", "H2", "OLD", "MAIN"):
        rows = [r for r in sleeves if (r["per"] == per or (per == "MAIN" and r["per"] != "OLD"))]
        agg = {}
        for v in VARS:
            H = sum(r[v]["bot_h"] for r in rows)
            agg[v] = {"sleeves": len(rows), "pl_sum": round(sum(r[v]["pl"] for r in rows), 2), "kills": sum(r[v]["killed"] for r in rows),
                      "min_eq": round(min((r[v]["min_eq"] for r in rows), default=START), 2), "bots": sum(r[v]["bots"] for r in rows),
                      "liq": sum(r[v]["liq"] for r in rows),
                      "usd_per_bot_h": round(sum(r[v]["usd"] for r in rows) / H, 4) if H else None}
        bx = [x for x in bots_all if (x["per"] == per or (per == "MAIN" and x["per"] != "OLD"))]
        R[per] = {"agg": agg, "base_by_quartile": {f"Q{q}": qsum([x for x in bx if x["q"] == q]) for q in (1, 2, 3, 4)},
                  "base_by_coin": {cn: qsum([x for x in bx if x["coin"] == cn]) for cn in use}}
        if per in ("H1", "H2"):
            b = agg["BASE"]
            GT[per] = {}
            for v in VARS[1:]:
                a = agg[v]
                g1 = a["pl_sum"] >= b["pl_sum"]
                g2 = (a["usd_per_bot_h"] or -9) > (b["usd_per_bot_h"] or -9)
                g3 = a["liq"] <= b["liq"] and a["min_eq"] >= b["min_eq"] - 50
                GT[per][v] = {"ok": bool(g1 and g2 and g3), "pl": g1, "per_bot_h": g2, "tail": g3}
    verdict = {v: bool(GT["H1"][v]["ok"] and GT["H2"][v]["ok"]) for v in VARS[1:]}
    verdict = {"pass_any": any(verdict.values()), "by_variant": verdict, "detail": GT}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=444 verdict::" + json.dumps(verdict), flush=True)
    for per in ("MAIN", "H1", "H2", "OLD"):
        print(f"::notice title=444 {per} agg::" + json.dumps(R[per]["agg"], ensure_ascii=False), flush=True)
        print(f"::notice title=444 {per} quartiles::" + json.dumps(R[per]["base_by_quartile"], ensure_ascii=False), flush=True)
    print(f"::notice title=444 MAIN coins::" + json.dumps(R["MAIN"]["base_by_coin"], ensure_ascii=False), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "sleeves": sleeves}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
