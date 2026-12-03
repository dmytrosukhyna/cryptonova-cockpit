"""The «план входа после NFP» evidence (owner 03.12.2026 21:40 Kyiv: bottom near 50k / 49k, Friday 04.12 NFP is a watch day).
Rules fixed before the run. Data: lab.npz (Binance USDT-M 15m → 1h, the last 2 years = since 2024-12-01). BTC first, then the top-10.
  spring      a 1h low below the lowest low of the previous 168 h (the 7-day low) and, within ≤ 2 bars, a 1h close back above that
              level with volume ≥ 1.5 × the 20-bar mean → entry at the next 1h open; stop = the sweep low − 0.2 ATR1h (skip if > 6 %)
  reclaim     a 4h close above the highest high of the previous 30 4h bars (5 days); then within 24 h a 1h bar whose low comes within
              0.3 % of that level and closes above it (the retest) → entry at the next open; stop = min(retest low, level) − 0.3 ATR1h
  spot_back   after a 1h close ≥ 1 % below the 30-day low (the spot stops' situation): buy SPOT at the first 4h close back above the
              broken level, vs buying at once; the result after 3 / 7 / 14 days (no stop, no leverage)
Exits for spring / reclaim: «2R» (stop and a 2R target, ≤ 72 h) and «d15» (half at 2R, the rest trails 1.5 × ATR1h under the highest close
— the adopted exit). Costs 0.2 % a round trip. Metrics: n, exp_R, t, win, max_dd_R, halves.
Weekdays: BTC UTC-day close-to-close over the last 2 years — the share of down days, the mean, the share ≤ −3 % per weekday; NFP days =
the first Friday of each month (an approximation: BLS moves some releases — noted), the day and 12:00 → 16:00 UTC.
Usage: nfp_scenarios.py lab.npz OUT.json"""
import json, math, statistics, sys
import datetime as dt

import numpy as np

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import post_crash_setups as P        # noqa: E402

T0 = int(dt.datetime(2024, 12, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
H = 3_600_000
TOP10 = P.TOP10


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def hourly_v(D, k):
    T, X = D["T"], D["P"][k]
    i0 = (-(int(T[0]) // 900_000)) % 4
    n = (len(T) - i0) // 4
    sl = slice(i0, i0 + n * 4)
    r = lambda a: a[sl].reshape(n, 4)          # noqa: E731
    o, h, l, c = r(X[0])[:, 0], r(X[1]).max(1), r(X[2]).min(1), r(X[3])[:, -1]
    v = r(X[4]).sum(1)
    t = T[sl].reshape(n, 4)[:, 0].astype(np.int64)
    m = t >= T0 - 40 * 24 * H
    return t[m], o[m].astype(float), h[m].astype(float), l[m].astype(float), c[m].astype(float), v[m].astype(float)


def summarize(L):
    L = [x for x in L if math.isfinite(x[1])]
    if len(L) < 3:
        return {"n": len(L)}
    L = sorted(L)
    R = [x[1] for x in L]
    eq = pk = dd = 0.0
    for r in R:
        eq += r
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    m, sd = statistics.mean(R), statistics.stdev(R)
    h1, h2 = R[:len(R) // 2], R[len(R) // 2:]
    return {"n": len(R), "exp_R": round(m, 3), "t": round(m / (sd / math.sqrt(len(R))), 2) if sd else 0.0,
            "win": round(sum(1 for r in R if r > 0) / len(R), 2), "max_dd_R": round(dd, 1),
            "exp_h1": round(statistics.mean(h1), 3), "exp_h2": round(statistics.mean(h2), 3),
            "stop_pct_med": round(100 * statistics.median(x[2] for x in L), 2)}


def setups(D, coins):
    out = {}
    for cc in coins:
        k = [str(x) for x in D["coins"]].index(cc)
        t, o, h, l, c, v = hourly_v(D, k)
        a = P.atr_arr(h, l, c)
        start = int(np.searchsorted(t, T0))
        busy = {"spring": -1, "reclaim": -1}
        # 4h closes (aligned)
        for i in range(max(start, 200), len(t) - 75):
            # spring
            if i > busy["spring"]:
                lvl = float(np.min(l[i - 168:i]))
                if l[i] < lvl:
                    vm = float(np.mean(v[i - 20:i]))
                    for j in range(i, min(i + 3, len(t) - 2)):
                        if c[j] > lvl and v[j] >= 1.5 * vm:
                            lo = float(np.min(l[i:j + 1]))
                            e = o[j + 1]
                            stop = lo - 0.2 * a[j]
                            if e > stop and (e - stop) / e <= 0.06:
                                for ex in ("2R", "d15"):
                                    out.setdefault((cc, "spring", ex), []).append((int(t[j + 1]), P.run_exit(j + 1, e, stop, h, l, c, a[j], ex), (e - stop) / e))
                                busy["spring"] = j + 24
                            break
            # reclaim: i is the LAST hour of a 4h bar
            if i > busy["reclaim"] and (int(t[i]) + H) % (4 * H) == 0:
                c4 = c[i]
                hi30 = float(np.max(h[i - 3 - 120:i - 3]))
                if c4 > hi30 and c[i - 4] <= hi30:
                    for j in range(i + 1, min(i + 25, len(t) - 2)):
                        if l[j] <= hi30 * 1.003 and c[j] > hi30:
                            e = o[j + 1]
                            stop = min(l[j], hi30) - 0.3 * a[j]
                            if e > stop and (e - stop) / e <= 0.06:
                                for ex in ("2R", "d15"):
                                    out.setdefault((cc, "reclaim", ex), []).append((int(t[j + 1]), P.run_exit(j + 1, e, stop, h, l, c, a[j], ex), (e - stop) / e))
                                busy["reclaim"] = j + 24
                            break
    return out


def spot_back(D, cc="BTC"):
    k = [str(x) for x in D["coins"]].index(cc)
    t, o, h, l, c, v = hourly_v(D, k)
    res = {"at_once": {3: [], 7: [], 14: []}, "reclaim_4h": {3: [], 7: [], 14: []}, "never_back": 0, "n": 0}
    i, start = max(int(np.searchsorted(t, T0)), 720), None
    while i < len(t) - 14 * 24:
        lvl = float(np.min(l[i - 720:i]))
        if c[i] <= lvl * 0.99:
            res["n"] += 1
            for d in (3, 7, 14):
                res["at_once"][d].append(float(c[i + d * 24] / o[i + 1] - 1))
            back = None
            for j in range(i + 1, min(i + 14 * 24, len(t) - 14 * 24)):
                if (int(t[j]) + H) % (4 * H) == 0 and c[j] > lvl:
                    back = j
                    break
            if back is None:
                res["never_back"] += 1
            else:
                for d in (3, 7, 14):
                    res["reclaim_4h"][d].append(float(c[back + d * 24] / o[back + 1] - 1))
                res.setdefault("reclaim_vs_break_px", []).append(float(o[back + 1] / c[i] - 1))
            i += 7 * 24
        else:
            i += 1
    f = lambda xs: {"n": len(xs), "mean_pct": round(100 * statistics.mean(xs), 2), "up": round(sum(1 for x in xs if x > 0) / len(xs), 2)} if xs else {"n": 0}  # noqa: E731
    return {"n": res["n"], "never_back": res["never_back"], "at_once": {d: f(x) for d, x in res["at_once"].items()},
            "reclaim_4h": {d: f(x) for d, x in res["reclaim_4h"].items()},
            "reclaim_px_vs_break_pct": round(100 * statistics.mean(res.get("reclaim_vs_break_px") or [0]), 2)}


def weekdays(D):
    k = [str(x) for x in D["coins"]].index("BTC")
    t, o, h, l, c, v = hourly_v(D, k)
    day = t // (24 * H)
    ends = np.nonzero(np.diff(day) > 0)[0]
    rows = []
    for a_, b_ in zip(ends[:-1], ends[1:]):
        d0 = int(t[b_]) - int(t[b_]) % (24 * H)
        if d0 < T0:
            continue
        rows.append((d0, float(c[b_] / c[a_] - 1)))
    names = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
    wd = {}
    for d0, r in rows:
        wd.setdefault(dt.datetime.fromtimestamp(d0 / 1000, dt.timezone.utc).weekday(), []).append(r)
    out = {names[w]: {"n": len(x), "down": round(sum(1 for r in x if r < 0) / len(x), 2), "mean_pct": round(100 * statistics.mean(x), 2),
                      "le_m3": round(sum(1 for r in x if r <= -0.03) / len(x), 3)} for w, x in sorted(wd.items())}
    tix = {int(x): j for j, x in enumerate(t)}
    nfp, nfp_win = [], []
    for d0, r in rows:
        g = dt.datetime.fromtimestamp(d0 / 1000, dt.timezone.utc)
        if g.weekday() == 4 and g.day <= 7:
            nfp.append(r)
            a_, b_ = tix.get(d0 + 12 * H), tix.get(d0 + 16 * H)
            if a_ is not None and b_ is not None:
                nfp_win.append(float(c[b_] / o[a_] - 1))
    other_fri = [r for d0, r in rows if dt.datetime.fromtimestamp(d0 / 1000, dt.timezone.utc).weekday() == 4
                 and dt.datetime.fromtimestamp(d0 / 1000, dt.timezone.utc).day > 7]
    f = lambda x: {"n": len(x), "down": round(sum(1 for r in x if r < 0) / len(x), 2), "mean_pct": round(100 * statistics.mean(x), 2),  # noqa: E731
                   "abs_mean_pct": round(100 * statistics.mean(abs(r) for r in x), 2)} if x else {"n": 0}
    allx = [r for _, r in rows]
    return {"weekday": out, "nfp_day": f(nfp), "nfp_12_16utc": f(nfp_win), "other_fridays": f(other_fri), "all_days": f(allx)}


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    coins = [c for c in TOP10 if c in [str(x) for x in D["coins"]]]
    S = setups(D, coins)
    res = {}
    for trig in ("spring", "reclaim"):
        for ex in ("2R", "d15"):
            res[f"{trig}|{ex}|BTC"] = summarize(S.get(("BTC", trig, ex), []))
            res[f"{trig}|{ex}|top10"] = summarize([x for (cc, tr, e_), L in S.items() if tr == trig and e_ == ex for x in L])
    sb = spot_back(D)
    wk = weekdays(D)
    note("NFP plan — setups (2 years)", "\n".join(f"{k}: {json.dumps(v)}" for k, v in res.items()))
    note("NFP plan — spot after a 30-day-low break (BTC)", json.dumps(sb, ensure_ascii=False))
    note("NFP plan — weekdays / NFP (BTC, 2 years)", json.dumps(wk, ensure_ascii=False))
    json.dump({"setups": res, "spot_back": sb, "weekdays": wk}, open(outp, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
