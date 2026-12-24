"""Backlog 421 (scout 24.12: «dynamic grid», arXiv 2506.11921 — a static grid/ladder has ~zero expectancy before costs, re-centring
the grid when price leaves its range adds edge). For the REAL DCA pilot (d3, no re-centring): does closing a bot that ran past its
last safety order and re-opening it from the current price beat plain d3? Research / paper only — money is not touched, nothing in the
engine changes.

PRE-REGISTERED (written into this file 24.12.2026 ~19:25 UTC, before the first run; nothing changed after seeing results):
Pilot as it trades now (config/owner_overrides.json dca_real_1202: rules d3, 10 bots × $50, both sides):
  d3 = TP 1 %, 7 safety orders 2 % ×1.3, isolated ×5, no stop; entries RSI(14) 25/75 + Bollinger(20, 2) on the closed 15m bar
  (dca_backtest.signals), coins = okx_dca.COINS present in the data. Bot arithmetic = cnq/agents/dca_desk.py (open_bot / step_bot /
  close_bot: fees 0.05 %, funding 0.01 %/8h, adverse extreme first, liquidation at isolated margin − MMR). Entry: at the signal bar's
  close, when < 10 bots open, free cash ≥ $50 and no bot of that coin and side is open. No safety-lab layers.
Variants (3 in all; the gate is on R only):
  BASE = d3 as is.
  R    = «re-grid»: when a bot has filled all 8 orders and a closed 15m bar's close is at least one more step (2 % of the first entry)
         beyond its last level (≈ 16 % against the first entry), it is closed at that close with 0.3 % slippage + fee + funding, and a
         fresh d3 bot is opened on the same coin and side at that close (its ladder starts from the current price), if a slot and $50
         are free.
  R0   = the same close, no re-open (control: is any gain the stop or the re-centring?). Descriptive.
Windows: consecutive non-overlapping 3-month fresh sleeves ($500) from 2022-12-01 (OLD, description) and 2024-12-01 → the end (MAIN, the
  last 2 years; H1 = start < 2025-12-01, H2 = later); a window needs ≥ 60 days of data. Sleeve kill as the pilot: the first bar with
  marked equity ≤ $300 ends the window (bots marked at that close). Window P/L = marked equity at the end − $500. Nothing is fitted.
GATE (R vs BASE): ΔP/L(MAIN) > 0 AND ΔP/L > 0 in both H1 and H2 AND R ≥ BASE in ≥ 60 % of the MAIN windows AND kills(R) ≤ kills(BASE)
  AND the worst MAIN window of R ≥ the worst of BASE. PASS → only a CANDIDATE paper DCA desk (real pilot — owner's yes only);
  FAIL → no rule.
Usage: dca_regrid421.py lab.npz OUT.json"""
from __future__ import annotations

import calendar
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
import dca_backtest as BT  # noqa: E402

DAY = 86_400_000
HOUR = 3_600_000
M15 = 900_000
START, KILL_EQ = 500.0, 300.0
CFG = dict(DD.VARIANTS["d3"], n=10, budget=50.0, name="pilot now d3 10 × $50")
SLIP = 0.003


def ms(d):
    return calendar.timegm(time.strptime(d, "%Y-%m-%d")) * 1000


def day(t):
    return time.strftime("%Y-%m-%d", time.gmtime(int(t) / 1000))


def sim(D, S, bi, i0, i1, mode):
    T, P = D["T"], D["P"]
    coins = list(D["coins"])
    ci = {c: k for k, c in enumerate(coins)}
    st = DD.new_desk(CFG, int(T[i0]))
    st["cash"] = st["start"] = START
    peak, mdd, liq, regrid, reopen, kill = START, 0.0, 0, 0, 0, None
    step = CFG["step"]
    e = START
    for i in range(i0, i1):
        t = int(T[i]) + M15
        for b in list(st["open"]):
            k = ci[b["coin"]]
            bar = (P[k, 0, i], P[k, 1, i], P[k, 2, i], P[k, 3, i])
            if bar[3] != bar[3]:
                continue
            r = DD.step_bot(b, CFG, bar, t)
            if r:
                DD.close_bot(st, b, t, *r)
                liq += r[1] == "ликвидация"
                continue
            if mode == "BASE" or b["filled"] < CFG["k"] + 1:
                continue
            s = 1 if b["side"] == "L" else -1
            beyond = b["levels"][-1] - s * step * b["entry"]
            c = float(bar[3])
            if s * (c - beyond) <= 0:                               # one more step past the last safety order, on the close
                px = c * (1 - s * SLIP)
                fund = b["cost"] * DD.FUND_8H * (t - b["t"]) / HOUR / 8
                DD.close_bot(st, b, t, DD.upnl(b, px) - b["fees"] - b["cost"] * DD.FEE - fund, "перецентровка")
                regrid += 1
                if mode == "R":
                    free = st["cash"] - sum(x["budget"] for x in st["open"])
                    if len(st["open"]) < CFG["n"] and free >= CFG["budget"]:
                        st["open"].append(DD.open_bot(CFG, b["coin"], b["side"], c, t))
                        reopen += 1
        # entries at the close
        for k, sd in bi.get(i, ()):
            c = P[k, 3, i]
            if c != c:
                continue
            side = "L" if sd > 0 else "S"
            free = st["cash"] - sum(x["budget"] for x in st["open"])
            if len(st["open"]) < CFG["n"] and free >= CFG["budget"] and not any(x["coin"] == coins[k] and x["side"] == side for x in st["open"]):
                st["open"].append(DD.open_bot(CFG, coins[k], side, float(c), t))
        u = 0.0
        for b in st["open"]:
            px = P[ci[b["coin"]], 3, i]
            if px == px:
                u += DD.upnl(b, px) - b["fees"]
        e = float(st["cash"] + u)
        peak = max(peak, e)
        mdd = max(mdd, (peak - e) / peak * 100)
        if e <= KILL_EQ:
            kill = day(t)
            break
    deep = [x for x in st["closed"] if x["filled"] >= CFG["k"] + 1]
    return {"pl": round(e - START, 2), "mdd_pct": round(mdd, 2), "liq": int(liq), "kill": kill, "closed": len(st["closed"]),
            "regrid": regrid, "reopen": reopen, "open_end": len(st["open"]), "deep_closed": len(deep),
            "closed_usd": round(float(sum(x["usd"] for x in st["closed"])), 2)}


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    keep = {coins.index(c) for c in OD.COINS if c in coins}
    S = np.stack([BT.signals(D["P"][j].astype(np.float64), DD.VARIANTS["d3"]) for j in range(K)])
    bi = {}
    for j, i in zip(*np.nonzero(S)):
        j, i = int(j), int(i)
        if j in keep:
            bi.setdefault(i, []).append((j, 1 if S[j, i] > 0 else -1))
    for i in bi:
        bi[i] = sorted(set(bi[i]))
    print(f"data {len(coins)} coins ({len(keep)} pilot), {n} bars, end {day(T[-1])}", flush=True)
    W = []
    s_ms = ms("2022-12-01")
    while s_ms + 60 * DAY < int(T[-1]):
        s = day(s_ms)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        e_ms = ms(f"{y:04d}-{m:02d}-01")
        i0 = max(100, int(np.searchsorted(T, s_ms)))
        i1 = min(n, int(np.searchsorted(T, e_ms)))
        per = "OLD" if s < "2024-12-01" else ("H1" if s < "2025-12-01" else "H2")
        if i1 - i0 >= 1000:
            row = {"start": s, "per": per}
            for mode in ("BASE", "R", "R0"):
                row[mode] = sim(D, S, bi, i0, i1, mode)
            W.append(row)
            print(s, per, " ".join(f"{m} {row[m]['pl']:+.1f} dd{row[m]['mdd_pct']:.0f} liq{row[m]['liq']} rg{row[m]['regrid']}"
                                   f"{' KILL' if row[m]['kill'] else ''}" for m in ("BASE", "R", "R0")), f"[{time.time() - t0:.0f}s]", flush=True)
        s_ms = e_ms

    def agg(per, mode):
        ws = [w for w in W if (w["per"] == per or (per == "MAIN" and w["per"] != "OLD"))]
        return {"n_win": len(ws), "pl": round(sum(w[mode]["pl"] for w in ws), 2), "kills": sum(bool(w[mode]["kill"]) for w in ws),
                "liq": sum(w[mode]["liq"] for w in ws), "regrid": sum(w[mode]["regrid"] for w in ws),
                "worst": min((w[mode]["pl"] for w in ws), default=None), "mdd_max": max((w[mode]["mdd_pct"] for w in ws), default=None)}
    R = {per: {m: agg(per, m) for m in ("BASE", "R", "R0")} for per in ("H1", "H2", "MAIN", "OLD")}
    main = [w for w in W if w["per"] != "OLD"]
    wins = sum(w["R"]["pl"] >= w["BASE"]["pl"] for w in main)
    d = {p: round(R[p]["R"]["pl"] - R[p]["BASE"]["pl"], 2) for p in ("H1", "H2", "MAIN", "OLD")}
    g = {"dMAIN>0": d["MAIN"] > 0, "dH1>0": d["H1"] > 0, "dH2>0": d["H2"] > 0,
         "wins>=60%": bool(main) and wins >= 0.6 * len(main),
         "kills<=": R["MAIN"]["R"]["kills"] <= R["MAIN"]["BASE"]["kills"],
         "worst>=": (R["MAIN"]["R"]["worst"] or 0) >= (R["MAIN"]["BASE"]["worst"] or 0)}
    verdict = "PASS" if all(g.values()) else "FAIL"
    out = {"asof": int(time.time() * 1000), "data_end": day(T[-1]), "variants_tried": 3, "windows": W, "agg": R, "delta_R_vs_BASE": d,
           "R_wins": f"{wins}/{len(main)}", "gate": g, "verdict": verdict}
    json.dump(out, open(outp, "w"), ensure_ascii=False, indent=1)
    print("AGG", json.dumps(R, ensure_ascii=False))
    print("DELTA", d, "wins", wins, "/", len(main))
    print("GATE", g, "→", verdict)
    print(f"::notice title=regrid421 {verdict}::ΔP/L MAIN {d['MAIN']:+.2f} H1 {d['H1']:+.2f} H2 {d['H2']:+.2f}; R wins {wins}/{len(main)}; "
          f"kills BASE {R['MAIN']['BASE']['kills']} R {R['MAIN']['R']['kills']} R0 {R['MAIN']['R0']['kills']}; "
          f"P/L MAIN BASE {R['MAIN']['BASE']['pl']:+.2f} R {R['MAIN']['R']['pl']:+.2f} R0 {R['MAIN']['R0']['pl']:+.2f}")


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
