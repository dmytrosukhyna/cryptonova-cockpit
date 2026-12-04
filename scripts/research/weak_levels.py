"""Weak (intraday) levels for the levels sleeve (owner 04.12.2026 16:49: 50 810 and 55 030 are too far apart — work off weaker levels too).
Rules fixed before the run. Data: lab.npz (Binance USDT-M 15m), the top-10 coins, the last 2 years.
Levels: 1h fractal swing highs / lows (2 bars each side; known 2 bars after the swing), formed within the last 72 h.
Entry (15m): a support S: the bar's low pierces S, the bar closes back above S, closes green, and its lower wick ≥ 50 % of its range →
long at the next 15m open; stop = S − 0.3 × ATR(1h, 14); target = the nearest level above the entry (a swing high or low of the last
72 h); skipped if the target is < 1R away. Resistances: the mirror (short). One trade per coin at a time.
Exits (on the 15m path, ≤ 72 bars = 18 h; costs 0.2 % a round trip in R) — both candidates of the exit test:
  A    half at the target, the rest trails 1.5 ATR(1h), floored at entry + fees once the target is hit
  E15  20 % at 1R / 2R / 3R / 4R; BE after TP2, TP1 after TP3, TP2 after TP4; the last 20 % trails 1.5 ATR
Splits: with vs against the 4h trend (4h close vs its EMA20 and the EMA's slope); the level's touch number (1st vs 2nd–3rd vs 4+;
a touch = a 15m bar within 0.1 ATR of the level, touches ≥ 4 bars apart); range vs trend day (the efficiency ratio of the last 24
1h closes < 0.3 = range). Metrics: n, avg R, PF, t, win, max DD (R). Gate for the real sleeve: avg R ≥ +0.10, n ≥ 200, t ≥ 2.
Usage: weak_levels.py lab.npz OUT.json"""
import json, math, statistics, sys

import numpy as np

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import exit_ladder as EX  # noqa: E402

TOP = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB"]
T2Y = 1733011200000
M15, H = 900_000, 3_600_000


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def ema(x, n):
    out = np.empty(len(x))
    a = 2 / (n + 1)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def run_coin(D, k):
    T, X = D["T"].astype(np.int64), D["P"][k].astype(float)
    o, h, l, c = X[0], X[1], X[2], X[3]
    ok = np.isfinite(c) & np.isfinite(o)
    T, o, h, l, c = T[ok], o[ok], h[ok], l[ok], c[ok]
    i0 = int(np.searchsorted(T, T2Y - 5 * 86_400_000))
    T, o, h, l, c = T[i0:], o[i0:], h[i0:], l[i0:], c[i0:]
    # 1h bars (aligned) from the 15m bars
    hk = T // H
    starts = np.r_[0, np.nonzero(np.diff(hk))[0] + 1]
    ends = np.r_[starts[1:], len(T)]
    Ht = hk[starts] * H
    Hh = np.array([h[a:b].max() for a, b in zip(starts, ends)])
    Hl = np.array([l[a:b].min() for a, b in zip(starts, ends)])
    Hc = c[ends - 1]
    full = (ends - starts) == 4
    tr = np.maximum(Hh[1:] - Hl[1:], np.maximum(abs(Hh[1:] - Hc[:-1]), abs(Hl[1:] - Hc[:-1])))
    atr1 = np.r_[np.nan, np.convolve(tr, np.ones(14) / 14, mode="full")[:len(tr)]]
    piv = []                                                            # (known_t, price, kind)
    for j in range(2, len(Ht) - 2):
        if not full[j]:
            continue
        if Hh[j] == max(Hh[j - 2:j + 3]):
            piv.append((Ht[j + 2] + H, Hh[j], "R", Ht[j]))
        if Hl[j] == min(Hl[j - 2:j + 3]):
            piv.append((Ht[j + 2] + H, Hl[j], "S", Ht[j]))
    piv.sort()
    # 4h trend and the day regime per 1h index
    k4 = Ht // (4 * H)
    s4 = np.r_[0, np.nonzero(np.diff(k4))[0] + 1]
    c4 = Hc[np.r_[s4[1:], len(Ht)] - 1]
    e4 = ema(c4, 20)
    h_of = np.searchsorted(Ht, T, side="right") - 1                    # the 1h bar a 15m bar belongs to
    trades, busy, pi = [], -1, 0
    act = []
    for q in range(1, len(T) - 80):
        t_close = T[q] + M15
        while pi < len(piv) and piv[pi][0] <= t_close:
            act.append(piv[pi])
            pi += 1
        act = [p for p in act if t_close - p[3] <= 72 * H]
        if T[q] < T2Y or q <= busy:
            continue
        hj = h_of[q] - 1                                                # the last CLOSED 1h bar
        if hj < 30:
            continue
        a = atr1[hj]
        if not a or a != a:
            continue
        rng = h[q] - l[q]
        if rng <= 0:
            continue
        for p in act:
            lv, kind = p[1], p[2]
            long = None
            if kind == "S" and l[q] < lv < c[q] and c[q] >= o[q] and (min(o[q], c[q]) - l[q]) >= 0.5 * rng:
                long = True
            elif kind == "R" and h[q] > lv > c[q] and c[q] <= o[q] and (h[q] - max(o[q], c[q])) >= 0.5 * rng:
                long = False
            if long is None:
                continue
            e = o[q + 1]
            stop = lv - 0.3 * a if long else lv + 0.3 * a
            others = [x[1] for x in act if x is not p]
            tg = min([x for x in others if x > e], default=None) if long else max([x for x in others if x < e], default=None)
            risk = (e - stop) if long else (stop - e)
            if tg is None or risk <= 0 or abs(tg - e) < risk:
                break
            # the splits
            j4 = int(np.searchsorted(s4, hj, side="right")) - 2         # the last closed 4h bar
            with_tr = None
            if j4 >= 1:
                up = c4[j4] > e4[j4] and e4[j4] > e4[j4 - 1]
                dn = c4[j4] < e4[j4] and e4[j4] < e4[j4 - 1]
                with_tr = "по тренду" if (long and up) or (not long and dn) else "против тренда" if (long and dn) or (not long and up) else "без тренда"
            qs = np.nonzero((T >= p[0]) & (T < T[q]) & (np.abs((l if long else h) - lv) <= 0.1 * a))[0]
            touches = 0
            lastq = -10
            for x in qs:
                if x - lastq >= 4:
                    touches += 1
                lastq = x
            nth = "1-е касание" if touches == 0 else "2–3-е" if touches <= 2 else "4+"
            cc = Hc[hj - 24:hj + 1]
            er = abs(cc[-1] - cc[0]) / max(1e-12, float(np.sum(np.abs(np.diff(cc)))))
            regime = "боковой день" if er < 0.3 else "трендовый день"
            K = 2 * e
            if long:
                hh, ll, ccl, ee, ss, tt = h, l, c, e, stop, tg
            else:                                                       # the mirror: a short as a long on 2e − price
                hh, ll, ccl, ee, ss, tt = K - l, K - h, K - c, K - e, K - stop, K - tg
            rec = {"t": int(T[q + 1]), "long": long, "trend": with_tr, "touch": nth, "regime": regime}
            for var in ("A", "E15"):
                r = EX.sim(hh, ll, ccl, q + 1, ee, ss, tt, a, var)
                rec[var] = r[0] if r else None
            trades.append(rec)
            busy = q + 1
            break
    return trades


def summ(R):
    R = [r for r in R if r is not None and math.isfinite(r)]
    if len(R) < 3:
        return {"n": len(R)}
    g, l_ = sum(r for r in R if r > 0), -sum(r for r in R if r < 0)
    eq = pk = dd = 0.0
    for r in R:
        eq += r
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    sd = statistics.stdev(R)
    return {"n": len(R), "avg_R": round(statistics.mean(R), 3), "pf": round(g / l_, 2) if l_ else None,
            "t": round(statistics.mean(R) / (sd / math.sqrt(len(R))), 2) if sd else 0.0, "win": round(sum(1 for r in R if r > 0) / len(R), 2),
            "max_dd_R": round(dd, 1)}


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    names = [str(x) for x in D["coins"]]
    allt = []
    for coin in TOP:
        if coin in names:
            tr = run_coin(D, names.index(coin))
            for x in tr:
                x["coin"] = coin
            allt += tr
            print(coin, len(tr), flush=True)
    allt.sort(key=lambda x: x["t"])
    res = {}
    for var in ("A", "E15"):
        res[var] = {"all": summ([x[var] for x in allt]),
                    "long": summ([x[var] for x in allt if x["long"]]), "short": summ([x[var] for x in allt if not x["long"]])}
        for key in ("trend", "touch", "regime"):
            for val in sorted({x[key] for x in allt if x[key]}):
                res[var][f"{key}:{val}"] = summ([x[var] for x in allt if x[key] == val])
    T12 = 1764547200000
    for var in ("A", "E15"):
        x12 = [x for x in allt if x["t"] >= T12]
        res[var]["12m:all"] = summ([x[var] for x in x12])
        for key in ("trend", "touch", "regime"):
            for val in sorted({x[key] for x in x12 if x[key]}):
                res[var][f"12m:{key}:{val}"] = summ([x[var] for x in x12 if x[key] == val])
    gate = {v: bool(r["all"].get("n", 0) >= 200 and (r["all"].get("avg_R") or -9) >= 0.10 and (r["all"].get("t") or 0) >= 2) for v, r in res.items()}
    for var in ("A", "E15"):
        note(f"weak levels — exit {var}", "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in res[var].items()) + f"\ngate (≥ +0.10R, n ≥ 200, t ≥ 2): {gate[var]}")
    json.dump({"res": res, "gate": gate, "n": len(allt)}, open(outp, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
