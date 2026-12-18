"""Backlog 407 (from 402, 18.12): the REAL DCA pilot in its current short-only mode, with its real layers. Does it lose / die, and does a
«BTC weakness» wait (short only after a BTC 1h close below the 1h EMA20, ≤ 6 h) help? Research / paper only — money is not touched.

PRE-REGISTERED (written into this file 18.12.2026 ~13:40 UTC, before the first run; nothing changed after seeing results):
The pilot as it trades now (config/owner_overrides.json dca_real_1202 + cnq/execution/okx_dca.py): working $100, 2 bots × $50, isolated ×5,
  TP 0.6 % from the average, K = 5 safety orders at 1.5 % ×1.5, no stop; entries RSI(14) ≥ 75 and close > upper Bollinger(20, 2) on the
  closed 15m bar — SHORTS ONLY (pause_longs since 16.12); coins = okx_dca.COINS present in the data. Engine: dca_safety_lab.sim
  (= cnq/agents/dca_desk.py, fees 0.05 %, funding 0.01 %/8h, adverse extreme first), its own safety layers off.
  Sleeve kill (key kill_equity 50 / kill_loss 50): the first bar where the marked sleeve equity ≤ $50 → everything closed there, the sleeve
  is dead for the rest of the window (P/L = equity at that bar − $100 − $1 haircut for the market close).
  NOT modelled: the range_floor guard (BTC 4h close below 40 700 → no new bots / SOs) — a fixed price floor has no history, and for SHORT
  bots it only fires while they are winning; whale-coin skips; OKX minimum size per coin.
Windows: fresh $100 sleeve every calendar month, 3 months each (rolling test-3m; nothing is fitted, so no fit-6m is needed).
  MAIN = starts 2024-12-01 … end − 92 days (the last 2 years), split H1 (start < 2025-12-01) / H2 (≥ 2025-12-01); OLD = starts 2022-12 … 2024-11.
Variants: NOW (enter at the signal bar close) and WAIT (402 rule: the first BTC 1h-close bar in [i, i+24] with BTC 1h close < EMA20 of 1h
  closes, entered at that bar's close; none → skipped).
Question 1 (NOW, MAIN): RED for the owner if the kill rate in 3-month windows ≥ 30 % OR the mean window P/L < 0 in BOTH H1 and H2.
Question 2 (WAIT vs NOW, MAIN): PASS (a DEMO filter only) if in BOTH H1 and H2 kill rate(WAIT) ≤ kill rate(NOW) − 10 p.p. AND mean P/L(WAIT)
  ≥ mean P/L(NOW); paired sign test over all MAIN windows on P/L (WAIT − NOW) reported. OLD windows and p5 (5 × $50, $250) — description.
Usage: dca_shortpilot407.py lab.npz OUT.json"""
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
import dca_btcbeta402 as B4  # noqa: E402

DAY = 86_400_000
DD.VARIANTS["p2"] = dict(DD.VARIANTS["d1"], n=2, budget=50.0, name="pilot now 2 × $50")
DD.VARIANTS["p5"] = dict(DD.VARIANTS["d1"], n=5, budget=50.0, name="pilot 5 × $50")
CFG = {"P2": "p2", "P5": "p5"}
KILL_EQ = {"P2": 50.0, "P5": 25.0}          # P2 = today's key (kill_equity 50 / kill_loss 50 on $100); P5 = the original $250 rules


def month_starts(a, b):
    y, m = int(a[:4]), int(a[5:7])
    out = []
    while True:
        s = f"{y:04d}-{m:02d}-01"
        if s > b:
            return out
        out.append(s)
        m += 1
        if m > 12:
            y, m = y + 1, 1


def sign_p(wins, n):
    """two-sided binomial sign test"""
    if not n:
        return None
    k = min(wins, n - wins)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n * 2
    return round(min(1.0, p), 4)


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    end_day = time.strftime("%Y-%m-%d", time.gmtime(int(T[-1]) / 1000))
    print(f"data {len(coins)} coins, {n} bars, end {end_day}", flush=True)
    cb = D["P"][coins.index("BTC"), 3].astype(np.float64)
    weak = B4.btc_weak(T, cb)
    f = L1.features(D)
    use = [c for c in OD.COINS if c in coins]
    keep = {coins.index(c) for c in use}
    import dca_backtest as BT
    S = np.stack([BT.signals(D["P"][j].astype(np.float64), DD.VARIANTS["d1"]) for j in range(K)])
    now_i, wait_i = {}, {}
    for j, i in zip(*np.nonzero(S)):
        j, i = int(j), int(i)
        if j not in keep or S[j, i] >= 0:
            continue
        now_i.setdefault(i, []).append((j, -1))
        hit = next((k for k in range(i, min(n, i + 25)) if weak[k]), None)
        if hit is not None:
            wait_i.setdefault(hit, []).append((j, -1))
    for d in (now_i, wait_i):
        for i in d:
            d[i] = sorted(set(d[i]))
    print(f"coins {use}; short signals NOW {sum(len(v) for v in now_i.values())}, WAIT {sum(len(v) for v in wait_i.values())}", flush=True)
    cc = {k: v[0] for k, v in L1.LAYERS.items()}
    cc["S2h"] = 0
    last_start = time.strftime("%Y-%m-%d", time.gmtime((int(T[-1]) - 92 * DAY) / 1000))
    starts = month_starts("2022-12-01", last_start)
    rows = []
    for s in starts:
        i0 = max(100, int(np.searchsorted(T, L1.ms(s))))
        i1 = min(n, int(np.searchsorted(T, L1.ms(s) + 91 * DAY)))
        if i1 - i0 < 1000:
            continue
        per = "OLD" if s < "2024-12-01" else ("H1" if s < "2025-12-01" else "H2")
        for cf, base in CFG.items():
            for vn, bi in (("NOW", now_i), ("WAIT", wait_i)):
                c = dict(cc, base=base, S6="off")
                st, eq, ex = L1.sim(D, f, c, (S, bi), i0, i1, L1.gates(c, f, n, K))
                start = st["start"]
                fin = np.where(np.isfinite(eq))[0]
                dead = np.where(eq[fin] <= KILL_EQ[cf])[0] if len(fin) else []
                if len(dead):
                    j = fin[dead[0]]
                    pnl, killed, kday = float(eq[j]) - start - 1.0, True, L1.day(int(T[i0 + j]))
                    cl = [x for x in st["closed"] if int(x["closed_t"]) <= int(T[i0 + j]) + 900_000]
                else:
                    pnl, killed, kday = (float(eq[fin[-1]]) - start) if len(fin) else 0.0, False, None
                    cl = st["closed"]
                low = float(np.nanmin(eq[: (fin[dead[0]] + 1) if len(dead) else len(eq)])) if len(fin) else start
                rows.append({"start": s, "per": per, "cfg": cf, "v": vn, "pnl": round(pnl, 2), "killed": killed, "kill_day": kday,
                             "trades": len(cl), "liq": sum(1 for x in cl if x["why"] == "ликвидация"),
                             "deep3": sum(1 for x in cl if x["filled"] >= 4), "low": round(low - start, 2)})
        r = [x for x in rows if x["start"] == s and x["cfg"] == "P2"]
        print(f"{s} {per} P2 " + " | ".join(f"{x['v']} {x['pnl']:+.1f}$ {'KILL ' + x['kill_day'] if x['killed'] else ''} n{x['trades']} liq{x['liq']}"
                                           for x in r) + f" [{time.time() - t0:.0f}s]", flush=True)

    def summ(xs):
        if not xs:
            return {"n": 0}
        p = [x["pnl"] for x in xs]
        return {"n": len(xs), "kill_pct": round(100 * sum(x["killed"] for x in xs) / len(xs), 1), "mean": round(float(np.mean(p)), 2),
                "median": round(float(np.median(p)), 2), "pos_pct": round(100 * sum(1 for v in p if v > 0) / len(p), 1),
                "worst": round(min(p), 2), "liq": sum(x["liq"] for x in xs), "trades": sum(x["trades"] for x in xs)}
    S_ = {}
    for cf in CFG:
        for vn in ("NOW", "WAIT"):
            for per in ("H1", "H2", "OLD", "MAIN"):
                xs = [x for x in rows if x["cfg"] == cf and x["v"] == vn and (x["per"] == per or (per == "MAIN" and x["per"] != "OLD"))]
                S_[f"{cf}:{vn}:{per}"] = summ(xs)
    q1_red = S_["P2:NOW:MAIN"].get("kill_pct", 0) >= 30 or all(S_[f"P2:NOW:{h}"].get("mean", 0) < 0 for h in ("H1", "H2"))
    q2 = all(S_[f"P2:WAIT:{h}"]["kill_pct"] <= S_[f"P2:NOW:{h}"]["kill_pct"] - 10 and S_[f"P2:WAIT:{h}"]["mean"] >= S_[f"P2:NOW:{h}"]["mean"]
             for h in ("H1", "H2"))
    pairs = {}
    for x in rows:
        if x["cfg"] == "P2" and x["per"] != "OLD":
            pairs.setdefault(x["start"], {})[x["v"]] = x["pnl"]
    diffs = [v["WAIT"] - v["NOW"] for v in pairs.values() if "WAIT" in v and "NOW" in v]
    nz = [d for d in diffs if abs(d) > 1e-9]
    verdict = {"q1_red": bool(q1_red), "q2_pass": bool(q2), "sign_wins": sum(1 for d in nz if d > 0), "sign_n": len(nz),
               "sign_p": sign_p(sum(1 for d in nz if d > 0), len(nz)), "mean_diff": round(float(np.mean(diffs)), 2) if diffs else None}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=407 verdict::Q1 RED={q1_red} Q2 PASS={q2} " + json.dumps(verdict), flush=True)
    for cf in CFG:
        for per in ("H1", "H2", "MAIN", "OLD"):
            print(f"::notice title=407 {cf}:{per}::" + " ; ".join(f"{vn} " + json.dumps(S_[f'{cf}:{vn}:{per}']) for vn in ("NOW", "WAIT")), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": S_, "verdict": verdict, "rows": rows}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
