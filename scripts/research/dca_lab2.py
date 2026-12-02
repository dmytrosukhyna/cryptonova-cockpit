"""DCA lab v2 «aggressive + crash-only safety» (owner 02.12.2026 13:03, via the coordinator). Research / paper only.
Same engine (cnq/agents/dca_desk.py) and the same prepared data as the safety lab (scripts/research/dca_safety_lab.py: lab.npz —
30 coins, Binance USDT-M 15m, 2022-11-20 → 2026-11-30, BTC taker flow, coin funding, FNG, BTC OI) plus the levels of
cnq/agents/levels_desk.py (levels_at on H1, the same pre-registered level rules as the levels desk) computed in `prep2`.

PRE-REGISTERED (committed before the first run):
  * N_COMBOS = 1000 random combos, seed 20261203, each dimension drawn independently; duplicates dropped, never redrawn; all counted.
  * Walk-forward halves as in the safety lab: H1 2022-11-20 → 2024-11-24, H2 → the end; a fresh desk per half; start equity $5,000.
  * Constraints (owner): in BOTH halves max equity drawdown < 40 %, no blowup, ≥ 1000 closed trades; every named crash < 20 %
    (same crashes and measure as the safety lab). Objective: the worse half's CAGR. Second ranking: worse-half CAGR / max DD.
  * Honesty: the count meeting the constraints in H1, H2, both, and the number expected by luck; the walk-forward top 10 by H1 with
    their H2; per-dimension marginal effects; the share of bars with entries paused by a switch (target < 5 %).
Dimensions:
  sizing: n bots ∈ {20, 25, 30} sharing $5,000 (budget = 5000 / n), leverage ∈ {5, 7, 10}, TP ∈ {0.4, 0.6, 0.8, 1.0} %,
          safety orders k ∈ {3 … 7}, step ∈ {1, 1.5, 2} %, volume multiplier ∈ {1.3, 1.5}.
  entry:  E = rsi (RSI 25/75 + Bollinger, as d1) | level (C2: the 15m low touches the nearest level below within 0.25 ATR(H1) and
          closes above it → long; mirror at the level above → short; levels of the last CLOSED hour) | both (either fires).
  C1 side: off | regime (BTC closed-4h EMA20 vs EMA50: longs only in the up regime, shorts only in the down regime). The whale
          consensus is not in the archive (3 months of server-side history only) — C1 uses the regime throughout.
  C3 level break: off | on — a closed H1 below its level below − 0.1 ATR flattens that coin's longs (above the level above: its shorts).
  Kill switches (flatten at the next bar's open, slippage 0.3 % / 1 % after a fast bar, then pause):
    S2 BTC 1h or 4h move ≥ 3 / 4 / 5 % (down → longs, up → shorts), pause 2 / 4 h;
    G8 storm score above its trailing 30-day 95th / 99th percentile → flatten all, pause 4 h;
    CR the coins' correlation proxy above its trailing 30-day 97th / 99th percentile → flatten all, pause 4 h;
    FJ FNG daily change ≥ 15 → no new bots for 24 h (FNG is daily, a flatten would come a day late);
    S4 open bots' loss ≥ 10 / 15 % of equity → flatten all, pause 24 h;
    GX FNG < 15 → longs only, FNG > 85 → shorts only.
  C4 (a capital allocator between DCA, the levels desk and the whale desk) is NOT backtested: the whale desk's history is ~3 months
  and lives on the server only; it is left to a live paper allocator.
Usage: dca_lab2.py prep2 lab.npz lab2.npz | run K N lab2.npz OUT.json | merge OUT.json… SUMMARY.json | best lab2.npz SUMMARY.json"""
from __future__ import annotations

import json
import os
import random
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from cnq.agents import dca_desk as DD  # noqa: E402
import dca_safety_lab as L1  # noqa: E402

M15, HOUR, DAY = 900_000, 3_600_000, 86_400_000
N_COMBOS, SEED = 1000, 20261203
START = 5000.0
MIN_TRADES = 1000
DIMS = {
    "n": [20, 25, 30], "lev": [5, 7, 10], "tp": [0.004, 0.006, 0.008, 0.01], "k": [3, 4, 5, 6, 7], "step": [0.01, 0.015, 0.02],
    "mult": [1.3, 1.5], "E": ["rsi", "level", "both"], "C1": ["off", "regime"], "C3": ["off", "on"],
    "S2": ["off", "3", "4", "5"], "S2h": [2, 4], "G8": ["off", "95", "99"], "CR": ["off", "97", "99"], "FJ": ["off", "on"],
    "S4": ["off", "10", "15"], "GX": ["off", "on"],
}


def combos():
    rnd = random.Random(SEED)
    out, seen = [], set()
    for _ in range(N_COMBOS):
        c = {k: rnd.choice(v) for k, v in DIMS.items()}
        if c["S2"] == "off":
            c["S2h"] = 0
        key = json.dumps(c, sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def cfg_of(c):
    return {"name": "lab2", "n": c["n"], "budget": START / c["n"], "lev": c["lev"], "tp": c["tp"], "k": c["k"], "step": c["step"],
            "mult": c["mult"], "estop": None, "rsi": (25, 75), "vol": False}


def name(c):
    return (f"{c['n']}×{c['lev']}x TP{c['tp'] * 100:g}% SO{c['k']}/{c['step'] * 100:g}%×{c['mult']} E:{c['E']}"
            + "".join(f" {k}:{c[k]}" for k in ("C1", "C3", "S2", "G8", "CR", "FJ", "S4", "GX") if c[k] != "off")
            + (f"/{c['S2h']}h" if c["S2"] != "off" else ""))


# ── prep2: the H1 levels per coin (levels_desk rules), forward-filled to 15m bars ───────────────────────────────────────────
def prep2(src, out):
    from cnq.agents import levels_desk as LD
    D = dict(np.load(src, allow_pickle=True))
    T, P = D["T"], D["P"]
    K, n = P.shape[0], len(T)
    nh = n // 4
    S = np.full((K, n), np.nan, dtype=np.float32)
    R = np.full((K, n), np.nan, dtype=np.float32)
    A = np.full((K, n), np.nan, dtype=np.float32)
    BRK = np.zeros((K, n), dtype=np.int8)                   # +1 a closed H1 above its previous R + 0.1A, −1 below S − 0.1A
    t0 = time.time()
    for k in range(K):
        X = P[k, :, :nh * 4].reshape(5, nh, 4).astype(np.float64)
        o, h, l, c, v = X[0, :, 0], np.nanmax(X[1], 1), np.nanmin(X[2], 1), X[3, :, -1], np.nansum(X[4], 1)
        th = [int(T[j * 4]) for j in range(nh)]
        ok = np.isfinite(c)
        idx = np.where(ok)[0]
        if len(idx) < 300:
            continue
        sub = lambda a: [float(a[j]) for j in idx]  # noqa: E731
        PP = LD.prep([th[j] for j in idx], sub(o), sub(h), sub(l), sub(c), sub(v))
        prevS = prevR = None
        for m, j in enumerate(idx):
            if m < 200:
                continue
            Lv = LD.levels_at(PP, m)
            s_, r_, _, _ = LD.nearest(Lv, PP["c"][m])
            a = PP["atr"][m] or 0.0
            bar_end = j * 4 + 3                              # the last 15m bar of this hour: the level is known from its close
            nxt = min(bar_end + 5, n)                         # used from the NEXT 15m bar on (no same-bar use of the level)
            S[k, bar_end + 1:nxt] = s_ if s_ else np.nan
            R[k, bar_end + 1:nxt] = r_ if r_ else np.nan
            A[k, bar_end + 1:nxt] = a
            if prevS and PP["c"][m] < prevS - 0.1 * a:
                BRK[k, bar_end] = -1
            if prevR and PP["c"][m] > prevR + 0.1 * a:
                BRK[k, bar_end] = 1
            prevS, prevR = s_, r_
        print(f"levels {D['coins'][k]} [{time.time() - t0:.0f}s]", flush=True)
    # carry the levels over gaps of up to 4 bars only (each hour writes its own 4 bars)
    np.savez_compressed(out, **D, LS=S, LR=R, LA=A, BRK=BRK)


# ── the sim ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def extra_features(D, f):
    import pandas as pd
    W = L1.W30
    st = f["storm"]
    f["storm95"] = st > pd.Series(st).rolling(W, min_periods=W // 4).quantile(0.95).to_numpy()
    f["storm99"] = st > pd.Series(st).rolling(W, min_periods=W // 4).quantile(0.99).to_numpy()
    # the correlation proxy itself is not kept by L1.features; recompute (same arithmetic)
    C = D["P"][:, 3].astype(np.float64)
    with np.errstate(all="ignore"):
        ret = np.full(C.shape, np.nan)
        ret[:, 1:] = C[:, 1:] / C[:, :-1] - 1
        mr = np.nanmean(ret, axis=0)
        var_m = pd.Series(mr).rolling(96, min_periods=48).var().to_numpy()
        var_i = np.nanmean(np.stack([pd.Series(ret[k]).rolling(96, min_periods=48).var().to_numpy() for k in range(C.shape[0])]), axis=0)
        corr = var_m / var_i
    f["corr97"] = corr > pd.Series(corr).rolling(W, min_periods=W // 4).quantile(0.97).to_numpy()
    f["corr99"] = corr > pd.Series(corr).rolling(W, min_periods=W // 4).quantile(0.99).to_numpy()
    fng = D["fng"]
    prev = np.full(len(fng), np.nan)
    prev[96:] = fng[:-96]
    f["fng_jump15"] = np.abs(fng - prev) >= 15
    for k in ("storm95", "storm99", "corr97", "corr99", "fng_jump15"):
        f[k] = np.nan_to_num(f[k], nan=False).astype(bool)
    return f


def level_signals(D):
    """C2: long when the 15m low comes within 0.25 ATR(H1) of the level below and closes above it; short: the mirror"""
    P = D["P"].astype(np.float64)
    S, R, A = D["LS"], D["LR"], D["LA"]
    l, h, c = P[:, 2], P[:, 1], P[:, 3]
    with np.errstate(invalid="ignore"):
        lo = (l <= S + 0.25 * A) & (c > S)
        sh = (h >= R - 0.25 * A) & (c < R)
    out = np.zeros(c.shape, dtype=np.int8)
    out[lo & ~sh] = 1
    out[sh & ~lo] = -1
    out[:, :40] = 0
    return out


def sim2(D, f, c, SIG, i0, i1):
    cfg = cfg_of(c)
    T, P = D["T"], D["P"]
    coins = list(D["coins"])
    K = len(coins)
    Cl = P[:, 3]
    st = DD.new_desk(cfg, int(T[i0]))
    st["start"] = st["cash"] = st["peak"] = START
    eq = np.full(i1 - i0, np.nan)
    by_i = SIG[c["E"]]
    trend = f["trend"]
    thr = int(c["S2"]) / 100 if c["S2"] != "off" else None
    kills = {"S2": 0, "G8": 0, "CR": 0, "S4": 0, "C3": 0}
    paused_bars = 0
    pause_until = 0
    pend_all = pend_sides = None
    pend_coin = {}
    liq, blow = 0, None
    fngv = D["fng"]
    brk = D["BRK"]

    def flat(b, px, t, why):
        fund = b["cost"] * DD.FUND_8H * (t - b["t"]) / HOUR / 8
        DD.close_bot(st, b, t, DD.upnl(b, px) - b["fees"] - b["cost"] * DD.FEE - fund, why)
    ci = {cc: k for k, cc in enumerate(coins)}
    for i in range(i0, i1):
        t = int(T[i]) + M15
        if pend_sides or pend_coin:
            for b in list(st["open"]):
                k = ci[b["coin"]]
                if (pend_sides and b["side"] in pend_sides) or b["side"] in pend_coin.get(k, ""):
                    o = P[k, 0, i]
                    if o == o:
                        s = 1 if b["side"] == "L" else -1
                        flat(b, o * (1 - s * (0.01 if f["range_hi"][k, i - 1] else 0.003)), t, "килл-свитч")
            pend_sides, pend_coin = None, {}
        for b in list(st["open"]):
            k = ci[b["coin"]]
            if P[k, 3, i] != P[k, 3, i]:
                continue
            r = DD.step_bot(b, cfg, (P[k, 0, i], P[k, 1, i], P[k, 2, i], P[k, 3, i]), t, None)
            if r:
                DD.close_bot(st, b, t, *r)
                if r[1] == "ликвидация":
                    liq += 1
        u = 0.0
        for b in st["open"]:
            px = Cl[ci[b["coin"]], i]
            if px == px:
                u += DD.upnl(b, px) - b["fees"]
        e = st["cash"] + u
        # switches at this close → flatten at the next open
        sides = ""
        if thr is not None:
            if f["r_min"][i] <= -thr:
                sides += "L"
            if f["r_max"][i] >= thr:
                sides += "S"
            if sides:
                kills["S2"] += 1
                pause_until = max(pause_until, t + c["S2h"] * HOUR)
        if c["G8"] != "off" and f["storm" + c["G8"]][i]:
            sides = "LS"
            kills["G8"] += 1
            pause_until = max(pause_until, t + 4 * HOUR)
        if c["CR"] != "off" and f["corr" + c["CR"]][i]:
            sides = "LS"
            kills["CR"] += 1
            pause_until = max(pause_until, t + 4 * HOUR)
        if c["S4"] != "off" and st["open"] and u <= -int(c["S4"]) / 100 * e:
            sides = "LS"
            kills["S4"] += 1
            pause_until = max(pause_until, t + DAY)
        if c["FJ"] == "on" and f["fng_jump15"][i]:
            pause_until = max(pause_until, t + DAY)
        if sides and any(b["side"] in sides for b in st["open"]):
            pend_sides = sides
        if c["C3"] == "on":
            for b in st["open"]:
                k = ci[b["coin"]]
                if (b["side"] == "L" and brk[k, i] < 0) or (b["side"] == "S" and brk[k, i] > 0):
                    pend_coin[k] = pend_coin.get(k, "") + b["side"]
                    kills["C3"] += 1
        # entries
        if t < pause_until:
            paused_bars += 1
        elif by_i.get(i):
            fv = fngv[i]
            for k, sd in by_i[i]:
                side = "L" if sd > 0 else "S"
                if c["C1"] == "regime" and ((side == "L" and trend[i] <= 0) or (side == "S" and trend[i] >= 0)):
                    continue
                if c["GX"] == "on" and fv == fv and ((fv < 15 and side == "S") or (fv > 85 and side == "L")):
                    continue
                if k in pend_coin:
                    continue
                coin = coins[k]
                free = st["cash"] - sum(x["budget"] for x in st["open"])
                if len(st["open"]) < cfg["n"] and free >= cfg["budget"] and not any(x["coin"] == coin and x["side"] == side for x in st["open"]):
                    st["open"].append(DD.open_bot(cfg, coin, side, float(Cl[k, i]), t))
        e = st["cash"] + sum(DD.upnl(b, Cl[ci[b["coin"]], i]) - b["fees"] for b in st["open"] if Cl[ci[b["coin"]], i] == Cl[ci[b["coin"]], i])
        eq[i - i0] = e
        st["peak"] = max(st["peak"], e)
        st["max_dd_pct"] = max(st["max_dd_pct"], (st["peak"] - e) / st["peak"] * 100)
        if e <= 0.1 * START:
            blow = t
            break
    ex = {"liq": liq, "kills": sum(kills.values()), "desk_stops": kills["S4"], "time_stops": 0, "blow": L1.day(blow) if blow else None}
    return st, eq, ex, {"kills": kills, "paused_pct": round(paused_bars / max(1, i1 - i0) * 100, 2)}


def ok_half(r, hh):
    h = r[hh]["hon"]
    return (h["dd"] < 40 and not h["blow"] and r[hh]["adv"]["trades"] >= MIN_TRADES
            and all(v is not None and v > -20 for v in r[hh]["crash"].values()))


def setup(data):
    D = dict(np.load(data, allow_pickle=True))
    f = L1.features(D)
    f = extra_features(D, f)
    import dca_backtest as BT
    K = D["P"].shape[0]
    Srsi = np.stack([BT.signals(D["P"][j].astype(np.float64), DD.VARIANTS["d1"]) for j in range(K)])
    Slev = level_signals(D)
    SIG = {}
    for nm, S in (("rsi", Srsi), ("level", Slev), ("both", np.where(Srsi != 0, Srsi, Slev))):
        by = {}
        for j, i in zip(*np.nonzero(S)):
            by.setdefault(int(i), []).append((int(j), int(S[j, i])))
        for i in by:
            by[i].sort()
        SIG[nm] = by
    return D, f, SIG


def run(k, nshard, data, outp):
    t0 = time.time()
    D, f, SIG = setup(data)
    T = D["T"]
    split = int(np.searchsorted(T, L1.ms(L1.SPLIT)))
    res = []
    for idx, c in enumerate(combos()):
        if idx % nshard != k:
            continue
        r = {"id": idx, "c": c, "name": name(c)}
        for hh, (a, b) in (("h1", (40, split)), ("h2", (split, len(T)))):
            st, eq, ex, more = sim2(D, f, c, SIG, a, b)
            r[hh] = L1.metrics(D, st, eq, ex, a, b, 1 if hh == "h1" else 2)
            r[hh]["more"] = more
        r["ok"] = ok_half(r, "h1") and ok_half(r, "h2")
        res.append(r)
        print(f"{idx} {r['name'][:70]} H1 {r['h1']['hon']['cagr']}%/{r['h1']['hon']['dd']} H2 {r['h2']['hon']['cagr']}%/{r['h2']['hon']['dd']} "
              f"{'OK' if r['ok'] else ''} [{time.time() - t0:.0f}s]", flush=True)
    json.dump({"res": res}, open(outp, "w"))


def line(r):
    a1, a2, h1, h2 = r["h1"]["adv"], r["h2"]["adv"], r["h1"]["hon"], r["h2"]["hon"]
    cr = " ".join(f"{d[2:]}:{v:+.0f}" if v is not None else f"{d[2:]}:–" for d, v in {**r["h1"]["crash"], **r["h2"]["crash"]}.items())
    ps = max(r["h1"]["more"]["paused_pct"], r["h2"]["more"]["paused_pct"])
    return (f"#{r['id']} {r['name']} || ADV win {a1['win']}/{a2['win']}% closed ${a1['closed']:+,}/${a2['closed']:+,} || HON CAGR "
            f"{h1['cagr']:+}/{h2['cagr']:+}% DD {h1['dd']}/{h2['dd']}% liq {h1['liq']}/{h2['liq']} m+ {h1['mpos']}/{h1['mtot']},"
            f"{h2['mpos']}/{h2['mtot']} worstm {(h1['worst_m'] or ['', 0])[1]:+.0f}/{(h2['worst_m'] or ['', 0])[1]:+.0f}% tr {a1['trades']}/"
            f"{a2['trades']} paused≤{ps}% || crash {cr}")


def merge(paths, outp):
    R = []
    for p in paths:
        R += json.load(open(p))["res"]
    R.sort(key=lambda r: r["id"])
    n = len(R)
    o1 = [r for r in R if ok_half(r, "h1")]
    o2 = [r for r in R if ok_half(r, "h2")]
    both = [r for r in R if r["ok"]]
    pos = [r for r in both if min(r["h1"]["hon"]["cagr"], r["h2"]["hon"]["cagr"]) > 0]
    wc = lambda r: min(r["h1"]["hon"]["cagr"], r["h2"]["hon"]["cagr"])  # noqa: E731
    top = sorted(both, key=lambda r: -wc(r))[:10]
    rdd = sorted(both, key=lambda r: -(wc(r) / max(r["h1"]["hon"]["dd"], r["h2"]["hon"]["dd"], 1)))[:10]
    wf = sorted(o1, key=lambda r: -r["h1"]["hon"]["cagr"])[:10]
    wf_ok = [r for r in wf if ok_half(r, "h2") and r["h2"]["hon"]["cagr"] > 0]
    head = (f"{n} combos (seed {SEED}; all counted). Meet the constraints: H1 {len(o1)}, H2 {len(o2)}, both {len(both)} (by luck if "
            f"independent: {len(o1) * len(o2) / n:.1f}); of those with worse-half CAGR > 0: {len(pos)}. Walk-forward: top 10 by H1 CAGR "
            f"(constraints in H1) → still OK with CAGR > 0 in H2: {len(wf_ok)}/10. Best worse-half CAGR: "
            f"{(f'{wc(top[0]):+.1f}% (#' + str(top[0]['id']) + ')') if top else 'none'}.")
    print(f"::notice title=lab2 summary::{head}", flush=True)
    print("::notice title=lab2 top10 worse-half CAGR::" + "%0A".join(line(r) for r in top)[:4000], flush=True)
    print("::notice title=lab2 top10 CAGR per DD::" + "%0A".join(line(r) for r in rdd)[:4000], flush=True)
    print("::notice title=lab2 walk-forward top10 by H1::" + "%0A".join(line(r) for r in wf)[:4000], flush=True)
    marg = {}
    for dname, opts in DIMS.items():
        if dname == "S2h":
            continue
        rows = []
        for o in opts:
            g = [r for r in R if r["c"][dname] == o]
            if g:
                rows.append((o, len(g), float(np.median([wc(r) for r in g])),
                             float(np.mean([max(r["h1"]["hon"]["dd"], r["h2"]["hon"]["dd"]) for r in g])),
                             float(np.mean([min([v if v is not None else -100 for v in {**r["h1"]["crash"], **r["h2"]["crash"]}.values()]) for r in g])),
                             sum(1 for r in g if r["ok"])))
        marg[dname] = rows
    txt = " | ".join(f"{d}: " + ", ".join(f"{o}(n{nn}) cagr {cg:+.0f} DD {dd:.0f} crash {cw:.0f} ok {ok}" for o, nn, cg, dd, cw, ok in rows)
                     for d, rows in marg.items())
    for j in range(0, min(len(txt), 8000), 3900):
        print(f"::notice title=lab2 marginal {j // 3900 + 1}::{txt[j:j + 3900]}", flush=True)
    json.dump({"head": head, "top": top, "top_dd": rdd, "walk_forward": wf, "marginal": marg, "all": R}, open(outp, "w"), default=float)


def best(data, summ):
    """the best combo over the whole data (monthly returns) and, from 2026-11-16, next to the raw d1 (20 × $250 ×5)"""
    S = json.load(open(summ))
    if not S["top"]:
        print("::notice title=lab2 best::nothing met the constraints")
        return
    D, f, SIG = setup(data)
    T = D["T"]
    i16 = int(np.searchsorted(T, L1.ms("2026-11-16")))
    i16 = min(i16, len(T) - 200)                                      # (synthetic test data ends earlier)
    msg = []
    for r in S["top"][:3]:
        c = r["c"]
        st, eq, ex, more = sim2(D, f, c, SIG, 40, len(T))
        m = L1.metrics(D, st, eq, ex, 40, len(T), 0)
        mo, prev = {}, START
        for j in np.where(np.isfinite(eq))[0]:
            mo[L1.day(int(T[40 + j]))[:7]] = float(eq[j])
        mret = {}
        for k_, v in mo.items():
            mret[k_] = (v / prev - 1) * 100
            prev = v
        st2, eq2, ex2, _ = sim2(D, f, c, SIG, i16, len(T))
        m2 = L1.metrics(D, st2, eq2, ex2, i16, len(T), 0)
        msg.append(f"#{r['id']} {r['name']}: FULL equity $5,000→${m['hon']['end']:,} DD {m['hon']['dd']}% liq {m['hon']['liq']} trades "
                   f"{m['adv']['trades']} win {m['adv']['win']}% | 16.11→: ADV {m2['adv']['trades']} tr win {m2['adv']['win']}% closed "
                   f"${m2['adv']['closed']:+,} | HON equity ${m2['hon']['end']:,} DD {m2['hon']['dd']}% | months: "
                   + " ".join(f"{k_[2:]}:{v:+.0f}" for k_, v in mret.items()))
    import dca_backtest as BT
    BT.REG = BT.regime_arrays(T, {cc: D["P"][k].astype(np.float64) for k, cc in enumerate(D["coins"])})
    st, eq, lq, bl, wb = BT.sim(T, {cc: D["P"][k].astype(np.float64) for k, cc in enumerate(D["coins"])}, DD.VARIANTS["d1"], i0=i16)
    s = BT.summarize(st, eq, lq, bl, wb, T, i0=i16)
    msg.append(f"RAW d1 16.11→: ADV {s['advertised']['trades']} tr win {s['advertised']['win_pct']}% closed ${s['advertised']['closed_usd']:+,.0f} "
               f"| HON equity ${s['honest']['end_equity']:,.0f} ({s['honest']['ret_pct']:+}%) DD {s['honest']['max_dd_pct']}%")
    print("::notice title=lab2 best::" + "%0A".join(msg)[:4000], flush=True)
    for r in S["top"][:3]:
        print(f"::notice title=lab2 combo {r['id']}::{json.dumps(r['c'])}", flush=True)


if __name__ == "__main__":
    m = sys.argv[1]
    if m == "prep2":
        prep2(sys.argv[2], sys.argv[3])
    elif m == "run":
        run(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5])
    elif m == "merge":
        merge(sys.argv[2:-1], sys.argv[-1])
    else:
        best(sys.argv[2], sys.argv[3])
