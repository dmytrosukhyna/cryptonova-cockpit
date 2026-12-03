"""Backlog 352 (owner 03.12 11:45: «несёмся вниз — почему не открываются срочные, резкие шорты») — the four candidates exactly as
written in the backlog line before any run. Research only; nothing here trades.

PRE-REGISTERED (written into this file before the first run; nothing changed after seeing results):
Data: the safety lab's archive lab.npz (Binance USDT-M 15m, 2022-11-20 → 2026-11-30). The backlog line said «OKX candles» — the session may
  not reach exchanges, so the archive already used for «Пробой вниз · шорт» is used instead (same coins, same bars). Coins: BTC, ETH, SOL.
Signals on CLOSED bars, entry at the next bar's open (no lookahead):
  a  1h bar: close/open − 1 ≤ −2 % AND close < the lowest low of the previous 24 bars → short; exit after 4 h at the close;
     stop = entry + 1.5 × ATR(14, 1h); take = entry − 2 × ATR.
  b  15m bar: close/open − 1 ≤ −1.2 % AND close < the lowest low of the previous 6 h (24 bars) → short; exit after 2 h;
     stop 1.5 × ATR(14, 15m), take 2 × ATR.
  c  continuation after the first bounce (1h): at closed bar i the 24h return ≤ −5 %, the lowest low L of the last 24 bars sits 1–3 bars
     back, and the highest high after it ≥ L × 1.015 → armed for the next 6 bars; the first of them whose low ≤ L × 1.005 fills a short
     at min(open, L × 1.005); exit after 8 h; stop 1.5 × ATR(14, 1h), take 2 × ATR (ATR at the arming bar).
  d  control: the SAME moments as a, b and c taken LONG (mirrored stop / take / time exit) — is the edge in the side or in the moment?
One trade per coin per variant at a time; a bar touching both stop and take counts as the stop.
Costs: 0.10 % round trip + 0.05 % slippage + funding 0.01 % per 8 h held (charged against both sides — conservative).
Score: net return per trade in % of the price. Counted period (owner 03.12 12:36): 2024-12-01 → 2026-11-30; 2022-11 → 2024-11 reported
  apart. Unit of the test = the pooled BTC+ETH+SOL trades of a variant (a, b, c and d-pooled): Bonferroni over 4 → |t| ≥ 2.24.
«Passes» = t ≥ 2.24 AND mean > 0 in both halves of the counted period (12.2024–11.2025, 12.2025–11.2026) AND still > 0 with the
  best single week removed (not one week of crashes) AND mean > 0 in the last 6 months.
Passing earns only a DEMO desk; real money is the owner's decision.
Usage: fast_shorts352.py lab.npz OUT.json"""
from __future__ import annotations

import json
import math
import statistics
import sys

import numpy as np

H = 3_600_000
T0 = 1733011200000          # 2024-12-01 00:00 UTC — counted period starts
TM = 1764547200000          # 2025-12-01 — second half starts
COST = 0.0015
FUND_PER_H = 0.0001 / 8


def agg(P, T, k):
    """15m (coins, 5, T) → k×15m bars: time, o, h, l, c."""
    n = P.shape[2] // k
    X = P[:, :, :n * k].reshape(P.shape[0], P.shape[1], n, k).astype(np.float64)
    with np.errstate(all="ignore"):
        return T[:n * k:k], X[:, 0, :, 0], np.nanmax(X[:, 1], 2), np.nanmin(X[:, 2], 2), X[:, 3, :, -1]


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


def low_prev(l, w):
    out = np.full(len(l), np.nan)
    for i in range(w, len(l)):
        out[i] = np.nanmin(l[i - w:i])
    return out


def simulate(side, entry, ei, A, h, l, c, hold, bar_h):
    """Trade from bar ei (filled at `entry`), returns (net %, exit index)."""
    n = len(c)
    if side < 0:
        stop, take = entry + 1.5 * A, entry - 2 * A
    else:
        stop, take = entry - 1.5 * A, entry + 2 * A
    end = min(ei + hold - 1, n - 1)
    px, ex = None, end
    for m in range(ei, end + 1):
        if side < 0:
            if h[m] >= stop:
                px, ex = stop, m
                break
            if l[m] <= take:
                px, ex = take, m
                break
        else:
            if l[m] <= stop:
                px, ex = stop, m
                break
            if h[m] >= take:
                px, ex = take, m
                break
    if px is None:
        px = c[end]
    ret = side * (px / entry - 1) - COST - FUND_PER_H * bar_h * (ex - ei + 1)
    return 100 * ret, ex


def run(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    coins = list(D["coins"])
    P, T = D["P"], D["T"]
    t1, o1, h1, l1, c1 = agg(P, T, 4)
    t15, o15, h15, l15, c15 = agg(P, T, 1)
    res = {}
    for coin in ("BTC", "ETH", "SOL"):
        j = coins.index(coin)
        # a / b: momentum breakdown on 1h and 15m
        for name, (t, o, h, l, c), thr, hold, bar_h in (("a", (t1, o1[j], h1[j], l1[j], c1[j]), -0.02, 4, 1.0),
                                                        ("b", (t15, o15[j], h15[j], l15[j], c15[j]), -0.012, 8, 0.25)):
            A = atr(h, l, c)
            lo = low_prev(l, 24)
            sig = (c / o - 1 <= thr) & (c < lo)
            for side, key in ((-1, name), (1, "d" + name)):
                trades, i, n = [], 30, len(c)
                while i < n - 2:
                    if not sig[i] or not (A[i] == A[i]) or not (o[i + 1] == o[i + 1]):
                        i += 1
                        continue
                    r, ex = simulate(side, o[i + 1], i + 1, A[i], h, l, c, hold, bar_h)
                    trades.append((int(t[i]), r))
                    i = ex + 1
                res[f"{key}:{coin}"] = trades
        # c: continuation after the first bounce (1h)
        o, h, l, c, t = o1[j], h1[j], l1[j], c1[j], t1
        A = atr(h, l, c)
        n = len(c)
        for side, key in ((-1, "c"), (1, "dc")):
            trades, i = [], 30
            while i < n - 8:
                if not (c[i - 24] == c[i - 24]) or not (A[i] == A[i]) or c[i] / c[i - 24] - 1 > -0.05:
                    i += 1
                    continue
                win = l[i - 23:i + 1]
                if np.isnan(win).all():
                    i += 1
                    continue
                jl = int(np.nanargmin(win)) + i - 23
                L = l[jl]
                back = i - jl
                if not (1 <= back <= 3) or np.nanmax(h[jl + 1:i + 1]) < L * 1.015:
                    i += 1
                    continue
                lvl = L * 1.005
                fill = None
                for m in range(i + 1, min(i + 7, n)):
                    if l[m] <= lvl:
                        fill = (min(o[m], lvl), m)
                        break
                if fill is None:
                    i += 1
                    continue
                r, ex = simulate(side, fill[0], fill[1], A[i], h, l, c, 8, 1.0)
                trades.append((int(t[i]), r))
                i = ex + 1
            res[f"{key}:{coin}"] = trades
    for key in ("a", "b", "c", "da", "db", "dc"):
        res[f"{key}:pooled"] = sorted(sum((res[f"{key}:{cn}"] for cn in ("BTC", "ETH", "SOL")), []))
    res["d:pooled"] = sorted(res["da:pooled"] + res["db:pooled"] + res["dc:pooled"])

    def st(xs):
        xs = [float(x) for x in xs if x == x]
        if len(xs) < 2:
            return {"n": len(xs)}
        m = sum(xs) / len(xs)
        sd = statistics.stdev(xs)
        return {"n": len(xs), "mean": round(m, 3), "win": round(sum(1 for x in xs if x > 0) / len(xs), 2),
                "t": round(m / (sd / math.sqrt(len(xs))), 2) if sd else 0.0, "sum": round(sum(xs), 1)}

    out = {}
    for key, tr in res.items():
        cnt = [(t, r) for t, r in tr if t >= T0]
        s = st([r for _, r in cnt])
        s["pre"] = st([r for t, r in tr if t < T0])
        s["h1"] = st([r for t, r in cnt if t < TM])
        s["h2"] = st([r for t, r in cnt if t >= TM])
        end = max([t for t, _ in cnt] or [0])
        s["m6"] = st([r for t, r in cnt if t >= end - 182 * 24 * H])
        s["m3"] = st([r for t, r in cnt if t >= end - 91 * 24 * H])
        weeks = {}
        for t, r in cnt:
            weeks[t // (7 * 24 * H)] = weeks.get(t // (7 * 24 * H), 0) + r
        bw = max(weeks, key=weeks.get) if weeks else None
        s["ex_best_week"] = st([r for t, r in cnt if t // (7 * 24 * H) != bw])
        s["best_week_share"] = round(weeks[bw] / s["sum"], 2) if bw is not None and s.get("sum") else None
        s["passes"] = bool(key.endswith("pooled") and s.get("t", 0) >= 2.24 and s["h1"].get("mean", -1) > 0 and s["h2"].get("mean", -1) > 0
                           and s["ex_best_week"].get("mean", -1) > 0 and s["m6"].get("mean", -1) > 0)
        out[key] = s
    json.dump(out, open(outp, "w"), default=float)
    lines = [f"{k}: n {s['n']} mean {s.get('mean')}% win {s.get('win')} t {s.get('t')} | h1 {s['h1'].get('mean')} h2 {s['h2'].get('mean')} "
             f"6m {s['m6'].get('mean')} (n{s['m6']['n']}) 3m {s['m3'].get('mean')} (n{s['m3']['n']}) exW {s['ex_best_week'].get('mean')} "
             f"pre {s['pre'].get('mean')} (n{s['pre']['n']}) bw {s['best_week_share']}{' PASS' if s['passes'] else ''}"
             for k, s in out.items() if k.endswith("pooled")]
    lines += [" ".join(f"{k}: n{s['n']} {s.get('mean')}% t{s.get('t')}" for k, s in out.items() if not k.endswith("pooled"))]
    print("::notice title=fast shorts 352::" + "%0A".join(lines)[:4000], flush=True)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
