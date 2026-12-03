"""Break-even handling, paper test (owner 03.12.2026 20:21: the runners closed at zero — «надо пробовать разные способы»). Last 2 years,
the top-10 coins of the lab archive (Binance 15m → 1h). Entries: the re-entry rule of cnq/agents/setups_long (a 1h close back above
the nearest recent pivot high with volume ≥ 1.5 × the 20-bar mean; stop = the last pivot low − 0.3 ATR, ≤ 4 % away; target = the next
pivot high above, else 2R; R ≥ 1.5), one trade per coin at a time, entry at the next 1h open, ≤ 48 h. Exit variants:
  a  half at the target, the rest's stop → break-even, the rest out at 2 × the target distance or 48 h   (the current live way)
  b  no partial; stop → break-even after +1R; out at the target
  c  as a, but break-even + fees (0.12 %) — only after the first take
  d1/d15/d2  half at the target, then the rest trails 1.0 / 1.5 / 2.0 × ATR1h under the highest close
  e  no partial; stop → break-even only after a CLOSED 1h bar above entry + 0.5 ATR; out at the target
  f  no break-even: the fixed stop and a 2R target
Costs 0.10 % a side. Metrics: expectancy (net R per trade, t), the share of break-even exits after which the price still reached the
target within 48 h, the max drawdown in R, last 6 / 3 months. Usage: be_test.py lab.npz OUT.json"""
import json, math, statistics, sys

import numpy as np

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", ".."))
from cnq.agents import setups_long as SL

TOP = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB"]
T0 = 1733011200000
COST = 0.002          # a round trip
VARS = ["a", "b", "c", "d1", "d15", "d2", "e", "f"]


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def hourly(D, coin):
    k = list(D["coins"]).index(coin)
    T, X = D["T"], D["P"][k]
    i0 = int(np.searchsorted(T, T0))
    i0 += (-(int(T[i0]) // 900_000)) % 4
    n = (len(T) - i0) // 4
    sl = slice(i0, i0 + n * 4)
    r = lambda a: a[sl].reshape(n, 4)          # noqa: E731
    o, h, l, c = r(X[0])[:, 0], r(X[1]).max(1), r(X[2]).min(1), r(X[3])[:, -1]
    v = r(X[4]).sum(1) if X.shape[0] > 4 else np.ones(n)
    t = T[sl].reshape(n, 4)[:, 0]
    return [(int(t[j]), float(o[j]), float(h[j]), float(l[j]), float(c[j]), float(v[j])) for j in range(n) if c[j] == c[j]]


def atr(rows, i, n=14):
    tr = [max(rows[j][2] - rows[j][3], abs(rows[j][2] - rows[j - 1][4]), abs(rows[j][3] - rows[j - 1][4])) for j in range(max(1, i - n + 1), i + 1)]
    return sum(tr) / len(tr) if tr else 0.0


def run(rows, i, e, stop, tgt, var):
    """→ (net R, exit kind, max price within 48 h after the exit reached the target?)"""
    risk = e - stop
    fut = rows[i:i + 48]
    half_done, s, best, rest_t, out_r = False, stop, e, tgt + (tgt - e), 0.0
    a_ = atr(rows, i - 1)
    for k, r in enumerate(fut):
        o, h, l, c = r[1], r[2], r[3], r[4]
        if l <= s:                                            # the stop (or break-even) first, conservatively
            leg = (s - e) / risk
            res = (out_r + (0.5 if half_done else 1.0) * leg)
            kind = "be" if abs(s / e - 1) < 0.0015 else "trail" if s > e else "stop"
            later = any(x[2] >= tgt for x in rows[i + k + 1:i + k + 49]) if kind == "be" else False
            return res - COST * e / risk, kind, later
        if var in ("a", "c", "d1", "d15", "d2") and not half_done and h >= tgt:
            half_done, out_r = True, 0.5 * (tgt - e) / risk
            if var == "a":
                s = e
            elif var == "c":
                s = e * 1.0012
        if half_done and var in ("a", "c") and h >= rest_t:
            return out_r + 0.5 * (rest_t - e) / risk - COST * e / risk, "target", False
        if half_done and var in ("d1", "d15", "d2"):
            m = {"d1": 1.0, "d15": 1.5, "d2": 2.0}[var]
            best = max(best, c)
            s = max(s, best - m * a_, e)
        if var == "b":
            if h >= e + risk:
                s = max(s, e)
            if h >= tgt:
                return (tgt - e) / risk - COST * e / risk, "target", False
        if var == "e":
            if c >= e + 0.5 * a_:
                s = max(s, e)
            if h >= tgt:
                return (tgt - e) / risk - COST * e / risk, "target", False
        if var == "f" and h >= e + 2 * risk:
            return 2.0 - COST * e / risk, "target", False
    c = fut[-1][4]
    return out_r + (0.5 if half_done else 1.0) * (c - e) / risk - COST * e / risk, "time", False


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    coins = [c for c in TOP if c in list(D["coins"])]
    trades = {v: [] for v in VARS}
    for coin in coins:
        rows = hourly(D, coin)
        busy = -1
        for i in range(100, len(rows) - 50):
            if i <= busy:
                continue
            w = rows[i - 96:i]                               # the setup from the bars before i
            s = SL.find(coin, [list(r[:5]) for r in w])
            if not s:
                continue
            r = rows[i]
            vm = sum(x[5] for x in rows[i - 20:i]) / 20
            if not (r[4] > s["level"] and rows[i - 1][4] <= s["level"] and r[5] >= 1.5 * vm):
                continue
            if i + 1 >= len(rows):
                break
            e = rows[i + 1][1]
            if e <= s["stop"] or e >= s["target"]:
                continue
            for v in VARS:
                R, kind, later = run(rows, i + 1, e, s["stop"], s["target"], v)
                trades[v].append((rows[i + 1][0], R, kind, later, coin))
            busy = i + 48
    t_end = max(x[0] for v in trades.values() for x in v) if any(trades.values()) else 0
    res = {}
    for v, L in trades.items():
        R = [x[1] for x in L]
        if len(R) < 2:
            res[v] = {"n": len(R)}
            continue
        eq, peak, dd = 0.0, 0.0, 0.0
        for x in sorted(L):
            eq += x[1]
            peak = max(peak, eq)
            dd = min(dd, eq - peak)
        be = [x for x in L if x[2] == "be"]
        m = statistics.mean(R)
        sd = statistics.stdev(R)
        r6 = [x[1] for x in L if x[0] >= t_end - 183 * 86_400_000]
        r3 = [x[1] for x in L if x[0] >= t_end - 92 * 86_400_000]
        res[v] = {"n": len(R), "exp_R": round(m, 3), "t": round(m / (sd / math.sqrt(len(R))), 2) if sd else 0.0,
                  "win": round(sum(1 for x in R if x > 0) / len(R), 2), "sum_R": round(sum(R), 1), "max_dd_R": round(dd, 1),
                  "be_exits": len(be), "be_then_target": round(sum(1 for x in be if x[3]) / len(be), 2) if be else None,
                  "exp_6m": round(statistics.mean(r6), 3) if r6 else None, "exp_3m": round(statistics.mean(r3), 3) if r3 else None}
    names = {"a": "половина на цели + остаток в безубыток (сейчас)", "b": "безубыток после +1R, без частичной", "c": "безубыток + комиссии после первой фиксации",
             "d1": "половина на цели + трейлинг 1,0 ATR", "d15": "половина на цели + трейлинг 1,5 ATR", "d2": "половина на цели + трейлинг 2,0 ATR",
             "e": "безубыток после закрытия 1ч выше входа + 0,5 ATR", "f": "без безубытка: стоп и цель 2R"}
    note("BE test (2 years, top-10, re-entry rule)", f"coins {coins}\n" + "\n".join(
        f"{v} {names[v]}: n{r.get('n')} exp {r.get('exp_R')}R (t {r.get('t')}) win {r.get('win')} sum {r.get('sum_R')}R maxDD {r.get('max_dd_R')}R "
        f"BE-exits {r.get('be_exits')} then target {r.get('be_then_target')} | 6m {r.get('exp_6m')} 3m {r.get('exp_3m')}" for v, r in res.items()))
    json.dump({"res": res, "names": names}, open(outp, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
