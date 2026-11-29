"""Weekend gap, Monday's first candle, Friday close position — gold, S&P, Nasdaq and BTC / ETH / SOL (owner 29.11.2026 21:45: «у
трейдера на золоте — закрытие пятницы и первая свеча понедельника»). RESEARCH ONLY.

PRE-REGISTERED 29.11.2026 ~20:10 UTC, before any run:
Data: Yahoo hourly GC=F (gold), ES=F (S&P 500), NQ=F (Nasdaq 100), the last 730 days (the most Yahoo serves intraday); daily since
  2000 for the long check; BTC / ETH / SOL hourly from lab-data-core18 (2022-11 → 2026-11). Clock = CME Chicago time: Friday close =
  the last bar before Friday 16:00 CT (crypto: the price at 16:00 CT), the Monday session = Sunday 17:00 CT → Monday 16:00 CT,
  its open O = the first bar at / after Sunday 17:00 CT. Halves: the middle of each asset's weeks.
T1 gap: g = O / Friday close − 1. Buckets: indices / gold g ≥ +0.25 %, ≥ +0.5 %, ≤ −0.25 %, ≤ −0.5 %; crypto ±1 %, ±2 %. Reported:
  the fill share (a bar back through the Friday close within the Monday session) and the continuation O → Monday close vs all other
  weeks (Welch t) — the test.
T2 first candle (Globex / MT5 Monday open): the sign of the first 1h and of the first 4h → the rest of the Monday session and the rest
  of the week (to Friday 16:00 CT) — test: the mean of sign × return vs 0; and the first-4h breakout (the first break of its high →
  long from that level, of its low → short, to the Monday close).
T3 Friday close position in that week's range (Sunday open → Friday close): ≥ 0.8 → Monday (Friday close → Monday close), ≤ 0.2 →
  the same, vs the other weeks.
Daily long check (2000 →, GC=F / ES=F / NQ=F): T1 with daily bars (Monday open vs Friday close, continuation Monday open → close) and
  T3 with daily bars.
COUNT: intraday 6 assets × (4 + 5 + 2) = 66 + daily 3 × (4 + 2) = 18 → 84 tests → Bonferroni two-sided |t| ≥ 3.24.
PASS: |t| ≥ 3.24, n ≥ 20 in each half, the same sign in both halves.
Usage: tradfi_weekend.py core18.npz OUT.json"""
import datetime as dt, json, math, statistics as st, sys
from zoneinfo import ZoneInfo
import numpy as np
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from tradfi_common import yahoo  # noqa: E402

CT = ZoneInfo("America/Chicago")
H = 3_600_000
Z = 3.24


def ms(d):
    return int(d.timestamp() * 1000)


def tstat(xs):
    if len(xs) < 3 or not st.stdev(xs):
        return None
    return round(st.mean(xs) / (st.stdev(xs) / math.sqrt(len(xs))), 2)


def welch(a, b):
    if len(a) < 3 or len(b) < 3:
        return None
    v = st.variance(a) / len(a) + st.variance(b) / len(b)
    return round((st.mean(a) - st.mean(b)) / math.sqrt(v), 2) if v else None


def weeks_of(bars, crypto=False):
    """bars [(t, o, h, l, c)] hourly → per week dict"""
    T = np.array([b[0] for b in bars], dtype=np.int64)
    out = []
    if not len(T):
        return out
    d = dt.datetime.fromtimestamp(T[0] / 1000, CT).date()
    while d.weekday() != 6:
        d += dt.timedelta(days=1)
    while True:
        so = ms(dt.datetime(d.year, d.month, d.day, 17, tzinfo=CT))
        if so > T[-1]:
            break
        fri = d - dt.timedelta(days=2)
        fc_t = ms(dt.datetime(fri.year, fri.month, fri.day, 16, tzinfo=CT))
        mon = d + dt.timedelta(days=1)
        mc_t = ms(dt.datetime(mon.year, mon.month, mon.day, 16, tzinfo=CT))
        nf = d + dt.timedelta(days=5)
        wc_t = ms(dt.datetime(nf.year, nf.month, nf.day, 16, tzinfo=CT))
        pw = d - dt.timedelta(days=7)
        pso = ms(dt.datetime(pw.year, pw.month, pw.day, 17, tzinfo=CT))
        i_f = int(np.searchsorted(T, fc_t)) - 1              # the last bar starting before Friday 16:00 CT
        i_o = int(np.searchsorted(T, so))                    # the first bar at / after the Sunday open
        i_m = int(np.searchsorted(T, mc_t)) - 1
        i_w = int(np.searchsorted(T, wc_t)) - 1
        i_p = int(np.searchsorted(T, pso))
        d += dt.timedelta(days=7)
        if i_f < 0 or i_o >= len(T) or i_m <= i_o + 4 or i_w <= i_m or T[i_o] - so > 3 * H or fc_t - T[i_f] > 3 * H:
            continue
        fclose = bars[i_f][4] if not crypto else bars[i_f + 1][1] if i_f + 1 < len(bars) else bars[i_f][4]
        O = bars[i_o][1]
        seg = bars[i_o:i_m + 1]
        g = O / fclose - 1
        fill = any(b[3] <= fclose for b in seg) if g > 0 else any(b[2] >= fclose for b in seg)
        h1, h4 = bars[i_o][4], bars[min(i_m, i_o + 3)][4]
        hi4, lo4 = max(b[2] for b in bars[i_o:i_o + 4]), min(b[3] for b in bars[i_o:i_o + 4])
        bo = None
        for b in bars[i_o + 4:i_m + 1]:
            if b[2] > hi4:
                bo = (bars[i_m][4] / hi4 - 1) * 100; break
            if b[3] < lo4:
                bo = -(bars[i_m][4] / lo4 - 1) * 100; break
        wk = bars[i_p:i_f + 1]
        pos = None
        if wk:
            hh, ll = max(b[2] for b in wk), min(b[3] for b in wk)
            pos = (fclose - ll) / (hh - ll) if hh > ll else None
        Mc, Wc = bars[i_m][4], bars[i_w][4]
        out.append({"t": so, "g": g * 100, "fill": fill, "cont": (Mc / O - 1) * 100, "mon_from_fri": (Mc / fclose - 1) * 100,
                    "s1": 1 if h1 > O else -1, "r1_day": (Mc / h1 - 1) * 100, "r1_week": (Wc / h1 - 1) * 100,
                    "s4": 1 if h4 > O else -1, "r4_day": (Mc / h4 - 1) * 100, "r4_week": (Wc / h4 - 1) * 100, "bo": bo, "pos": pos})
    return out


def tests_for(W, crypto, daily=False):
    res = {}
    if not W:
        return res
    mid = W[len(W) // 2]["t"]
    th = (1.0, 2.0) if crypto else (0.25, 0.5)

    def row(ins, out_, key, vs_zero=False):
        a = [x[key] if not callable(key) else key(x) for x in ins]
        b = [x[key] if not callable(key) else key(x) for x in out_] if out_ is not None else None
        r = {"n": len(a), "mean": round(st.mean(a), 3) if a else None, "t": (tstat(a) if vs_zero else welch(a, b))}
        if b is not None:
            r["others"] = round(st.mean(b), 3) if b else None
        hs = []
        for f in (lambda x: x["t"] < mid, lambda x: x["t"] >= mid):
            aa = [x[key] if not callable(key) else key(x) for x in ins if f(x)]
            bb = [x[key] if not callable(key) else key(x) for x in (out_ or []) if f(x)]
            hs.append({"n": len(aa), "mean": round(st.mean(aa), 3) if aa else None, "others": round(st.mean(bb), 3) if bb else None})
        r["h1"], r["h2"] = hs
        d1 = (hs[0]["mean"] or 0) - (hs[0]["others"] or 0 if not vs_zero else 0)
        d2 = (hs[1]["mean"] or 0) - (hs[1]["others"] or 0 if not vs_zero else 0)
        r["passes"] = bool(hs[0]["n"] >= 20 and hs[1]["n"] >= 20 and d1 * d2 > 0 and abs(r["t"] or 0) >= Z)
        return r
    for nm, f in ((f"gap>=+{th[0]}", lambda x: x["g"] >= th[0]), (f"gap>=+{th[1]}", lambda x: x["g"] >= th[1]),
                  (f"gap<=-{th[0]}", lambda x: x["g"] <= -th[0]), (f"gap<=-{th[1]}", lambda x: x["g"] <= -th[1])):
        ins = [x for x in W if f(x)]
        r = row(ins, [x for x in W if not f(x)], "cont")
        r["fill_share"] = round(sum(x["fill"] for x in ins) / len(ins), 2) if ins else None
        res["T1 " + nm] = r
    if not daily:
        for nm, key in (("1h→day", lambda x: x["s1"] * x["r1_day"]), ("1h→week", lambda x: x["s1"] * x["r1_week"]),
                        ("4h→day", lambda x: x["s4"] * x["r4_day"]), ("4h→week", lambda x: x["s4"] * x["r4_week"])):
            res["T2 " + nm] = row(W, None, key, vs_zero=True)
        res["T2 4h breakout"] = row([x for x in W if x["bo"] is not None], None, "bo", vs_zero=True)
    for nm, f in (("fri>=0.8", lambda x: x["pos"] is not None and x["pos"] >= 0.8), ("fri<=0.2", lambda x: x["pos"] is not None and x["pos"] <= 0.2)):
        res["T3 " + nm] = row([x for x in W if f(x)], [x for x in W if not f(x) and x["pos"] is not None], "mon_from_fri")
    return res


def weeks_daily(bars):
    """daily [(t, o, h, l, c)] → T1 / T3 rows with daily bars (Friday close → Monday open / close)"""
    out = []
    for i in range(5, len(bars)):
        d = dt.datetime.fromtimestamp(bars[i][0] / 1000, dt.timezone.utc)
        dp = dt.datetime.fromtimestamp(bars[i - 1][0] / 1000, dt.timezone.utc)
        if d.weekday() != 0 or dp.weekday() != 4:
            continue
        fc, O, Mc = bars[i - 1][4], bars[i][1], bars[i][4]
        wk = bars[max(0, i - 5):i]
        hh, ll = max(b[2] for b in wk), min(b[3] for b in wk)
        g = O / fc - 1
        out.append({"t": bars[i][0], "g": g * 100, "fill": (bars[i][3] <= fc) if g > 0 else (bars[i][2] >= fc), "cont": (Mc / O - 1) * 100,
                    "mon_from_fri": (Mc / fc - 1) * 100, "pos": (fc - ll) / (hh - ll) if hh > ll else None})
    return out


def main(npz, outp):
    res = {"z": Z, "source": "Yahoo Finance chart API (hourly 730 days, daily since 2000); crypto: lab-data-core18", "assets": {}}
    for sym, nm in (("GC=F", "gold"), ("ES=F", "sp500"), ("NQ=F", "nasdaq100")):
        b = yahoo(sym, "1h", "730d")
        W = weeks_of(b)
        res["assets"][nm] = {"bars": len(b), "weeks": len(W), "tests": tests_for(W, False)}
        bd = yahoo(sym, "1d", period1=946684800)
        res["assets"][nm + "_daily"] = {"bars": len(bd), "tests": tests_for(weeks_daily(bd), False, daily=True)}
    d = np.load(npz)
    T = d["times"].astype(np.int64)
    syms = [str(s) for s in d["syms"]]
    for c in ("BTC", "ETH", "SOL"):
        k = syms.index(c)
        o, h, l, cl = (d[x][k].astype(float) for x in ("open", "high", "low", "close"))
        rows = {}
        for i in range(len(T)):
            if not np.isfinite(cl[i]) or cl[i] <= 0:
                continue
            b = int(T[i] - T[i] % H)
            r = rows.get(b)
            if r is None:
                rows[b] = [b, o[i], h[i], l[i], cl[i]]
            else:
                r[2] = max(r[2], h[i]); r[3] = min(r[3], l[i]); r[4] = cl[i]
        bars = [tuple(rows[x]) for x in sorted(rows)]
        W = weeks_of(bars, crypto=True)
        res["assets"][c] = {"bars": len(bars), "weeks": len(W), "tests": tests_for(W, True)}
    n = sum(len(a["tests"]) for a in res["assets"].values())
    res["n_tests"] = n
    res["passed"] = [f"{a}|{k}" for a, A in res["assets"].items() for k, r in A["tests"].items() if r["passes"]]
    json.dump(res, open(outp, "w"), indent=1)
    sh = lambda r: [r["n"], r["mean"], r.get("others"), r["t"], [r["h1"]["n"], r["h1"]["mean"], r["h1"]["others"]], [r["h2"]["n"], r["h2"]["mean"], r["h2"]["others"]], r.get("fill_share"), r["passes"]]  # noqa: E731
    for a, A in res["assets"].items():
        print(f"::notice title=tw {a} (bars {A['bars']}, weeks {A.get('weeks')}; n, mean %, others, t, h1, h2, fill, pass)::" +
              json.dumps({k: sh(r) for k, r in A["tests"].items()})[:4000])
    print("::notice title=tw pass::" + json.dumps({"tests": n, "z": Z, "passed": res["passed"]}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
