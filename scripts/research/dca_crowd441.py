"""Backlog 441 (diary 28.12: 27.12 the real pilot held 5 shorts at once, 4 closed within 17 min on one BTC flush — one bet on BTC):
when >= 4 pilot bots are open on the same side, is the tail worse than when <= 2 are?
Research / paper only — money is not touched, nothing in the engine changes.

PRE-REGISTERED (written into this file 30.12.2026 ~01:20 UTC, before the first run; nothing changed after seeing results).
Pilot as in 435 (rules d3, 10 bots x $50, both sides, sleeve kill at marked equity <= $300), same harness
  (dca_safety_lab.sim = cnq/agents/dca_desk.py, fees 0.05 %, funding 0.01 %/8h, adverse extreme first, own safety layers off).
Class of a bot by the number of OPEN bots on its side at its open moment, itself included (others: opened at or before it and
  closed after it): CROWD = >= 4, SOLO = <= 2 (3 = not used).
Windows: consecutive 3-month sleeves from 2024-12-01 (2 years), H1 < 2025-12-01, H2 later; OLD 2022-12 ... 2024-11 description only.
Metrics per class: n, share >= 1 SO, share >= 2 SO (filled >= 3), liquidated %, mean $ per bot, p05 / mean of 'worst' (min unrealized $),
  plus per sleeve: max simultaneous same-side bots, and the worst summed unrealized of a same-side cluster (sum of 'worst' of the
  bots that were open together at a CROWD open — an upper bound, worst points need not coincide).
GATE (backlog 441: «хвост >= x1.5 хуже в обеих половинах»): in H1 and in H2 each: n(CROWD) >= 30, n(SOLO) >= 30,
  so2(CROWD) >= 1.5 x so2(SOLO) AND p05 worst(CROWD) <= 1.5 x p05 worst(SOLO) (both negative $).
  PASS -> only a CANDIDATE paper variant «<= N bots one side» on the DCA desk, tested separately; the real pilot — owner's yes only.
  FAIL -> no rule.
Usage: dca_crowd441.py lab.npz OUT.json"""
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
                bots.append({"per": per, "start": s, "coin": x["coin"], "side": side, "long": side > 0, "why": x["why"], "filled": int(x["filled"]),
                             "hold_h": round((int(x["closed_t"]) - int(x["t"])) / 3.6e6, 2), "liq": x["why"] == "ликвидация",
                             "worst": float(x.get("worst") or 0), "usd": float(x["usd"]), "t": int(x["t"]), "ct": int(x["closed_t"])})
                kept += 1
            print(f"{s} {per} bots {kept} {'KILL' if len(dead) else ''} eq_end {float(eq[fin[-1]]) if len(fin) else 0:.0f} [{time.time() - t0:.0f}s]",
                  flush=True)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        s_ms = L1.ms(f"{y:04d}-{m:02d}-01")

    # concurrency class per sleeve and side
    clusters = {}
    for (per_s) in sorted({x["start"] for x in bots}):
        xs = [x for x in bots if x["start"] == per_s]
        mx = 0
        for x in xs:
            same = [y for y in xs if y["side"] == x["side"] and y["t"] <= x["t"] < y["ct"]]
            x["nsame"] = len(same)
            mx = max(mx, len(same))
            x["cls"] = "CROWD" if len(same) >= 4 else ("SOLO" if len(same) <= 2 else "MID")
            if len(same) >= 4:
                s_w = sum(y["worst"] for y in same)
                clusters[per_s] = min(clusters.get(per_s, 0.0), s_w)
        clusters[per_s + ":max_same"] = mx
    print("clusters", json.dumps(clusters), flush=True)
    TAKE = lambda x: (not x["liq"]) and ("тейк" in str(x["why"]).lower() or "take" in str(x["why"]).lower() or x["why"] in ("tp", "цель"))
    whys = {}
    for x in bots:
        whys[x["why"]] = whys.get(x["why"], 0) + 1
    print("close reasons", json.dumps(whys, ensure_ascii=False), flush=True)

    def summ(xs):
        if not xs:
            return {"n": 0}
        N = len(xs)
        tk = [x["hold_h"] for x in xs if TAKE(x)]
        bh = sum(x["hold_h"] for x in xs)
        return {"n": N, "n_take": len(tk),
                "take_med_h": round(float(np.median(tk)), 2) if tk else None,
                "take_p75_h": round(float(np.percentile(tk, 75)), 2) if tk else None,
                "so1_pct": round(100 * sum(x["filled"] >= 2 for x in xs) / N, 2),
                "so2_pct": round(100 * sum(x["filled"] >= 3 for x in xs) / N, 2),
                "liq_pct": round(100 * sum(x["liq"] for x in xs) / N, 2),
                "usd_mean": round(float(np.mean([x["usd"] for x in xs])), 3), "worst_mean": round(float(np.mean([x["worst"] for x in xs])), 3), "worst_p05": round(float(np.percentile([x["worst"] for x in xs], 5)), 3),
                "usd_per_bot_h": round(float(sum(x["usd"] for x in xs)) / bh, 4) if bh else None}

    def mw_p(a, b):
        """one-sided P(a stochastically larger than b), Mann-Whitney U, normal approximation"""
        if not a or not b:
            return None
        allv = sorted([(v, 0) for v in a] + [(v, 1) for v in b])
        ranks, i = {}, 0
        r = np.zeros(len(allv))
        while i < len(allv):
            j = i
            while j + 1 < len(allv) and allv[j + 1][0] == allv[i][0]:
                j += 1
            r[i:j + 1] = (i + j) / 2 + 1
            i = j + 1
        ra = sum(r[k] for k in range(len(allv)) if allv[k][1] == 0)
        n1, n2 = len(a), len(b)
        u = ra - n1 * (n1 + 1) / 2
        mu, sd = n1 * n2 / 2, math.sqrt(n1 * n2 * (n1 + n2 + 1) / 12)
        z = (u - mu) / sd if sd else 0
        return round(0.5 * math.erfc(z / math.sqrt(2)), 5)

    R, G = {}, {}
    for per in ("MAIN", "H1", "H2", "OLD"):
        inper = lambda x: x["per"] == per or (per == "MAIN" and x["per"] != "OLD")
        for cls in ("CROWD", "SOLO", "MID"):
            R[f"{per}:{cls}"] = summ([x for x in bots if x["cls"] == cls and inper(x)])
            R[f"{per}:{cls}_LONG"] = summ([x for x in bots if x["cls"] == cls and x["long"] and inper(x)])
            R[f"{per}:{cls}_SHORT"] = summ([x for x in bots if x["cls"] == cls and not x["long"] and inper(x)])
        cr, so = R[f"{per}:CROWD"], R[f"{per}:SOLO"]
        r_so2 = round(cr["so2_pct"] / so["so2_pct"], 2) if cr.get("n") and so.get("n") and so["so2_pct"] else None
        r_w = round(cr["worst_p05"] / so["worst_p05"], 2) if cr.get("n") and so.get("n") and so["worst_p05"] < 0 else None
        ok = bool(cr.get("n", 0) >= 30 and so.get("n", 0) >= 30 and r_so2 is not None and r_so2 >= 1.5 and r_w is not None and r_w >= 1.5)
        G[per] = {"ok": ok, "so2_ratio": r_so2, "worst_p05_ratio": r_w}
    gate = all(G[p]["ok"] for p in ("H1", "H2"))
    verdict = {"pass": gate, "by_period": G}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=441 verdict::PASS={gate} " + json.dumps(verdict), flush=True)
    for per in ("MAIN", "H1", "H2", "OLD"):
        print(f"::notice title=441 {per}::" + " ; ".join(f"{cls} " + json.dumps(R[f'{per}:{cls}']) for cls in ("CROWD", "SOLO", "MID", "CROWD_LONG", "SOLO_LONG", "CROWD_SHORT", "SOLO_SHORT")), flush=True)
    print("::notice title=441 clusters::" + json.dumps(clusters), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "close_reasons": whys, "clusters": clusters}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
