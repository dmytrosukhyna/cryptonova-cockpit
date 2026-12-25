"""Backlog 423 (tech scout 25.12): Kitron & Wengrowicz, «Short-horizon mean reversion in cryptocurrency markets» (arXiv 2608.21888):
on 15m Binance bars the reversal after a move is STRONGER when the move went WITH the taker flow (AUC 0.540) and weaker when it went
AGAINST it (0.519). The DCA pilot is a reversal bet on the closed 15m bar (RSI 25/75 + Bollinger). Question: do pilot bots opened after a
bar whose move came WITH the taker flow (a short after buyers were aggressive, a long after sellers were) reach the take faster and need
fewer safety orders than bots opened after an AGAINST-flow bar? Research / paper only — money is not touched.

PRE-REGISTERED (written 25.12.2026 ~13:10 UTC, before any run of THIS test; nothing changed after seeing results):
Data: lab.npz has taker-buy QUOTE volume for BTC only (Binance klines col 10) and quote volume per coin. So the flow of the signal bar is
  measured on BTC (market flow proxy) for every coin: s = taker_buy_quote(BTC, q) / volume_quote(BTC, q), q = the latest bar in
  (k−1, k) with the coin's d3 signal (k = bar of the bot's entry time; same mapping slack as 415/420/422).
Class per closed bot: WITH = short and s > 0.5, or long and s < 0.5; AGAINST = short and s < 0.5, or long and s > 0.5; s missing → NA (dropped).
Harness: same as 415/420/422 (rules d3 as the pilot now, 10 × $50, dca_safety_lab.sim = cnq/agents/dca_desk.py code, fees 0.05 %,
  funding 0.01 %/8 h, sleeve kill at marked equity ≤ $300), 3-month sleeves from 2022-12-01; OLD = 12.2022–11.2024, H1 = 12.2024–11.2025,
  H2 = 12.2025 → end; ALL.
Two coin sets, run separately: PILOT = okx_dca.COINS (gated), HOLD = the 12 other lab coins (replication only).
Metrics: mean hold hours (PRIMARY 1), share with ≥ 4 safety orders (filled ≥ 5, PRIMARY 2), liquidations, mean $ per bot.
GATE (all of): (1) PILOT ALL n(WITH) ≥ 200 and n(AGAINST) ≥ 200;
  (2) PILOT ALL: hold(WITH) ≤ 0.8 × hold(AGAINST) AND so4(WITH) ≤ 0.8 × so4(AGAINST);
  (3) PILOT: both ratios < 1 in each of OLD, H1, H2;
  (4) HOLD ALL: both ratios < 1.
  Also reported, not gated: the same on BTC bots only (BTC's own flow, exact), strong flow |s − 0.5| ≥ 0.05, median s.
PASS → only a CANDIDATE paper DCA variant «prefer / size up WITH-flow entries» (the real pilot changes only with the owner's yes);
FAIL → no rule. Usage: dca_flow423.py lab.npz OUT.json"""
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





def sim_set(D, f, S, keep, s_arr, label):
    T = D["T"]; coins = list(D["coins"]); n, K = len(T), D["P"].shape[0]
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
    t0 = time.time()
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
                jc = coins.index(x["coin"])
                qs = [q for q in (k, k - 1) if 0 <= q < n and S[jc, q] != 0]
                q = qs[0] if qs else k
                sv = float(s_arr[q]) if 0 <= q < n else float("nan")
                side = 1 if x["side"] in ("L", "long", 1, "buy") else -1
                own = None
                if x["coin"] == "BTC":
                    own = sv
                if not math.isfinite(sv):
                    cls = "NA"
                else:
                    cls = "WITH" if (side < 0 and sv > 0.5) or (side > 0 and sv < 0.5) else "AGAINST"
                bots.append({"set": label, "per": per, "start": s, "coin": x["coin"], "side": side, "cls": cls, "s": sv,
                             "strong": bool(math.isfinite(sv) and abs(sv - 0.5) >= 0.05), "filled": int(x["filled"]),
                             "hold_h": round((int(x["closed_t"]) - int(x["t"])) / 3.6e6, 2), "liq": x["why"] == "ликвидация",
                             "worst": float(x.get("worst") or 0), "usd": float(x["usd"])})
                kept += 1
            print(f"{label} {s} {per} bots {kept} {'KILL' if len(dead) else ''} [{time.time() - t0:.0f}s]", flush=True)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        s_ms = L1.ms(f"{y:04d}-{m:02d}-01")
    return bots


def summ(xs):
    if not xs:
        return {"n": 0}
    N = len(xs)
    return {"n": N, "hold_mean": round(float(np.mean([x["hold_h"] for x in xs])), 2),
            "hold_median": round(float(np.median([x["hold_h"] for x in xs])), 2),
            "so4_pct": round(100 * sum(x["filled"] >= 5 for x in xs) / N, 2),
            "liq_pct": round(100 * sum(x["liq"] for x in xs) / N, 2),
            "usd_mean": round(float(np.mean([x["usd"] for x in xs])), 3), "usd_sum": round(float(sum(x["usd"] for x in xs)), 2)}


def ratios(R, key):
    a, o = R.get(f"{key}:WITH", {}), R.get(f"{key}:AGAINST", {})
    if not a.get("n") or not o.get("n"):
        return None, None
    h = a["hold_mean"] / o["hold_mean"] if o["hold_mean"] else None
    s = (a["so4_pct"] / o["so4_pct"]) if o["so4_pct"] else (0.0 if a["so4_pct"] == 0 else math.inf)
    return (round(h, 3) if h is not None else None), (round(s, 3) if s != math.inf else 99.0)


def run(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]; coins = list(D["coins"]); K = D["P"].shape[0]
    bj = coins.index("BTC")
    with np.errstate(all="ignore"):
        s_arr = D["taker"].astype(np.float64) / D["P"][bj][4].astype(np.float64)
    fin = s_arr[np.isfinite(s_arr)]
    print(f"data {len(coins)} coins, {len(T)} bars; BTC taker share finite {len(fin) / len(T):.1%}, median {np.median(fin):.3f}, "
          f"p10 {np.percentile(fin, 10):.3f} p90 {np.percentile(fin, 90):.3f}", flush=True)
    f = L1.features(D)
    import dca_backtest as BT
    S = np.stack([BT.signals(D["P"][j].astype(np.float64), DD.VARIANTS["d3"]) for j in range(K)])
    pilot = {coins.index(c) for c in coins if c in OD.COINS}
    hold = {coins.index(c) for c in coins if c not in OD.COINS}
    bots = sim_set(D, f, S, pilot, s_arr, "PILOT") + sim_set(D, f, S, hold, s_arr, "HOLD")
    R = {}
    for st in ("PILOT", "HOLD"):
        for per in ("OLD", "H1", "H2", "ALL"):
            for cls in ("WITH", "AGAINST", "NA"):
                R[f"{st}:{per}:{cls}"] = summ([x for x in bots if x["set"] == st and x["cls"] == cls and (per == "ALL" or x["per"] == per)])
            for cls in ("WITH", "AGAINST"):
                R[f"{st}:{per}:strong:{cls}"] = summ([x for x in bots if x["set"] == st and x["cls"] == cls and x["strong"]
                                                      and (per == "ALL" or x["per"] == per)])
    for cls in ("WITH", "AGAINST"):
        R[f"BTC:ALL:{cls}"] = summ([x for x in bots if x["coin"] == "BTC" and x["cls"] == cls])
    rr = {k: ratios(R, k) for k in ("PILOT:ALL", "PILOT:OLD", "PILOT:H1", "PILOT:H2", "HOLD:ALL", "BTC:ALL", "PILOT:ALL:strong")}
    a, o = R["PILOT:ALL:WITH"], R["PILOT:ALL:AGAINST"]
    g1 = a.get("n", 0) >= 200 and o.get("n", 0) >= 200
    h, s = rr["PILOT:ALL"]
    g2 = h is not None and h <= 0.8 and s is not None and s <= 0.8
    g3 = all(rr[p][0] is not None and rr[p][0] < 1 and rr[p][1] is not None and rr[p][1] < 1 for p in ("PILOT:OLD", "PILOT:H1", "PILOT:H2"))
    g4 = rr["HOLD:ALL"][0] is not None and rr["HOLD:ALL"][0] < 1 and rr["HOLD:ALL"][1] is not None and rr["HOLD:ALL"][1] < 1
    gate = bool(g1 and g2 and g3 and g4)
    verdict = {"pass": gate, "gates": [bool(g1), bool(g2), bool(g3), bool(g4)], "ratios_hold_so4": rr}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=423 verdict::PASS={gate} " + json.dumps(verdict), flush=True)
    for k in ("PILOT:ALL", "PILOT:OLD", "PILOT:H1", "PILOT:H2", "HOLD:ALL", "PILOT:ALL:strong"):
        print(f"::notice title=423 {k}::" + " ; ".join(f"{cls} " + json.dumps(R[f'{k}:{cls}']) for cls in ("WITH", "AGAINST")), flush=True)
    print("::notice title=423 BTC own::" + " ; ".join(f"{cls} " + json.dumps(R[f'BTC:ALL:{cls}']) for cls in ("WITH", "AGAINST")), flush=True)
    with open(outp, "w") as fh:
        json.dump({"summary": R, "verdict": verdict, "bots": bots}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
