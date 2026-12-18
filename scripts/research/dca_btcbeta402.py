"""Backlog 402 (diary 18.12): DCA SHORT bots and BTC beta. Do pilot-style short bots take profit mostly on BTC drops, and does waiting
for BTC weakness before a short (BTC 1h close below its 1h EMA20) cut the averaging-up depth? Example 17.12: DOGE (+8.4 % against, ≈ 3
safety orders) and BNB (+4.9 %, 2 SO) closed together 23:19–23:34 UTC on a BTC 45.3k → 44.5k drop. Research / paper only.

PRE-REGISTERED (written into this file 18.12.2026 ~08:25 UTC, before the first run; nothing changed after seeing results):
Data: lab.npz (Binance USDT-M 15m, newest research-loop-data). Engine: dca_safety_lab.sim (= cnq/agents/dca_desk.py, fees 0.05 %,
  funding 0.01 %/8h, isolated, adverse extreme first), all safety layers off. Entries: d1 RSI(14) 25/75 + Bollinger on 15m, only the 16
  pilot coins, SHORTS ONLY (the live pilot is short-only since 16.12). Configs: D = d1 (20 × $250) — PRIMARY; P = the pilot (5 × $50) — check.
Windows (a fresh desk each): W0 2022-11-20 → 2024-12-01 (reported apart), H1 2024-12-01 → 2025-12-01, H2 2025-12-01 → the end.
Part A (marker, variant NOW): for every closed short with a take («тейк») — was BTC 1h move at the close bar ≤ −1 % (close vs 4 bars back)?
  Share of takes vs the base rate of such bars in the window. The backlog trigger: share ≥ 60 %.
Part B (run in any case; counts only if Part A share ≥ 60 % in both H1 and H2 for D): variant WAIT — a short signal at bar i is entered at the
  first 1h-close bar i' in [i, i+24] (≤ 6 h) where the BTC 1h close < EMA20 of BTC 1h closes, at that bar's close; none → skipped.
  PASS (D, both H1 and H2): deep3%(WAIT) − deep3%(NOW) ≤ −5 p.p. with two-proportion z ≤ −2, AND liquidations(WAIT) ≤ liquidations(NOW),
  AND desk end equity(WAIT) ≥ end equity(NOW). deep3 = bot closed with ≥ 3 safety orders filled (filled ≥ 4).
Passing earns only a ДЕМО filter on the d-desks; the real pilot is the owner's decision.
Usage: dca_btcbeta402.py lab.npz OUT.json"""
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
HOUR = 3_600_000
PILOT = ["ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]
WIN = {"W0": ("2022-11-20", "2024-12-01"), "H1": ("2024-12-01", "2025-12-01"), "H2": ("2025-12-01", "2099-01-01")}
DD.VARIANTS["p5"] = dict(DD.VARIANTS["d1"], n=5, budget=50.0, name="pilot 5 × $50")
CFG = {"D": "d1", "P": "p5"}
GATE_Z, GATE_PP, GATE_A = 2.0, 5.0, 60.0


def ztest(k1, n1, k0, n0):
    if not n1 or not n0:
        return None
    p = (k1 + k0) / (n1 + n0)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n0)) if 0 < p < 1 else 0
    return round((k1 / n1 - k0 / n0) / se, 2) if se else None


def btc_weak(T, c):
    """bool per bar: bar i is a 1h close and BTC 1h close < EMA20 of 1h closes."""
    n = len(T)
    out = np.zeros(n, dtype=bool)
    hc = np.where(((T.astype(np.int64) + M15) % HOUR) == 0)[0]
    a, ema = 2 / 21, None
    for i in hc:
        x = c[i]
        if x != x:
            continue
        ema = x if ema is None else ema + a * (x - ema)
        out[i] = x < ema
    return out


def grp(xs, T, drop):
    if not xs:
        return {"n": 0}
    hrs = [(int(x["closed_t"]) - int(x["t"])) / HOUR for x in xs]
    d3 = sum(1 for x in xs if x["filled"] >= 4)
    tp = [x for x in xs if x["why"] == "тейк"]
    on_drop = 0
    for x in tp:
        i = int(np.searchsorted(T, int(x["closed_t"]) - M15))
        if 0 <= i < len(drop) and drop[i]:
            on_drop += 1
    return {"n": len(xs), "deep3": d3, "deep3_pct": round(100 * d3 / len(xs), 1),
            "deep2_pct": round(100 * sum(1 for x in xs if x["filled"] >= 3) / len(xs), 1),
            "liq": sum(1 for x in xs if x["why"] == "ликвидация"), "tp": len(tp),
            "tp_on_btc_drop_pct": round(100 * on_drop / len(tp), 1) if tp else None,
            "med_h": round(float(np.median(hrs)), 1), "p90_h": round(float(np.percentile(hrs, 90)), 1),
            "usd": round(sum(x["usd"] for x in xs), 1), "mean_pct": round(float(np.mean([x["pct"] for x in xs])), 2),
            "worst5": round(float(np.percentile([x["worst"] for x in xs], 5)), 2)}


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    print(f"data {len(coins)} coins, {n} bars, end {time.strftime('%Y-%m-%d', time.gmtime(int(T[-1]) / 1000))}", flush=True)
    b = coins.index("BTC")
    cb = D["P"][b, 3].astype(np.float64)
    drop = np.zeros(n, dtype=bool)
    drop[4:] = cb[4:] / cb[:-4] - 1 <= -0.01
    weak = btc_weak(T, cb)
    f = L1.features(D)
    keep = {coins.index(x) for x in PILOT if x in coins}
    import dca_backtest as BT
    S = np.stack([BT.signals(D["P"][j].astype(np.float64), DD.VARIANTS["d1"]) for j in range(K)])
    now_i, wait_i, skipped = {}, {}, 0
    for j, i in zip(*np.nonzero(S)):
        j, i = int(j), int(i)
        if j not in keep or S[j, i] >= 0:
            continue
        now_i.setdefault(i, []).append((j, -1))
        hit = next((k for k in range(i, min(n, i + 25)) if weak[k]), None)
        if hit is None:
            skipped += 1
        else:
            wait_i.setdefault(hit, []).append((j, -1))
    for d in (now_i, wait_i):
        for i in d:
            d[i] = sorted(set(d[i]))
    print(f"short signals {sum(len(v) for v in now_i.values())}, wait skipped {skipped}", flush=True)
    base_c = {k: v[0] for k, v in L1.LAYERS.items()}
    base_c["S2h"] = 0
    res = {"marker": {}, "runs": {}, "base_drop_pct": {}, "skipped_wait": skipped}
    for w, (a_, b_) in WIN.items():
        i0, i1 = max(100, int(np.searchsorted(T, L1.ms(a_)))), int(np.searchsorted(T, L1.ms(b_)))
        res["base_drop_pct"][w] = round(100 * float(drop[i0:i1].mean()), 2)
        for cf, base in CFG.items():
            for vn, bi in (("NOW", now_i), ("WAIT", wait_i)):
                cc = dict(base_c, base=base, S6="off")
                st, eq, ex = L1.sim(D, f, cc, (S, bi), i0, i1, L1.gates(cc, f, n, K))
                m = L1.metrics(D, st, eq, ex, i0, i1, 0)
                key = f"{cf}:{w}:{vn}"
                res["runs"][key] = {"hon": m["hon"], "adv": m["adv"]}
                res["marker"][key] = grp([x for x in st["closed"] if x["side"] == "S"], T, drop)
                g = res["marker"][key]
                print(f"{key} n {g['n']} deep3 {g.get('deep3_pct')}% tp@drop {g.get('tp_on_btc_drop_pct')}% liq {g.get('liq')} "
                      f"end {m['hon']['end']} dd {m['hon']['dd']} [{time.time() - t0:.0f}s]", flush=True)
    M = res["marker"]
    trig = all((M[f"D:{w}:NOW"].get("tp_on_btc_drop_pct") or 0) >= GATE_A for w in ("H1", "H2"))
    ok, halves = True, {}
    for w in ("H1", "H2"):
        a, z0 = M[f"D:{w}:WAIT"], M[f"D:{w}:NOW"]
        z = ztest(a.get("deep3", 0), a.get("n", 0), z0.get("deep3", 0), z0.get("n", 0))
        pp = round(a["deep3_pct"] - z0["deep3_pct"], 1) if a.get("n") and z0.get("n") else None
        e1, e0 = res["runs"][f"D:{w}:WAIT"]["hon"]["end"], res["runs"][f"D:{w}:NOW"]["hon"]["end"]
        halves[w] = {"pp": pp, "z": z, "liq": [a.get("liq"), z0.get("liq")], "end": [e1, e0]}
        ok &= z is not None and pp is not None and pp <= -GATE_PP and z <= -GATE_Z and a.get("liq", 0) <= z0.get("liq", 0) and e1 >= e0
    res["verdict"] = {"partA_trigger": trig, "partB_pass": bool(ok), "pass": bool(trig and ok), "halves": halves}
    print("VERDICT", json.dumps(res["verdict"]), flush=True)
    print(f"::notice title=402 verdict::trigger(A≥60% both)={trig} B={ok} PASS={trig and ok} " + json.dumps(halves), flush=True)
    for w in ("H1", "H2", "W0"):
        for cf in CFG:
            print(f"::notice title=402 {cf}:{w}::base drop bars {res['base_drop_pct'][w]}% ; " + " ; ".join(
                f"{vn} n{M[f'{cf}:{w}:{vn}'].get('n')} deep3 {M[f'{cf}:{w}:{vn}'].get('deep3_pct')}% deep2 {M[f'{cf}:{w}:{vn}'].get('deep2_pct')}% "
                f"tp@drop {M[f'{cf}:{w}:{vn}'].get('tp_on_btc_drop_pct')}% liq {M[f'{cf}:{w}:{vn}'].get('liq')} med {M[f'{cf}:{w}:{vn}'].get('med_h')}h "
                f"mean {M[f'{cf}:{w}:{vn}'].get('mean_pct')}% ${M[f'{cf}:{w}:{vn}'].get('usd')} end {res['runs'][f'{cf}:{w}:{vn}']['hon']['end']} "
                f"dd {res['runs'][f'{cf}:{w}:{vn}']['hon']['dd']}" for vn in ("NOW", "WAIT")), flush=True)
    with open(outp, "w") as fh:
        json.dump(res, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
