"""Backlog 440 (scouting 28.12, Krestenko et al. arXiv 2605.05089: margin from a liquidation-probability budget, not a fixed %).
Question: can a bot's liquidation probability be computed from its coin's volatility at entry, and does it match the frequency
actually seen on the pilot's history (d3, 422: 0.42–1.15 %)? CALCULATION ONLY — no pilot rule, no engine code is changed.

PRE-REGISTERED (written 01.01.2027 ~01:40 UTC, before the first run; nothing changed after seeing results).
Stand = 447 BASE exactly: d3, 20 bots x $50, both sides, isolated x5, trend filter btc_coin_ema200_4h, sleeve kill <= $600,
  dca_safety_lab.sim (fees 0.05 %, funding 0.01 %/8h, adverse extreme first), 3-month sleeves from 2022-12-01;
  OLD 2022-12 … 2024-11 (fit), MAIN = H1 2024-12 … 2025-11 + H2 2025-12 … (test).
Liquidation distance L of a d3 bot after its full ladder: computed from the engine's own step_bot on a straight adverse path
  (long ≈ 27.4 %, short ≈ 30.8 %).
σ of a coin at entry = std of 1h log returns over the trailing 30 days (720 h, min 240) of CLOSED 1h candles (no look-ahead).
Q1 (normal model): p = P(max adverse excursion ≥ L within H) under driftless Brownian motion, reflection principle,
  p = 2·(1 − Φ(ln(1+L) / (σ·√H))) for longs (ln(1/(1−L)) … sign-correct), H = 72 h. Reported: Σp vs actual count, MAIN and OLD.
  «usable» only if actual / predicted is within 0.5 … 2 in both periods.
Q2 (ranking): AUC of σ at entry for «liquidated» in MAIN and in OLD; «useful ranking» if AUC ≥ 0.60 in both.
Q3 (empirical, honest fit/test): σ quintile cut points and per-quintile liquidation rates fixed on OLD; on MAIN —
  Brier of the OLD quintile rates vs the constant OLD rate; «skill» if Brier improves (> 0) AND the top quintile's MAIN rate
  ≥ 2 × the bottom quintile's.
Verdict: if Q2 and Q3 both pass → candidate for a paper «probability budget» variant (a new backlog line, pre-registered);
  otherwise → closed, the pilot keeps its fixed ladder. The real pilot is never changed from here (owner's yes).
Usage: dca_liqprob440.py lab.npz OUT.json"""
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
import dca_backtest as BT  # noqa: E402
import dca_down442 as D442  # noqa: E402

DAY = 86_400_000
BAR = 900_000
HOUR = 3_600_000
H_MODEL = 72.0
DD.VARIANTS["p20"] = dict(DD.VARIANTS["d3"], n=20, budget=50.0, name="pilot now d3 20 × $50")
START, KILL_EQ = 1000.0, 600.0


def liq_dist(side):
    cfg = DD.VARIANTS["p20"]
    b = DD.open_bot(cfg, "X", side, 1.0, 0)
    s = 1 if side == "L" else -1
    for i in range(1, 20000):
        px = 1 - s * i * 1e-4
        r = DD.step_bot(b, cfg, (px, px, px, px), i * BAR)
        if r and r[1] == "ликвидация":
            return i * 1e-4
    return None


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def p_norm(side, sig, L):
    if not (sig and sig > 0):
        return None
    d = math.log(1 / (1 - L)) if side == "L" else math.log(1 + L)
    return 2 * (1 - phi(d / (sig * math.sqrt(H_MODEL))))


def auc(x, y):
    x, y = np.asarray(x, float), np.asarray(y, bool)
    if y.sum() == 0 or (~y).sum() == 0:
        return None
    from scipy.stats import rankdata  # noqa
    r = rankdata(x)
    n1 = y.sum()
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * (~y).sum()))


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    end_day = time.strftime("%Y-%m-%d", time.gmtime(int(T[-1]) / 1000))
    bj = coins.index("BTC")
    f = L1.features(D)
    use = [c for c in OD.COINS if c in coins]
    keep = sorted(coins.index(c) for c in use)
    P = D["P"]
    TR = np.stack([D442.trend_bars(T, P[j, 3, :]) for j in range(K)])
    import pandas as pd
    o, h, l, c1, v = L1._agg(P, 4)
    SG = np.full((K, n), np.nan)
    for k in range(K):
        with np.errstate(all="ignore"):
            r = np.diff(np.log(c1[k]), prepend=np.nan)
        SG[k] = L1._ffill_closed(pd.Series(r).rolling(720, min_periods=240).std().to_numpy(), n, 4)
    LD = {"L": liq_dist("L"), "S": liq_dist("S")}
    print(f"data {len(coins)} coins, {n} bars, end {end_day}; L {LD} [{time.time() - t0:.0f}s]", flush=True)
    S0 = np.stack([BT.signals(P[j].astype(np.float64), DD.VARIANTS["d3"]) for j in range(K)])
    S0f = D442.filt(S0, TR, bj)
    SIG = (S0f, D442.index(S0f, set(keep)))
    ci = {cc: k for k, cc in enumerate(coins)}

    def sig_at(coin, t):
        i = int(np.searchsorted(T, t - BAR))
        a = SG[ci[coin], min(i, n - 1)]
        return float(a) if a == a else None

    c = {k: v[0] for k, v in L1.LAYERS.items()}
    c["S2h"] = 0
    c = dict(c, base="p20", S6="off")
    G = L1.gates(c, f, n, K)
    bots = []
    s_ms = L1.ms("2022-12-01")
    while s_ms + 60 * DAY < int(T[-1]):
        s = L1.day(s_ms)
        i0 = max(100, int(np.searchsorted(T, s_ms)))
        i1 = min(n, int(np.searchsorted(T, s_ms + 91 * DAY)))
        per = "OLD" if s < "2024-12-01" else ("H1" if s < "2025-12-01" else "H2")
        if i1 - i0 >= 1000:
            st, eq, ex = L1.sim(D, f, c, SIG, i0, i1, G)
            fin = np.where(np.isfinite(eq))[0]
            dead = np.where(eq[fin] <= KILL_EQ)[0] if len(fin) else []
            kb = int(fin[dead[0]]) if len(dead) else (int(fin[-1]) if len(fin) else 0)
            cut_t = int(T[i0 + kb]) + BAR
            cl = [x for x in st["closed"] if int(x["closed_t"]) <= cut_t]
            for x in cl:
                sg = sig_at(x["coin"], int(x["t"]))
                bots.append({"per": per, "coin": x["coin"], "side": x["side"], "liq": x["why"] == "ликвидация", "sig": sg,
                             "p": p_norm(x["side"], sg, LD[x["side"]]), "hold_h": (int(x["closed_t"]) - int(x["t"])) / HOUR})
            print(f"{s} {per} bots {len(cl)} liq {sum(x['why'] == 'ликвидация' for x in cl)} [{time.time() - t0:.0f}s]", flush=True)
        y, m = int(s[:4]), int(s[5:7]) + 3
        if m > 12:
            y, m = y + 1, m - 12
        s_ms = L1.ms(f"{y:04d}-{m:02d}-01")

    B = [b for b in bots if b["sig"] is not None]
    old = [b for b in B if b["per"] == "OLD"]
    main = [b for b in B if b["per"] != "OLD"]
    out = {"end": end_day, "L": LD, "H_model_h": H_MODEL, "n_bots": len(bots), "n_with_sigma": len(B)}
    q1 = {}
    for nm, g in (("OLD", old), ("MAIN", main), ("H1", [b for b in B if b["per"] == "H1"]), ("H2", [b for b in B if b["per"] == "H2"])):
        act = sum(b["liq"] for b in g)
        pr = sum(b["p"] for b in g)
        q1[nm] = {"bots": len(g), "liq": act, "liq_pct": round(100 * act / len(g), 3) if g else None, "pred_sum": pr,
                  "pred_pct": 100 * pr / len(g) if g else None, "ratio": (act / pr) if pr > 0 else None,
                  "sig_med_pct": round(100 * float(np.median([b["sig"] for b in g])), 3) if g else None}
    q1_ok = all(q1[p]["ratio"] is not None and 0.5 <= q1[p]["ratio"] <= 2 for p in ("OLD", "MAIN"))
    # implied horizon / sigma multiplier that would make the normal model match MAIN
    q2 = {p: auc([b["sig"] for b in g], [b["liq"] for b in g]) for p, g in (("OLD", old), ("MAIN", main))}
    q2_ok = all(q2[p] is not None and q2[p] >= 0.60 for p in q2)
    cuts = np.percentile([b["sig"] for b in old], [20, 40, 60, 80])
    qi = lambda s_: int(np.searchsorted(cuts, s_, side="right"))  # noqa: E731
    rate_old = [float(np.mean([b["liq"] for b in old if qi(b["sig"]) == k] or [0])) for k in range(5)]
    base_old = float(np.mean([b["liq"] for b in old]))
    tab = []
    for k in range(5):
        go = [b for b in old if qi(b["sig"]) == k]
        gm = [b for b in main if qi(b["sig"]) == k]
        tab.append({"q": k + 1, "sig_hi_pct": round(100 * float(cuts[k]), 3) if k < 4 else None, "old_n": len(go),
                    "old_liq_pct": round(100 * rate_old[k], 3), "main_n": len(gm),
                    "main_liq_pct": round(100 * float(np.mean([b["liq"] for b in gm])), 3) if gm else None,
                    "main_liq": sum(b["liq"] for b in gm)})
    y = np.array([b["liq"] for b in main], float)
    br_q = float(np.mean((np.array([rate_old[qi(b["sig"])] for b in main]) - y) ** 2))
    br_c = float(np.mean((base_old - y) ** 2))
    skill = 1 - br_q / br_c if br_c > 0 else None
    top, bot = tab[4]["main_liq_pct"], tab[0]["main_liq_pct"]
    q3_ok = bool(skill is not None and skill > 0 and top is not None and bot is not None and top >= 2 * max(bot, 1e-9))
    coin_tab = {}
    for b in main:
        d = coin_tab.setdefault(b["coin"], {"n": 0, "liq": 0, "pred": 0.0, "sig": []})
        d["n"] += 1
        d["liq"] += b["liq"]
        d["pred"] += b["p"]
        d["sig"].append(b["sig"])
    coin_tab = {k: {"n": d["n"], "liq": d["liq"], "liq_pct": round(100 * d["liq"] / d["n"], 2), "pred_pct": 100 * d["pred"] / d["n"],
                    "sig_med_pct": round(100 * float(np.median(d["sig"])), 3)} for k, d in sorted(coin_tab.items())}
    verdict = {"q1_normal_usable": q1_ok, "q2_ranking": q2_ok, "q3_skill": q3_ok, "candidate": bool(q2_ok and q3_ok),
               "auc": q2, "brier_skill": skill}
    out.update({"q1": q1, "q3_table": tab, "verdict": verdict, "coins": coin_tab})
    print("VERDICT", json.dumps(verdict), flush=True)
    print("::notice title=440 verdict::" + json.dumps(verdict), flush=True)
    print("::notice title=440 q1::" + json.dumps(q1), flush=True)
    print("::notice title=440 q3::" + json.dumps(tab), flush=True)
    print("::notice title=440 coins::" + json.dumps(coin_tab), flush=True)
    with open(outp, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
