"""Backlog 432 (watch 27.12: the real pilot opened shorts BNB (Sat) and SUI (Sun 06:15 UTC) inside a flat weekend range; question
before Monday): do REAL-pilot DCA bots opened in the «week-open» window — Sunday 18:00 UTC … Monday 08:00 UTC, when CME futures and
Asia reopen and a weekend range often breaks — go into ≥ 2 safety orders more often than bots opened on ordinary weekdays?
Research / paper only — money is not touched, nothing in the engine changes.

PRE-REGISTERED (written into this file 27.12.2026 ~07:20 UTC, before the first run; nothing changed after seeing results):
Pilot as it trades now (dca_real_1202: rules d3, 10 bots × $50, both sides, sleeve kill at marked equity ≤ $300). Same harness as 430
  (dca_safety_lab.sim = cnq/agents/dca_desk.py, fees 0.05 %, funding 0.01 %/8h, adverse extreme first, own safety layers off).
All closed bots (longs and shorts, all pilot coins). Class by the UTC open time of the bot:
  OPEN = Sun 18:00 … Mon 07:59; WKND = Sat 00:00 … Sun 17:59; WEEK = every other time (Mon 08:00 … Fri 23:59).
Windows: consecutive 3-month sleeves from 2024-12-01 (last 2 years), H1 < 2025-12-01, H2 later; OLD 2022-12 … 2024-11 description only.
PRIMARY metric: share of bots with ≥ 2 safety orders (filled ≥ 3). Also: median hold, > 6 h, ≥ 4 SO, liquidated, worst, mean P/L $.
GATE (backlog 432): MAIN n(OPEN) ≥ 30 AND n(WEEK) ≥ 30 AND primary(OPEN) ≥ 1.5 × primary(WEEK) AND ratio > 1 in both H1 and H2.
  One-sided hypergeometric p reported. WKND vs WEEK — description only (no gate).
  PASS → only a CANDIDATE paper variant «без новых ботов вс 18:00 – пн 08:00 UTC» on the DCA desk (real pilot — owner's yes only);
  FAIL → no rule.
Usage: dca_sunopen432.py lab.npz OUT.json"""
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
                if (wd == 6 and hr >= 18) or (wd == 0 and hr < 8):
                    cls = "AGAINST"   # OPEN window (kept the 430 key name for the shared summary code)
                elif wd == 5 or wd == 6:
                    cls = "WKND"
                else:
                    cls = "OUT"       # WEEK
                bots.append({"per": per, "start": s, "coin": x["coin"], "side": side, "cls": cls, "btc_ext": side > 0, "filled": int(x["filled"]),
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
        return {"n": N, "prim_pct": round(100 * sum(x["filled"] >= 3 for x in xs) / N, 2),
                "prim_n": sum(x["filled"] >= 3 for x in xs), "hold_med_h": round(float(np.median([x["hold_h"] for x in xs])), 2),
                "so2_pct": round(100 * sum(x["filled"] >= 3 for x in xs) / N, 2),
                "hold6h_pct": round(100 * sum(x["hold_h"] > 6 for x in xs) / N, 2), "so4_pct": round(100 * sum(x["filled"] >= 5 for x in xs) / N, 2),
                "so3_pct": round(100 * sum(x["filled"] >= 4 for x in xs) / N, 2),
                "hold4h_pct": round(100 * sum(x["hold_h"] > 4 for x in xs) / N, 2),
                "liq_pct": round(100 * sum(x["liq"] for x in xs) / N, 2), "worst_mean": round(float(np.mean([x["worst"] for x in xs])), 2),
                "usd_mean": round(float(np.mean([x["usd"] for x in xs])), 3), "usd_sum": round(float(sum(x["usd"] for x in xs)), 2),
                "so4_n": sum(x["filled"] >= 5 for x in xs)}
    R = {}
    for per in ("H1", "H2", "MAIN", "OLD"):
        inper = lambda x: x["per"] == per or (per == "MAIN" and x["per"] != "OLD")
        for cls in ("AGAINST", "OUT", "WKND"):
            R[f"{per}:{cls}"] = summ([x for x in bots if x["cls"] == cls and inper(x)])
        R[f"{per}:LONG"] = summ([x for x in bots if x["btc_ext"] and inper(x)])
        R[f"{per}:SHORT"] = summ([x for x in bots if not x["btc_ext"] and inper(x)])
        R[f"{per}:OPEN_LONG"] = summ([x for x in bots if x["cls"] == "AGAINST" and x["btc_ext"] and inper(x)])
        R[f"{per}:OPEN_SHORT"] = summ([x for x in bots if x["cls"] == "AGAINST" and not x["btc_ext"] and inper(x)])

    def ratio(per):
        a, o = R[f"{per}:AGAINST"], R[f"{per}:OUT"]
        if not a.get("n") or not o.get("n"):
            return None
        return round(a["prim_pct"] / o["prim_pct"], 2) if o["prim_pct"] else (math.inf if a["prim_pct"] else None)
    a, o = R["MAIN:AGAINST"], R["MAIN:OUT"]
    rr = {p: ratio(p) for p in ("MAIN", "H1", "H2", "OLD")}
    gate = bool(a.get("n", 0) >= 30 and o.get("n", 0) >= 30 and rr["MAIN"] is not None and rr["MAIN"] >= 1.5 and all((rr[h] or 0) > 1 for h in ("H1", "H2")))
    verdict = {"pass": gate, "ratio": rr, "n_against": a.get("n", 0),
               "p_one_sided": hyper_p(a.get("prim_n", 0), a.get("n", 0), o.get("prim_n", 0), o.get("n", 0)) if a.get("n") else None,
               "wknd_ratio": {p: (round(R[f"{p}:WKND"]["prim_pct"] / R[f"{p}:OUT"]["prim_pct"], 2) if R[f"{p}:WKND"].get("n") and R[f"{p}:OUT"].get("prim_pct") else None) for p in ("MAIN", "H1", "H2", "OLD")}}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=432 verdict::PASS={gate} " + json.dumps(verdict), flush=True)
    for per in ("MAIN", "H1", "H2", "OLD"):
        print(f"::notice title=432 {per}::" + " ; ".join(f"{cls} " + json.dumps(R[f'{per}:{cls}']) for cls in ("AGAINST", "OUT", "WKND", "LONG", "SHORT", "OPEN_LONG", "OPEN_SHORT")), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "bots": bots}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
