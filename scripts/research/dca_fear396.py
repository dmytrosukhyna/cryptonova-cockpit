"""Backlog 396 (diary 17.12): DCA SHORT bots opened at EXTREME FEAR. Do pilot-style short bots opened when Fear & Greed ≤ 10 go deeper
(more safety orders) / worse than short bots opened at fear > 20? Example 16–17.12: ADA/ARB shorts closed in ≤ 1 h, BNB/DOGE averaged up on a
+6.8 % bounce. Research / paper only.

PRE-REGISTERED (written into this file 17.12.2026 ~19:20 UTC, before the first run; nothing changed after seeing results):
Data: lab.npz (Binance USDT-M 15m, 2022-11 → the archive end, newest research-loop-data) + alternative.me Fear & Greed (value dated D is
  known at 00:00 UTC of D; a bot opened at bar close time t gets the F&G of t's UTC date). Engine: dca_safety_lab.sim (= cnq/agents/dca_desk.py,
  fees 0.05 %, funding 0.01 %/8h, isolated, adverse extreme first). Entries: d1 RSI(14) 25/75 + Bollinger on 15m, only the 16 pilot coins.
  Configs: D = d1 (20 × $250, the pilot ladder) — PRIMARY; P = the real pilot (5 × $50) — check.
Groups: X = F&G ≤ 10 («extreme fear»), N = F&G > 20; 11–20 reported apart (M). PRIMARY side = shorts (the live pilot is short-only since 16.12);
  longs reported as a mirror (description only).
deep3 = bot closed with ≥ 3 safety orders filled (filled ≥ 4). Also: ≥ 2 SO share, median hours to close, TP share, 5th pct worst, mean %, $.
Windows (a fresh desk each): W0 2022-11-20 → 2024-12-01 (reported apart), H1 2024-12-01 → 2025-12-01, H2 2025-12-01 → the end.
TEST «shorts at extreme fear are worse» (D config, shorts): in BOTH H1 and H2: n(X) ≥ 30, n(N) ≥ 30, deep3%(X) − deep3%(N) ≥ 5 p.p. and
  two-proportion z ≥ 2. Opposite (X better by ≥ 5 p.p., z ≤ −2 both halves) = «reverse».
Passing earns only a ДЕМО filter «DCA shorts only at fear > 10» on the d-desks; the real pilot is the owner's decision.
Usage: dca_fear396.py lab.npz OUT.json"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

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
GATE_N, GATE_Z, GATE_PP = 30, 2.0, 5.0


def fng():
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://api.alternative.me/fng/?limit=0&format=json",
                                                               headers={"User-Agent": "cnq-research"}), timeout=60) as r:
                d = json.loads(r.read())["data"]
            return {datetime.fromtimestamp(int(x["timestamp"]), timezone.utc).date(): float(x["value"]) for x in d}
        except Exception:  # noqa: BLE001
            time.sleep(3 + 3 * i)
    raise RuntimeError("fng unavailable")


def tag(x, FG):
    v = FG.get(datetime.fromtimestamp(int(x["t"]) / 1000, timezone.utc).date())
    if v is None:
        return None
    return "X" if v <= 10 else ("M" if v <= 20 else "N")


def grp(xs):
    if not xs:
        return {"n": 0}
    hrs = [(int(x["closed_t"]) - int(x["t"])) / 3_600_000 for x in xs]
    d3 = sum(1 for x in xs if x["filled"] >= 4)
    d2 = sum(1 for x in xs if x["filled"] >= 3)
    return {"n": len(xs), "deep3": d3, "deep3_pct": round(100 * d3 / len(xs), 1), "deep2_pct": round(100 * d2 / len(xs), 1),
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
        a, b = g["X"], g["N"]
        z = ztest(a.get("deep3", 0), a.get("n", 0), b.get("deep3", 0), b.get("n", 0))
        t = welch(a.get("_pct", []), b.get("_pct", []))
        pp = round(a["deep3_pct"] - b["deep3_pct"], 1) if a.get("n") and b.get("n") else None
        out["halves"][w] = {"z_deep3": z, "pp": pp, "t_mean_pct": t}
        enough = a.get("n", 0) >= GATE_N and b.get("n", 0) >= GATE_N and z is not None
        fwd &= enough and z >= GATE_Z and pp >= GATE_PP
        rev &= enough and z <= -GATE_Z and pp <= -GATE_PP
    out["pass"], out["reverse"] = bool(fwd), bool(rev)
    return out


def run(path, outp):
    t0 = time.time()
    FG = fng()
    print(f"fng {len(FG)} days, {min(FG)} → {max(FG)}", flush=True)
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    print(f"data {len(coins)} coins, {n} bars, end {time.strftime('%Y-%m-%d', time.gmtime(int(T[-1]) / 1000))}", flush=True)
    f = L1.features(D)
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
                g = {"X": [], "M": [], "N": []}
                for x in st["closed"]:
                    if x["side"] != side:
                        continue
                    tg = tag(x, FG)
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
    print("::notice title=396 verdict::" + " | ".join(
        f"{k} pass={x['pass']} rev={x['reverse']} " + " ".join(f"{h} z{y['z_deep3']} t{y['t_mean_pct']}" for h, y in x["halves"].items())
        for k, x in res["verdict"].items()), flush=True)
    for k in ("D:H1", "D:H2", "D:W0", "P:H1", "P:H2"):
        for side in ("L", "S"):
            g = res["marker"][k][side]
            print(f"::notice title=396 {k} {side}::" + " ; ".join(
                f"{t} n{g[t].get('n', 0)} deep3 {g[t].get('deep3_pct')}% deep2 {g[t].get('deep2_pct')}% so5/liq {g[t].get('so5_or_liq')} med {g[t].get('med_h')}h "
                f"tp {g[t].get('tp_pct')}% mean {g[t].get('mean_pct')}% w5 {g[t].get('worst5')}% ${g[t].get('usd')}" for t in ("X", "M", "N")), flush=True)
    with open(outp, "w") as fh:
        json.dump(res, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
