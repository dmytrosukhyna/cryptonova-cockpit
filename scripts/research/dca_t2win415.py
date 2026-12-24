"""Backlog 415 (diary 23.12): do REAL-pilot DCA entries taken AGAINST a fresh T2 price-velocity alarm (a short in the first 30 min after
T2 «up», a long after T2 «down») go deep (many safety orders, long holds, deep adverse excursion) much more often than other entries?
Research / paper only — money is not touched, nothing in the engine changes.

PRE-REGISTERED (written into this file 23.12.2026 ~14:20 UTC, before the first run; nothing changed after seeing results):
Pilot as it trades now (config/owner_overrides.json dca_real_1202: rules d3, 10 bots × $50, both sides, kill_equity 300 / kill_loss 200):
  d3 = TP 1 %, 7 safety orders 2 % ×1.3, isolated ×5, no stop; entries RSI(14) 25/75 + Bollinger(20, 2) on the closed 15m bar
  (dca_backtest.signals), coins = okx_dca.COINS present in the data. Engine dca_safety_lab.sim (= cnq/agents/dca_desk.py, fees 0.05 %,
  funding 0.01 %/8h, adverse extreme first), its own safety layers off. Sleeve kill: first bar with marked equity ≤ $300 → trades after it
  dropped, fresh sleeve next window.
T2 (cnq/agents/velocity.py DEFAULT) rebuilt on BTC 15m closes: r60 = 4 bars, r240 = 16 bars; T2 up if r60 ≥ +2.5 % or r240 ≥ +3.5 %
  (down mirrored), cooldown 120 min per direction. NOT modelled: the «level break» T2 rule (needs 1m data) — so the window set is a subset
  of the live one. Window = the alarm bar and the next 2 bars (≈ 30 min; ± 1 bar mapping slack of the entry time).
Classes per closed bot: AGAINST (short in an up-window / long in a down-window), WITH (same side as the alarm), OUT (no window).
Windows: consecutive non-overlapping 3-month sleeves from 2024-12-01 to the end (the last 2 years), H1 = start < 2025-12-01, H2 = later;
  OLD = 2022-12 … 2024-11 for description. Nothing is fitted (no fit-6m needed).
Metrics per class: n, share with ≥ 4 safety orders (filled ≥ 5) — PRIMARY, share ≥ 3 SO (filled ≥ 4), share held > 4 h, share liquidated,
  mean worst %, mean P/L $ per bot.
GATE (from the backlog): MAIN n(AGAINST) ≥ 30 AND share≥4SO(AGAINST) ≥ 2 × share≥4SO(OUT) AND the ratio > 1 in both H1 and H2.
  Fisher-style one-sided p (hypergeometric) reported. PASS → only a CANDIDATE «pause DCA entries 30 min after T2 against the side», which
  needs the owner's yes; FAIL → no rule.
FIX 24.12 ~13:40 UTC (researcher): the harness stores side as "L"/"S"; the side test only knew "long", so every bot was read
  as a short (longs leaked into the classes). Side test fixed, rules unchanged; rerun replaces the first verdict.
Usage: dca_t2win415.py lab.npz OUT.json"""
from __future__ import annotations

import json
import math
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

DAY = 86_400_000
BAR = 900_000
DD.VARIANTS["p10"] = dict(DD.VARIANTS["d3"], n=10, budget=50.0, name="pilot now d3 10 × $50")
KILL_EQ = 300.0


def t2_flags(cb):
    """→ (up, down) bool arrays over bars: inside a T2 window (alarm bar + 2)"""
    n = len(cb)
    up, dn = np.zeros(n, bool), np.zeros(n, bool)
    last = {1: -10**9, -1: -10**9}
    ev = {1: 0, -1: 0}
    for i in range(16, n):
        r60 = (cb[i] / cb[i - 4] - 1) * 100
        r240 = (cb[i] / cb[i - 16] - 1) * 100
        for sg, arr in ((1, up), (-1, dn)):
            if (sg * r60 >= 2.5 or sg * r240 >= 3.5) and i - last[sg] >= 8:
                last[sg] = i
                ev[sg] += 1
                arr[i:i + 3] = True
    return up, dn, ev


def hyper_p(a_hit, a_n, o_hit, o_n):
    """one-sided P(X ≥ a_hit), X ~ hypergeometric (AGAINST drawn from the pool)"""
    N, K, n = a_n + o_n, a_hit + o_hit, a_n
    if not n or not K:
        return None
    lg = lambda x, y: math.lgamma(x + 1) - math.lgamma(y + 1) - math.lgamma(x - y + 1)
    tot = lg(N, n)
    p = sum(math.exp(lg(K, k) + lg(N - K, n - k) - tot) for k in range(a_hit, min(K, n) + 1) if n - k <= N - K)
    return round(min(1.0, p), 5)


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    end_day = time.strftime("%Y-%m-%d", time.gmtime(int(T[-1]) / 1000))
    cb = D["P"][coins.index("BTC"), 3].astype(np.float64)
    up, dn, ev = t2_flags(cb)
    print(f"data {len(coins)} coins, {n} bars, end {end_day}; T2 events up {ev[1]} down {ev[-1]}", flush=True)
    f = L1.features(D)
    use = [c for c in OD.COINS if c in coins]
    keep = {coins.index(c) for c in use}
    import dca_backtest as BT
    S = np.stack([BT.signals(D["P"][j].astype(np.float64), DD.VARIANTS["d3"]) for j in range(K)])
    bi = {}
    for j, i in zip(*np.nonzero(S)):
        j, i = int(j), int(i)
        if j in keep:
            bi.setdefault(i, []).append((j, 1 if S[j, i] > 0 else -1))
    for i in bi:
        bi[i] = sorted(set(bi[i]))
    cc = {k: v[0] for k, v in L1.LAYERS.items()}
    cc["S2h"] = 0
    c = dict(cc, base="p10", S6="off")
    bots = []
    s_ms = L1.ms("2022-12-01")
    while s_ms + 60 * DAY < int(T[-1]):
        s = L1.day(s_ms)
        i0 = max(100, int(np.searchsorted(T, s_ms)))
        i1 = min(n, int(np.searchsorted(T, s_ms + 91 * DAY)))
        per = "OLD" if s < "2024-12-01" else ("H1" if s < "2025-12-01" else "H2")
        if i1 - i0 >= 1000:
            st, eq, ex = L1.sim(D, f, c, (S, bi), i0, i1, L1.gates(c, f, n, K))
            fin = np.where(np.isfinite(eq))[0]
            dead = np.where(eq[fin] <= KILL_EQ)[0] if len(fin) else []
            cut = int(T[i0 + fin[dead[0]]]) + BAR if len(dead) else None
            kept = 0
            for x in st["closed"]:
                if cut is not None and int(x["closed_t"]) > cut:
                    continue
                k = int(np.searchsorted(T, int(x["t"]), "right")) - 1
                ks = [q for q in (k - 1, k) if 0 <= q < n]
                side = 1 if x["side"] in ("L", "long", 1, "buy") else -1
                inu, ind = any(up[q] for q in ks), any(dn[q] for q in ks)
                if (side < 0 and inu) or (side > 0 and ind):
                    cls = "AGAINST"
                elif inu or ind:
                    cls = "WITH"
                else:
                    cls = "OUT"
                bots.append({"per": per, "start": s, "coin": x["coin"], "side": side, "cls": cls, "filled": int(x["filled"]),
                             "hold_h": round((int(x["closed_t"]) - int(x["t"])) / 3.6e6, 2), "liq": x["why"] == "ликвидация",
                             "worst": float(x.get("worst") or 0), "usd": float(x["usd"])})
                kept += 1
            print(f"{s} {per} bots {kept} {'KILL' if len(dead) else ''} eq_end {float(eq[fin[-1]]) if len(fin) else 0:.0f} [{time.time() - t0:.0f}s]",
                  flush=True)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        s_ms = L1.ms(f"{y:04d}-{m:02d}-01")

    def summ(xs):
        if not xs:
            return {"n": 0}
        N = len(xs)
        return {"n": N, "so4_pct": round(100 * sum(x["filled"] >= 5 for x in xs) / N, 2),
                "so3_pct": round(100 * sum(x["filled"] >= 4 for x in xs) / N, 2),
                "hold4h_pct": round(100 * sum(x["hold_h"] > 4 for x in xs) / N, 2),
                "liq_pct": round(100 * sum(x["liq"] for x in xs) / N, 2), "worst_mean": round(float(np.mean([x["worst"] for x in xs])), 2),
                "usd_mean": round(float(np.mean([x["usd"] for x in xs])), 3), "usd_sum": round(float(sum(x["usd"] for x in xs)), 2),
                "so4_n": sum(x["filled"] >= 5 for x in xs)}
    R = {}
    for per in ("H1", "H2", "MAIN", "OLD"):
        for cls in ("AGAINST", "WITH", "OUT"):
            R[f"{per}:{cls}"] = summ([x for x in bots if x["cls"] == cls and (x["per"] == per or (per == "MAIN" and x["per"] != "OLD"))])

    def ratio(per):
        a, o = R[f"{per}:AGAINST"], R[f"{per}:OUT"]
        if not a.get("n") or not o.get("n"):
            return None
        return round(a["so4_pct"] / o["so4_pct"], 2) if o["so4_pct"] else (math.inf if a["so4_pct"] else None)
    a, o = R["MAIN:AGAINST"], R["MAIN:OUT"]
    rr = {p: ratio(p) for p in ("MAIN", "H1", "H2", "OLD")}
    gate = bool(a.get("n", 0) >= 30 and rr["MAIN"] is not None and rr["MAIN"] >= 2 and all((rr[h] or 0) > 1 for h in ("H1", "H2")))
    verdict = {"pass": gate, "ratio": rr, "n_against": a.get("n", 0),
               "p_one_sided": hyper_p(a.get("so4_n", 0), a.get("n", 0), o.get("so4_n", 0), o.get("n", 0)) if a.get("n") else None,
               "t2_events": {"up": ev[1], "down": ev[-1]}}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=415 verdict::PASS={gate} " + json.dumps(verdict), flush=True)
    for per in ("MAIN", "H1", "H2", "OLD"):
        print(f"::notice title=415 {per}::" + " ; ".join(f"{cls} " + json.dumps(R[f'{per}:{cls}']) for cls in ("AGAINST", "WITH", "OUT")), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "bots": bots}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
