"""Exit design (owner 04.12.2026 15:08: «подумай, как лучше. И сделай, как лучше всего»; his own practice: break-even after take 2,
after take 3 the stop to take 1). Rules fixed before the run. Data: lab.npz (Binance USDT-M 15m → 1h), the top-10 coins.
Entries (one trade per coin at a time, entry at the next 1h open):
  rebound  the BE-test entries (cnq/agents/setups_long rule, as scripts/research/be_test.py), the last 2 years; target = the setup's
  levels   the live levels desk variant «range|L|sym» (cnq/agents/levels_desk.signals), the last 2 years; target = the desk's target
  setup1   «второй тест минимума при фандинге < 0» after a BTC ≤ −5 % day (cn_system.detect_retest_low), all 4 years; target = 2R
Exits (≤ 72 h; costs 0.2 % a round trip, in R; a bar touching the stop and a take counts as the stop):
  A  half at the target, the rest trails 1.5 × ATR1h under the highest close, floored at entry + fees once the target is hit (now)
  B  thirds at 1R / 2R; the last third runs: stop → entry + fees after TP2; once 3R is touched the stop → TP1 and trails 1.5 ATR above it
  C  thirds at 1R / 2R; stop → entry + fees after TP1, → TP1 after TP2; the last third trails 1.5 ATR, floored at TP1
  D  thirds at 1R / 2R; no break-even: the last third trails 1.5 ATR after TP2 (the original stop before)
  E  (owner 15:10) 20 % at 1R / 2R / 3R / 4R; stop → entry + fees after TP2, → TP1 after TP3, → TP2 after TP4; the last 20 % trails
     1.5 ATR above TP2 (E15; E10 / E20 trail 1.0 / 2.0 ATR); E075 = the same with takes every 0.75R
Metrics per source and pooled: n, exp_R, win, max_dd_R (cumulative, by entry time), the share of trades with a break-even stop-out
after which the price reached the next take within 48 h. Adoption (pre-agreed): B, C or E beats A by ≥ 0.03R pooled, n ≥ 200, max_dd no worse.
Usage: exit_ladder.py lab.npz OUT.json"""
import json, math, statistics, sys, time

import numpy as np

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", ".."))
from cnq.agents import levels_desk as LD  # noqa: E402
from cnq.agents import setups_long as SL  # noqa: E402
from cnq.execution import cn_system as CN  # noqa: E402

TOP = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB"]
T2Y = 1733011200000
H = 3_600_000
FEE = 0.0012
COST = 0.002
VARS = ["A", "B", "C", "D", "E15", "E10", "E20", "E075"]   # E: the owner's 5-take ladder (15:10)


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def hourly(D, k):
    T, X = D["T"], D["P"][k]
    i0 = (-(int(T[0]) // 900_000)) % 4
    n = (len(T) - i0) // 4
    sl = slice(i0, i0 + n * 4)
    r = lambda a: a[sl].reshape(n, 4)          # noqa: E731
    o, h, l, c = r(X[0])[:, 0], r(X[1]).max(1), r(X[2]).min(1), r(X[3])[:, -1]
    v = r(X[4]).sum(1)
    t = T[sl].reshape(n, 4)[:, 0].astype(np.int64)
    f = D["fund"][k][sl].reshape(n, 4)[:, -1] if "fund" in D else np.full(n, np.nan)
    ok = np.isfinite(c) & np.isfinite(o)
    return t[ok], o[ok].astype(float), h[ok].astype(float), l[ok].astype(float), c[ok].astype(float), v[ok].astype(float), f[ok].astype(float)


def atr_at(h, l, c, i, n=14):
    j0 = max(1, i - n + 1)
    tr = [max(h[j] - l[j], abs(h[j] - c[j - 1]), abs(l[j] - c[j - 1])) for j in range(j0, i + 1)]
    return sum(tr) / len(tr) if tr else 0.0


def sim(h, l, c, i, e, stop, tgt, a, var):
    """→ (net R, a break-even stop-out happened, next take reached within 48 h after it)"""
    risk = e - stop
    if risk <= 0:
        return None
    be = e * (1 + FEE)
    end = min(len(c), i + 72)
    em = {"E15": (1.0, 1.5), "E10": (1.0, 1.0), "E20": (1.0, 2.0), "E075": (0.75, 1.5)}.get(var)
    if var == "A":
        levels, fr = [tgt], [0.5]
    elif em:
        levels, fr = [e + em[0] * q * risk for q in (1, 2, 3, 4)], [0.2] * 4
    else:
        levels, fr = [e + risk, e + 2 * risk], [1 / 3, 1 / 3]
    run = 1 - sum(fr)
    taken = [False] * len(levels)
    out, s, best, floor = 0.0, stop, e, None
    touched3 = False
    be_exit, nxt = None, None
    for j in range(i, end):
        if l[j] <= s:                                          # the stop first (conservative)
            left = run + sum(f for f, tk in zip(fr, taken) if not tk)
            out += left * (s - e) / risk
            if abs(s - be) < 1e-9 * e or (abs(s / be - 1) < 1e-6):
                be_exit = j
                nxt = next((lv for lv, tk in zip(levels, taken) if not tk),
                           (e + 5 * em[0] * risk) if em else (e + 3 * risk) if var != "A" else e + 2 * (tgt - e))
            break
        for q, lv in enumerate(levels):
            if not taken[q] and h[j] >= lv:
                taken[q] = True
                out += fr[q] * (lv - e) / risk
        if var != "A" and h[j] >= e + 3 * risk:
            touched3 = True
        best = max(best, c[j])
        tr = best - (em[1] if em else 1.5) * a
        if var == "A" and taken[0]:
            s = max(s, be, tr)
        elif var == "B":
            if taken[1]:
                s = max(s, be)
            if touched3:
                s = max(s, levels[0], tr)
        elif var == "C":
            if taken[0]:
                s = max(s, be)
            if taken[1]:
                s = max(s, levels[0], tr)
        elif var == "D" and taken[1]:
            s = max(s, tr)
        elif em:                                   # TP2 → BE + fees, TP3 → TP1, TP4 → TP2 and the last fifth trails above it
            if taken[1]:
                s = max(s, be)
            if taken[2]:
                s = max(s, levels[0])
            if taken[3]:
                s = max(s, levels[1], tr)
    else:
        left = run + sum(f for f, tk in zip(fr, taken) if not tk)
        out += left * (c[end - 1] - e) / risk
    later = bool(be_exit is not None and nxt and np.any(h[be_exit + 1:be_exit + 49] >= nxt))
    return out - COST * e / risk, be_exit is not None, later


def entries_rebound(t, o, h, l, c, v, coin):
    out, busy = [], -1
    i0 = int(np.searchsorted(t, T2Y))
    for i in range(max(i0, 100), len(c) - 75):
        if i <= busy:
            continue
        w = [[int(t[x]), o[x], h[x], l[x], c[x]] for x in range(i - 96, i)]
        s = SL.find(coin, w)
        if not s:
            continue
        vm = float(np.mean(v[i - 20:i]))
        if not (c[i] > s["level"] and c[i - 1] <= s["level"] and v[i] >= 1.5 * vm):
            continue
        e = o[i + 1]
        if e <= s["stop"] or e >= s["target"]:
            continue
        out.append((i + 1, e, s["stop"], s["target"]))
        busy = i + 48
    return out


def entries_levels(t, o, h, l, c, v, coin, budget_s=600):
    out = []
    P = LD.prep(list(t), list(o), list(h), list(l), list(c), list(v))
    i0 = max(int(np.searchsorted(t, T2Y)), 24 * 40)
    busy, t_start, Lp = -1, time.time(), None
    for i in range(i0, len(c) - 75):
        if time.time() - t_start > budget_s:
            print(f"levels {coin}: time budget hit at {i}", flush=True)
            break
        L = LD.levels_at(P, i)
        if Lp is not None and i > busy:
            for sg in LD.signals(P, i, Lp, L, "range", "L"):
                if sg.get("kind", "market") != "market":
                    continue
                e = o[i + 1]
                if e > sg["stop"] and sg["tgt"] > e:
                    out.append((i + 1, e, float(sg["stop"]), float(sg["tgt"])))
                    busy = i + 24
                break
        Lp = L
    return out


def entries_setup1(t, o, h, l, c, v, f, ev_ends):
    """ev_ends: sorted ends (ms) of the BTC ≤ −5 % days; one trade per coin per event"""
    import bisect
    out, done = [], set()
    for j in range(200, len(c) - 75):
        k = bisect.bisect_right(ev_ends, int(t[j]) + H) - 1
        if k < 0:
            continue
        te = ev_ends[k]
        if int(t[j]) + H - te > 72 * H or te in done or not (f[j] == f[j] and f[j] < 0):
            continue
        rows = [(int(t[x]), o[x], h[x], l[x], c[x]) for x in range(max(0, j - 100), j + 1)]
        sg = CN.detect_retest_low(rows, te, float(f[j]))
        if not sg:
            continue
        done.add(te)
        e = o[j + 1]
        if e > sg["stop"] and (e - sg["stop"]) / e <= 0.08:
            out.append((j + 1, e, sg["stop"], e + 2 * (e - sg["stop"])))
    return out


def summ(L):
    if len(L) < 3:
        return {"n": len(L)}
    L = sorted(L)
    R = [x[1] for x in L]
    eq = pk = dd = 0.0
    for r in R:
        eq += r
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    be = [x for x in L if x[2]]
    sd = statistics.stdev(R)
    g_, l_ = sum(r for r in R if r > 0), -sum(r for r in R if r < 0)
    return {"n": len(R), "exp_R": round(statistics.mean(R), 3), "pf": round(g_ / l_, 2) if l_ else None, "t": round(statistics.mean(R) / (sd / math.sqrt(len(R))), 2) if sd else 0,
            "win": round(sum(1 for r in R if r > 0) / len(R), 2), "max_dd_R": round(dd, 1), "be_exits": len(be),
            "be_then_next": round(sum(1 for x in be if x[3]) / len(be), 2) if be else None}


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    coins = [x for x in TOP if x in [str(y) for y in D["coins"]]]
    kb = [str(y) for y in D["coins"]].index("BTC")
    tb, ob, hb, lb, cb, vb, fb = hourly(D, kb)
    day = tb // 86_400_000
    ends = np.nonzero(np.diff(day) > 0)[0]
    ev_ends, last_ = [], -10 ** 15                 # crash days < 3 days after the previous event belong to it (as the study)
    for a_, b_ in zip(ends[:-1], ends[1:]):
        te_ = int(tb[b_]) + H
        if cb[b_] / cb[a_] - 1 <= -0.05 and te_ - last_ >= 3 * 86_400_000:
            ev_ends.append(te_)
            last_ = te_
    res = {v: {} for v in VARS}
    for coin in coins:
        k = [str(y) for y in D["coins"]].index(coin)
        t, o, h, l, c, v, f = hourly(D, k)
        t0 = time.time()
        srcs = {"rebound": entries_rebound(t, o, h, l, c, v, coin), "levels": entries_levels(t, o, h, l, c, v, coin),
                "setup1": entries_setup1(t, o, h, l, c, v, f, ev_ends)}
        print(f"{coin}: " + ", ".join(f"{s} {len(x)}" for s, x in srcs.items()) + f" [{time.time() - t0:.0f}s]", flush=True)
        for s, E in srcs.items():
            for (i, e, stop, tgt) in E:
                a = atr_at(h, l, c, i - 1)
                for var in VARS:
                    r = sim(h, l, c, i, e, stop, tgt, a, var)
                    if r and math.isfinite(r[0]):
                        res[var].setdefault(s, []).append((int(t[i]), r[0], r[1], r[2]))
    table = {var: {**{s: summ(L) for s, L in by.items()}, "pooled": summ([x for L in by.values() for x in L])} for var, by in res.items()}
    T12 = 1764547200000                                   # 04.12 (owner 17:17): the last 12 months as a column of its own
    t12 = {var: {**{s: summ([x for x in L if x[0] >= T12]) for s, L in by.items()}, "pooled": summ([x for L in by.values() for x in L if x[0] >= T12])}
           for var, by in res.items()}
    for s in ("pooled", "rebound", "levels", "setup1"):
        note(f"exit ladder 12m — {s}", "\n".join(f"{v}: {json.dumps(t12[v].get(s))}" for v in VARS))
    A = table["A"]["pooled"]
    win = None
    for cand in ("B", "C", "E15", "E10", "E20", "E075"):
        X = table[cand]["pooled"]
        if X.get("n", 0) >= 200 and X.get("exp_R", -9) >= A.get("exp_R", 9) + 0.03 and X.get("max_dd_R", -1e9) >= A.get("max_dd_R", 0):
            if win is None or X["exp_R"] > table[win]["pooled"]["exp_R"]:
                win = cand
    note("exit ladder — pooled", "\n".join(f"{v}: {json.dumps(table[v]['pooled'])}" for v in VARS) + f"\nwinner (rule): {win or 'A stays'}")
    for s in ("rebound", "levels", "setup1"):
        note(f"exit ladder — {s}", "\n".join(f"{v}: {json.dumps(table[v].get(s))}" for v in VARS))
    json.dump({"table": table, "table_12m": t12, "winner": win}, open(outp, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
