"""Backlog 441 (diary 28.12: on 27.12 the real pilot held 5 shorts at once and 4 of them closed within 17 min on one BTC flush — they were
one bet on BTC): are bots opened into a "crowd" of ≥ 4 open bots on the same side worse in the tail than bots opened with ≤ 2?
Research / paper only — money is not touched, nothing in the engine changes.

PRE-REGISTERED (written into this file 28.12.2026 ~13:25 UTC, committed before the first run; nothing changed after seeing results).
Pilot as it trades now (dca_real_1202: rules d3, 10 bots × $50, both sides, sleeve kill at marked equity ≤ $300). Same harness as
  430/432/435 (dca_safety_lab.sim = cnq/agents/dca_desk.py, fees 0.05 %, funding 0.01 %/8h, adverse extreme first, own safety layers off).
Crowd of a bot = number of bots of the SAME side open right after it opens (itself included; bots opened on the same bar count),
  counted inside the same 3-month sleeve simulation from the closed-bot list (open t ≤ bot t < closed_t).
Classes: C4 = crowd ≥ 4; C2 = crowd ≤ 2; C3 = crowd 3 (description only).
Windows: consecutive 3-month sleeves from 2024-12-01 (2 years), H1 < 2025-12-01, H2 later; OLD 2022-12 … 2024-11 description only.
Metrics per class: n, share with ≥ 2 safety orders (filled ≥ 3), share ≥ 1 SO, liquidated %, mean $ per bot, mean worst open $ per bot,
  5th pct worst $; plus per "cluster event" (a moment when same-side crowd reaches ≥ 4): sum of worst $ of the bots in it (description).
GATE (backlog 441): in MAIN, H1 and H2 each: n(C4) ≥ 30 and n(C2) ≥ 30, and the tail is ≥ × 1.5 worse in C4:
  so2(C4) ≥ 1.5 × so2(C2) AND mean worst $ (C4) ≤ 1.5 × mean worst $ (C2) (worst is negative); hypergeometric one-sided p on so2 reported.
  PASS → only a CANDIDATE paper rule «≤ N bots of one side» on the DCA desk, tested separately; the real pilot — owner's yes only.
  FAIL → no rule.
Usage: dca_cluster441.py lab.npz OUT.json"""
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


def rel24(P, bj, w=96):
    """→ (K, n) array: coin 24 h return minus BTC 24 h return on 15m closes (nan where unknown)"""
    c = P[:, 3, :].astype(np.float64)
    r = np.full(c.shape, np.nan)
    with np.errstate(all="ignore"):
        r[:, w:] = c[:, w:] / c[:, :-w] - 1
    return r - r[bj][None, :]


def bounce_flags(P, w=96, rec=24, up=1.015):
    """→ bool array: close ≥ up × min(low[k−w … k]) and that low is within the last rec bars"""
    l, c = P[2].astype(np.float64), P[3].astype(np.float64)
    n = len(c)
    out = np.zeros(n, bool)
    if n > w:
        from numpy.lib.stride_tricks import sliding_window_view as sw
        W = sw(np.where(np.isfinite(l), l, np.inf), w + 1)   # W[j] = l[j … j+w] → bar k = j + w
        am = np.argmin(W, axis=1)
        mn = W[np.arange(len(W)), am]
        age = w - am
        out[w:] = (c[w:] >= up * mn) & (age <= rec)
    return out


def ext_flags(P, w=288):
    """→ (hi, lo) bool arrays: close at/above the max high (at/below the min low) of the previous w bars"""
    h, l, c = P[1].astype(np.float64), P[2].astype(np.float64), P[3].astype(np.float64)
    n = len(c)
    hi, lo = np.zeros(n, bool), np.zeros(n, bool)
    if n > w:
        from numpy.lib.stride_tricks import sliding_window_view as sw
        mh = np.nanmax(sw(h[:-1], w), axis=1)   # mh[j] = max h[j … j+w−1] → for bar k = j + w
        ml = np.nanmin(sw(l[:-1], w), axis=1)
        hi[w:] = c[w:] >= mh
        lo[w:] = c[w:] <= ml
    return hi, lo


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
    bj = coins.index("BTC")
    print(f"data {len(coins)} coins, {n} bars, end {end_day}", flush=True)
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
                tt = time.gmtime(int(x["t"]) / 1000)
                wd, hr = tt.tm_wday, tt.tm_hour   # Mon=0 … Sun=6
                cls = "WE" if wd in (5, 6) else "WD"
                bots.append({"per": per, "start": s, "t": int(x["t"]), "ct": int(x["closed_t"]), "coin": x["coin"], "side": side, "long": side > 0, "why": x["why"], "filled": int(x["filled"]),
                             "hold_h": round((int(x["closed_t"]) - int(x["t"])) / 3.6e6, 2), "liq": x["why"] == "ликвидация",
                             "worst": float(x.get("worst") or 0), "usd": float(x["usd"])})
                kept += 1
            print(f"{s} {per} bots {kept} {'KILL' if len(dead) else ''} eq_end {float(eq[fin[-1]]) if len(fin) else 0:.0f} [{time.time() - t0:.0f}s]",
                  flush=True)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        s_ms = L1.ms(f"{y:04d}-{m:02d}-01")

    # crowd per bot inside its own sleeve simulation
    by = {}
    for x in bots:
        by.setdefault((x["start"], x["side"]), []).append(x)
    for xs in by.values():
        for x in xs:
            x["crowd"] = sum(1 for y in xs if y["t"] <= x["t"] < y["ct"])
            x["cls"] = "C4" if x["crowd"] >= 4 else ("C3" if x["crowd"] == 3 else "C2")
    whys = {}
    for x in bots:
        whys[x["why"]] = whys.get(x["why"], 0) + 1
    print("close reasons", json.dumps(whys, ensure_ascii=False), flush=True)

    def summ(xs):
        if not xs:
            return {"n": 0}
        N = len(xs)
        w = [x["worst"] for x in xs]
        return {"n": N,
                "so1_pct": round(100 * sum(x["filled"] >= 2 for x in xs) / N, 2),
                "so2_pct": round(100 * sum(x["filled"] >= 3 for x in xs) / N, 2),
                "so2_n": sum(x["filled"] >= 3 for x in xs),
                "liq_pct": round(100 * sum(x["liq"] for x in xs) / N, 2),
                "usd_mean": round(float(np.mean([x["usd"] for x in xs])), 3),
                "worst_mean": round(float(np.mean(w)), 3),
                "worst_p5": round(float(np.percentile(w, 5)), 3),
                "hold_med_h": round(float(np.median([x["hold_h"] for x in xs])), 2)}

    def clusters(xs):
        """moments when a same-side crowd reaches ≥ 4: sum of worst $ of the bots open then (each bot counted in one event)"""
        out, used = [], set()
        for (s, sd), ys in by.items():
            ys = sorted(ys, key=lambda y: y["t"])
            for y in ys:
                if y["crowd"] >= 4 and id(y) not in used:
                    grp = [z for z in ys if z["t"] <= y["t"] < z["ct"] and id(z) not in used]
                    for z in grp:
                        used.add(id(z))
                    if xs(y):
                        out.append(sum(z["worst"] for z in grp))
        return {"n": len(out), "sum_worst_med": round(float(np.median(out)), 2) if out else None,
                "sum_worst_min": round(float(min(out)), 2) if out else None}

    R, G = {}, {}
    for per in ("MAIN", "H1", "H2", "OLD"):
        inper = lambda x, per=per: x["per"] == per or (per == "MAIN" and x["per"] != "OLD")
        for cls in ("C4", "C3", "C2"):
            R[f"{per}:{cls}"] = summ([x for x in bots if x["cls"] == cls and inper(x)])
            R[f"{per}:{cls}_LONG"] = summ([x for x in bots if x["cls"] == cls and x["long"] and inper(x)])
            R[f"{per}:{cls}_SHORT"] = summ([x for x in bots if x["cls"] == cls and not x["long"] and inper(x)])
        R[f"{per}:CLUSTERS"] = clusters(inper)
        c4, c2 = R[f"{per}:C4"], R[f"{per}:C2"]
        ok = bool(c4.get("n", 0) >= 30 and c2.get("n", 0) >= 30 and c4["so2_pct"] >= 1.5 * c2["so2_pct"]
                  and c4["worst_mean"] <= 1.5 * c2["worst_mean"])
        G[per] = {"ok": ok,
                  "so2_ratio": round(c4["so2_pct"] / c2["so2_pct"], 2) if c4.get("n") and c2.get("so2_pct") else None,
                  "worst_ratio": round(c4["worst_mean"] / c2["worst_mean"], 2) if c4.get("n") and c2.get("worst_mean") else None,
                  "hyper_p_so2": hyper_p(c4.get("so2_n", 0), c4.get("n", 0), c2.get("so2_n", 0), c2.get("n", 0)) if c4.get("n") and c2.get("n") else None}
    gate = all(G[p]["ok"] for p in ("MAIN", "H1", "H2"))
    verdict = {"pass": gate, "by_period": G}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=441 verdict::PASS={gate} " + json.dumps(verdict), flush=True)
    for per in ("MAIN", "H1", "H2", "OLD"):
        print(f"::notice title=441 {per}::" + " ; ".join(f"{cls} " + json.dumps(R[f'{per}:{cls}']) for cls in ("C4", "C3", "C2", "C4_LONG", "C2_LONG", "C4_SHORT", "C2_SHORT", "CLUSTERS")), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "close_reasons": whys}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
