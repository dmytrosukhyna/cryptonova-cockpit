"""Backlog 422 (from 420's side note, found AFTER looking): when BTC ITSELF closes a 15m bar at a fresh 72 h extreme AGAINST the bot's
side (a short opened while BTC closes ≥ its 72 h high; a long while BTC closes ≤ its 72 h low), do DCA bots go to LIQUIDATION much more
often than other bots? On the 18 pilot coins 2022-12 … 2026-12 (all already seen): liq 1.9 % vs 0.6 % (n 580), mean −$0.73 vs −$0.10.
That sample is spent, and lab.npz starts 2022-11-20, so there is no older history. Research / paper only — money is not touched.

PRE-REGISTERED (written 25.12.2026 ~07:30 UTC, before any run of THIS test; nothing changed after seeing results):
HOLDOUT = the lab coins NOT traded by the pilot (lab 30 coins minus okx_dca.COINS, i.e. the 12 others) — never looked at for this
  question. Same harness as 415/420 (rules d3 as the pilot now, 10 × $50, dca_safety_lab.sim = cnq/agents/dca_desk.py code, fees 0.05 %,
  funding 0.01 %/8 h, sleeve kill at marked equity ≤ $300), signals RSI/BB d3, but only holdout coins may open bots.
  Caveat written in advance: the BTC events are the same timestamps as in the spent sample, so the holdout is new coins, not new time.
Class per closed bot: BTC_EXT = short with BTC close[k] ≥ max(BTC high[k−288 … k−1]) or long with BTC close[k] ≤ min(BTC low …), k−1 or k
  (entry mapping slack as in 415/420); BTC_IN = every other bot.
Windows: 3-month sleeves from 2022-12-01; H1 = 12.2024–11.2025, H2 = 12.2025 → end; OLD = 12.2022–11.2024; ALL = all three.
PRIMARY metric: share liquidated. GATE (all of):
  (1) ALL: n(BTC_EXT) ≥ 100 and liquidations(BTC_EXT) ≥ 5;
  (2) ALL: liq share BTC_EXT ≥ 2 × BTC_IN;
  (3) liq ratio > 1 in each of OLD, H1, H2 (where BTC_IN has ≥ 1 liquidation; if BTC_IN has 0 and BTC_EXT > 0 counts as > 1;
      if both 0 → that period fails);
  (4) mean $ per bot BTC_EXT < BTC_IN in ALL.
  Also reported, not gated: ≥ 4 safety orders share, the $ a «skip entry while BTC is at a 72 h extreme against it» rule would have
  saved (sum $ of BTC_EXT bots, sign flipped; no capital interaction), one-sided hypergeometric p for liquidations.
PASS → only a CANDIDATE for a paper DCA desk + forward record on the real pilot (the real pilot changes only with the owner's yes);
FAIL → no rule, the side note is closed.
Usage: dca_btcext422.py lab.npz OUT.json"""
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
    EX = {j: ext_flags(D["P"][j]) for j in range(K)}
    bj = coins.index("BTC")
    ev = {1: int(EX[bj][0].sum()), -1: int(EX[bj][1].sum())}
    print(f"data {len(coins)} coins, {n} bars, end {end_day}; BTC bars at 72h high {ev[1]} low {ev[-1]}", flush=True)
    f = L1.features(D)
    use = [c for c in coins if c not in OD.COINS]   # HOLDOUT: the coins the pilot does not trade
    print("holdout coins", use, flush=True)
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
                jc = coins.index(x["coin"])
                hi, lo = EX[jc]
                bhi, blo = EX[bj]
                ext = (side < 0 and any(hi[q] for q in ks)) or (side > 0 and any(lo[q] for q in ks))
                bext = (side < 0 and any(bhi[q] for q in ks)) or (side > 0 and any(blo[q] for q in ks))
                cls = "AGAINST" if ext else "OUT"
                bots.append({"per": per, "start": s, "coin": x["coin"], "side": side, "cls": cls, "btc_ext": bool(bext), "filled": int(x["filled"]),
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
    for per in ("H1", "H2", "MAIN", "OLD", "ALL"):
        inper = lambda x: x["per"] == per or (per == "MAIN" and x["per"] != "OLD") or per == "ALL"
        for cls in ("AGAINST", "OUT"):
            R[f"{per}:{cls}"] = summ([x for x in bots if x["cls"] == cls and inper(x)])
        R[f"{per}:BTC_EXT"] = summ([x for x in bots if x["btc_ext"] and inper(x)])
        R[f"{per}:BTC_IN"] = summ([x for x in bots if not x["btc_ext"] and inper(x)])

    def lr(per):
        a, o = R[f"{per}:BTC_EXT"], R[f"{per}:BTC_IN"]
        if not a.get("n") or not o.get("n"):
            return None
        if o["liq_pct"] == 0:
            return math.inf if a["liq_pct"] > 0 else 0.0
        return round(a["liq_pct"] / o["liq_pct"], 2)
    a, o = R["ALL:BTC_EXT"], R["ALL:BTC_IN"]
    liq_n = lambda xs: sum(x["liq"] for x in xs)
    allb = [x for x in bots]
    a_liq = liq_n([x for x in allb if x["btc_ext"]]); o_liq = liq_n([x for x in allb if not x["btc_ext"]])
    rr = {p: lr(p) for p in ("ALL", "OLD", "H1", "H2", "MAIN")}
    g1 = a.get("n", 0) >= 100 and a_liq >= 5
    g2 = rr["ALL"] is not None and rr["ALL"] >= 2
    g3 = all((rr[p] or 0) > 1 for p in ("OLD", "H1", "H2"))
    g4 = bool(a.get("n") and o.get("n") and a["usd_mean"] < o["usd_mean"])
    gate = bool(g1 and g2 and g3 and g4)
    verdict = {"pass": gate, "gates": [bool(g1), bool(g2), bool(g3), g4], "liq_ratio": {k: (str(v) if v == math.inf else v) for k, v in rr.items()},
               "liq_n": {"ext": a_liq, "in": o_liq}, "n_ext": a.get("n", 0), "n_in": o.get("n", 0),
               "p_liq_one_sided": hyper_p(a_liq, a.get("n", 0), o_liq, o.get("n", 0)) if a.get("n") else None,
               "skip_rule_saves_usd": round(-a.get("usd_sum", 0), 2) if a.get("n") else 0, "btc_ext_bars": {"high": ev[1], "low": ev[-1]}}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=422 verdict::PASS={gate} " + json.dumps(verdict), flush=True)
    for per in ("ALL", "OLD", "H1", "H2"):
        print(f"::notice title=422 {per}::" + " ; ".join(f"{cls} " + json.dumps(R[f'{per}:{cls}']) for cls in ("BTC_EXT", "BTC_IN")), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "bots": bots}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
