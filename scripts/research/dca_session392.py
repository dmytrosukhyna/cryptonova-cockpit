"""Backlog 392 (diary 09.12): DCA bots by session and BTC state at the signal. Do pilot-style DCA bots opened during Europe/US hours
while BTC is stretched in the signal's direction (a market-wide flush) close faster / shallower than bots opened at night (Asia) while
BTC is calm? Research / paper only; nothing here trades.

PRE-REGISTERED (written into this file 16.12.2026 ~13:30 UTC, before the first run; nothing changed after seeing results):
Data: lab.npz (Binance USDT-M 15m, 2022-11 → the archive end, newest research-loop-data). Engine: dca_safety_lab.sim (= cnq/agents/dca_desk.py,
  fees 0.05 %, funding 0.01 %/8h, isolated, adverse extreme first). Entries: d1 RSI(14) 25/75 + Bollinger on 15m, longs and shorts, only the
  16 coins of the real pilot. Configs: D = d1 (20 × $250, same ladder as the pilot: ×5, TP 0.6 %, 5 SO step 1.5 % ×1.5, no stop) — PRIMARY
  (more bots); P = the real pilot (5 × $50) — check.
Tag of a bot opened at the close of 15m bar i (closed bars only): hour h = UTC hour of the open time; m4 = BTC close[i] / close[i-16] − 1.
  «stretch» s = −m4 for a long bot, +m4 for a short bot (BTC moved ≥ X in the direction that made the coin oversold / overbought).
  Group A («flush, Europe/US»): 07 ≤ h < 21 UTC and s ≥ 1.5 %. Group B («quiet night/Asia»): (h ≥ 22 or h < 7) and |m4| < 0.7 %.
  Everything else = rest (reported only).
deep2 = bot closed with ≥ 2 safety orders filled (filled ≥ 3). Also reported: median hours to close, share closed by TP, 5th pct worst, mean %.
Windows (a fresh desk each): W0 2022-11-20 → 2024-12-01 (reported apart), H1 2024-12-01 → 2025-12-01, H2 2025-12-01 → the end.
TEST (D config, both sides pooled): «session matters» = in BOTH H1 and H2: n(A) ≥ 30, n(B) ≥ 30, deep2%(B) − deep2%(A) ≥ 10 p.p.,
  AND pooled H1+H2 two-proportion z ≥ 2. Secondary, same gates: shorts only (the live pilot is short-only since 16.12) and P config.
  The opposite sign (A deeper than B by ≥ 10 p.p. in both halves, z ≤ −2) is reported as «reverse».
Passing earns only a paper/ДЕМО filter on the d-desks («no new bots in group B» or «A only»); the real pilot is the owner's decision.
Usage: dca_session392.py lab.npz OUT.json"""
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
import dca_safety_lab as L1  # noqa: E402

M15 = 900_000
PILOT = ["ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]
WIN = {"W0": ("2022-11-20", "2024-12-01"), "H1": ("2024-12-01", "2025-12-01"), "H2": ("2025-12-01", "2099-01-01")}
DD.VARIANTS["p5"] = dict(DD.VARIANTS["d1"], n=5, budget=50.0, name="pilot 5 × $50")
CFG = {"D": "d1", "P": "p5"}
SA, QB, GATE_N, GATE_PP = 0.015, 0.007, 30, 10.0


def tag(x, tix, m4):
    i = tix.get(int(x["t"]))
    if i is None or not np.isfinite(m4[i]):
        return "rest"
    h = (int(x["t"]) // 3_600_000) % 24
    s = -m4[i] if x["side"] == "L" else m4[i]
    if 7 <= h < 21 and s >= SA:
        return "A"
    if (h >= 22 or h < 7) and abs(m4[i]) < QB:
        return "B"
    return "rest"


def grp(xs):
    if not xs:
        return {"n": 0}
    hrs = [(int(x["closed_t"]) - int(x["t"])) / 3_600_000 for x in xs]
    d2 = sum(1 for x in xs if x["filled"] >= 3)
    return {"n": len(xs), "deep2": d2, "deep2_pct": round(100 * d2 / len(xs), 1),
            "so5_or_liq": sum(1 for x in xs if x["filled"] >= 6 or x["why"] == "ликвидация"),
            "tp_pct": round(100 * sum(1 for x in xs if x["why"] == "тейк") / len(xs), 1),
            "med_h": round(float(np.median(hrs)), 1), "p90_h": round(float(np.percentile(hrs, 90)), 1),
            "usd": round(sum(x["usd"] for x in xs), 1), "mean_pct": round(float(np.mean([x["pct"] for x in xs])), 2),
            "worst5": round(float(np.percentile([x["worst"] for x in xs], 5)), 2)}


def ztest(k1, n1, k0, n0):
    if not n1 or not n0:
        return None
    p = (k1 + k0) / (n1 + n0)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n0)) if 0 < p < 1 else 0
    return round((k1 / n1 - k0 / n0) / se, 2) if se else None


def verdict(M, cf, side):
    key = lambda w: M[f"{cf}:{w}"][side]  # noqa: E731
    ok_fwd = ok_rev = True
    for w in ("H1", "H2"):
        a, b = key(w)["A"], key(w)["B"]
        if a.get("n", 0) < GATE_N or b.get("n", 0) < GATE_N:
            ok_fwd = ok_rev = False
            continue
        d = b["deep2_pct"] - a["deep2_pct"]
        ok_fwd &= d >= GATE_PP
        ok_rev &= d <= -GATE_PP
    kb = sum(key(w)["B"].get("deep2", 0) for w in ("H1", "H2"))
    nb = sum(key(w)["B"].get("n", 0) for w in ("H1", "H2"))
    ka = sum(key(w)["A"].get("deep2", 0) for w in ("H1", "H2"))
    na = sum(key(w)["A"].get("n", 0) for w in ("H1", "H2"))
    z = ztest(kb, nb, ka, na)
    return {"pass": bool(ok_fwd and z is not None and z >= 2), "reverse": bool(ok_rev and z is not None and z <= -2), "z": z,
            "pooled_B": [kb, nb], "pooled_A": [ka, na]}


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    print(f"data {len(coins)} coins, {n} bars, end {time.strftime('%Y-%m-%d', time.gmtime(int(T[-1]) / 1000))}", flush=True)
    f = L1.features(D)
    c = D["P"][coins.index("BTC"), 3].astype(np.float64)
    m4 = np.full(n, np.nan)
    m4[16:] = c[16:] / c[:-16] - 1
    tix = {int(T[i]) + M15: i for i in range(n)}
    keep = {coins.index(x) for x in PILOT if x in coins}
    import dca_backtest as BT
    S = np.stack([BT.signals(D["P"][j].astype(np.float64), DD.VARIANTS["d1"]) for j in range(K)])
    by_i = {}
    for j, i in zip(*np.nonzero(S)):
        if int(j) in keep:
            by_i.setdefault(int(i), []).append((int(j), int(S[j, i])))
    for i in by_i:
        by_i[i].sort()
    sig = (S, by_i)
    base_c = {k: v[0] for k, v in L1.LAYERS.items()}
    base_c["S2h"] = 0
    res = {"marker": {}, "runs": {}}
    for w, (a_, b_) in WIN.items():
        i0, i1 = max(40, int(np.searchsorted(T, L1.ms(a_)))), int(np.searchsorted(T, L1.ms(b_)))
        for cf, base in CFG.items():
            cc = dict(base_c, base=base, S6="off")
            st, eq, ex = L1.sim(D, f, cc, sig, i0, i1, L1.gates(cc, f, n, K))
            m = L1.metrics(D, st, eq, ex, i0, i1, 0)
            res["runs"][f"{cf}:{w}"] = {"hon": m["hon"], "adv": m["adv"]}
            out = {}
            for side, flt in (("all", lambda x: True), ("S", lambda x: x["side"] == "S"), ("L", lambda x: x["side"] == "L")):
                xs = [x for x in st["closed"] if flt(x)]
                g = {"A": [], "B": [], "rest": []}
                for x in xs:
                    g[tag(x, tix, m4)].append(x)
                out[side] = {k: grp(v) for k, v in g.items()}
            res["marker"][f"{cf}:{w}"] = out
            print(f"{cf}:{w} closed {len(st['closed'])} end {m['hon']['end']} dd {m['hon']['dd']} liq {m['hon']['liq']} "
                  f"[{time.time() - t0:.0f}s]", flush=True)
    res["verdict"] = {f"{cf}:{side}": verdict(res["marker"], cf, side) for cf in CFG for side in ("all", "S", "L")}
    print("VERDICT", json.dumps(res["verdict"]), flush=True)
    for k, v in res["marker"].items():
        for side, g in v.items():
            print("MARK", k, side, json.dumps(g, ensure_ascii=False), flush=True)
    vv = res["verdict"]
    print("::notice title=392 verdict::" + " | ".join(f"{k} pass={x['pass']} rev={x['reverse']} z={x['z']}" for k, x in vv.items()), flush=True)
    for k in ("D:H1", "D:H2", "D:W0"):
        for side in ("all", "S"):
            g = res["marker"][k][side]
            print(f"::notice title=392 {k} {side}::" + " ; ".join(
                f"{t} n{g[t].get('n', 0)} deep2 {g[t].get('deep2_pct')}% med {g[t].get('med_h')}h tp {g[t].get('tp_pct')}% "
                f"mean {g[t].get('mean_pct')}% w5 {g[t].get('worst5')}% ${g[t].get('usd')}" for t in ("A", "B", "rest")), flush=True)
    with open(outp, "w") as fh:
        json.dump(res, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
