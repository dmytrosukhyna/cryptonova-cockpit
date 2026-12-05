"""Backlog 361 — the "close above the previous high" long on the desks that actually take it, each on ITS OWN exit rules.
Pre-registered 05.12.2026 03:30 Kyiv, before any result (the rules below are copied from the live code and not tuned):

Q  «Квант-стол» (cnq/agents/quantum.py, paper): the first closed 4h bar whose close > the previous 4h bar's high; entry at the
   next 15m open; stop = that 4h bar's low − 0.3 × ATR(1h, 14, simple mean of the last 14 TR); half at +2R, then the stop rises to
   max(stop, entry × 1.0012, best 1h close − 1.5 ATR); time exit 72 h; inside a bar the stop is checked first; cost 0.2 % of entry.
   The live desk only arms it for 72 h after a GOOD quantum news item — that news history does not exist, so this is the
   UNCONDITIONAL base rate of the trigger (the news filter must beat it). Coins: ZEC, STRK, ALGO (the basket); BTC/ETH/SOL as a check.
   One open position per coin; a new trigger only after the previous trade closed.
S  «Ситуация сейчас» (cnq/agents/situation_desk.py, paper), LONG side, BTC trigger: two consecutive closed 1h bars close above the
   high of the 24 bars before them; entry at the next 1h open on BTC, ETH, SOL (the desk adds the 4 highest-beta alts — ETH/SOL here);
   stop = entry − k × ATR(coin, 1h) with k = (|BTC close − level| + 0.5 ATR_BTC) / ATR_BTC; cost 0.1 %. The live exit is
   "the stance stops agreeing", which depends on 7 inputs without history — two pre-set proxies: S1 = the stop or 24 h;
   S2 = the stop or the first BTC 1h close below its EMA20 (the desk's trend input flipping), cap 72 h. One position set at a time.
Window: entries 01.12.2024 → data end; halves split at 01.12.2025. Regime "спад" = BTC 4h EMA20 < EMA50 at entry.
Verdict per desk (from the backlog item): mean ≤ −0.05R with n ≥ 50 and both halves < 0 → «не входить по одному этому триггеру
без второго условия». Paper desks only; nothing real changes.
Usage: python scripts/research361_okx.py okx15m.npz --md results.md"""
from __future__ import annotations

import json
import math
import sys

import numpy as np

H = 3_600_000
START = 1733011200000          # 2024-12-01 UTC
SPLIT = 1764547200000          # 2025-12-01 UTC


def bars(z, coin, k):
    """15m arrays → k×15m bars [t, o, h, l, c] (rows with NaN dropped)"""
    syms = [str(s) for s in z["syms"]]
    i = syms.index(coin)
    t = z["times"].astype(np.int64)
    o, h, l, c = (z[x][i].astype(np.float64) for x in ("open", "high", "low", "close"))
    n = len(t) // k * k
    T = t[:n].reshape(-1, k)[:, 0]
    O = o[:n].reshape(-1, k)[:, 0]
    Hh = np.nanmax(h[:n].reshape(-1, k), axis=1) if k > 1 else h[:n]
    L = np.nanmin(l[:n].reshape(-1, k), axis=1) if k > 1 else l[:n]
    C = c[:n].reshape(-1, k)[:, -1]
    ok = ~(np.isnan(O) | np.isnan(C) | np.isnan(Hh) | np.isnan(L))
    if k > 1:
        ok &= ~np.isnan(o[:n].reshape(-1, k)).any(axis=1)
    return np.stack([T[ok].astype(np.float64), O[ok], Hh[ok], L[ok], C[ok]], axis=1)


def atr_simple(b1, j, n=14):
    """mean of the last n TR on 1h bars ending at index j (inclusive)"""
    s = max(1, j - n + 1)
    tr = [max(b1[i, 2] - b1[i, 3], abs(b1[i, 2] - b1[i - 1, 4]), abs(b1[i, 3] - b1[i - 1, 4])) for i in range(s, j + 1)]
    return sum(tr) / len(tr) if tr else 0.0


def ema_series(x, n):
    out, e = np.empty(len(x)), None
    for i, v in enumerate(x):
        e = v if e is None else e + (v - e) * 2 / (n + 1)
        out[i] = e
    return out


def regime_fn(b4btc):
    e20, e50 = ema_series(b4btc[:, 4], 20), ema_series(b4btc[:, 4], 50)
    ends = b4btc[:, 0] + 4 * H

    def down(t):
        j = np.searchsorted(ends, t, side="right") - 1      # the last 4h bar closed by t
        return bool(j >= 50 and e20[j] < e50[j])
    return down


def run_Q(z, coin, down):
    b4, b1, b15 = bars(z, coin, 16), bars(z, coin, 4), bars(z, coin, 1)
    if len(b4) < 60:
        return []
    t1 = b1[:, 0]
    t15 = b15[:, 0]
    out, busy_until = [], 0
    for q in range(1, len(b4)):
        P, Q = b4[q - 1], b4[q]
        if Q[0] != P[0] + 4 * H or Q[4] <= P[2]:
            continue
        te = Q[0] + 4 * H                                    # the bar closed; entry on the next 15m open
        if te < START or te < busy_until:
            continue
        k15 = np.searchsorted(t15, te)
        if k15 >= len(b15) or t15[k15] != te:
            continue
        e = b15[k15, 1]
        j1 = np.searchsorted(t1, te) - 1                     # last closed 1h bar
        if j1 < 15:
            continue
        a = atr_simple(b1, j1)
        stop = Q[3] - 0.3 * a
        if a <= 0 or stop >= e:
            continue
        risk = e - stop
        tp, half, rh, best = e + 2 * risk, False, 0.0, e
        res, tx = None, None
        j = j1 + 1
        while j < len(b1) and b1[j, 0] < te + 72 * H:      # 1h bars after the entry (the live desk walks closed 1h bars)
            r = b1[j]
            if r[3] <= stop:
                res, tx = (0.5 if half else 1.0) * (stop - e) / risk + rh, r[0] + H
                break
            if not half and r[2] >= tp:
                half, rh = True, 1.0
            best = max(best, r[4])
            if half:
                stop = max(stop, e * 1.0012, best - 1.5 * a)
            j += 1
        if res is None:
            if j >= len(b1):
                break                                        # open at data end — not counted
            last = b1[j - 1, 4]
            res, tx = (0.5 if half else 1.0) * (last - e) / risk + rh, te + 72 * H
        res -= 0.002 * e / risk
        out.append({"t": int(te), "R": float(res), "c": 0.002 * e / risk, "down": down(te), "stop_pct": 100 * risk / e})
        busy_until = tx
    return out


def run_S(z, down, coins=("BTC", "ETH", "SOL")):
    B = {c: bars(z, c, 4) for c in coins}
    b = B["BTC"]
    tb = b[:, 0]
    e20 = ema_series(b[:, 4], 20)
    res = {"S1": {c: [] for c in coins}, "S2": {c: [] for c in coins}}
    busy = {"S1": 0, "S2": 0}
    for i in range(26, len(b) - 1):
        hi = b[i - 25:i - 1, 2].max()                        # the 24 bars before the first of the two closes
        if not (b[i - 1, 4] > hi and b[i, 4] > hi):
            continue
        if not (b[i - 1, 0] == b[i, 0] - H and b[i - 25, 0] == b[i, 0] - 25 * H):
            continue
        te = b[i, 0] + H
        if te < START:
            continue
        ab = atr_simple(b, i, 14)
        if ab <= 0:
            continue
        k = (abs(b[i, 4] - hi) + 0.5 * ab) / ab
        for v in ("S1", "S2"):
            if te < busy[v]:
                continue
            exits = []
            for c in coins:
                bc = B[c]
                jc = np.searchsorted(bc[:, 0], te)
                if jc >= len(bc) or bc[jc, 0] != te:
                    continue
                e = bc[jc, 1]
                a = atr_simple(bc, jc - 1, 14)
                if a <= 0:
                    continue
                stop = e - k * a
                risk = e - stop
                cap = te + (24 if v == "S1" else 72) * H
                ex, tx, j = None, None, jc
                while j < len(bc) and bc[j, 0] < cap:
                    if bc[j, 3] <= stop:
                        ex, tx = stop, bc[j, 0] + H
                        break
                    if v == "S2":
                        jb = np.searchsorted(tb, bc[j, 0])
                        if jb < len(b) and tb[jb] == bc[j, 0] and b[jb, 4] < e20[jb]:
                            ex, tx = bc[j, 4], bc[j, 0] + H
                            break
                    j += 1
                if ex is None:
                    if j >= len(bc):
                        continue
                    ex, tx = bc[j - 1, 4], cap
                R = (ex - e) / risk - 0.001 * e / risk
                res[v][c].append({"t": int(te), "R": float(R), "c": 0.001 * e / risk, "down": down(te), "stop_pct": 100 * risk / e})
                exits.append(tx)
            if exits:
                busy[v] = max(exits)
    return res


def stat(tr):
    if not tr:
        return {"n": 0}
    r = np.array([x["R"] for x in tr])
    m, sd = float(r.mean()), float(r.std(ddof=1)) if len(r) > 1 else 0.0
    h1 = [x["R"] for x in tr if x["t"] < SPLIT]
    h2 = [x["R"] for x in tr if x["t"] >= SPLIT]
    dn = [x["R"] for x in tr if x["down"]]
    up = [x["R"] for x in tr if not x["down"]]
    f = lambda a: round(float(np.mean(a)), 3) if a else None  # noqa: E731
    return {"n": len(r), "R": round(m, 3), "t": round(m / sd * math.sqrt(len(r)), 2) if sd > 0 else None,
            "win": round(float((r > 0).mean()), 2), "gross": round(m + float(np.mean([x["c"] for x in tr])), 3), "H1": f(h1), "nH1": len(h1), "H2": f(h2), "nH2": len(h2),
            "down": f(dn), "n_down": len(dn), "not_down": f(up), "n_not_down": len(up),
            "stop_med": round(float(np.median([x["stop_pct"] for x in tr])), 2), "sum_R": round(float(r.sum()), 1)}


def verdict(s):
    if s.get("n", 0) < 50:
        return "мало сделок"
    neg = s["R"] <= -0.05 and (s["H1"] or 0) < 0 and (s["H2"] or 0) < 0
    return "МИНУС подтверждён" if neg else "минус не подтверждён"


def main(argv):
    src = argv[1]
    md = argv[argv.index("--md") + 1] if "--md" in argv else "results.md"
    z = np.load(src, allow_pickle=True)
    down = regime_fn(bars(z, "BTC", 16))
    rep = {"Q": {}, "S": {}}
    for c in ("ZEC", "STRK", "ALGO", "BTC", "ETH", "SOL"):
        rep["Q"][c] = stat(run_Q(z, c, down))
    basket = []
    for c in ("ZEC", "STRK", "ALGO"):
        basket += run_Q(z, c, down)
    rep["Q"]["basket"] = stat(basket)
    S = run_S(z, down)
    for v in ("S1", "S2"):
        for c, tr in S[v].items():
            rep["S"][f"{v}_{c}"] = stat(tr)
        rep["S"][f"{v}_all"] = stat(sum(S[v].values(), []))
    rep["data_end"] = int(z["times"][-1])
    json.dump(rep, open("research361.json", "w"), ensure_ascii=False, indent=1)
    L = ["# Backlog 361 — 'close above the previous high' long on the desks' own exits (OKX 15m)", "",
         "| set | n | R | gross R | t | win | H1 (n) | H2 (n) | down (n) | not down (n) | stop med % | ΣR | verdict |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for g in ("Q", "S"):
        for k, s in rep[g].items():
            if not s.get("n"):
                L.append(f"| {g} {k} | 0 ||||||||||||")
                continue
            L.append(f"| {g} {k} | {s['n']} | {s['R']} | {s['gross']} | {s['t']} | {s['win']} | {s['H1']} ({s['nH1']}) | {s['H2']} ({s['nH2']}) | "
                     f"{s['down']} ({s['n_down']}) | {s['not_down']} ({s['n_not_down']}) | {s['stop_med']} | {s['sum_R']} | {verdict(s)} |")
    L += ["", f"data_end: {rep['data_end']}"]
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv)
