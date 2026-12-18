"""Backlog 403 (diary 18.12): a stop just beyond a ROUND level — is it taken out by a wick and the price comes back? Would a stop moved
beyond the round thousand (BTC) / hundred (ETH) and beyond the 24 h high / low by +0.5 ATR do better, counting its larger risk?
Research / paper only — money is not touched.

PRE-REGISTERED (written into this file 18.12.2026 ~19:35 UTC, before the first run; nothing changed after seeing results):
Data: lab.npz (research-loop-data, Binance USDT-M 15m) → 1h bars (breakdown_short.hourly). Coins BTC, ETH. MAIN = signals with the bar
  close in [2024-12-01, end]; H1 = before 2025-12-01, H2 = from 2025-12-01. Older bars only warm the levels up.
Desks (the live rules, the same code):
  LVL-L / LVL-S = «Уровни» range|L|sym and range|S|sym (cnq/agents/levels_desk.py prep / levels_at / signals / plan / step_trade;
    entry at the next 1h open; one position per coin per desk; costs and funding = levels_desk.ret_pct). The real sleeve mirrors LVL-L.
  BD-A = «Пробой вниз · шорт» signal A (close < the lowest low of the previous 24 h; stop = signal-bar high + 0.5 ATR(14,1h), target 2R
    on the original risk, ≤ 24 h, costs 0.10 %; one position per coin). Signal B needs OI / taker history — left out.
Stops (paired: the trades are the entries of stop (a); every entry is re-simulated with each stop; the target PRICE stays the same):
  (a) as now.
  (b) the backlog rule: short → max(a, ceil(a / step) · step + 0.5A, high of the last 24 h (bars i−23 … i) + 0.5A); long → mirror
      (floor, low of 24 h, − 0.5A). step = 1 000 (BTC) / 100 (ETH). A = ATR(14, 1h) at the signal bar.
  (c) round only, softer (description): when a multiple of step lies in [a − 0.25A, a + 1A] (short; mirror for long) → that round + 0.5A,
      else (a).
  A trade whose target is no longer beyond the entry under the new stop keeps the same target (nothing is skipped).
Metric 1 (stop (a) only): the share of stops «taken by a wick» = within 12 1h bars after the stop bar a 1h close comes back past the ENTRY
  (short: close < entry; long: close > entry); also «back past the stop level» (short: close < stop).
Metric 2: R per trade = net return / the variant's own risk (|entry − stop| / entry), i.e. equal $ risk per trade, so a wider stop is a
  smaller position; mean R, PF (gross wins / gross losses in R), win rate, n — MAIN, H1, H2, per desk, BTC+ETH pooled.
PASS (b) for a desk (→ DEMO only, real stops are the owner's): mean R (b) > mean R (a) in BOTH H1 and H2, AND PF (b) ≥ PF (a) on MAIN,
  AND a paired bootstrap (10 000, seed 403) of mean (R_b − R_a) on MAIN gives p < 0.05 (one-sided). 3 desks → p is also reported ×3.
  AND mean R (b) > 0 on MAIN and in both halves — added before the first REAL run, after a synthetic random-walk smoke test showed
  that a wider stop at equal $ risk «wins» on pure noise because the 0.10 % cost is a smaller share of a wider risk. Gross R (no costs,
  no funding) is reported next to it to separate the fee effect from the wick effect. Otherwise «не прошло». (c) — description only.
Usage: round_stop403.py lab.npz OUT.json"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
from cnq.agents import levels_desk as LD  # noqa: E402
import breakdown_short as BS  # noqa: E402

T0 = 1733011200000          # 2024-12-01 UTC
SPLIT = 1764547200000       # 2025-12-01 UTC
STEP = {"BTC": 1000.0, "ETH": 100.0}
WARM = 24 * 200             # bars of warm-up before T0


def stop_b(side, a_stop, A, P, i, step):
    if side == "S":
        r = math.ceil(a_stop / step) * step
        hi = max(P["h"][max(0, i - 23):i + 1])
        return max(a_stop, r + 0.5 * A, hi + 0.5 * A)
    r = math.floor(a_stop / step) * step
        # mirror for longs
    lo = min(P["l"][max(0, i - 23):i + 1])
    return min(a_stop, r - 0.5 * A, lo - 0.5 * A)


def stop_c(side, a_stop, A, step):
    if side == "S":
        r = math.ceil((a_stop - 0.25 * A) / step) * step
        return r + 0.5 * A if r <= a_stop + A else a_stop
    r = math.floor((a_stop + 0.25 * A) / step) * step
    return r - 0.5 * A if r >= a_stop - A else a_stop


def run_trade(P, i, side, entry, stop, tgt, maxb, A_at):
    """from the open of bar i+1 → (exit bar, exit price, why, bars)"""
    tr = {"side": side, "entry": entry, "stop": stop, "tgt": tgt, "maxb": maxb, "bars": 0, "trail": False, "risk": abs(entry - stop)}
    n = len(P["c"])
    for m in range(i + 1, n):
        r = LD.step_trade(tr, (P["o"][m], P["h"][m], P["l"][m], P["c"][m]), A_at)
        if r:
            return m, r[0], r[1], tr["bars"]
    return None


def rr(side, entry, stop, ex_px, bars, cost_mode):
    risk = abs(entry - stop) / entry * 100
    if cost_mode == "gross":
        return (1 if side == "L" else -1) * (ex_px / entry - 1) * 100 / risk
    if cost_mode == "lvl":
        ret = LD.ret_pct(side, entry, ex_px, bars)
    else:
        s = 1 if side == "L" else -1
        ret = (s * (ex_px / entry - 1) - 0.001) * 100
    return ret / risk


def wick(P, m, side, entry, stop):
    n = len(P["c"])
    cs = P["c"][m + 1:min(n, m + 13)]
    if side == "S":
        return any(x < entry for x in cs), any(x < stop for x in cs)
    return any(x > entry for x in cs), any(x > stop for x in cs)


def sim_levels(P, coin, side):
    out, n = [], len(P["c"])
    t = P["t"]
    i0 = max(30, next((k for k in range(n) if t[k] >= T0), n) - WARM)
    Lc = {}
    lv = lambda k: Lc.setdefault(k, LD.levels_at(P, k))  # noqa: E731
    busy = -1
    for i in range(i0, n - 2):
        if i <= busy:
            continue
        sigs = LD.signals(P, i, lv(i - 1), lv(i), "range", side)
        if not sigs or t[i] < T0:
            Lc.pop(i - 2, None)
            continue
        sg = sigs[0]
        entry = P["o"][i + 1]
        pl = LD.plan(sg, side, "sym", entry)
        if not pl:
            continue
        A = P["atr"][i]
        row = {"t": int(t[i]), "coin": coin, "side": side}
        res_a = None
        for name, st in (("a", pl["stop"]), ("b", stop_b(side, pl["stop"], A, P, i, STEP[coin])), ("c", stop_c(side, pl["stop"], A, STEP[coin]))):
            if (side == "S" and st <= entry) or (side == "L" and st >= entry):
                st = pl["stop"]
            r = run_trade(P, i, side, entry, st, pl["tgt"], pl["maxb"], A)
            if not r:
                break
            m, px, why, bars = r
            row[name] = rr(side, entry, st, px, bars, "lvl")
            row[name + "g"] = rr(side, entry, st, px, bars, "gross")
            row[name + "_why"] = why
            if name == "a":
                res_a = r
                if why == "стоп":
                    row["wick_entry"], row["wick_stop"] = wick(P, m, side, entry, st)
        else:
            out.append(row)
            busy = res_a[0]
        Lc.pop(i - 2, None)
    return out


def sim_bd(P, coin):
    out, n = [], len(P["c"])
    h, l, c, o, t, A_ = P["h"], P["l"], P["c"], P["o"], P["t"], P["atr"]
    i = 30
    while i < n - 2:
        if t[i] < T0 or not A_[i] or not c[i] < min(l[i - 24:i]):
            i += 1
            continue
        entry = o[i + 1]
        sa = h[i] + 0.5 * A_[i]
        if not sa > entry:
            i += 1
            continue
        tgt = entry - 2 * (sa - entry)
        row = {"t": int(t[i]), "coin": coin, "side": "S"}
        ex_a = None
        for name, st in (("a", sa), ("b", stop_b("S", sa, A_[i], P, i, STEP[coin])), ("c", stop_c("S", sa, A_[i], STEP[coin]))):
            r = run_trade(P, i, "S", entry, st, tgt, 24, A_[i])
            if not r:
                break
            m, px, why, bars = r
            row[name] = rr("S", entry, st, px, bars, "bd")
            row[name + "g"] = rr("S", entry, st, px, bars, "gross")
            row[name + "_why"] = why
            if name == "a":
                ex_a = m
                if why == "стоп":
                    row["wick_entry"], row["wick_stop"] = wick(P, m, "S", entry, st)
        else:
            out.append(row)
            i = ex_a + 1
            continue
        break
    return out


def stats(xs):
    xs = [x for x in xs if x == x]
    if not xs:
        return {"n": 0}
    w = sum(x for x in xs if x > 0)
    lo = -sum(x for x in xs if x < 0)
    return {"n": len(xs), "mean_R": round(float(np.mean(xs)), 3), "pf": round(w / lo, 2) if lo else None,
            "win": round(sum(x > 0 for x in xs) / len(xs), 3)}


def boot_p(d, seed=403, k=10_000):
    d = np.array(d, dtype=float)
    if len(d) < 5:
        return None
    rng = np.random.default_rng(seed)
    m = rng.choice(d, (k, len(d))).mean(1)
    return round(float((m <= 0).mean()), 4)


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    coins = list(D["coins"])
    th, o, h, l, c, v = BS.hourly(D["P"], D["T"])
    desks = {"LVL-L": [], "LVL-S": [], "BD-A": []}
    span = {}
    for coin in ("BTC", "ETH"):
        j = coins.index(coin)
        ok = np.isfinite(c[j]) & np.isfinite(o[j]) & np.isfinite(h[j]) & np.isfinite(l[j])
        idx = np.where(ok)[0]
        k0 = idx[0]
        sl = slice(k0, idx[-1] + 1)
        cc = c[j, sl].copy()
        for arr in (cc,):
            for q in range(1, len(arr)):
                if arr[q] != arr[q]:
                    arr[q] = arr[q - 1]
        oo, hh, ll = [np.where(np.isfinite(x[j, sl]), x[j, sl], cc) for x in (o, h, l)]
        vv = np.nan_to_num(v[j, sl])
        P = LD.prep([int(x) for x in th[sl]], oo.tolist(), hh.tolist(), ll.tolist(), cc.tolist(), vv.tolist())
        span[coin] = [int(th[sl][0]), int(th[sl][-1])]
        desks["LVL-L"] += sim_levels(P, coin, "L")
        desks["LVL-S"] += sim_levels(P, coin, "S")
        desks["BD-A"] += sim_bd(P, coin)
    res = {"span": span, "desks": {}}
    for name, rows in desks.items():
        R = {}
        for part, f in (("MAIN", lambda r: True), ("H1", lambda r: r["t"] < SPLIT), ("H2", lambda r: r["t"] >= SPLIT)):
            rs = [r for r in rows if f(r)]
            R[part] = {k: stats([r[k] for r in rs]) for k in ("a", "b", "c", "ag", "bg", "cg")}
            st = [r for r in rs if r["a_why"] == "стоп"]
            R[part]["stops_a"] = len(st)
            R[part]["wick_entry"] = round(sum(r["wick_entry"] for r in st) / len(st), 3) if st else None
            R[part]["wick_stop"] = round(sum(r["wick_stop"] for r in st) / len(st), 3) if st else None
            R[part]["b_stop_share"] = round(sum(r["b_why"] == "стоп" for r in rs) / len(rs), 3) if rs else None
        d_b = [r["b"] - r["a"] for r in rows]
        d_c = [r["c"] - r["a"] for r in rows]
        R["p_b"] = boot_p(d_b)
        R["p_b_gross"] = boot_p([r["bg"] - r["ag"] for r in rows])
        R["p_c"] = boot_p(d_c)
        R["mean_diff_b"] = round(float(np.mean(d_b)), 3) if d_b else None
        R["mean_diff_c"] = round(float(np.mean(d_c)), 3) if d_c else None
        m, h1, h2 = R["MAIN"], R["H1"], R["H2"]
        ok = (h1["b"].get("n", 0) and h2["b"].get("n", 0) and h1["b"]["mean_R"] > h1["a"]["mean_R"] and h2["b"]["mean_R"] > h2["a"]["mean_R"]
              and (m["b"]["pf"] or 0) >= (m["a"]["pf"] or 0) and R["p_b"] is not None and R["p_b"] < 0.05
              and m["b"]["mean_R"] > 0 and h1["b"]["mean_R"] > 0 and h2["b"]["mean_R"] > 0)
        R["verdict"] = "PASS (DEMO)" if ok else "не прошло"
        res["desks"][name] = R
        print(f"::notice title=403 {name}::" + json.dumps({k: R[k] for k in ("verdict", "p_b", "p_b_gross", "mean_diff_b", "p_c", "mean_diff_c")}, ensure_ascii=False))
        for part in ("MAIN", "H1", "H2"):
            print(f"::notice title=403 {name} {part}::" + json.dumps(R[part], ensure_ascii=False))
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
