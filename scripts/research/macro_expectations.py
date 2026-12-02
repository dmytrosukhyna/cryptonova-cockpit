"""Macro events × what the market expected (owner 03.12.2026 00:26). Research only — nothing here trades.

PRE-REGISTERED (committed before the first run; not changed after seeing results):
Events
  * FOMC decisions 2018-01 → now (scheduled meetings, 14:00 ET; the two emergency cuts of March 2020 are kept apart as «emergency»):
    dates 2018–2020 below (federalreserve.gov calendars), 2021+ from scripts/macro_events.json. The ACTION comes from FRED
    DFEDTARU (the upper target): the change from the day before to the day after → hike / hold / cut and its size.
  * The EXPECTATION: the fed funds futures front month (Yahoo ZQ=F) on the day before, with FRED DFF (the effective rate) as the
    rate before the meeting: implied post-meeting rate r1 = (avg − d/D·r0) / (1 − d/D), only when the meeting is in the first two
    thirds of its month (1 − d/D ≥ 1/3; later meetings are too noisy in the front month and get no futures expectation). Expected
    action = the implied change rounded to 25 bp. CME FedWatch history is not reachable (no public archive) — not used.
  * The TONE / SURPRISE (objective, market-implied): the 2-year Treasury yield change on the event day (FRED DGS2, close vs the
    previous close): > +5 bp hawkish, < −5 bp dovish, else in line. (The 30-minute 2y move is not available historically.)
  * CPI and NFP 2021-01 → now (scripts/macro_events.json, 08:30 ET). Analyst CONSENSUS is NOT reachable from a public archive here —
    the surprise is the same market-implied 2y-yield measure (hawkish / in line / dovish), and a naive «vs trend» proxy is shown
    alongside only as context (FRED CPILFESL m/m − its prior 6-month mean; PAYEMS change − its prior 3-month mean, in SD units).
Reactions (vs the price at the event time t = the last close before t)
  * BTC, ETH: Binance spot 1h (data.binance.vision), windows pre −72h, −24h, −4h (price(t)/price(t−w) − 1) and post +1h, +4h, +24h,
    +72h (price(t+w)/price(t) − 1).
  * ES=F, NQ=F, GC=F (gold), DX-Y.NYB (DXY): Yahoo daily (full history): pre 3 trading days (close d−1 / close d−4), event day (close
    d / close d−1), post 3 days (close d+3 / close d); plus Yahoo 1h for the last 730 days: +1h / +4h when the market is open.
  * A tradable variant (the classification is only known at the day's close): «after the close» = BTC from t_close (21:00 UTC of the
    event day) to +72h.
Splits: FOMC by action (hike / hold / cut), by tone (hawkish / in line / dovish), «as expected» (futures expectation = action) vs
  «action surprise» (they differ, where the futures expectation exists), by regime (the target's change over the previous 180 days:
  > 0 hiking, < 0 cutting, 0 hold — computed, not hand-labelled); CPI / NFP by tone; «buy the rumour, sell the news»: the post +72h
  return after a pre −72h drift > +2 % vs < −2 % and the correlation of pre −72h with post +72h.
Statistics: n, mean, median, hit rate (share > 0), t (mean / (sd / √n)); halves by date where n ≥ 16. A cell is ANECDOTAL when n < 12.
  The correction counts EVERY cell × window × asset evaluated (Bonferroni, two-sided 5 %): |t| ≥ the normal critical value for 0.05 /
  N_cells. «Edge» = passes the correction AND the same sign with |t| ≥ 1 in both halves. Only an edge is proposed as a paper desk.
Apply: the next FOMC (2026-12-09) — the front-month futures' implied change today, the current regime, its historical cell; the CPI /
  NFP releases in the next 14 days (scripts/macro_events.json).
Usage: macro_expectations.py OUT.json"""
from __future__ import annotations

import calendar
import csv
import datetime as dt
import io
import json
import math
import os
import statistics
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
H, DAY = 3_600_000, 86_400_000
UA = {"User-Agent": "Mozilla/5.0 (research)"}

FOMC_2018_2020 = ["2018-01-31", "2018-03-21", "2018-05-02", "2018-06-13", "2018-08-01", "2018-09-26", "2018-11-08", "2018-12-19",
                  "2019-01-30", "2019-03-20", "2019-05-01", "2019-06-19", "2019-07-31", "2019-09-18", "2019-10-30", "2019-12-11",
                  "2020-01-29", "2020-04-29", "2020-06-10", "2020-07-29", "2020-09-16", "2020-11-05", "2020-12-16"]
EMERGENCY = [("2020-03-03", "15:00"), ("2020-03-15", "21:00")]       # UTC: 10:00 ET (EST) and Sunday 17:00 EDT


def ms(d, hhmm="00:00"):
    return int(dt.datetime.strptime(d + " " + hhmm, "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


def day(t):
    return dt.datetime.utcfromtimestamp(t / 1000).strftime("%Y-%m-%d")


def et_to_utc(d, hhmm):
    """US Eastern → UTC (DST from the 2nd Sunday of March to the 1st Sunday of November)"""
    y, m, dd = map(int, d.split("-"))
    x = dt.date(y, m, dd)
    mar = dt.date(y, 3, 8 + (6 - dt.date(y, 3, 8).weekday()) % 7)
    nov = dt.date(y, 11, 1 + (6 - dt.date(y, 11, 1).weekday()) % 7)
    off = 4 if mar <= x < nov else 5
    h, mi = map(int, hhmm.split(":"))
    return ms(d) + (h + off) * H + mi * 60_000


def get(url, binary=False):
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                b = r.read()
                return b if binary else b.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            import time
            time.sleep(2 + 3 * k)
    return None


def fred(series):
    txt = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}")
    out = {}
    if not txt:
        return out
    for row in list(csv.reader(io.StringIO(txt)))[1:]:
        try:
            out[row[0]] = float(row[1])
        except (ValueError, IndexError):
            pass
    return out


def nyfed():
    """NY Fed: EFFR daily with the target range (targetRateFrom / To) — the FRED CSV does not answer from a runner"""
    out_t, out_e = {}, {}
    y0 = 2017
    while y0 <= dt.date.today().year:
        txt = get(f"https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate={y0}-01-01&endDate={y0}-12-31")
        try:
            for r in json.loads(txt or "{}").get("refRates") or []:
                d = r.get("effectiveDate")
                if r.get("targetRateTo") is not None:
                    out_t[d] = float(r["targetRateTo"])
                if r.get("percentRate") is not None:
                    out_e[d] = float(r["percentRate"])
        except ValueError:
            pass
        y0 += 1
    return out_t, out_e


def treasury_2y():
    """US Treasury daily par yield curve CSVs, the 2-year column"""
    out = {}
    for y in range(2017, dt.date.today().year + 1):
        txt = get(f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
                  f"?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        if not txt:
            continue
        rows = list(csv.reader(io.StringIO(txt)))
        if not rows:
            continue
        hd = rows[0]
        if "2 Yr" not in hd:
            continue
        i2 = hd.index("2 Yr")
        for r in rows[1:]:
            try:
                m, d, yy = r[0].split("/")
                out[f"{yy}-{int(m):02d}-{int(d):02d}"] = float(r[i2])
            except (ValueError, IndexError):
                pass
    return out


def bls(series):
    """BLS public API v1 (no key, ≤ 10 years a call): monthly values keyed YYYY-MM-01"""
    out = {}
    for a, b in ((2014, 2023), (2024, dt.date.today().year)):
        txt = get(f"https://api.bls.gov/publicAPI/v1/timeseries/data/{series}?startyear={a}&endyear={b}")
        try:
            for x in json.loads(txt or "{}")["Results"]["series"][0]["data"]:
                if x["period"].startswith("M") and x["period"] != "M13":
                    out[f"{x['year']}-{x['period'][1:]}-01"] = float(x["value"])
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    return out


def binance_1h(sym):
    import fetch_alt100 as FA
    out = {}
    y, m = 2017, 12
    today = dt.date.today()
    while (y, m) <= (today.year, today.month):
        mo = f"{y}-{m:02d}"
        s, b = FA.http(f"https://data.binance.vision/data/spot/monthly/klines/{sym}/1h/{sym}-1h-{mo}.zip", binary=True)
        rows = FA.read_zip_csv(b) if s == 200 else []
        if s != 200:                                   # the current month: daily files
            d = dt.date(y, m, 1)
            while d.month == m and d < today:
                s2, b2 = FA.http(f"https://data.binance.vision/data/spot/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip", binary=True)
                if s2 == 200:
                    rows += FA.read_zip_csv(b2)
                d += dt.timedelta(days=1)
        for x in rows:
            t = int(x[0])
            t = t // 1000 if t > 10 ** 14 else t
            out[t] = float(x[4])                        # close of the hour starting at t
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def px_before(series: dict, t: int):
    """the close of the last full hour ending at or before t (hour bars keyed by their open)"""
    k = (t // H) * H - H
    for _ in range(6):
        if k in series:
            return series[k]
        k -= H
    return None


def px_after(series: dict, t: int):
    k = -(-t // H) * H - H                               # the bar that closes at the first hour mark at or after t
    for _ in range(6):
        if k in series:
            return series[k]
        k += H
    return None


# ── events ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def events():
    ev = []
    for d in FOMC_2018_2020:
        ev.append({"type": "FOMC", "date": d, "t": et_to_utc(d, "14:00")})
    for d, hm in EMERGENCY:
        ev.append({"type": "FOMC", "date": d, "t": ms(d, hm), "emergency": True})
    E = json.load(open(os.path.join(HERE, "..", "macro_events.json")))["events"]
    now = dt.datetime.utcnow().timestamp() * 1000
    for e in E:
        if e.get("type") in ("FOMC", "CPI", "NFP") and e.get("utc"):
            t = int(dt.datetime.strptime(e["utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
            if t < now - 4 * H:
                ev.append({"type": e["type"], "date": e["date_et"], "t": t, "ref_month": e.get("ref_month")})
    return sorted(ev, key=lambda x: x["t"])


def nearest(d: dict, date: str, back: int):
    """the series value on `date` shifted by back days (negative = earlier), skipping missing days"""
    x = dt.date.fromisoformat(date) + dt.timedelta(days=back)
    for _ in range(7):
        v = d.get(x.isoformat())
        if v is not None:
            return v
        x += dt.timedelta(days=-1 if back <= 0 else 1)
    return None


def classify(ev, F):
    tgt, dff, dgs2, zq = F["DFEDTARU"], F["DFF"], F["DGS2"], F["ZQ"]
    for e in ev:
        d = e["date"]
        b0, a0 = nearest(dgs2, d, -1), nearest(dgs2, d, 0)
        e["d2y_bp"] = round((a0 - b0) * 100, 1) if a0 is not None and b0 is not None and nearest(dgs2, d, 0) != b0 else None
        if e["d2y_bp"] is not None:
            e["tone"] = "hawkish" if e["d2y_bp"] > 5 else "dovish" if e["d2y_bp"] < -5 else "inline"
        if e["type"] != "FOMC":
            continue
        before, after = nearest(tgt, d, -1), nearest(tgt, d, 1)
        if before is not None and after is not None:
            ch = round((after - before) * 100)
            e["change_bp"] = ch
            e["action"] = "hike" if ch > 0 else "cut" if ch < 0 else "hold"
        back180 = nearest(tgt, d, -181)
        if before is not None and back180 is not None:
            r = before - back180
            e["regime"] = "hiking" if r > 0 else "cutting" if r < 0 else "holding"
        y, m, dd = map(int, d.split("-"))
        D = calendar.monthrange(y, m)[1]
        frac = (dd - 1) / D
        dprev = (dt.date.fromisoformat(d) - dt.timedelta(days=1))
        zprev = nearest(zq, d, -1) if dprev.month == m else None       # the day before must trade the meeting's own month
        r0 = nearest(dff, d, -1)
        if zprev is not None and r0 is not None and 1 - frac >= 1 / 3 and not e.get("emergency"):
            avg = 100 - zprev
            r1 = (avg - frac * r0) / (1 - frac)
            exp_bp = round((r1 - r0) * 100)
            e["exp_bp"] = exp_bp
            e["expected"] = "hike" if exp_bp >= 13 else "cut" if exp_bp <= -13 else "hold"
            e["exp_vs_act"] = "as_expected" if e.get("action") == e["expected"] else "action_surprise"
    return ev


def naive_proxy(ev, F):
    core, pay = F["CPILFESL"], F["PAYEMS"]
    ck = sorted(core)
    pk = sorted(pay)
    cm = {ck[i]: core[ck[i]] / core[ck[i - 1]] - 1 for i in range(1, len(ck))}
    pm = {pk[i]: pay[pk[i]] - pay[pk[i - 1]] for i in range(1, len(pk))}
    zs = []
    for e in ev:
        if e["type"] not in ("CPI", "NFP") or not e.get("ref_month"):
            continue
        key = e["ref_month"] + "-01"
        S, n = (cm, 6) if e["type"] == "CPI" else (pm, 3)
        ks = sorted(S)
        if key not in S:
            continue
        i = ks.index(key)
        if i < n:
            continue
        prior = [S[k] for k in ks[i - n:i]]
        e["naive_dev"] = S[key] - sum(prior) / n
        zs.append((e["type"], e["naive_dev"]))
    for typ in ("CPI", "NFP"):
        v = [x for t, x in zs if t == typ]
        if len(v) > 5:
            sd = statistics.pstdev(v) or 1
            for e in ev:
                if e["type"] == typ and "naive_dev" in e:
                    e["naive_z"] = round(e["naive_dev"] / sd, 2)
    return ev


# ── reactions ────────────────────────────────────────────────────────────────────────────────────────────────────────────
PRE = {"pre72h": 72, "pre24h": 24, "pre4h": 4}
POST = {"post1h": 1, "post4h": 4, "post24h": 24, "post72h": 72}


def reactions(ev, C, D, Hh):
    for e in ev:
        t = e["t"]
        R = {}
        for a, s in C.items():
            p0 = px_before(s, t)
            if not p0:
                continue
            for k, h in PRE.items():
                p = px_before(s, t - h * H)
                if p:
                    R[f"{a}:{k}"] = p0 / p - 1
            for k, h in POST.items():
                p = px_after(s, t + h * H)
                if p:
                    R[f"{a}:{k}"] = p / p0 - 1
            tc = ms(day(t), "21:00")
            if tc > t:
                pc, p3 = px_before(s, tc + H), px_after(s, tc + 72 * H)
                if pc and p3:
                    R[f"{a}:after_close72h"] = p3 / pc - 1
        for a, s in D.items():
            ks = sorted(s)
            d = day(t)
            i = next((j for j, k in enumerate(ks) if k >= d), None)
            if i is None or i < 4 or i + 3 >= len(ks):
                continue
            if ks[i] != d:                              # the event day is not a trading day (a Sunday emergency): next day
                pass
            c = [s[ks[j]] for j in range(i - 4, i + 4)]
            R[f"{a}:pre3d"] = c[3] / c[0] - 1
            R[f"{a}:day0"] = c[4] / c[3] - 1
            R[f"{a}:post3d"] = c[7] / c[4] - 1
        for a, s in Hh.items():
            p0 = px_before(s, t)
            if not p0 or (t // H) * H - H not in s:
                continue
            for k, h in (("post1h", 1), ("post4h", 4)):
                p = s.get((t // H) * H - H + h * H)
                if p:
                    R[f"{a}:{k}"] = p / p0 - 1
        e["r"] = R
    return ev


# ── statistics ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def stat(xs):
    n = len(xs)
    if n < 2:
        return {"n": n}
    m = sum(xs) / n
    sd = statistics.stdev(xs)
    return {"n": n, "mean": round(m * 100, 3), "median": round(statistics.median(xs) * 100, 3), "hit": round(sum(1 for x in xs if x > 0) / n, 2),
            "t": round(m / (sd / math.sqrt(n)), 2) if sd > 0 else 0.0}


def zcrit(alpha):
    lo, hi = 0.0, 10.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if math.erfc(mid / math.sqrt(2)) > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def cells(ev):
    keys = sorted({k for e in ev for k in e["r"]})
    groups = []
    F = [e for e in ev if e["type"] == "FOMC" and not e.get("emergency")]
    for v in ("hike", "hold", "cut"):
        groups.append((f"FOMC action={v}", [e for e in F if e.get("action") == v]))
    for v in ("hawkish", "inline", "dovish"):
        groups.append((f"FOMC tone={v}", [e for e in F if e.get("tone") == v]))
    for v in ("as_expected", "action_surprise"):
        groups.append((f"FOMC {v}", [e for e in F if e.get("exp_vs_act") == v]))
    for v in ("hiking", "holding", "cutting"):
        groups.append((f"FOMC regime={v}", [e for e in F if e.get("regime") == v]))
    for v in ("hike", "hold", "cut"):
        for tn in ("hawkish", "inline", "dovish"):
            groups.append((f"FOMC {v}+{tn}", [e for e in F if e.get("action") == v and e.get("tone") == tn]))
    groups.append(("FOMC all", F))
    for typ in ("CPI", "NFP"):
        X = [e for e in ev if e["type"] == typ]
        groups.append((f"{typ} all", X))
        for v in ("hawkish", "inline", "dovish"):
            groups.append((f"{typ} tone={v}", [e for e in X if e.get("tone") == v]))
    out = []
    for name, g in groups:
        for k in keys:
            xs = [(e["t"], e["r"][k]) for e in g if k in e["r"]]
            if len(xs) < 2:
                continue
            s = stat([x for _, x in xs])
            h = len(xs) // 2
            if len(xs) >= 16:
                s["h1"], s["h2"] = stat([x for _, x in xs[:h]]), stat([x for _, x in xs[h:]])
            out.append({"cell": name, "k": k, **s})
    return out


def rumour(ev):
    res = {}
    for typ in ("FOMC", "CPI", "NFP"):
        for a in ("BTC", "ETH"):
            pairs = [(e["r"].get(f"{a}:pre72h"), e["r"].get(f"{a}:post72h")) for e in ev if e["type"] == typ]
            pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
            if len(pairs) < 10:
                continue
            xs, ys = zip(*pairs)
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            cov = sum((x - mx) * (y - my) for x, y in pairs)
            vx, vy = sum((x - mx) ** 2 for x in xs), sum((y - my) ** 2 for y in ys)
            res[f"{typ}:{a}"] = {"n": len(pairs), "corr": round(cov / math.sqrt(vx * vy), 2) if vx and vy else None,
                                 "after_up": stat([y for x, y in pairs if x > 0.02]), "after_down": stat([y for x, y in pairs if x < -0.02])}
    return res


def main(outp):
    import tradfi_common as TC
    F = {s: fred(s) for s in ("DFEDTARU", "DGS2")}
    tg, ef = nyfed()
    F["DFEDTARU"], F["DFF"] = (F["DFEDTARU"] or tg), ef
    if not F["DGS2"]:
        F["DGS2"] = treasury_2y()
    if not F["DGS2"]:                                  # fallback: the 2-year T-note future (Yahoo ZT=F), yield ≈ −Δprice / duration 1.9
        zt = TC.yahoo("ZT=F", "1d", period1=ms("2017-06-01") // 1000)
        acc, out = 0.0, {}
        for i, (t, o, h, l, c) in enumerate(zt):
            if i:
                acc += -(c / zt[i - 1][4] - 1) / 1.9 * 100
            out[day(t)] = acc                           # a cumulative yield index in % — only its day changes are used
        F["DGS2"], F["DGS2_src"] = out, "ZT=F"
    F["CPILFESL"], F["PAYEMS"] = bls("CUSR0000SA0L1E"), bls("CES0000000001")
    zq = TC.yahoo("ZQ=F", "1d", period1=ms("2017-06-01") // 1000)
    F["ZQ"] = {day(t): c for t, o, h, l, c in zq}
    print(f"::notice title=macro data::{', '.join(f'{k}:{len(v)}' for k, v in F.items() if isinstance(v, dict))}; 2y from "
          f"{F.get('DGS2_src', 'FRED/Treasury')}", flush=True)
    ev = naive_proxy(classify(events(), F), F)
    C = {"BTC": binance_1h("BTCUSDT"), "ETH": binance_1h("ETHUSDT")}
    D, Hh = {}, {}
    for a, sym in (("ES", "ES=F"), ("NQ", "NQ=F"), ("GOLD", "GC=F"), ("DXY", "DX-Y.NYB")):
        D[a] = {day(t): c for t, o, h, l, c in TC.yahoo(sym, "1d", period1=ms("2017-06-01") // 1000)}
        Hh[a] = {t: c for t, o, h, l, c in TC.yahoo(sym, "1h", "730d")}
    print("::notice title=macro prices::" + ", ".join(f"{a}:{len(s)}h" for a, s in C.items()) + " | "
          + ", ".join(f"{a}:{len(s)}d/{len(Hh[a])}h" for a, s in D.items()), flush=True)
    ev = reactions(ev, C, D, Hh)
    cs = cells(ev)
    N = len(cs)
    zc = zcrit(0.05 / max(1, N))
    for c in cs:
        c["anecdotal"] = c["n"] < 12
        c["passes"] = (not c["anecdotal"]) and abs(c.get("t", 0)) >= zc
        c["edge"] = c["passes"] and "h1" in c and all(
            abs((c[h].get("t") or 0)) >= 1 and (c[h].get("mean") or 0) * (c.get("mean") or 0) > 0 for h in ("h1", "h2"))
    # apply: the next FOMC and the CPI / NFP in the next 14 days
    nxt = {}
    E = json.load(open(os.path.join(HERE, "..", "macro_events.json")))["events"]
    now = dt.datetime.utcnow().timestamp() * 1000
    up = [e for e in E if e.get("utc") and e["type"] in ("FOMC", "CPI", "NFP")
          and now < dt.datetime.strptime(e["utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc).timestamp() * 1000 < now + 14 * DAY]
    nxt["upcoming"] = [f"{e['type']} {e['utc']}" for e in up]
    fo = next((e for e in up if e["type"] == "FOMC"), None)
    if fo:
        d = fo["date_et"]
        y, m, dd = map(int, d.split("-"))
        Dm = calendar.monthrange(y, m)[1]
        frac = (dd - 1) / Dm
        zk = sorted(F["ZQ"])[-1] if F["ZQ"] else None
        r0 = F["DFF"][sorted(F["DFF"])[-1]] if F["DFF"] else None
        if zk and r0 is not None and 1 - frac >= 1 / 3:
            r1 = (100 - F["ZQ"][zk] - frac * r0) / (1 - frac)
            nxt["fomc"] = {"date": d, "zq_date": zk, "zq": F["ZQ"][zk], "effr": r0, "implied_change_bp": round((r1 - r0) * 100, 1),
                           "p_cut25_linear": round(min(1, max(0, -(r1 - r0) / 0.25)), 2)}
        tg = F["DFEDTARU"]
        if tg:
            last = sorted(tg)[-1]
            b180 = nearest(tg, last, -180)
            nxt["regime"] = "hiking" if tg[last] - (b180 or tg[last]) > 0 else "cutting" if tg[last] - (b180 or tg[last]) < 0 else "holding"
            nxt["target_upper"] = tg[last]
    json.dump({"events": ev, "cells": cs, "n_cells": N, "z_crit": round(zc, 2), "rumour": rumour(ev), "next": nxt}, open(outp, "w"),
              default=float)
    print(f"::notice title=macro summary::events {len(ev)} (FOMC {sum(1 for e in ev if e['type'] == 'FOMC')}, CPI "
          f"{sum(1 for e in ev if e['type'] == 'CPI')}, NFP {sum(1 for e in ev if e['type'] == 'NFP')}); cells {N}; Bonferroni |t| ≥ {zc:.2f}; "
          f"pass {sum(1 for c in cs if c['passes'])}; edge (both halves) {sum(1 for c in cs if c['edge'])}", flush=True)


def report(path, part):
    """annotations from the result JSON (≤ 10 per step): part 1 = FOMC events table; 2 = the cells; 3 = rumour / next / edges"""
    d = json.load(open(path))
    ev = d["events"]
    out = []
    if part == 1:
        F = [e for e in ev if e["type"] == "FOMC"]
        rows = [f"{e['date']} {e.get('action', '?')}{e.get('change_bp', '')} exp:{e.get('expected', '–')}({e.get('exp_bp', '–')}) "
                f"2y:{e.get('d2y_bp')} {e.get('tone', '')} reg:{e.get('regime', '')}{' EMERG' if e.get('emergency') else ''} "
                f"BTC24h:{e['r'].get('BTC:post24h', 0) * 100:+.1f} ES0:{e['r'].get('ES:day0', 0) * 100:+.1f}" for e in F]
        txt = "%0A".join(rows)
        for j in range(0, len(txt), 3900):
            out.append((f"macro FOMC events {j // 3900 + 1}", txt[j:j + 3900]))
        X = [e for e in ev if e["type"] in ("CPI", "NFP")]
        rows = [f"{e['type']} {e['date']} 2y:{e.get('d2y_bp')} {e.get('tone', '')} naive_z:{e.get('naive_z', '–')} "
                f"BTC24h:{e['r'].get('BTC:post24h', 0) * 100:+.1f}" for e in X]
        txt = "%0A".join(rows)
        for j in range(0, min(len(txt), 3 * 3900), 3900):
            out.append((f"macro CPI/NFP events {j // 3900 + 1}", txt[j:j + 3900]))
    elif part == 2:
        cs = [c for c in d["cells"] if not c["anecdotal"]]
        cs.sort(key=lambda c: -abs(c.get("t") or 0))
        rows = [f"{c['cell']} {c['k']} n{c['n']} mean {c.get('mean')}% med {c.get('median')}% hit {c.get('hit')} t {c.get('t')}"
                + (f" | H1 {c['h1'].get('mean')}%/t{c['h1'].get('t')} H2 {c['h2'].get('mean')}%/t{c['h2'].get('t')}" if "h1" in c else "")
                + (" PASS" if c["passes"] else "") + (" EDGE" if c["edge"] else "") for c in cs[:120]]
        txt = "%0A".join(rows)
        out.append(("macro cells header", f"cells {d['n_cells']} (all counted), Bonferroni |t| ≥ {d['z_crit']}; the 120 strongest non-anecdotal (n ≥ 12) by |t|"))
        for j in range(0, min(len(txt), 8 * 3900), 3900):
            out.append((f"macro cells {j // 3900 + 1}", txt[j:j + 3900]))
    else:
        out.append(("macro rumour", json.dumps(d["rumour"], ensure_ascii=False)[:3900]))
        out.append(("macro next", json.dumps(d["next"], ensure_ascii=False)[:3900]))
        ed = [c for c in d["cells"] if c["edge"]]
        out.append(("macro edges", json.dumps(ed, ensure_ascii=False)[:3900] if ed else "no cell passes the correction with the same sign in both halves"))
        keyc = [c for c in d["cells"] if c["cell"] in ("FOMC action=cut", "FOMC action=hold", "FOMC cut+inline", "FOMC cut+dovish",
                                                       "FOMC cut+hawkish", "FOMC regime=cutting", "FOMC tone=hawkish", "FOMC tone=dovish",
                                                       "FOMC as_expected", "FOMC action_surprise")
                and c["k"] in ("BTC:pre72h", "BTC:post24h", "BTC:post72h", "BTC:after_close72h", "ES:day0", "ES:post3d", "NQ:post3d", "GOLD:post3d", "DXY:post3d")]
        rows = [f"{c['cell']} {c['k']} n{c['n']} mean {c.get('mean')}% med {c.get('median')}% hit {c.get('hit')} t {c.get('t')}"
                + (" (anecdotal)" if c["anecdotal"] else "") for c in keyc]
        txt = "%0A".join(rows)
        for j in range(0, min(len(txt), 4 * 3900), 3900):
            out.append((f"macro key cells {j // 3900 + 1}", txt[j:j + 3900]))
    if part == 4:                                       # the cells the next FOMC falls into (an expected hike, the hiking regime)
        sel = [c for c in d["cells"] if c["cell"] in ("FOMC action=hike", "FOMC regime=hiking", "FOMC hike+inline", "FOMC hike+hawkish",
                                                      "FOMC hike+dovish", "NFP all", "CPI all")
               and c["k"].split(":")[0] in ("BTC", "ETH", "ES", "NQ", "GOLD", "DXY")]
        rows = [f"{c['cell']} {c['k']} n{c['n']} mean {c.get('mean')}% med {c.get('median')}% hit {c.get('hit')} t {c.get('t')}"
                + (" (anecdotal)" if c["anecdotal"] else "") + (f" | H1 {c['h1'].get('mean')} H2 {c['h2'].get('mean')}" if "h1" in c else "")
                for c in sel]
        txt = "%0A".join(rows)
        for j in range(0, min(len(txt), 10 * 3900), 3900):
            out.append((f"macro next-cells {j // 3900 + 1}", txt[j:j + 3900]))
    for title, msg in out[:10]:
        print(f"::notice title={title}::{msg}", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report(sys.argv[2], int(sys.argv[3]))
    else:
        main(sys.argv[1])
