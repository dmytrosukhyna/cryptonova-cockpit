"""Backlog 442 (diary 28.12: after a wave of take-profits the real pilot sat empty for 7.5 h while BTC fell 1.6 % — the trend filter
`btc_coin_ema200_4h` blocks longs, and an RSI-75 short signal rarely comes on a falling market).
Question: in the DOWN phase (BTC's last closed 4h candle below a FALLING EMA200), how often is the pilot empty, and would a softer
short entry there (RSI >= 60 + close above the upper Bollinger band) earn more than the base rules?
Research / paper only — money is not touched, nothing in the engine changes.

PRE-REGISTERED (written into this file 30.12.2026 ~07:10 UTC, before the first run; nothing changed after seeing results).
Pilot as it trades now: rules d3 (DD.VARIANTS d3: TP 1 %, 7 SOs 2 % x1.3), 20 bots x $50, both sides, isolated x5,
  trend filter btc_coin_ema200_4h exactly as cnq/execution/okx_dca.trend_from_closes (EMA200 on closed 4h closes, slope vs 6 bars,
  <260 bars -> no new bot), sleeve kill at marked equity <= $600 (owner 26.12: loss >= $400 or equity <= $600).
  Harness = dca_safety_lab.sim (cnq/agents/dca_desk.py, fees 0.05 %, funding 0.01 %/8h, adverse extreme first, own layers off),
  same as 430/432/435/441.
BASE: d3 signals (RSI(14) <= 25 & close < lower band -> long; RSI >= 75 & close > upper band -> short), then the trend filter.
V60:  as BASE, but on bars where BTC is DOWN the short signal is RSI >= 60 & close > upper band (longs unchanged); trend filter after.
  «extra» bots = V60 shorts opened in the DOWN phase on a bar where the BASE short signal for that coin was absent.
Windows: consecutive 3-month sleeves from 2024-12-01 (fresh $1 000 each), H1 < 2025-12-01, H2 later; OLD 2022-12 … 2024-11 described only.
Metrics per sleeve and variant: P/L at the end (or at the kill), killed, min equity, bots, DOWN-phase bars and the share of them with
  0 open bots; for «extra» bots: n, mean $, share >= 2 SOs, liquidations.
GATE (all in H1 and in H2 separately):
  (1) sum of sleeve P/L V60 >= BASE;  (2) extra bots n >= 30 and mean $ per extra bot > 0;
  (3) extra-bot liquidations <= 1 % and the lowest sleeve min-equity of V60 >= BASE's lowest − $50.
  PASS -> only a CANDIDATE paper variant on the DCA desk, tested forward; the real pilot — owner's yes only.  FAIL -> no change.
Usage: dca_down442.py lab.npz OUT.json"""
from __future__ import annotations

import json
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
import dca_backtest as BT  # noqa: E402

DAY = 86_400_000
BAR = 900_000
H4 = 4 * 3_600_000
DD.VARIANTS["p20"] = dict(DD.VARIANTS["d3"], n=20, budget=50.0, name="pilot now d3 20 × $50")
START, KILL_EQ = 1000.0, 600.0


def trend_bars(T, close):
    """→ float array per 15m bar: the okx_dca trend (+1 / −1 / 0) of the last 4h candle closed at this bar's close; nan = no data"""
    n = len(T)
    out = np.full(n, np.nan)
    idx = np.where((((T.astype(np.int64) + BAR) % H4) == 0) & np.isfinite(close))[0]
    if len(idx) < OD.TREND_MIN_BARS:
        return out
    c4 = close[idx].astype(np.float64)
    e = np.empty(len(c4))
    a = 2 / 201
    e[0] = c4[0]
    for g in range(1, len(c4)):
        e[g] = e[g - 1] + a * (c4[g] - e[g - 1])
    tr = np.full(len(c4), np.nan)
    g = np.arange(len(c4))
    ok = g >= OD.TREND_MIN_BARS - 1
    prev = np.concatenate([np.full(6, np.nan), e[:-6]])
    up = (c4 > e) & (e > prev)
    dn = (c4 < e) & (e < prev)
    tr[ok] = np.where(up[ok], 1, np.where(dn[ok], -1, 0))
    pos = np.searchsorted(idx, np.arange(n), "right") - 1
    have = pos >= 0
    out[have] = tr[pos[have]]
    return out


def filt(S, TR, bj):
    """trend filter: no long while BTC or coin == −1, no short while BTC or coin == +1, nan → nothing"""
    S = S.copy()
    tb = TR[bj]
    for j in range(S.shape[0]):
        tc = TR[j]
        nan = ~np.isfinite(tb) | ~np.isfinite(tc)
        S[j][nan] = 0
        S[j][(S[j] > 0) & ((tb == -1) | (tc == -1))] = 0
        S[j][(S[j] < 0) & ((tb == 1) | (tc == 1))] = 0
    return S


def index(S, keep):
    bi = {}
    for j, i in zip(*np.nonzero(S)):
        j, i = int(j), int(i)
        if j in keep:
            bi.setdefault(i, []).append((j, 1 if S[j, i] > 0 else -1))
    return {i: sorted(set(v)) for i, v in bi.items()}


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
    P = D["P"]
    TR = np.stack([trend_bars(T, P[j, 3, :]) for j in range(K)])
    down = TR[bj] == -1
    print(f"BTC DOWN bars {int(down.sum())} of {n} ({100 * down.mean():.1f} %) [{time.time() - t0:.0f}s]", flush=True)
    S0 = np.stack([BT.signals(P[j].astype(np.float64), DD.VARIANTS["d3"]) for j in range(K)])
    S6 = np.stack([BT.signals(P[j].astype(np.float64), dict(DD.VARIANTS["d3"], rsi=(25, 60))) for j in range(K)])
    SV = S0.copy()
    for j in range(K):
        m = down & (S6[j] < 0)
        SV[j][m] = -1
    base_short_raw = S0 < 0
    S0f, SVf = filt(S0, TR, bj), filt(SV, TR, bj)
    sigs = {"BASE": (S0f, index(S0f, keep)), "V60": (SVf, index(SVf, keep))}
    c = {k: v[0] for k, v in L1.LAYERS.items()}
    c["S2h"] = 0
    c = dict(c, base="p20", S6="off")
    G = L1.gates(c, f, n, K)
    sleeves, extra = [], []
    s_ms = L1.ms("2022-12-01")
    while s_ms + 60 * DAY < int(T[-1]):
        s = L1.day(s_ms)
        i0 = max(100, int(np.searchsorted(T, s_ms)))
        i1 = min(n, int(np.searchsorted(T, s_ms + 91 * DAY)))
        per = "OLD" if s < "2024-12-01" else ("H1" if s < "2025-12-01" else "H2")
        if i1 - i0 >= 1000:
            row = {"start": s, "per": per}
            for name, sg in sigs.items():
                st, eq, ex = L1.sim(D, f, c, sg, i0, i1, G)
                fin = np.where(np.isfinite(eq))[0]
                dead = np.where(eq[fin] <= KILL_EQ)[0] if len(fin) else []
                kb = int(fin[dead[0]]) if len(dead) else (int(fin[-1]) if len(fin) else 0)
                cut_t = int(T[i0 + kb]) + BAR
                pl = float(eq[kb]) - START
                mine = float(np.nanmin(eq[:kb + 1])) if len(fin) else START
                bots = [x for x in st["closed"] if int(x["t"]) <= cut_t] + [dict(b, closed_t=cut_t, usd=None) for b in st["open"]]
                occ = np.zeros(i1 - i0 + 1, np.int32)
                for x in bots:
                    a_ = int(np.searchsorted(T, int(x["t"]) - BAR)) - i0
                    b_ = int(np.searchsorted(T, min(int(x["closed_t"]), cut_t) - BAR)) - i0
                    if b_ > a_:
                        occ[max(a_, 0)] += 1
                        occ[min(b_, i1 - i0)] -= 1
                occ = np.cumsum(occ)[: kb + 1]
                dwin = down[i0: i0 + kb + 1]
                empty_down = float((occ[dwin] == 0).mean()) if dwin.any() else None
                cl = [x for x in st["closed"] if int(x["closed_t"]) <= cut_t]
                row[name] = {"pl": round(pl, 2), "killed": bool(len(dead)), "min_eq": round(mine, 2), "bots": len(cl),
                             "liq": sum(x["why"] == "ликвидация" for x in cl), "down_bars": int(dwin.sum()),
                             "empty_down_pct": round(100 * empty_down, 1) if empty_down is not None else None,
                             "empty_all_pct": round(100 * float((occ == 0).mean()), 1),
                             "shorts_down": sum(1 for x in cl if x["side"] == "S" and down[int(np.searchsorted(T, int(x["t"]) - BAR))])}
                if name == "V60":
                    for x in cl:
                        i = int(np.searchsorted(T, int(x["t"]) - BAR))
                        j = coins.index(x["coin"])
                        if x["side"] == "S" and down[i] and not base_short_raw[j, i]:
                            extra.append({"per": per, "start": s, "coin": x["coin"], "usd": float(x["usd"]), "filled": int(x["filled"]),
                                          "liq": x["why"] == "ликвидация", "hold_h": round((int(x["closed_t"]) - int(x["t"])) / 3.6e6, 2),
                                          "worst": float(x.get("worst") or 0)})
            sleeves.append(row)
            print(f"{s} {per} BASE {json.dumps(row['BASE'])} | V60 {json.dumps(row['V60'])} [{time.time() - t0:.0f}s]", flush=True)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        s_ms = L1.ms(f"{y:04d}-{m:02d}-01")

    def ex_sum(xs):
        if not xs:
            return {"n": 0}
        N = len(xs)
        return {"n": N, "usd_mean": round(float(np.mean([x["usd"] for x in xs])), 3), "usd_sum": round(float(sum(x["usd"] for x in xs)), 2),
                "so2_pct": round(100 * sum(x["filled"] >= 3 for x in xs) / N, 2), "liq_pct": round(100 * sum(x["liq"] for x in xs) / N, 2),
                "hold_med_h": round(float(np.median([x["hold_h"] for x in xs])), 2),
                "worst_p05": round(float(np.percentile([x["worst"] for x in xs], 5)), 3)}

    R, GT = {}, {}
    for per in ("H1", "H2", "OLD", "MAIN"):
        rows = [r for r in sleeves if (r["per"] == per or (per == "MAIN" and r["per"] != "OLD"))]
        xs = [x for x in extra if (x["per"] == per or (per == "MAIN" and x["per"] != "OLD"))]
        agg = {}
        for v in ("BASE", "V60"):
            ed = [r[v]["empty_down_pct"] for r in rows if r[v]["empty_down_pct"] is not None]
            agg[v] = {"sleeves": len(rows), "pl_sum": round(sum(r[v]["pl"] for r in rows), 2), "kills": sum(r[v]["killed"] for r in rows),
                      "min_eq": round(min((r[v]["min_eq"] for r in rows), default=START), 2), "bots": sum(r[v]["bots"] for r in rows),
                      "empty_down_pct_mean": round(float(np.mean(ed)), 1) if ed else None, "down_bars": sum(r[v]["down_bars"] for r in rows)}
        e_ = ex_sum(xs)
        R[per] = {"agg": agg, "extra": e_}
        g1 = agg["V60"]["pl_sum"] >= agg["BASE"]["pl_sum"]
        g2 = e_.get("n", 0) >= 30 and e_.get("usd_mean", -1) > 0
        g3 = e_.get("liq_pct", 100) <= 1.0 and agg["V60"]["min_eq"] >= agg["BASE"]["min_eq"] - 50
        GT[per] = {"ok": bool(g1 and g2 and g3), "pl": g1, "extra_pos": g2, "tail": g3}
    gate = GT["H1"]["ok"] and GT["H2"]["ok"]
    verdict = {"pass": bool(gate), "by_period": {p: GT[p] for p in ("H1", "H2")}}
    print("VERDICT", json.dumps(verdict), flush=True)
    print(f"::notice title=442 verdict::PASS={gate} " + json.dumps(verdict), flush=True)
    for per in ("MAIN", "H1", "H2", "OLD"):
        print(f"::notice title=442 {per}::" + json.dumps(R[per], ensure_ascii=False), flush=True)
    for r in sleeves:
        print(f"::notice title=442 sleeve {r['start']}::" + json.dumps({"BASE": r["BASE"], "V60": r["V60"]}), flush=True)
    with open(outp, "w") as fh:
        json.dump({"end": end_day, "coins": use, "summary": R, "verdict": verdict, "sleeves": sleeves}, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
