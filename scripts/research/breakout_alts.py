"""«Пробой BTC → альты» (owner 03.12.2026 12:35 / 12:36). Research only. Symmetric: a confirmed BTC break of its 24h low / high →
the same side on BTC itself or on the alts with the highest beta to BTC.

PRE-REGISTERED (committed before the run; nothing changed after seeing results):
Data: the safety lab's archive (lab.npz, Binance USDT-M 15m, 30 coins) → closed 1h bars, ONLY 2024-12-01 → 2026-11-30 (the owner: older
  history no longer reflects this market). Reported: the 2 years, the last 6 months, the last 3 months, and a rolling walk-forward —
  every 3 months the variant with the best mean R over the previous 6 months is picked and its next 3 months are recorded (out of sample).
Trigger (both directions, at a closed BTC 1h bar i):
  break: close_i < L (the lowest low of the 24 h before bar i) [up: close_i > the highest high]; then the confirmation —
  «close2»: the next bar also closes beyond L → trigger at that close;
  «retest»: within the next 3 bars a bar reaches back to L (high ≥ L for a down break) and closes beyond it again → trigger at that close.
  One trigger per direction per 12 h.
Trade (side = the break's side):
  assets — «btc»: BTC only; «top3» / «top5»: the alts with the highest beta to BTC (1h returns, the 30 days before) among the 30 coins
  (BTC excluded), at most 5 positions;
  entry — «now»: the trigger bar's close; «pullback»: a limit 0.5 ATR(14, 1h) back toward the level, valid for 4 bars, else no trade;
  stop — the BTC level ± 0.5 ATR_BTC; its distance in BTC ATRs is mapped to each alt with the alt's ATR;
  exit — «2R», «3R», or «trail» (a stop that trails 1 ATR behind the best close once +1R is reached; no fixed target); at most 24 h;
  regime — «off», or «on»: only when the BTC 4h EMA20 vs EMA50 agrees with the side.
  A bar touching both the stop and the target counts as the stop. Costs 0.10 % round trip. Result per position in R (1 % risk each).
Variants: 3 assets × 2 confirmations × 2 entries × 3 exits × 2 regimes = 72, all counted: Bonferroni |t| ≥ 3.19 (two-sided 5 %/72).
  «Works» = passes on the 2 years AND mean R > 0 in the last 6 months, the last 3 months and the walk-forward.
New coins: the best variant again with the alts limited to the 12 coins added in 11.2026 (ATOM INJ ETC FIL UNI AAVE XLM HBAR FET ICP TIA SEI).
Usage: breakout_alts.py lab.npz OUT.json"""
from __future__ import annotations

import itertools
import json
import math
import statistics
import sys

import numpy as np

H = 3_600_000
import os
T0 = int(os.environ.get("T0_MS", "1733011200000"))   # 2024-12-01
NEW12 = set("ATOM INJ ETC FIL UNI AAVE XLM HBAR FET ICP TIA SEI".split())


def hourly(P, T):
    n = P.shape[2] // 4
    X = P[:, :, :n * 4].reshape(P.shape[0], 5, n, 4).astype(np.float64)
    with np.errstate(all="ignore"):
        return T[:n * 4:4], X[:, 0, :, 0], np.nanmax(X[:, 1], 2), np.nanmin(X[:, 2], 2), X[:, 3, :, -1]


def atr_arr(h, l, c, n=14):
    out = np.full(len(c), np.nan)
    a = None
    for i in range(1, len(c)):
        tr = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        if tr == tr:
            a = tr if a is None else a + (tr - a) / n
        out[i] = a if a is not None else np.nan
    return out


def ema(x, n):
    out = np.full(len(x), np.nan)
    e = None
    for i, v in enumerate(x):
        if v == v:
            e = v if e is None else e + (v - e) * 2 / (n + 1)
        out[i] = e if e is not None else np.nan
    return out


def triggers(h, l, c, conf):
    """[(bar index of the trigger close, side, level)]"""
    out, last = [], {"S": -99, "L": -99}
    n = len(c)
    for i in range(25, n - 4):
        lo, hi = np.nanmin(l[i - 24:i]), np.nanmax(h[i - 24:i])
        for side, brk, lev in (("S", c[i] < lo, lo), ("L", c[i] > hi, hi)):
            if not brk or i - last[side] < 12:
                continue
            j = None
            if conf == "close2":
                if (side == "S" and c[i + 1] < lev) or (side == "L" and c[i + 1] > lev):
                    j = i + 1
            else:
                for m in range(i + 1, i + 4):
                    touched = h[m] >= lev if side == "S" else l[m] <= lev
                    if touched and ((side == "S" and c[m] < lev) or (side == "L" and c[m] > lev)):
                        j = m
                        break
            if j is not None:
                out.append((j, side, lev))
                last[side] = i
    return out


def simulate(D, variant, coins_ok=None):
    assets, conf, entry, exit_, regime = variant
    th, o, h, l, c = D["th"], D["o"], D["h"], D["l"], D["c"]
    coins, A, b = D["coins"], D["A"], D["b"]
    n = len(th)
    res = []
    for j, side, lev in D["trig"][conf]:
        if th[j] < T0:
            continue
        s = 1 if side == "L" else -1
        if regime == "on" and not ((D["e20"][j] > D["e50"][j]) == (s > 0)):
            continue
        stop_btc_atr = (abs(c[b, j] - lev) + 0.5 * A[b, j]) / A[b, j] if A[b, j] else None
        if not stop_btc_atr:
            continue
        if assets == "btc":
            picks = [b]
        else:
            k = 3 if assets == "top3" else 5
            beta = D["beta"][:, j]
            cand = [x for x in np.argsort(-np.nan_to_num(beta, nan=-9)) if x != b and beta[x] == beta[x]
                    and (coins_ok is None or coins[x] in coins_ok)]
            picks = cand[:k]
        for x in picks:
            a = A[x, j]
            if not (a == a and a > 0):
                continue
            dist = stop_btc_atr * a
            if entry == "now":
                e, start = c[x, j], j + 1
            else:
                e0 = c[x, j] + s * 0.5 * a                      # back toward the level: a short sells higher, a long buys lower
                start = None
                for m in range(j + 1, min(j + 5, n)):
                    if (s < 0 and h[x, m] >= e0) or (s > 0 and l[x, m] <= e0):
                        start = m
                        break
                if start is None:
                    continue
                e = e0
            stop = e - s * dist
            tgt = None if exit_ == "trail" else e + s * dist * (2 if exit_ == "2R" else 3)
            best, trail, R = e, stop, None
            m = start
            for m in range(start, min(start + 24, n)):
                if (s > 0 and l[x, m] <= trail) or (s < 0 and h[x, m] >= trail):
                    R = s * (trail - e) / dist
                    break
                if tgt is not None and ((s > 0 and h[x, m] >= tgt) or (s < 0 and l[x, m] <= tgt)):
                    R = s * (tgt - e) / dist
                    break
                if exit_ == "trail":
                    best = max(best, c[x, m]) if s > 0 else min(best, c[x, m])
                    if s * (best - e) >= dist:
                        trail = max(trail, best - a) if s > 0 else min(trail, best + a)
            if R is None:
                R = s * (c[x, m] - e) / dist
            R -= 0.001 * e / dist
            if R == R:
                res.append((int(th[j]), R))
    return res


def st(xs):
    xs = [float(x) for x in xs if x == x and abs(float(x)) != float("inf")]
    if len(xs) < 2:
        return {"n": len(xs)}
    m = sum(xs) / len(xs)
    sd = statistics.stdev(xs)
    m = float(m)
    return {"n": len(xs), "meanR": round(m, 3), "win": round(sum(1 for x in xs if x > 0) / len(xs), 2),
            "t": round(m / (float(sd) / math.sqrt(len(xs))), 2) if sd else 0.0, "sumR": round(float(sum(xs)), 1)}


def main(path, outp):
    Z = dict(np.load(path, allow_pickle=True))
    coins = list(Z["coins"])
    th, o, h, l, c = hourly(Z["P"], Z["T"])
    b = coins.index("BTC")
    A = np.stack([atr_arr(h[k], l[k], c[k]) for k in range(len(coins))])
    ret = np.full(c.shape, np.nan)
    ret[:, 1:] = c[:, 1:] / c[:, :-1] - 1
    beta = np.full(c.shape, np.nan)
    W = 720
    for j in range(W, len(th), 24):                         # daily refresh of the 30-day betas (no lookahead)
        rb = ret[b, j - W:j]
        vb = np.nanvar(rb)
        for k in range(len(coins)):
            rk = ret[k, j - W:j]
            ok = np.isfinite(rk) & np.isfinite(rb)
            if ok.sum() > 300 and vb > 0:
                beta[k, j:j + 24] = np.cov(rk[ok], rb[ok])[0, 1] / np.var(rb[ok])
    c4 = c[b, 3::4]
    e20 = np.repeat(ema(c4, 20 * 1), 4)[:len(th)]
    e50 = np.repeat(ema(c4, 50 * 1), 4)[:len(th)]
    e20 = np.concatenate([[np.nan] * 4, e20[:-4]])           # the 4h bar is known only after it closes
    e50 = np.concatenate([[np.nan] * 4, e50[:-4]])
    D = {"th": th, "o": o, "h": h, "l": l, "c": c, "coins": coins, "A": A, "b": b, "beta": beta, "e20": e20, "e50": e50,
         "trig": {cf: triggers(h[b], l[b], c[b], cf) for cf in ("close2", "retest")}}
    V = list(itertools.product(("btc", "top3", "top5"), ("close2", "retest"), ("now", "pullback"), ("2R", "3R", "trail"), ("off", "on")))
    end = int(th[-1])
    six, three = end - 182 * 24 * H, end - 91 * 24 * H
    R = {v: simulate(D, v) for v in V}
    rows = {}
    for v, tr in R.items():
        rows["|".join(v)] = {"all": st([r for _, r in tr]), "6m": st([r for t, r in tr if t >= six]), "3m": st([r for t, r in tr if t >= three])}
    # walk-forward: fit on the previous 6 months, test the next 3
    wf, t_ = [], T0 + 182 * 24 * H
    while t_ < end:
        best = max(V, key=lambda v: (lambda xs: sum(xs) / len(xs) if len(xs) >= 10 else -9)([r for t, r in R[v] if t_ - 182 * 24 * H <= t < t_]))
        wf += [(t, r, "|".join(best)) for t, r in R[best] if t_ <= t < t_ + 91 * 24 * H]
        t_ += 91 * 24 * H
    wfs = st([r for _, r, _ in wf])
    zc = 3.19
    for k_, s_ in rows.items():
        a = s_["all"]
        s_["works"] = bool(abs(a.get("t", 0)) >= zc and a.get("meanR", 0) > 0 and (s_["6m"].get("meanR") or 0) > 0
                           and (s_["3m"].get("meanR") or 0) > 0 and (wfs.get("meanR") or 0) > 0)
    top = sorted(rows.items(), key=lambda kv: -(kv[1]["all"].get("meanR") or -9) if kv[1]["all"].get("n", 0) >= 20 else 9)[:12]
    bestv = tuple(top[0][0].split("|"))
    new12 = st([r for _, r in simulate(D, bestv, NEW12)]) if bestv[0] != "btc" else None
    json.dump({"rows": rows, "wf": wfs, "wf_picks": sorted({p for _, _, p in wf}), "new12": new12}, open(outp, "w"), default=float)
    lines = [f"{k}: 2y {v['all']} | 6m {v['6m'].get('meanR')} (n{v['6m']['n']}) | 3m {v['3m'].get('meanR')} (n{v['3m']['n']})"
             + (" WORKS" if v["works"] else "") for k, v in top]
    print("::notice title=btc→alts top12 by mean R (n ≥ 20)::" + "%0A".join(lines)[:4000], flush=True)
    print(f"::notice title=btc→alts summary::72 variants, Bonferroni |t| ≥ {zc}; works {sum(1 for v in rows.values() if v['works'])}; "
          f"walk-forward (6m fit → 3m test) {wfs}; picks {sorted({p for _, _, p in wf})}; best on the new 12 coins: {new12}", flush=True)
    sh = [f"{k}: {v['all']}" for k, v in rows.items() if k.startswith("btc|") and k.endswith("|off") and "|now|" in k]
    print("::notice title=btc→alts BTC-only (now, no regime)::" + "%0A".join(sh)[:4000], flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
