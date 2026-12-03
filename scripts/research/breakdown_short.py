"""«Пробой вниз · шорт» — intraday breakdown shorts (backlog 352; owner 03.12.2026 12:03 during a BTC drop). Research only.

PRE-REGISTERED (committed before the run; nothing changed after seeing results):
Data: the safety lab's prepared archive (lab.npz: Binance USDT-M 15m 2022-11-20 → 2026-11-30, BTC taker-buy volume, BTC open interest),
  aggregated to closed 1h bars. Coins: BTC, ETH, SOL.
Signals at a closed 1h bar (no lookahead; entry at the next bar's open):
  A «пробой суток»: close < the lowest low of the previous 24 hours;
  B «обвал с плечами»: the 4h return ≤ −3 % AND BTC open interest up over the same 4 h AND the BTC taker-sell share of the last 4 h > 55 %
    (OI and taker flow exist for BTC only — they gate all three coins);
  AB = A or B (the paper desk's rule).
Trade: short; stop = the signal bar's high + 0.5 × ATR(14, 1h); target = entry − 2R; at most 24 h (then the close); one trade per coin at a
  time; a bar touching both the stop and the target counts as the stop. Costs 0.10 % of the price round trip, charged in R.
Report: per variant × coin and pooled: n, mean R, median R, win rate, t; the last 6 months and the last 3 months (owner 03.12 12:36:
  only 2024-12 → now counts, before the first run). Bonferroni over
  the 12 cells (3 variants × (3 coins + pooled)): |t| ≥ 2.87. «Works» = passes AND mean R > 0 in the last 6 and 3 months.
Context: earlier work (R7, the «panic» rules) found that shorting after drops tended to lose — this checks whether it still holds.
Usage: breakdown_short.py lab.npz OUT.json"""
from __future__ import annotations

import json
import math
import statistics
import sys

import numpy as np

H = 3_600_000
SPLIT_MS = 1732406400000          # 2024-11-24 00:00 UTC
T0 = 1733011200000                # 03.12 (owner 12:36): only 2024-12-01 → now counts; the last 6 and 3 months reported apart


def hourly(P, T):
    n = P.shape[2] // 4
    X = P[:, :, :n * 4].reshape(P.shape[0], 5, n, 4).astype(np.float64)
    with np.errstate(all="ignore"):
        return T[:n * 4:4], X[:, 0, :, 0], np.nanmax(X[:, 1], 2), np.nanmin(X[:, 2], 2), X[:, 3, :, -1], np.nansum(X[:, 4], 2)


def atr(h, l, c, n=14):
    pc = np.concatenate([[np.nan], c[:-1]])
    tr = np.nanmax(np.stack([h - l, np.abs(h - pc), np.abs(l - pc)]), 0)
    out = np.full(len(c), np.nan)
    a = None
    for i, x in enumerate(tr):
        if x == x:
            a = x if a is None else a + (x - a) / n
        out[i] = a if a is not None else np.nan
    return out


def run(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    coins = list(D["coins"])
    th, o, h, l, c, v = hourly(D["P"], D["T"])
    n = len(th)
    b = coins.index("BTC")
    tk = D["taker"][: n * 4].reshape(n, 4).sum(1)                       # BTC taker-buy quote volume per hour
    share = np.full(n, np.nan)
    for i in range(4, n):
        vv = v[b, i - 3:i + 1].sum()
        share[i] = tk[i - 3:i + 1].sum() / vv if vv else np.nan
    oi = D["oi"][: n * 4].reshape(n, 4)[:, -1]
    oi_up = np.zeros(n, dtype=bool)
    oi_up[4:] = oi[4:] > oi[:-4]
    res = {}
    for k, coin in enumerate(("BTC", "ETH", "SOL")):
        j = coins.index(coin)
        A_ = atr(h[j], l[j], c[j])
        low24 = np.full(n, np.nan)
        for i in range(24, n):
            low24[i] = np.nanmin(l[j, i - 24:i])
        r4 = np.full(n, np.nan)
        r4[4:] = c[j, 4:] / c[j, :-4] - 1
        sigA = c[j] < low24
        sigB = (r4 <= -0.03) & oi_up & (share < 0.45)
        for name, sig in (("A", sigA), ("B", sigB), ("AB", sigA | sigB)):
            trades, i = [], 30
            while i < n - 2:
                if not sig[i] or not (A_[i] == A_[i]):
                    i += 1
                    continue
                entry = o[j, i + 1]
                stop = h[j, i] + 0.5 * A_[i]
                risk = stop - entry
                if not (risk > 0) or entry != entry:
                    i += 1
                    continue
                tgt = entry - 2 * risk
                R, ex = None, None
                for m in range(i + 1, min(i + 25, n)):
                    if h[j, m] >= stop:
                        R, ex = -1.0, m
                        break
                    if l[j, m] <= tgt:
                        R, ex = 2.0, m
                        break
                if R is None:
                    ex = min(i + 24, n - 1)
                    R = (entry - c[j, ex]) / risk
                R -= 0.001 * entry / risk
                if th[i] >= T0:
                    trades.append((int(th[i]), R))
                i = ex + 1
            res[f"{name}:{coin}"] = trades
    for name in ("A", "B", "AB"):
        res[f"{name}:pooled"] = sorted(sum((res[f"{name}:{cn}"] for cn in ("BTC", "ETH", "SOL")), []))

    def st(xs):
        xs = [float(x) for x in xs if x == x and abs(float(x)) != float("inf")]
        if len(xs) < 2:
            return {"n": len(xs)}
        m = sum(xs) / len(xs)
        sd = statistics.stdev(xs)
        return {"n": len(xs), "meanR": round(m, 3), "medR": round(statistics.median(xs), 3), "win": round(sum(1 for x in xs if x > 0) / len(xs), 2),
                "t": round(m / (sd / math.sqrt(len(xs))), 2) if sd else 0.0, "sumR": round(sum(xs), 1)}
    out = {}
    for key, tr in res.items():
        s = st([r for _, r in tr])
        end = max([t for t, _ in tr] or [0])
        s["H1"] = st([r for t, r in tr if t >= end - 182 * 24 * H])         # the last 6 months
        s["H2"] = st([r for t, r in tr if t >= end - 91 * 24 * H])          # the last 3 months
        s["works"] = bool(abs(s.get("t", 0)) >= 2.87 and s.get("meanR", 0) > 0 and s["H1"].get("meanR", 0) > 0 and s["H2"].get("meanR", 0) > 0)
        out[key] = s
    json.dump(out, open(outp, "w"), default=float)
    lines = [f"{k}: 2y n {s['n']} meanR {s.get('meanR')} med {s.get('medR')} win {s.get('win')} t {s.get('t')} sumR {s.get('sumR')} | "
             f"6m {s['H1'].get('meanR')} (n{s['H1']['n']}) 3m {s['H2'].get('meanR')} (n{s['H2']['n']}){' WORKS' if s['works'] else ''}"
             for k, s in out.items()]
    print("::notice title=breakdown short::" + "%0A".join(lines)[:4000], flush=True)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
