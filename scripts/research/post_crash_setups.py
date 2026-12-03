"""Post-crash LONG setups (lead decision 03.12.2026: hourly entry points go to the owner only with n ≥ 30 and a positive expectancy
after fees). Rules fixed BEFORE the run. Data: lab.npz (30 coins, Binance USDT-M 15m, 2022-11 → 2026-11, coin funding, Fear & Greed of the
previous UTC day). 15m → 1h bars.

Capitulation event: a UTC day whose BTC close-to-close return is ≤ −X % (X = 5 / 6 / 8). The window: from that day's close for 72 h.
Triggers (each coin, the FIRST signal per coin per event per trigger; entry at the next 1h open):
  day_open     baseline: buy at the next UTC day open
  reclaim_4h   the price traded below the previous completed 4h bar's low and a 1h bar closes back above that low;
               stop = the lowest low since the break − 0.2 ATR1h
  retest_low   the window low L; a bounce ≥ 1.5 ATR1h off L, then a 1h bar whose low comes within 0.6 % of L without closing below L,
               and closes green; stop = min(L, bar low) − 0.3 ATR1h
  fund_flip    the coin's funding printed < 0 in the window and the first print ≥ 0 after it; stop = the window low − 0.3 ATR1h
  day_open, fund_flip: if the window low is above the entry, stop = entry − 2 ATR1h. Stops > 8 % away → skipped.
Filters (the known factor edges, scripts/research/factor_scorecard.py): all / fng ≤ 20 (previous day) / coin funding < 0 at entry /
ETH/BTC 7-day momentum > 0 at entry.
Exits: «2R» fixed stop and a 2R target; «d15» half at 2R + the rest trails 1.5 × ATR1h under the highest close (the adopted exit).
Max hold 72 h. Costs 0.2 % a round trip, counted in R. Metrics per (X, trigger, filter, exit, universe top-10 / all-30): n, the distinct
events, exp_R, t, win, max_dd_R, the average loss/gain in %, the first and second half of the sample (by date).
A setup PASSES only with n ≥ 30, exp_R > 0 after fees AND exp_R > 0 in both halves (many variants are tested; one half alone is luck).
Usage: post_crash_setups.py lab.npz OUT.json"""
import json, math, statistics, sys

import numpy as np

TOP10 = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB"]
H = 3_600_000
DAY = 86_400_000
COST = 0.002
XS = [5, 6, 8]
TRIG = ["day_open", "reclaim_4h", "retest_low", "fund_flip"]
FILT = ["all", "fng20", "fund_neg", "ethbtc_up"]
EXITS = ["2R", "d15"]


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def hourly(D, k):
    T, X = D["T"], D["P"][k]
    i0 = (-(int(T[0]) // 900_000)) % 4
    n = (len(T) - i0) // 4
    sl = slice(i0, i0 + n * 4)
    r = lambda a: a[sl].reshape(n, 4)          # noqa: E731
    o, h, l, c = r(X[0])[:, 0], r(X[1]).max(1), r(X[2]).min(1), r(X[3])[:, -1]
    t = T[sl].reshape(n, 4)[:, 0].astype(np.int64)
    f = D["fund"][k][sl].reshape(n, 4)[:, -1] if "fund" in D else np.full(n, np.nan)
    g = D["fng"][sl].reshape(n, 4)[:, -1] if "fng" in D else np.full(n, np.nan)
    return t, o.astype(float), h.astype(float), l.astype(float), c.astype(float), f.astype(float), g.astype(float)


def atr_arr(h, l, c, n=14):
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    out = np.full(len(tr), np.nan)
    cs = np.nancumsum(tr)
    out[n:] = (cs[n:] - cs[:-n]) / n
    return out


def events(t, c, x):
    """the UTC days with BTC close-to-close ≤ −x %, → the end of that day (ms)"""
    day = t // DAY
    ends = np.nonzero(np.diff(day) > 0)[0]          # the last hour of each day
    out, last = [], -10 * DAY
    for a, b in zip(ends[:-1], ends[1:]):
        if c[a] == c[a] and c[b] == c[b] and c[b] / c[a] - 1 <= -x / 100:
            te = int(t[b]) + H
            if te - last >= 3 * DAY:                 # one event per 3 days (a crash spread over days is one event)
                out.append(te)
                last = te
    return out


def run_exit(i, e, stop, h, l, c, a, kind):
    return float(_run_exit(i, float(e), float(stop), h, l, c, float(a), kind))


def _run_exit(i, e, stop, h, l, c, a, kind):
    risk = e - stop
    tgt = e + 2 * risk
    half, s, best, out = False, stop, e, 0.0
    end = min(len(c), i + 72)
    for j in range(i, end):
        if l[j] <= s:
            return out + (0.5 if half else 1.0) * (s - e) / risk - COST * e / risk
        if kind == "2R":
            if h[j] >= tgt:
                return 2.0 - COST * e / risk
            continue
        if not half and h[j] >= tgt:
            half, out = True, 1.0
        if half:
            best = max(best, c[j])
            s = max(s, best - 1.5 * a, e)
    return out + (0.5 if half else 1.0) * (c[end - 1] - e) / risk - COST * e / risk


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    coins = [str(x) for x in D["coins"]]
    H1 = {cc: hourly(D, k) for k, cc in enumerate(coins)}
    tb, _, _, _, cb, _, _ = H1["BTC"]
    te_ = H1.get("ETH")
    ethbtc = None
    if te_ is not None:
        m = dict(zip(te_[0].tolist(), te_[4].tolist()))
        ethbtc = {int(tb[j]): m.get(int(tb[j]), np.nan) / cb[j] for j in range(len(tb))}
    tbi = {int(x): j for j, x in enumerate(tb)}
    trades = {}
    ev_all = {x: events(tb, cb, x) for x in XS}
    for x, EV in ev_all.items():
        for cc in coins:
            t, o, h, l, c, f, g = H1[cc]
            if len(t) < 200:
                continue
            a = atr_arr(h, l, c)
            idx = {int(v): j for j, v in enumerate(t)}
            for te in EV:
                i0 = idx.get(te)
                if i0 is None or i0 + 80 >= len(t) or i0 < 30:
                    continue
                w_end = i0 + 72
                sig = {}
                # day_open
                sig["day_open"] = (i0, None)
                # reclaim_4h: the previous completed 4h bar (aligned to 4h boundaries)
                broke, lowb, blk = False, None, None
                for j in range(i0, w_end):
                    b4 = (int(t[j]) // (4 * H)) * 4 * H - 4 * H
                    if b4 != blk:                            # a new reference 4h bar → the break must happen against it
                        broke, lowb, blk = False, None, b4
                    js = [idx.get(b4 + q * H) for q in range(4)]
                    if any(q is None for q in js):
                        continue
                    lo4 = min(l[q] for q in js)
                    if l[j] < lo4:
                        broke, lowb = True, min(lowb if lowb is not None else l[j], l[j])
                    if broke and c[j] > lo4 and j > i0:
                        sig["reclaim_4h"] = (j + 1, lowb - 0.2 * a[j])
                        break
                    if broke:
                        lowb = min(lowb, l[j])
                # retest_low
                L, bounced = None, False
                for j in range(i0, w_end):
                    if L is None or l[j] < L:
                        if L is not None and l[j] < L * 0.994:
                            bounced = False                  # a new low → the bounce must start again
                        L = l[j]
                    if c[j] >= L + 1.5 * a[j]:
                        bounced = True
                    if bounced and l[j] <= L * 1.006 and c[j] > L and c[j] > o[j] and j > i0:
                        sig["retest_low"] = (j + 1, min(L, l[j]) - 0.3 * a[j])
                        break
                # fund_flip
                neg = False
                for j in range(i0, w_end):
                    if f[j] == f[j] and f[j] < 0:
                        neg = True
                    elif neg and f[j] == f[j] and f[j] >= 0 and (j == 0 or f[j - 1] < 0):
                        sig["fund_flip"] = (j + 1, None)
                        break
                for trig, (i, stop) in sig.items():
                    if i >= len(t) - 2 or a[i - 1] != a[i - 1]:
                        continue
                    e = o[i]
                    if not (e == e and a[i - 1] == a[i - 1]):
                        continue
                    if stop is None:
                        wl = float(np.min(l[max(i0 - 24, 0):i]))
                        stop = wl - 0.3 * a[i - 1] if wl < e else e - 2 * a[i - 1]
                    if stop >= e or (e - stop) / e > 0.08:
                        continue
                    jb = tbi.get(int(t[i]))
                    eb_up = None
                    if ethbtc is not None and jb is not None and jb >= 168:
                        r0, r1 = ethbtc.get(int(tb[jb - 168])), ethbtc.get(int(tb[jb]))
                        eb_up = bool(r0 and r1 and r1 == r1 and r0 == r0 and r1 > r0)
                    flt = {"all": True, "fng20": g[i] == g[i] and g[i] <= 20, "fund_neg": f[i - 1] == f[i - 1] and f[i - 1] < 0,
                           "ethbtc_up": bool(eb_up)}
                    for ex in EXITS:
                        R = run_exit(i, e, stop, h, l, c, a[i - 1], ex)
                        if not math.isfinite(R):                 # a bar with no price (coin not listed yet / a gap)
                            continue
                        for fl, ok in flt.items():
                            if not ok:
                                continue
                            for uni in ("top10", "all30"):
                                if uni == "top10" and cc not in TOP10:
                                    continue
                                trades.setdefault((x, trig, fl, ex, uni), []).append((int(t[i]), R, cc, te, (e - stop) / e))
    res = []
    for key, L in trades.items():
        R = [z[1] for z in L]
        if len(R) < 5:
            continue
        L = sorted(L)
        eq = peak = dd = 0.0
        for z in L:
            eq += z[1]
            peak = max(peak, eq)
            dd = min(dd, eq - peak)
        m, sd = statistics.mean(R), statistics.stdev(R)
        h1, h2 = L[:len(L) // 2], L[len(L) // 2:]
        e1, e2 = statistics.mean(z[1] for z in h1), statistics.mean(z[1] for z in h2)
        coins_ = {}
        for z in L:
            coins_.setdefault(z[2], []).append(z[1])
        r = {"x": key[0], "trig": key[1], "filt": key[2], "exit": key[3], "uni": key[4], "n": len(R), "events": len({z[3] for z in L}),
             "exp_R": round(m, 3), "t": round(m / (sd / math.sqrt(len(R))), 2) if sd else 0.0, "win": round(sum(1 for v in R if v > 0) / len(R), 2),
             "max_dd_R": round(dd, 1), "exp_h1": round(e1, 3), "exp_h2": round(e2, 3), "stop_pct_med": round(100 * statistics.median(z[4] for z in L), 2),
             "per_coin": {k: [len(v), round(statistics.mean(v), 2)] for k, v in sorted(coins_.items(), key=lambda kv: -len(kv[1]))[:12]},
             "first": L[0][0], "last": L[-1][0]}
        r["pass"] = bool(r["n"] >= 30 and r["exp_R"] > 0 and e1 > 0 and e2 > 0)
        r["pass_lead_gate"] = bool(r["n"] >= 30 and r["exp_R"] > 0)
        res.append(r)
    res.sort(key=lambda r: (-r["pass"], -r["exp_R"]))
    note("post-crash — events", "; ".join(f"BTC ≤ −{x}%: {len(v)} days" for x, v in ev_all.items()) + f" · variants {len(res)}")
    ok = [r for r in res if r["pass"]]
    note("post-crash — PASS (n≥30, exp>0, both halves>0)", "\n".join(
        f"−{r['x']}% {r['trig']} {r['filt']} {r['exit']} {r['uni']}: n{r['n']} ev{r['events']} exp {r['exp_R']}R t {r['t']} win {r['win']} "
        f"dd {r['max_dd_R']}R halves {r['exp_h1']}/{r['exp_h2']} stop {r['stop_pct_med']}%" for r in ok[:25]) or "ничего")
    base = [r for r in res if r["filt"] == "all" and r["uni"] == "top10"]
    note("post-crash — baseline (all, top-10)", "\n".join(
        f"−{r['x']}% {r['trig']} {r['exit']}: n{r['n']} ev{r['events']} exp {r['exp_R']}R t {r['t']} win {r['win']} dd {r['max_dd_R']}R "
        f"halves {r['exp_h1']}/{r['exp_h2']}" for r in sorted(base, key=lambda r: (r['x'], r['trig'], r['exit']))))
    near = [r for r in res if r["pass_lead_gate"] and not r["pass"]]
    note("post-crash — n≥30 & exp>0 but one half negative", "\n".join(
        f"−{r['x']}% {r['trig']} {r['filt']} {r['exit']} {r['uni']}: n{r['n']} exp {r['exp_R']}R halves {r['exp_h1']}/{r['exp_h2']}" for r in near[:20]) or "нет")
    for r in ok[:3]:
        note(f"post-crash — per coin {r['x']} {r['trig']} {r['filt']} {r['exit']} {r['uni']}", json.dumps(r["per_coin"]))
    json.dump({"res": res, "events": {str(k): v for k, v in ev_all.items()}}, open(outp, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
