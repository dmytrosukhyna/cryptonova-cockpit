"""Backlog 381 (b) (from 376, 07.12): the BTC «dispersion» flag — variance of 15m log returns over 24 h at or above the 95th percentile
of its own trailing 30 days — as a «big move soon, either side» regime. Does it mark DCA bots that go deep (all 5 safety orders) or get
liquidated, and does «no new bots while the flag is on» make the pilot safer? Research / paper only; nothing here trades.

PRE-REGISTERED (written into this file 07.12.2026 ~19:20 UTC, before the first run; nothing changed after seeing results):
Data: the safety lab's archive lab.npz (Binance USDT-M 15m, 2022-11-20 → 2026-11-30). Engine: dca_safety_lab.sim (= cnq/agents/dca_desk.py,
  fees 0.05 %, funding 0.01 %/8h, isolated, adverse extreme first). Entries: d1 RSI(14) 25/75 + Bollinger on 15m, longs and shorts, only the
  16 coins of the real pilot. Configs: P = the real pilot (5 bots × $50, ×5, TP 0.6 %, 5 SO step 1.5 % ×1.5, no stop); D = d1 (20 × $250) check.
Flag VF (BTC, CLOSED bars only, exactly the 376 feature): v_i = variance of the last 96 15m log returns; p_i = its rank among the previous
  2 880 values (past only, ≥ 720 needed); VF_i = p_i ≥ 0.95. A bot opened at the close of bar i is «flagged» if VF_i.
Windows (a fresh desk each): W0 2022-11-20 → 2024-12-01 (reported apart), H1 2024-12-01 → 2025-12-01, H2 2025-12-01 → the end.
Test 1 (descriptive marker), P config, variant A (raw): deep = bot closed with all 5 safety orders filled (filled = 6) or liquidated.
  «VF marks deep bots» = in BOTH H1 and H2 deep share(flagged) ≥ deep share(not flagged) + 5 p.p., AND pooled H1+H2 two-proportion z ≥ 2.
Test 2 (rule), P config: V = A + no new bots (either side) while VF is on (open bots kept, safety orders untouched).
  «VF0 helps» = in BOTH H1 and H2: liquidations ≤, max drawdown ≤, end equity ≥ A's − 1 % of the start; AND strictly fewer liquidations or a
  lower drawdown in at least one of them (the same test as 353). D config and W0 = a check of sign only. Two tests, no search.
Passing earns only the paper d-desks (ДЕМО); the real DCA pilot is the owner's decision. Part (a) of 381 (sizing of «Ситуация» / «Импульс») is
  not in this script.
Usage: dca_vflag381.py lab.npz OUT.json"""
from __future__ import annotations

import bisect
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

M15, DAY = 900_000, 86_400_000
WINB, HIST, Q = 96, 2880, 0.95
PILOT = ["ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]
WIN = {"W0": ("2022-11-20", "2024-12-01"), "H1": ("2024-12-01", "2025-12-01"), "H2": ("2025-12-01", "2099-01-01")}
DD.VARIANTS["p5"] = dict(DD.VARIANTS["d1"], n=5, budget=50.0, name="pilot 5 × $50")
CFG = {"P": "p5", "D": "d1"}


def vflag(D):
    b = list(D["coins"]).index("BTC")
    c = D["P"][b, 3].astype(np.float64)
    n = len(c)
    with np.errstate(all="ignore"):
        r = np.diff(np.log(c), prepend=np.nan)
    r = np.where(np.isfinite(r), r, 0.0)
    s1, s2 = np.cumsum(np.r_[0, r]), np.cumsum(np.r_[0, r * r])
    v = np.full(n, np.nan)
    i = np.arange(WINB, n)
    m = (s1[i + 1] - s1[i + 1 - WINB]) / WINB
    v[i] = (s2[i + 1] - s2[i + 1 - WINB]) / WINB - m * m
    p = np.full(n, np.nan)
    srt, buf = [], []
    for k in range(n):
        x = v[k]
        if not np.isfinite(x):
            continue
        if len(buf) >= HIST // 4:
            p[k] = bisect.bisect_left(srt, x) / len(srt)
        buf.append(x)
        bisect.insort(srt, x)
        if len(buf) > HIST:
            srt.pop(bisect.bisect_left(srt, buf.pop(0)))
    return np.nan_to_num(p >= Q, nan=False).astype(bool)


def deep(x):
    return x["filled"] >= 6 or x["why"] == "ликвидация"


def grp(xs):
    if not xs:
        return {"n": 0}
    return {"n": len(xs), "deep": sum(1 for x in xs if deep(x)), "deep_pct": round(100 * sum(1 for x in xs if deep(x)) / len(xs), 1),
            "so5": sum(1 for x in xs if x["filled"] >= 6), "liq": sum(1 for x in xs if x["why"] == "ликвидация"),
            "usd": round(sum(x["usd"] for x in xs), 1), "mean_pct": round(float(np.mean([x["pct"] for x in xs])), 2),
            "worst5_pct": round(float(np.percentile([x["pct"] for x in xs], 5)), 2)}


def ztest(k1, n1, k0, n0):
    if not n1 or not n0:
        return None
    p = (k1 + k0) / (n1 + n0)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n0)) if 0 < p < 1 else 0
    return round((k1 / n1 - k0 / n0) / se, 2) if se else None


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    f = L1.features(D)
    VF = vflag(D)
    print(f"features+flag {time.time() - t0:.0f}s, VF on {VF.mean() * 100:.1f}% of bars", flush=True)
    tix = {int(T[i]) + M15: i for i in range(n)}
    keep = {coins.index(c) for c in PILOT if c in coins}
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
    res = {"vf_on_pct": round(float(VF.mean()) * 100, 2), "vf_on_by_window": {}, "runs": {}, "marker": {}}
    for w, (a_, b_) in WIN.items():
        i0, i1 = max(40, int(np.searchsorted(T, L1.ms(a_)))), int(np.searchsorted(T, L1.ms(b_)))
        res["vf_on_by_window"][w] = round(float(VF[i0:i1].mean()) * 100, 2)
        for cf, base in CFG.items():
            for v in ("A", "V"):
                c = dict(base_c, base=base, S6="off")
                E_, X, XK, aL, aS, kL, kS = L1.gates(c, f, n, K)
                if v == "V":
                    aL, aS = aL & ~VF, aS & ~VF
                st, eq, ex = L1.sim(D, f, c, sig, i0, i1, (E_, X, XK, aL, aS, kL, kS))
                m = L1.metrics(D, st, eq, ex, i0, i1, 0)
                m["start"] = st["start"]
                if v == "A":
                    fl = lambda x: bool(VF[tix[int(x["t"])]]) if int(x["t"]) in tix else False  # noqa: E731
                    ins = [x for x in st["closed"] if fl(x)]
                    outs = [x for x in st["closed"] if not fl(x)]
                    res["marker"][f"{cf}:{w}"] = {"flagged": grp(ins), "other": grp(outs),
                                                  "L_flagged": grp([x for x in ins if x["side"] == "L"]),
                                                  "S_flagged": grp([x for x in ins if x["side"] == "S"])}
                res["runs"][f"{cf}:{v}:{w}"] = m
                h = m["hon"]
                print(f"{cf}:{v}:{w} end {h['end']} (start {st['start']:.0f}) dd {h['dd']} liq {h['liq']} blow {h['blow']} "
                      f"trades {m['adv']['trades']} [{time.time() - t0:.0f}s]", flush=True)
    M = res["marker"]
    t1 = all(M[f"P:{w}"]["flagged"].get("n") and M[f"P:{w}"]["flagged"]["deep_pct"] >= M[f"P:{w}"]["other"]["deep_pct"] + 5
             for w in ("H1", "H2"))
    k1 = sum(M[f"P:{w}"]["flagged"].get("deep", 0) for w in ("H1", "H2"))
    n1 = sum(M[f"P:{w}"]["flagged"].get("n", 0) for w in ("H1", "H2"))
    k0 = sum(M[f"P:{w}"]["other"].get("deep", 0) for w in ("H1", "H2"))
    n0 = sum(M[f"P:{w}"]["other"].get("n", 0) for w in ("H1", "H2"))
    z = ztest(k1, n1, k0, n0)
    ok, strict = True, False
    for w in ("H1", "H2"):
        a, b = res["runs"][f"P:V:{w}"]["hon"], res["runs"][f"P:A:{w}"]["hon"]
        st0 = res["runs"][f"P:A:{w}"]["start"]
        ok &= a["liq"] <= b["liq"] and a["dd"] <= b["dd"] and a["end"] >= b["end"] - 0.01 * st0
        strict |= a["liq"] < b["liq"] or a["dd"] < b["dd"]
    res["verdict"] = {"T1_marker": bool(t1 and z is not None and z >= 2), "T1_z": z, "T1_pooled": [k1, n1, k0, n0],
                      "T2_VF0_helps": bool(ok and strict)}
    print("VERDICT", json.dumps(res["verdict"]), flush=True)
    print("VFON", json.dumps(res["vf_on_by_window"]), flush=True)
    for k, v in M.items():
        print("MARK", k, json.dumps(v, ensure_ascii=False), flush=True)
    for k, v in res["runs"].items():
        h = v["hon"]
        print("RUN", k, json.dumps(v["adv"]), h["end"], h["dd"], h["liq"], h["cagr"], flush=True)
    with open(outp, "w") as fh:
        json.dump(res, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
