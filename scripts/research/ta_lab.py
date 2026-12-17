"""TA lab (owner 03.12.2026 15:37 / 15:38): the standing re-test of technical analysis — the catalog's methods (config/ta_catalog.json,
Wyckoff first) on BTC / ETH / SOL and the lab's coins, 4h / 1h / 15m, the last 2 years; plus a pre-registered «wild» batch of random
recombinations. PAPER RESEARCH ONLY.

Standard: entry at the next bar's open; stops from each definition; exits 2R (max 48 bars) / 24 bars / the opposite edge; costs taker
0.05% + slippage 0.05% a side (alts: slippage 0.10%); R = net % / risk %. Per variant: pooled over coins (t-stat; trades of different
coins at the same time are correlated, so t is optimistic), the majors separately, the last 6 and 3 months; rolling walk-forward per
method (fit 6 months → the best variant → its next 3 months); results by the BTC 1d regime at entry (up / down / range / high-vol).
Bonferroni per batch. Statuses: works (passes, WF > 0, last 6m > 0) / works-in-regime (a regime cell passes Bonferroni over
variants × 4 and its last 6m > 0) / fails (WF ≤ 0 and nothing passes) / tested (inconclusive).
Usage: ta_lab.py lab.npz OUT.json [--wild-seed N] [--wild-n 60]"""
import datetime as dt
import json, math, os, random, sys, time, urllib.request

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cnq.agents import patterns as PT

T0 = 1733011200000                     # 2024-12-01
MAJ = ("BTC", "ETH", "SOL")
FEE, SLIP, SLIP_ALT = 0.05, 0.05, 0.10
TFS = {"15m": 1, "1h": 4, "4h": 16}
HMAX = 48
DAY = 86_400_000


def note(title, msg):
    print(f"::notice title={title}::" + str(msg).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


# ── data ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def load(path):
    D = dict(np.load(path, allow_pickle=True))
    T, P = D["T"].astype(np.int64), D["P"]
    coins = [str(c) for c in D["coins"]]
    i0 = int(np.searchsorted(T, T0))
    return T[i0:], P[:, :, i0:], coins


def bars(T, X, k):
    """15m → k×15m bars aligned to k×15m from the epoch: dict of arrays t, o, h, l, c, v"""
    step = k * 900_000
    off = int((-(int(T[0]) % step)) % step // 900_000)
    T, X = T[off:], X[:, off:]
    n = (len(T)) // k
    T, X = T[:n * k], X[:, :n * k]
    r = lambda a: a.reshape(n, k)                       # noqa: E731
    o = r(X[0])[:, 0]
    h = np.nanmax(r(X[1]), 1)
    lo = np.nanmin(r(X[2]), 1)
    c = r(X[3])[:, -1]
    v = np.nansum(r(X[4]), 1) if X.shape[0] > 4 else np.ones(n)
    ok = ~np.isnan(c) & ~np.isnan(o)
    return {"t": r(T)[:, 0][ok], "o": o[ok].astype(float), "h": h[ok].astype(float), "l": lo[ok].astype(float), "c": c[ok].astype(float),
            "v": v[ok].astype(float)}


def prep(b):
    c, h, l = b["c"], b["h"], b["l"]
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    b["atr"] = pd.Series(tr).rolling(14, min_periods=14).mean().values
    b["vm"] = pd.Series(b["v"]).rolling(20, min_periods=10).mean().shift(1).values
    b["S"] = pd.Series(l).shift(2).rolling(40, min_periods=40).min().values       # the TR edges from the 40 bars before t (excl. 2)
    b["R"] = pd.Series(h).shift(2).rolling(40, min_periods=40).max().values
    b["ret60"] = pd.Series(c).shift(42).pct_change(60).values
    return b


# ── the regime (BTC 1d at the previous completed day) ───────────────────────────────────────────────────────────────────
def regimes(btc):
    d = bars(btc["T"], btc["X"], 96)
    c = pd.Series(d["c"])
    e = c.ewm(span=50, adjust=False).mean()
    slope = e - e.shift(10)
    pc = c.shift(1)
    tr = pd.concat([pd.Series(d["h"]) - pd.Series(d["l"]), (pd.Series(d["h"]) - pc).abs(), (pd.Series(d["l"]) - pc).abs()], axis=1).max(1)
    atrp = tr.rolling(14).mean() / c
    q80 = atrp.rolling(365, min_periods=60).quantile(0.8)
    lab = np.where(atrp >= q80, "highvol", np.where((c > e) & (slope > 0), "up", np.where((c < e) & (slope < 0), "down", "range")))
    return d["t"], lab


def regime_at(rt, rl, t):
    i = int(np.searchsorted(rt, t - DAY, side="right")) - 1
    return str(rl[i]) if i >= 0 else "range"


# ── the signals: [(i, side, stop, target|None)] ────────────────────────────────────────────────────────────────────────
def tr_ok(b, i):
    S, R, a = b["S"][i], b["R"][i], b["atr"][i]
    if not (a > 0) or S != S or R != R:
        return False
    w = (R - S) / a
    if not 3 <= w <= 12:
        return False
    lo, hi = b["l"][i - 42:i - 2], b["h"][i - 42:i - 2]
    return (lo <= S + 0.5 * a).sum() >= 2 and (hi >= R - 0.5 * a).sum() >= 2


def ctx(b, i):
    """«acc» / «dist» / «none»: the prior trend + the volume on down vs up bars inside the TR"""
    r = b["ret60"][i]
    sl = slice(i - 42, i - 2)
    dn = b["v"][sl][b["c"][sl] < b["o"][sl]].sum()
    up = b["v"][sl][b["c"][sl] > b["o"][sl]].sum()
    if r == r and r > 0.08 and dn > up:
        return "dist"
    if r == r and r < -0.08 and up > dn:
        return "acc"
    return "none"


def wyckoff(b, kind, vol="any", context="any"):
    o, h, l, c, v, a, vm, S, R = (b[k] for k in ("o", "h", "l", "c", "v", "atr", "vm", "S", "R"))
    n, out = len(c), []
    with np.errstate(invalid="ignore"):
        if kind == "spring":
            m = (l < S - 0.1 * a) & (c > S)
        elif kind == "utad":
            m = (h > R + 0.1 * a) & (c < R)
        elif kind in ("sos", "lps"):
            m = (c > R + 0.1 * a) & (np.r_[np.inf, c[:-1]] <= R) & (v >= 1.5 * vm)
        elif kind in ("sow", "lpsy"):
            m = (c < S - 0.1 * a) & (np.r_[-np.inf, c[:-1]] >= S) & (v >= 1.5 * vm)
        else:
            m = (v >= 2 * vm) & ((h - l) <= 0.7 * a)
    m[:110] = False
    m[n - 1:] = False
    for i in np.where(m)[0]:
        if not (a[i] > 0) or not tr_ok(b, i):
            continue
        if vol == "quiet" and kind in ("spring", "utad") and not (v[i] <= 1.5 * vm[i]):
            continue
        if context == "ctx" and ctx(b, i) != ("acc" if kind in ("spring", "sos", "lps") else "dist"):
            continue
        if kind == "spring":
            out.append((i, 1, l[i] - 0.2 * a[i], R[i]))
        elif kind == "utad":
            out.append((i, -1, h[i] + 0.2 * a[i], S[i]))
        elif kind == "sos":
            out.append((i, 1, R[i] - a[i], None))
        elif kind == "sow":
            out.append((i, -1, S[i] + a[i], None))
        elif kind == "lps":
            for j in range(i + 1, min(n - 1, i + 13)):
                if R[i] - 0.5 * a[j] <= l[j] <= R[i] + 0.5 * a[j] and c[j] > o[j]:
                    out.append((j, 1, R[i] - a[j], None))
                    break
        elif kind == "lpsy":
            for j in range(i + 1, min(n - 1, i + 13)):
                if S[i] - 0.5 * a[j] <= h[j] <= S[i] + 0.5 * a[j] and c[j] < o[j]:
                    out.append((j, -1, S[i] + a[j], None))
                    break
        else:
            pos = (c[i] - S[i]) / max(R[i] - S[i], 1e-12)
            if pos > 0.66:
                out.append((i, -1, c[i] + 1.5 * a[i], S[i]))
            elif pos < 0.33:
                out.append((i, 1, c[i] - 1.5 * a[i], R[i]))
    return out


def swings(b, k=3):
    if "_sw" not in b:
        h, l = pd.Series(b["h"]), pd.Series(b["l"])
        b["_sw"] = ((h == h.rolling(2 * k + 1, center=True).max()).values, (l == l.rolling(2 * k + 1, center=True).min()).values)
    return b["_sw"]


def smc(b, kind):
    """bos / choch / sweep from confirmed swings (a swing at i is known at i + 3)"""
    o, h, l, c, a = (b[k] for k in ("o", "h", "l", "c", "atr"))
    sh, sl = swings(b)
    H, L = [], []
    used_h, used_l = set(), set()
    out = []
    for i in range(10, len(c) - 1):
        j = i - 3
        if sh[j]:
            H.append((j, h[j]))
        if sl[j]:
            L.append((j, l[j]))
        if len(H) < 2 or len(L) < 2 or not (a[i] > 0):
            continue
        up = H[-1][1] > H[-2][1] and L[-1][1] > L[-2][1]
        dn = H[-1][1] < H[-2][1] and L[-1][1] < L[-2][1]
        if kind in ("bos", "choch"):
            if c[i] < L[-1][1] <= c[i - 1] and L[-1][0] not in used_l:
                used_l.add(L[-1][0])
                if (kind == "bos" and dn) or (kind == "choch" and up):
                    out.append((i, -1, H[-1][1], None))
            if c[i] > H[-1][1] >= c[i - 1] and H[-1][0] not in used_h:
                used_h.add(H[-1][0])
                if (kind == "bos" and up) or (kind == "choch" and dn):
                    out.append((i, 1, L[-1][1], None))
        elif kind == "sweep":
            if i - H[-1][0] <= 50 and h[i] > H[-1][1] and c[i] < H[-1][1] and H[-1][0] not in used_h:
                used_h.add(H[-1][0])
                out.append((i, -1, h[i] + 0.2 * a[i], L[-1][1]))
            if i - L[-1][0] <= 50 and l[i] < L[-1][1] and c[i] > L[-1][1] and L[-1][0] not in used_l:
                used_l.add(L[-1][0])
                out.append((i, 1, l[i] - 0.2 * a[i], H[-1][1]))
    return out


def triangles(b, kind):
    rows = list(zip(b["t"].tolist(), b["o"].tolist(), b["h"].tolist(), b["l"].tolist(), b["c"].tolist()))
    out, seen = [], set()
    want = {"desc": "descending_triangle", "asc": "ascending_triangle", "weak": "weakening_support"}[kind]
    for i in range(60, len(rows) - 1):
        for p in PT.detect(rows[:i + 1], "4h", "X"):
            if p["kind"] != want or p["status"] not in ("broken_down", "broken_up") or p["id"] in seen:
                continue
            seen.add(p["id"])
            a = b["atr"][i]
            if p["status"] == "broken_down":
                stop = p.get("line_now") if kind == "desc" and p.get("line_now") else p["level"] + a
                out.append((i, -1, stop, p["target"] if kind != "asc" else None))
            elif kind == "asc":
                out.append((i, 1, p.get("line_now") or p["level"] - a, p["target"]))
            elif kind == "desc":                                   # an upside break of a descending triangle (the minority case)
                out.append((i, 1, p["level"], None))
    return out


def baseline(b, kind):
    c, h, l, a = b["c"], b["h"], b["l"], b["atr"]
    out = []
    if kind == "donchian":
        hi = pd.Series(h).shift(1).rolling(20).max().values
        lo = pd.Series(l).shift(1).rolling(20).min().values
        for i in range(21, len(c) - 1):
            if c[i] > hi[i] and c[i - 1] <= hi[i - 1]:
                out.append((i, 1, c[i] - 2 * a[i], None))
            elif c[i] < lo[i] and c[i - 1] >= lo[i - 1]:
                out.append((i, -1, c[i] + 2 * a[i], None))
    elif kind == "ema_cross":
        f = pd.Series(c).ewm(span=20, adjust=False).mean().values
        s = pd.Series(c).ewm(span=50, adjust=False).mean().values
        for i in range(51, len(c) - 1):
            if f[i] > s[i] and f[i - 1] <= s[i - 1]:
                out.append((i, 1, c[i] - 2 * a[i], None))
            elif f[i] < s[i] and f[i - 1] >= s[i - 1]:
                out.append((i, -1, c[i] + 2 * a[i], None))
    elif kind == "supertrend":
        mid = (h + l) / 2
        up, dn = mid - 3 * a, mid + 3 * a
        trend, fu, fd = 1, up[14], dn[14]
        for i in range(15, len(c) - 1):
            if not (a[i] > 0):
                continue
            fu = max(up[i], fu) if c[i - 1] > fu else up[i]
            fd = min(dn[i], fd) if c[i - 1] < fd else dn[i]
            nt = 1 if c[i] > fd else -1 if c[i] < fu else trend
            if nt != trend:
                out.append((i, nt, fu if nt > 0 else fd, None))
            trend = nt
    elif kind == "crowd":                                          # 3 same-direction closes with rising volume → the crowd's side
        v = b["v"]
        for i in range(4, len(c) - 1):
            d = np.sign(c[i - 2:i + 1] - b["o"][i - 2:i + 1])
            if abs(d.sum()) == 3 and v[i] > v[i - 1] > v[i - 2]:
                out.append((i, int(d[0]), c[i] - d[0] * 1.5 * a[i], None))
    return out


METHODS = {   # catalog id → [(variant name, fn(b) → events)]
    "wy_spring": [(f"spring|{vo}|{cx}", (lambda vo, cx: lambda b: wyckoff(b, "spring", vo, cx))(vo, cx)) for vo in ("any", "quiet") for cx in ("any", "ctx")],
    "wy_utad": [(f"utad|{vo}|{cx}", (lambda vo, cx: lambda b: wyckoff(b, "utad", vo, cx))(vo, cx)) for vo in ("any", "quiet") for cx in ("any", "ctx")],
    "wy_sos_lps": [(f"{k}|{cx}", (lambda k, cx: lambda b: wyckoff(b, k, "any", cx))(k, cx)) for k in ("sos", "lps") for cx in ("any", "ctx")],
    "wy_sow_lpsy": [(f"{k}|{cx}", (lambda k, cx: lambda b: wyckoff(b, k, "any", cx))(k, cx)) for k in ("sow", "lpsy") for cx in ("any", "ctx")],
    "wy_effort": [("effort", lambda b: wyckoff(b, "effort"))],
    "smc_bos": [("bos", lambda b: smc(b, "bos"))],
    "smc_choch": [("choch", lambda b: smc(b, "choch"))],
    "smc_sweep": [("sweep", lambda b: smc(b, "sweep"))],
    "pat_desc_tri": [("desc", lambda b: triangles(b, "desc"))],
    "pat_asc_tri": [("asc", lambda b: triangles(b, "asc"))],
    "pat_weak_sup": [("weak", lambda b: triangles(b, "weak"))],
    "ind_donchian": [("donchian20", lambda b: baseline(b, "donchian"))],
    "ind_supertrend": [("st10x3", lambda b: baseline(b, "supertrend"))],
    "ind_ema_cross": [("ema20x50", lambda b: baseline(b, "ema_cross"))],
}
EXITS = ("2R", "24b", "edge")


def simulate(b, ev, alt):
    """→ {exit: [(t, R, net%)]} for the events"""
    o, h, l, c, t = b["o"], b["h"], b["l"], b["c"], b["t"]
    cost = 2 * FEE + 2 * (SLIP_ALT if alt else SLIP)
    res = {x: [] for x in EXITS}
    n = len(c)
    for (i, s, stop, tgt) in ev:
        if i + 2 >= n:
            continue
        e = o[i + 1]
        risk = abs(e - stop)
        if not (risk > 0) or risk / e > 0.15 or risk / e < 0.0005 or (s > 0 and stop >= e) or (s < 0 and stop <= e):
            continue
        j1 = min(n, i + 1 + HMAX)
        hh, ll, cc = h[i + 1:j1], l[i + 1:j1], c[i + 1:j1]
        adv = (ll <= stop) if s > 0 else (hh >= stop)
        fs = int(np.argmax(adv)) if adv.any() else len(cc)
        for x in EXITS:
            if x == "edge" and tgt is None:
                continue
            if x == "24b":
                k = min(24, len(cc)) - 1
                ex = stop if fs <= k else cc[k]
            else:
                tp = e + s * 2 * risk if x == "2R" else tgt
                if (s > 0 and tp <= e) or (s < 0 and tp >= e):
                    continue
                hit = (hh >= tp) if s > 0 else (ll <= tp)
                ft = int(np.argmax(hit)) if hit.any() else len(cc)
                ex = stop if fs <= ft and fs < len(cc) else tp if ft < len(cc) else cc[-1]
            net = s * (ex - e) / e * 100 - cost
            res[x].append((int(t[i]), net / (risk / e * 100), net))
    return res


def stt(rs):
    xs = np.array(rs, float)
    if len(xs) < 2:
        return {"n": int(len(xs))}
    sd = xs.std(ddof=1)
    return {"n": int(len(xs)), "meanR": round(float(xs.mean()), 3), "win": round(float((xs > 0).mean()), 2),
            "t": round(float(xs.mean() / (sd / math.sqrt(len(xs)))), 2) if sd > 0 else 0.0}


def cst(L):
    """t on per-timestamp means (trades of different coins at the same bar are one observation) — the honest t; n = trades"""
    if not L:
        return {"n": 0}
    g = {}
    for x in L:
        g.setdefault(x[0], []).append(x[1])
    s = stt([sum(v) / len(v) for v in g.values()])
    xs = [x[1] for x in L]
    return {"n": len(xs), "n_t": len(g), "meanR": round(float(np.mean(xs)), 3), "win": round(float((np.array(xs) > 0).mean()), 2),
            "t": s.get("t", 0.0)}


def zcrit(m):
    """two-sided Bonferroni critical |t| for m tests at α = 0.05 (normal approximation)"""
    from statistics import NormalDist
    return round(NormalDist().inv_cdf(1 - 0.025 / max(1, m)), 2)


# ── overfitting checks (backlog 372 + 391, 17.12): CSCV / PBO, the deflated Sharpe ratio, the parameter plateau ─────────
WEEK = 7 * DAY


def weekly_matrix(trades, t0, t1, min_n=20):
    """(method, variant, tf, exit) → trades  ⇒  keys, M[variants × weeks] of the summed R per week (0 = no trade that week)"""
    nw = max(1, int((t1 - t0) // WEEK) + 1)
    keys, rows = [], []
    for k, L in trades.items():
        if len(L) < min_n:
            continue
        w = np.zeros(nw)
        for x in L:
            j = int((x[0] - t0) // WEEK)
            if 0 <= j < nw:
                w[j] += x[1]
        keys.append(k)
        rows.append(w)
    return keys, (np.array(rows) if rows else np.zeros((0, nw)))


def _sharpe(M):
    sd = M.std(axis=-1, ddof=1)
    return np.where(sd > 0, M.mean(axis=-1) / np.where(sd > 0, sd, 1), 0.0)


def pbo_cscv(M, S=16, max_combos=12870, seed=7):
    """Bailey, Borwein, López de Prado, Zhu (2015): split the weeks into S blocks; for every half/half split pick the best in-sample
    Sharpe and read its out-of-sample rank; PBO = share of splits where it lands in the bottom half (logit ≤ 0)."""
    from itertools import combinations
    N, T = M.shape
    if N < 2 or T < 2 * S:
        return {"pbo": None, "n_var": int(N), "weeks": int(T)}
    blocks = np.array_split(np.arange(T), S)
    combos = list(combinations(range(S), S // 2))
    if len(combos) > max_combos:
        combos = random.Random(seed).sample(combos, max_combos)
    lam, deg = [], []
    for cmb in combos:
        ins = np.concatenate([blocks[i] for i in cmb])
        oos = np.concatenate([blocks[i] for i in range(S) if i not in cmb])
        si, so = _sharpe(M[:, ins]), _sharpe(M[:, oos])
        b = int(np.argmax(si))
        w = (np.sum(so < so[b]) + 0.5 * (np.sum(so == so[b]) - 1) + 1) / (N + 1)
        lam.append(math.log(w / (1 - w)))
        deg.append(so[b])
    lam = np.array(lam)
    return {"pbo": round(float((lam <= 0).mean()), 3), "n_var": int(N), "weeks": int(T), "splits": len(combos),
            "oos_sharpe_of_best_median": round(float(np.median(deg)), 3), "oos_sharpe_of_best_neg": round(float((np.array(deg) <= 0).mean()), 3)}


def dsr(x, sr_all, null_var=True):
    """Bailey & López de Prado (2014): P(true Sharpe > the best-of-N luck bar) for the weekly series x, N = len(sr_all) trials.
    null_var: the bar uses the null variance of a Sharpe estimate, 1/(T-1) (the trial cells are very uneven — sparse cells and
    plainly losing ones — so their cross-section variance would put the bar far too high); False = the cross-trial variance."""
    from statistics import NormalDist
    nd = NormalDist()
    x = np.asarray(x, float)
    T, N = len(x), len(sr_all)
    if T < 10 or N < 2 or x.std(ddof=1) == 0:
        return None
    sr = x.mean() / x.std(ddof=1)
    z = (x - x.mean()) / x.std(ddof=0)
    sk, ku = float((z ** 3).mean()), float((z ** 4).mean())
    g = 0.5772156649
    v = 1.0 / (T - 1) if null_var else float(np.var(sr_all, ddof=1))
    sr0 = math.sqrt(max(v, 0.0)) * ((1 - g) * nd.inv_cdf(1 - 1 / N) + g * nd.inv_cdf(1 - 1 / (N * math.e)))
    den = 1 - sk * sr + (ku - 1) / 4 * sr * sr
    if den <= 0:
        return None
    return {"sr_w": round(float(sr), 3), "sr0_w": round(sr0, 3), "dsr": round(nd.cdf((sr - sr0) * math.sqrt(T - 1) / math.sqrt(den)), 3),
            "psr0": round(nd.cdf(sr * math.sqrt(T - 1) / math.sqrt(den)), 3)}


def overfit(trades, t0, t1):
    """the whole batch and each method: PBO, DSR of the best cells, the plateau (cells of the method within 90 % of its best Sharpe)"""
    keys, M = weekly_matrix(trades, t0, t1)
    if not len(keys):
        return {}
    sr = _sharpe(M)
    order = np.argsort(-sr)
    out = {"all": pbo_cscv(M), "weeks": int(M.shape[1]), "n_var": len(keys),
           "top": [{"key": "|".join(keys[i]), **(dsr(M[i], sr) or {}), "dsr_xvar": (dsr(M[i], sr, False) or {}).get("dsr")} for i in order[:8]], "methods": {}}
    for mid in sorted({k[0] for k in keys}):
        ix = [i for i, k in enumerate(keys) if k[0] == mid]
        b = max(ix, key=lambda i: sr[i])
        near = [i for i in ix if sr[b] > 0 and sr[i] >= 0.9 * sr[b]]
        out["methods"][mid] = {"n_var": len(ix), "best": "|".join(keys[b][1:]), "sr_w": round(float(sr[b]), 3),
                               "plateau": len(near), "median_sr_w": round(float(np.median(sr[ix])), 3),
                               "pbo": pbo_cscv(M[ix]).get("pbo") if len(ix) >= 4 else None,
                               "dsr_in_method": (dsr(M[b], sr[ix]) or {}).get("dsr") if len(ix) >= 2 else None,
                               "dsr_in_batch": (dsr(M[b], sr) or {}).get("dsr")}
    return out


# ── the wild batch (pre-registered, seeded) ────────────────────────────────────────────────────────────────────────────
def wild_specs(base_ids, seed, n):
    rnd = random.Random(seed)
    ops = ["AND", "NOT", "INV", "SHIFT", "CROSS", "REGIME", "CROWD_FADE"]
    out = []
    while len(out) < n:
        op = rnd.choice(ops)
        a, b2 = rnd.sample(base_ids, 2)
        sp = {"op": op, "a": a, "tf": rnd.choice(list(TFS)), "exit": rnd.choice(["2R", "24b"])}
        if op in ("AND", "NOT"):
            sp.update(b=b2, k=rnd.choice([3, 6, 12]))
        elif op == "SHIFT":
            sp.update(s=rnd.choice([1, 2, 3, 6]))
        elif op == "REGIME":
            sp.update(r=rnd.choice(["up", "down", "range", "highvol"]))
        elif op == "CROWD_FADE":
            sp.update(a="crowd")
        sp["id"] = "|".join(f"{k}={v}" for k, v in sp.items())
        if sp["id"] not in {x["id"] for x in out}:
            out.append(sp)
    return out


def wild_events(sp, cache, b, coin, btc_events):
    A = cache.get((sp["a"], coin, sp["tf"])) or []
    if sp["op"] == "AND" or sp["op"] == "NOT":
        B = cache.get((sp["b"], coin, sp["tf"])) or []
        bi = {}
        for (i, s, _, _) in B:
            bi.setdefault(s, []).append(i)
        keep = []
        for e in A:
            near = any(0 <= e[0] - j <= sp["k"] for j in bi.get(e[1], []))
            if (sp["op"] == "AND") == near:
                keep.append(e)
        return keep
    if sp["op"] == "INV" or sp["op"] == "CROWD_FADE":
        return [(i, -s, b["o"][i + 1] + (b["o"][i + 1] - stop) if i + 1 < len(b["o"]) else stop, None) for (i, s, stop, _) in A]
    if sp["op"] == "SHIFT":
        out = []
        for (i, s, stop, _) in A:
            j = i + sp["s"]
            if j + 1 < len(b["o"]):
                d = abs(b["o"][min(i + 1, len(b["o"]) - 1)] - stop)
                out.append((j, s, b["o"][j + 1] - s * d, None))
        return out
    if sp["op"] == "CROSS":                                      # a BTC event → the same side on this coin, stop 2 ATR
        ti = {int(t): k for k, t in enumerate(b["t"])}
        out = []
        for (tt, s) in btc_events.get((sp["a"], sp["tf"]), []):
            k = ti.get(tt)
            if k is not None and k + 1 < len(b["o"]) and b["atr"][k] > 0:
                out.append((k, s, b["o"][k + 1] - s * 2 * b["atr"][k], None))
        return out
    return A                                                      # REGIME: filtered later


def okx_hist(coin, bar, n=300):
    rows, after = [], ""
    for _ in range((n + 99) // 100):
        u = f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar={bar}&limit=100" + (f"&after={after}" if after else "")
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "cnq-research"}), timeout=20) as r:
            d = json.loads(r.read().decode()).get("data") or []
        if not d:
            break
        rows += d
        after = d[-1][0]
        time.sleep(0.15)
    rows = sorted({int(r[0]): r for r in rows if str(r[8]) == "1"}.values(), key=lambda r: int(r[0]))[-n:]
    return {"t": np.array([int(r[0]) for r in rows]), "o": np.array([float(r[1]) for r in rows]), "h": np.array([float(r[2]) for r in rows]),
            "l": np.array([float(r[3]) for r in rows]), "c": np.array([float(r[4]) for r in rows]), "v": np.array([float(r[7]) for r in rows])}


def today_replay():
    """would Wyckoff distribution / UTAD / SOW / LPSY (and the triangle, BOS/CHoCH) have flagged the 58k breakdown, and when?"""
    out = {}
    for tf, bar in (("4h", "4H"), ("1h", "1H")):
        b = prep(okx_hist("BTC", bar, 300))
        f = lambda t: dt.datetime.utcfromtimestamp(t / 1000).strftime("%d.%m %H:%M")    # noqa: E731
        evs = []
        for name, fn in (("utad", lambda b: wyckoff(b, "utad")), ("utad_ctx", lambda b: wyckoff(b, "utad", "any", "ctx")),
                         ("sow", lambda b: wyckoff(b, "sow")), ("lpsy", lambda b: wyckoff(b, "lpsy")), ("effort", lambda b: wyckoff(b, "effort")),
                         ("choch", lambda b: smc(b, "choch")), ("bos", lambda b: smc(b, "bos")), ("sweep", lambda b: smc(b, "sweep"))) + \
                ((("desc_tri", lambda b: triangles(b, "desc")),) if tf == "4h" else ()):
            for (i, s, stop, tgt) in fn(b):
                if b["t"][i] >= 1795046400000:                      # since 19.11.2026
                    evs.append([f(b["t"][i]), name, "short" if s < 0 else "long", round(b["c"][i], 1), round(stop, 1)])
        ctxs = []
        for i in range(110, len(b["c"])):
            if b["t"][i] >= 1795046400000 and tr_ok(b, i):
                ctxs.append((f(b["t"][i]), ctx(b, i), round(b["S"][i], 1), round(b["R"][i], 1)))
        out[tf] = {"events": sorted(evs), "tr_context_first_last": [ctxs[0], ctxs[-1]] if ctxs else None,
                   "dist_bars": sum(1 for x in ctxs if x[1] == "dist"), "tr_bars": len(ctxs)}
    return out


# ── main ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def main(path, outp, seed=None, wild_n=60):
    t_start = time.time()
    T, P, coins = load(path)
    t_end = int(T[-1])
    t6, t3 = t_end - 183 * DAY, t_end - 92 * DAY
    rt, rl = regimes({"T": T, "X": P[coins.index("BTC")]})
    trades = {}                   # (method, variant, tf, exit) → list of (t, R, net, coin, regime)
    cache = {}                    # (method_variant_first, coin, tf) → events (for the wild batch)
    btc_ev = {}
    for tf, k in TFS.items():
        for ci, coin in enumerate(coins):
            b = prep(bars(T, P[ci], k))
            alt = coin not in MAJ
            for mid, variants in METHODS.items():
                if mid.startswith("pat_") and tf != "4h":
                    continue
                for vi, (vn, fn) in enumerate(variants):
                    ev = fn(b)
                    if vi == 0:
                        cache[(mid, coin, tf)] = ev
                        if coin == "BTC":
                            btc_ev[(mid, tf)] = [(int(b["t"][i]), s) for (i, s, _, _) in ev]
                    for ex, rows in simulate(b, ev, alt).items():
                        L = trades.setdefault((mid, vn, tf, ex), [])
                        L += [(tt, r, net, coin, regime_at(rt, rl, tt)) for (tt, r, net) in rows]
            cache[("crowd", coin, tf)] = baseline(b, "crowd")
        print(f"ta lab {tf}: {len(trades)} variant cells so far · {time.time() - t_start:.0f}s", flush=True)   # a log line, not a notice: GitHub keeps 10 notices a step
    # stats
    rows, nvar = [], len(trades)
    zb, zr = zcrit(nvar), zcrit(nvar * 4)
    for key, L in trades.items():
        if len(L) < 20:
            continue
        s = cst(L)
        s6 = cst([x for x in L if x[0] >= t6])
        s3 = cst([x for x in L if x[0] >= t3])
        sm = cst([x for x in L if x[3] in MAJ])
        reg = {g: cst([x for x in L if x[4] == g]) for g in ("up", "down", "range", "highvol")}
        reg6 = {g: cst([x for x in L if x[4] == g and x[0] >= t6]) for g in reg}
        rows.append({"key": "|".join(key), "method": key[0], **s, "m6": s6.get("meanR"), "t6": s6.get("t"), "n6": s6.get("n"),
                     "m3": s3.get("meanR"), "t3": s3.get("t"), "majors": sm, "regime": reg, "regime6": reg6})
    # walk-forward per method: fit 6m → best variant (n ≥ 20) → next 3m
    wf = {}
    for mid in METHODS:
        keys = [k for k in trades if k[0] == mid]
        oos, folds, f0 = [], [], T0
        while f0 + 275 * DAY <= t_end:
            fe, te = f0 + 183 * DAY, f0 + 275 * DAY
            best, bm = None, -1e9
            for k in keys:
                xs = [x[1] for x in trades[k] if f0 <= x[0] < fe]
                if len(xs) >= 20 and np.mean(xs) > bm:
                    best, bm = k, float(np.mean(xs))
            if best:
                xs = [x for x in trades[best] if fe <= x[0] < te]
                oos += xs
                folds.append([dt.datetime.utcfromtimestamp(f0 / 1000).strftime("%Y-%m"), "|".join(best[1:]), round(bm, 3), cst(xs)])
            f0 += 92 * DAY
        wf[mid] = {"oos": cst(oos), "folds": folds}
    # statuses
    status = {}
    for mid in METHODS:
        mr = [r for r in rows if r["method"] == mid]
        works = [r for r in mr if r["t"] >= zb and (r.get("m6") or 0) > 0 and (wf[mid]["oos"].get("meanR") or 0) > 0]
        wir = [(r["key"], g) for r in mr for g, s in r["regime"].items()
               if s.get("n_t", 0) >= 30 and s.get("t", 0) >= zr and (r["regime6"][g].get("meanR") or 0) > 0]
        st_ = "works" if works else "works-in-regime" if wir else "fails" if (wf[mid]["oos"].get("meanR") or 0) <= 0 else "tested"
        best = max(mr, key=lambda r: r["t"]) if mr else None
        status[mid] = {"status": st_, "best": best["key"] if best else None, "best_t": best["t"] if best else None,
                       "best_meanR": best.get("meanR") if best else None, "wf_oos": wf[mid]["oos"], "regime_pass": wir[:6],
                       "regime_best": {g: max(((r["key"], r["regime"][g].get("meanR"), r["regime"][g].get("t"), r["regime"][g].get("n"))
                                               for r in mr if r["regime"][g].get("n", 0) >= 30), key=lambda x: x[2] or -9, default=None)
                                       for g in ("up", "down", "range", "highvol")}}
    note("ta lab batch 1 — statuses", f"variants {nvar}, Bonferroni t ≥ {zb} (regime cells t ≥ {zr})\n" + "\n".join(
        f"{m}: {s['status']} · best {s['best']} t {s['best_t']} R {s['best_meanR']} · WF OOS {s['wf_oos'].get('meanR')} (n {s['wf_oos'].get('n')}, t {s['wf_oos'].get('t')})"
        for m, s in status.items()))
    wy = [r for r in rows if r["method"].startswith("wy_")]
    wy.sort(key=lambda r: -r["t"])
    note("ta lab Wyckoff top", "\n".join(f"{r['key']}: n{r['n']} R{r['meanR']} t{r['t']} win{r['win']} | 6m {r['m6']} t{r['t6']} | 3m {r['m3']} t{r['t3']} | majors R{r['majors'].get('meanR')} n{r['majors'].get('n')}" for r in wy[:14]))
    note("ta lab regimes (best cell per method)", "\n".join(
        f"{m}: " + "; ".join(f"{g} {v[0].split('|',1)[1] if v else '-'} R{v[1] if v else '-'} t{v[2] if v else '-'} n{v[3] if v else '-'}" for g, v in s["regime_best"].items())
        for m, s in status.items()))
    top = sorted(rows, key=lambda r: -r["t"])[:12]
    note("ta lab top cells (all methods)", "\n".join(f"{r['key']}: n{r['n']} R{r['meanR']} t{r['t']} | 6m {r['m6']} | 3m {r['m3']}" for r in top))
    ovf = {}
    try:
        ovf = overfit(trades, int(T[0]), t_end)
        a = ovf.get("all", {})
        note("ta overfit — PBO / DSR (backlog 372, 391)",
             f"batch: {ovf.get('n_var')} cells × {ovf.get('weeks')} weeks · PBO {a.get('pbo')} ({a.get('splits')} CSCV splits, S=16) · "
             f"best-IS cell's OOS Sharpe median {a.get('oos_sharpe_of_best_median')}, ≤ 0 in {a.get('oos_sharpe_of_best_neg')}\n" +
             "\n".join(f"{x['key']}: SR/wk {x.get('sr_w')} bar {x.get('sr0_w')} DSR {x.get('dsr')} (cross-trial var {x.get('dsr_xvar')}; PSR0 {x.get('psr0')})" for x in ovf.get("top", [])[:5])
             + "\nper method:\n" + "\n".join(
            f"{m}: {v['n_var']} cells, best {v['best']} SR/wk {v['sr_w']} (median {v['median_sr_w']}), plateau {v['plateau']}, "
            f"PBO {v['pbo']}, DSR {v['dsr_in_method']} / {v['dsr_in_batch']}" for m, v in ovf.get("methods", {}).items()))
    except Exception as e:  # noqa: BLE001
        note("ta overfit", f"failed: {type(e).__name__} {e}")

    # the wild batch
    seed = seed if seed is not None else int(dt.datetime.utcnow().strftime("%Y%m%d"))
    specs = wild_specs([m for m in METHODS], seed, wild_n)
    note("ta wild — pre-registered", f"seed {seed}, {len(specs)} specs, Bonferroni over the batch t ≥ {zcrit(len(specs))}\n" + "\n".join(s["id"] for s in specs[:40]))
    wres = []
    for sp in specs:
        L = []
        for ci, coin in enumerate(coins):
            if sp["op"] == "CROSS" and coin == "BTC":
                continue
            b = prep(bars(T, P[ci], TFS[sp["tf"]]))
            ev = wild_events(sp, cache, b, coin, btc_ev)
            for tt, r, net in simulate(b, ev, coin not in MAJ)[sp["exit"]]:
                g = regime_at(rt, rl, tt)
                if sp["op"] == "REGIME" and g != sp["r"]:
                    continue
                L.append((tt, r))
        s = cst(L)
        s3 = cst([x for x in L if x[0] >= t3])
        s6 = cst([x for x in L if x[0] >= t6])
        wres.append({"spec": sp, **s, "m6": s6.get("meanR"), "m3": s3.get("meanR")})
    zw = zcrit(len(specs))
    surv = [w for w in wres if w.get("t", 0) >= zw and (w.get("m6") or 0) > 0 and (w.get("m3") or 0) > 0]
    note("ta wild — results", f"survivors {len(surv)} / {len(specs)} (t ≥ {zw}, last 6m and 3m > 0)\n" + "\n".join(
        f"{w['spec']['id']}: n{w.get('n')} R{w.get('meanR')} t{w.get('t')} | 6m {w.get('m6')} | 3m {w.get('m3')}" for w in sorted(wres, key=lambda w: -(w.get('t') or -9))[:12]))
    rep = {}
    try:
        rep = today_replay()
        note("ta today BTC (since 19.11)", json.dumps(rep, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        note("ta today BTC", f"failed: {type(e).__name__} {e}")
    doc = {"asof": int(time.time() * 1000), "data_to": t_end, "variants": nvar, "bonferroni_t": zb, "regime_t": zr, "status": status,
           "top": top, "wyckoff": wy[:30], "wf": wf, "wild": {"seed": seed, "specs": specs, "results": wres, "survivors": surv, "t": zw},
           "today": rep, "overfit": ovf}
    json.dump(doc, open(outp, "w"), default=float, ensure_ascii=False)
    note("ta lab done", f"{time.time() - t_start:.0f}s")


if __name__ == "__main__":
    a = sys.argv
    seed = int(a[a.index("--wild-seed") + 1]) if "--wild-seed" in a else None
    wn = int(a[a.index("--wild-n") + 1]) if "--wild-n" in a else 60
    main(a[1], a[2], seed, wn)
