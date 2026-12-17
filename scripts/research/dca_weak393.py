"""Backlog 393 (diary 09.12, mirror of 386): DCA long bots on a coin WEAKER than the market. Do pilot-style long bots opened when the
coin lagged BTC over the last 24 h by ≥ 2 p.p. go deeper (more safety orders) / worse than the other long bots? Research / paper only.

PRE-REGISTERED (written into this file 17.12.2026 ~01:30 UTC, before the first run; nothing changed after seeing results):
Data: lab.npz (Binance USDT-M 15m, 2022-11 → the archive end, newest research-loop-data). Engine: dca_safety_lab.sim (= cnq/agents/dca_desk.py,
  fees 0.05 %, funding 0.01 %/8h, isolated, adverse extreme first). Entries: d1 RSI(14) 25/75 + Bollinger on 15m, longs and shorts, only the
  16 coins of the real pilot. Configs: D = d1 (20 × $250, the pilot ladder: ×5, TP 0.6 %, 5 SO step 1.5 % ×1.5, no stop) — PRIMARY;
  P = the real pilot (5 × $50) — check.
Tag of a bot opened at the close of 15m bar i (closed bars only): rel = coin close[i]/close[i-96] − BTC close[i]/close[i-96] (24 h, p.p.).
  PRIMARY (longs): W = rel ≤ −2 p.p. («weaker than the market»), O = the other long bots.
  SECONDARY mirror (shorts, the live pilot is short-only since 16.12): W = rel ≥ +2 p.p. («stronger than the market»), O = the other shorts.
deep3 = bot closed with ≥ 3 safety orders filled (filled ≥ 4). Also: median hours to close, share closed by TP, 5th pct worst, mean %.
Windows (a fresh desk each): W0 2022-11-20 → 2024-12-01 (reported apart), H1 2024-12-01 → 2025-12-01, H2 2025-12-01 → the end.
TEST «weak is worse» (D config): in BOTH H1 and H2: n(W) ≥ 30, n(O) ≥ 30, deep3%(W) > deep3%(O) with two-proportion z ≥ 2 in each half
  (backlog: «t ≥ 2 in both halves»). Also reported: Welch t of mean % (W − O) per half. Opposite sign (z ≤ −2 both halves) = «reverse».
Passing earns only a ДЕМО filter on the d-desks («no new long bots on a coin ≥ 2 p.p. weaker than BTC over 24 h»); the real pilot is the
  owner's decision.
Usage: dca_weak393.py lab.npz OUT.json"""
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
REL, GATE_N, GATE_Z = 0.02, 30, 2.0


def tag(x, tix, r24, cix):
    i = tix.get(int(x["t"]))
    j = cix.get(x["coin"], x["coin"] if isinstance(x["coin"], int) else None)
    if i is None or j is None or not np.isfinite(r24[j, i]) or not np.isfinite(r24[cix["BTC"], i]):
        return None
    rel = r24[j, i] - r24[cix["BTC"], i]
    if x["side"] == "L":
        return "W" if rel <= -REL else "O"
    return "W" if rel >= REL else "O"


def grp(xs):
    if not xs:
        return {"n": 0}
    hrs = [(int(x["closed_t"]) - int(x["t"])) / 3_600_000 for x in xs]
    d3 = sum(1 for x in xs if x["filled"] >= 4)
    return {"n": len(xs), "deep3": d3, "deep3_pct": round(100 * d3 / len(xs), 1),
            "so5_or_liq": sum(1 for x in xs if x["filled"] >= 6 or x["why"] == "ликвидация"),
            "tp_pct": round(100 * sum(1 for x in xs if x["why"] == "тейк") / len(xs), 1),
            "med_h": round(float(np.median(hrs)), 1), "p90_h": round(float(np.percentile(hrs, 90)), 1),
            "usd": round(sum(x["usd"] for x in xs), 1), "mean_pct": round(float(np.mean([x["pct"] for x in xs])), 2),
            "worst5": round(float(np.percentile([x["worst"] for x in xs], 5)), 2), "_pct": [x["pct"] for x in xs]}


def ztest(k1, n1, k0, n0):
    if not n1 or not n0:
        return None
    p = (k1 + k0) / (n1 + n0)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n0)) if 0 < p < 1 else 0
    return round((k1 / n1 - k0 / n0) / se, 2) if se else None


def welch(a, b):
    if len(a) < 2 or len(b) < 2:
        return None
    se = math.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b))
    return round((np.mean(a) - np.mean(b)) / se, 2) if se else None


def verdict(M, cf, side):
    out = {"halves": {}}
    fwd = rev = True
    for w in ("H1", "H2"):
        g = M[f"{cf}:{w}"][side]
        a, b = g["W"], g["O"]
        z = ztest(a.get("deep3", 0), a.get("n", 0), b.get("deep3", 0), b.get("n", 0))
        t = welch(a.get("_pct", []), b.get("_pct", []))
        out["halves"][w] = {"z_deep3": z, "t_mean_pct": t}
        enough = a.get("n", 0) >= GATE_N and b.get("n", 0) >= GATE_N and z is not None
        fwd &= enough and z >= GATE_Z
        rev &= enough and z <= -GATE_Z
    out["pass"], out["reverse"] = bool(fwd), bool(rev)
    return out


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    print(f"data {len(coins)} coins, {n} bars, end {time.strftime('%Y-%m-%d', time.gmtime(int(T[-1]) / 1000))}", flush=True)
    f = L1.features(D)
    C = D["P"][:, 3].astype(np.float64)
    r24 = np.full((K, n), np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        r24[:, 96:] = C[:, 96:] / C[:, :-96] - 1
    r24[~np.isfinite(r24)] = np.nan
    cix = {str(c): k for k, c in enumerate(coins)}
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
    res = {"marker": {}, "runs": {}, "untagged": {}}
    for w, (a_, b_) in WIN.items():
        i0, i1 = max(100, int(np.searchsorted(T, L1.ms(a_)))), int(np.searchsorted(T, L1.ms(b_)))
        for cf, base in CFG.items():
            cc = dict(base_c, base=base, S6="off")
            st, eq, ex = L1.sim(D, f, cc, sig, i0, i1, L1.gates(cc, f, n, K))
            m = L1.metrics(D, st, eq, ex, i0, i1, 0)
            res["runs"][f"{cf}:{w}"] = {"hon": m["hon"], "adv": m["adv"]}
            out, miss = {}, 0
            for side in ("L", "S"):
                g = {"W": [], "O": []}
                for x in st["closed"]:
                    if x["side"] != side:
                        continue
                    tg = tag(x, tix, r24, cix)
                    if tg is None:
                        miss += 1
                        continue
                    g[tg].append(x)
                out[side] = {k: grp(v) for k, v in g.items()}
            res["marker"][f"{cf}:{w}"] = out
            res["untagged"][f"{cf}:{w}"] = miss
            print(f"{cf}:{w} closed {len(st['closed'])} untagged {miss} end {m['hon']['end']} dd {m['hon']['dd']} liq {m['hon']['liq']} "
                  f"[{time.time() - t0:.0f}s]", flush=True)
    res["verdict"] = {f"{cf}:{side}": verdict(res["marker"], cf, side) for cf in CFG for side in ("L", "S")}
    for v in res["marker"].values():
        for g in v.values():
            for x in g.values():
                x.pop("_pct", None)
    print("VERDICT", json.dumps(res["verdict"]), flush=True)
    print("::notice title=393 verdict::" + " | ".join(
        f"{k} pass={x['pass']} rev={x['reverse']} " + " ".join(f"{h} z{y['z_deep3']} t{y['t_mean_pct']}" for h, y in x["halves"].items())
        for k, x in res["verdict"].items()), flush=True)
    for k in ("D:H1", "D:H2", "D:W0", "P:H1", "P:H2"):
        for side in ("L", "S"):
            g = res["marker"][k][side]
            print(f"::notice title=393 {k} {side}::" + " ; ".join(
                f"{t} n{g[t].get('n', 0)} deep3 {g[t].get('deep3_pct')}% so5/liq {g[t].get('so5_or_liq')} med {g[t].get('med_h')}h "
                f"tp {g[t].get('tp_pct')}% mean {g[t].get('mean_pct')}% w5 {g[t].get('worst5')}% ${g[t].get('usd')}" for t in ("W", "O")), flush=True)
    with open(outp, "w") as fh:
        json.dump(res, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
