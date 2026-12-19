"""Backlog 405 (19.12.2026): volatility-scaled time-series momentum (Moskowitz–Ooi–Pedersen), monthly rebalance, on BTC / ETH.
Idea from Kumar & Jenefer (zenodo 19671502): after the spot ETFs (11.01.2024) Sharpe 1.22 vs 0.82 before (p 0.58).
REFERENCE ONLY for the spot core (owner rule nospotsell_1123: spot is never sold) — nothing here goes to real money.

RULES — fixed in this file BEFORE the first run (19.12.2026 01:30 UTC), no tuning afterwards:
  data     : data.binance.vision SPOT BTCUSDT / ETHUSDT 1d klines, 2017-09 .. END (END = today − 2 d; current month from daily files)
  signal   : at the close of the last day of each calendar month M: R_L = close(M) / close(M − L months) − 1, L ∈ {1, 3, 6, 12}
  modes    : LS = +1 if R_L > 0 else −1 ; LF = +1 if R_L > 0 else 0 (long / flat — the only form compatible with a spot core)
  scaling  : w = mode × min(0.40 / σ, 2.0), σ = stdev of the last 60 daily log returns × √365 (known at the month-end close)
  returns  : daily strategy return = w × simple daily return of the coin (constant weight inside the month; short = perp proxy,
             funding NOT charged — stated as a limitation); cost 0.10 % × |w_new − w_old| at each month-end
  variants : 4 L × 2 modes = 8 per coin, 16 in all (reported always)
  bench    : BH = buy & hold (w = 1, no costs); BHV = always long, same vol scaling (separates timing from scaling)
  walk-fwd : test quarters start every 3 months from 2019-01-01; for each, pick among the 8 variants of that coin the one with the best
             Sharpe on the previous 6 months (daily returns, ties → longer L), hold it through the 3-month test; OOS = concatenated tests
  periods  : PRE = 2018-01-01 .. 2024-01-10, POST = 2024-01-11 .. END, L2Y = END − 730 d .. END (halves L2Y-A / L2Y-B by date)
  stats    : CAGR %, ann. vol, Sharpe (mean/sd × √365, rf 0), max drawdown; Sharpe difference vs BH by circular block bootstrap
             (blocks 20 d, 5 000 draws), one-sided p = share of draws with diff ≤ 0
  GATE     : PASS (reference flag for the spot core, DEMO note only) iff ALL:
             (a) BTC walk-forward OOS Sharpe over L2Y > BH Sharpe over L2Y and > 0, bootstrap p < 0.10
             (b) BTC walk-forward OOS return > 0 in BOTH L2Y halves
             (c) ETH walk-forward OOS Sharpe over L2Y > ETH BH Sharpe over L2Y
             Anything else = not passed. Also reported: the paper's claim (fixed LS L=12 BTC: Sharpe POST > PRE?) and the
             current signal of every variant at END.

Public files only, no keys, no trading. Nothing touches the real account.
usage: python scripts/research/tsmom405.py out.md out.json
"""
import json, math, os, random, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/ts405cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402

SPOT = "https://data.binance.vision/data/spot"
START = date(2017, 9, 1)
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
ETF = date(2024, 1, 11)
L2Y0 = END - timedelta(days=730)
LS_, MODES, TV, CAP, VOLN, COST = (1, 3, 6, 12), ("LS", "LF"), 0.40, 2.0, 60, 0.0010
random.seed(405)


def closes(sym):
    urls = [f"{SPOT}/monthly/klines/{sym}/1d/{sym}-1d-{y}-{m:02d}.zip" for y, m in M.months(START, END)]
    urls += [f"{SPOT}/daily/klines/{sym}/1d/{sym}-1d-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    C = {}
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            try:
                C[M.dkey(int(float(r[0])))] = float(r[4])
            except (ValueError, IndexError, TypeError):
                pass
    return dict(sorted((d, c) for d, c in C.items() if d <= END))


def month_ends(days):
    out = []
    for i, d in enumerate(days):
        if i + 1 == len(days) or days[i + 1].month != d.month:
            out.append(d)
    return out


def back_months(d, L, C):
    y, m = d.year, d.month - L
    while m <= 0:
        y, m = y - 1, m + 12
    # last available day of month (y, m)
    nd = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    for k in range(6):
        if nd - timedelta(days=k) in C:
            return C[nd - timedelta(days=k)]
    return None


def build(C):
    days = list(C)
    ret = {days[i]: C[days[i]] / C[days[i - 1]] - 1 for i in range(1, len(days))}
    lr = {d: math.log(1 + r) for d, r in ret.items()}
    me = month_ends(days)
    idx = {d: i for i, d in enumerate(days)}
    series = {}
    sig_now = {}
    for L in LS_:
        for mode in MODES + ("BHV",):
            if mode == "BHV" and L != 1:
                continue
            w_by_day, w_prev, cost_day = {}, 0.0, {}
            for k, d in enumerate(me):
                i = idx[d]
                if i < VOLN + 1:
                    continue
                win = [lr[days[j]] for j in range(i - VOLN + 1, i + 1)]
                mu = sum(win) / len(win)
                sd = math.sqrt(sum((x - mu) ** 2 for x in win) / (len(win) - 1)) * math.sqrt(365)
                scale = min(TV / sd, CAP) if sd > 0 else 0
                if mode == "BHV":
                    s = 1
                else:
                    b = back_months(d, L, C)
                    if b is None:
                        continue
                    R = C[d] / b - 1
                    s = (1 if R > 0 else -1) if mode == "LS" else (1 if R > 0 else 0)
                w = s * scale
                nxt = me[k + 1] if k + 1 < len(me) else days[-1]
                for j in range(i + 1, idx[nxt] + 1):
                    w_by_day[days[j]] = w
                if i + 1 < len(days):
                    cost_day[days[i + 1]] = COST * abs(w - w_prev)
                w_prev = w
                if d == me[-1] or k == len(me) - 1:
                    pass
            key = "BHV" if mode == "BHV" else f"{mode}{L}"
            series[key] = {d: w_by_day[d] * ret[d] - cost_day.get(d, 0) for d in w_by_day}
            sig_now[key] = round(w_prev, 2)
    series["BH"] = dict(ret)
    return series, sig_now


def stats(r, a, b):
    xs = [v for d, v in r.items() if a <= d <= b]
    if len(xs) < 30:
        return None
    eq, peak, mdd = 1.0, 1.0, 0.0
    for x in xs:
        eq *= 1 + x
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    mu = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (len(xs) - 1))
    yrs = len(xs) / 365
    return {"n": len(xs), "ret": round((eq - 1) * 100, 1), "cagr": round((eq ** (1 / yrs) - 1) * 100, 1) if eq > 0 else -100,
            "vol": round(sd * math.sqrt(365) * 100, 1), "sharpe": round(mu / sd * math.sqrt(365), 2) if sd else 0,
            "mdd": round(mdd * 100, 1)}


def sharpe(xs):
    if len(xs) < 2:
        return 0
    mu = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - mu) ** 2 for x in xs) / (len(xs) - 1))
    return mu / sd * math.sqrt(365) if sd else 0


def boot_p(a, b, block=20, draws=5000):
    """one-sided p that Sharpe(a) − Sharpe(b) ≤ 0, circular block bootstrap on paired days"""
    n = len(a)
    if n < 60:
        return None
    worse = 0
    for _ in range(draws):
        ia = []
        while len(ia) < n:
            s = random.randrange(n)
            ia += [(s + k) % n for k in range(block)]
        ia = ia[:n]
        if sharpe([a[i] for i in ia]) - sharpe([b[i] for i in ia]) <= 0:
            worse += 1
    return round(worse / draws, 3)


def add_months(d, k):
    y, m = d.year, d.month - 1 + k
    return date(y + m // 12, m % 12 + 1, 1)


def walk_forward(series):
    cands = [f"{m}{L}" for m in MODES for L in LS_]
    oos, picks = {}, []
    t0 = date(2019, 1, 1)
    while t0 <= END:
        f0, t1 = add_months(t0, -6), add_months(t0, 3)
        best, bk = None, None
        for c in cands:
            xs = [v for d, v in series[c].items() if f0 <= d < t0]
            if len(xs) < 150:
                continue
            s = sharpe(xs)
            L = int(c[2:])
            if best is None or (s, L) > (best, int(bk[2:])):
                best, bk = s, c
        if bk:
            picks.append({"test": str(t0), "pick": bk, "fit_sharpe": round(best, 2)})
            for d, v in series[bk].items():
                if t0 <= d < t1:
                    oos[d] = v
        t0 = t1
    return oos, picks


PER = {"ALL": (date(2018, 1, 1), None), "PRE": (date(2018, 1, 1), ETF - timedelta(days=1)), "POST": (ETF, None),
       "L2Y": (L2Y0, None), "L2Y-A": (L2Y0, L2Y0 + timedelta(days=364)), "L2Y-B": (L2Y0 + timedelta(days=365), None)}


def main(md, js):
    out = {"end": str(END), "variants": 16, "coins": {}}
    for sym in ("BTCUSDT", "ETHUSDT"):
        C = closes(sym)
        series, now = build(C)
        oos, picks = walk_forward(series)
        series["WF"] = oos
        tab = {}
        for k, r in series.items():
            tab[k] = {p: stats(r, a, b or END) for p, (a, b) in PER.items()}
        common = sorted(d for d in oos if d >= L2Y0 and d in series["BH"])
        p = boot_p([oos[d] for d in common], [series["BH"][d] for d in common])
        out["coins"][sym] = {"first": str(next(iter(C))), "last": str(list(C)[-1]), "last_close": list(C.values())[-1],
                             "table": tab, "wf_picks": picks, "wf_boot_p_L2Y": p, "signal_now": now}
    B, E = out["coins"]["BTCUSDT"], out["coins"]["ETHUSDT"]
    g = lambda c, k, p, f="sharpe": (c["table"][k][p] or {}).get(f)  # noqa: E731
    a = g(B, "WF", "L2Y") > g(B, "BH", "L2Y") and g(B, "WF", "L2Y") > 0 and (B["wf_boot_p_L2Y"] or 1) < 0.10
    bb = g(B, "WF", "L2Y-A", "ret") > 0 and g(B, "WF", "L2Y-B", "ret") > 0
    c = g(E, "WF", "L2Y") > g(E, "BH", "L2Y")
    out["gate"] = {"a": a, "b": bb, "c": c, "pass": a and bb and c}
    out["paper_claim"] = {"LS12_pre": g(B, "LS12", "PRE"), "LS12_post": g(B, "LS12", "POST")}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# Backlog 405 · TSMOM vol-scaled, monthly (data to {END})", "",
         f"GATE a={a} b={bb} c={c} → {'PASS' if out['gate']['pass'] else 'not passed'}; variants 16 + walk-forward", ""]
    for sym, X in out["coins"].items():
        L += [f"## {sym} ({X['first']}..{X['last']}, last {X['last_close']}) — boot p WF vs BH (L2Y) {X['wf_boot_p_L2Y']}", "",
              "| var | " + " | ".join(PER) + " |", "|---|" + "---|" * len(PER)]
        for k, row in X["table"].items():
            L.append(f"| {k} | " + " | ".join(
                (f"S {v['sharpe']} · {v['ret']}% · dd {v['mdd']}%" if v else "—") for v in row.values()) + " |")
        L += ["", "signal now (weight): " + ", ".join(f"{k} {v}" for k, v in X["signal_now"].items()),
              "WF picks (last 8): " + ", ".join(f"{p['test']}:{p['pick']}" for p in X["wf_picks"][-8:]), ""]
    open(md, "w").write("\n".join(L))
    print("\n".join(L))
    if os.environ.get("GITHUB_ACTIONS"):  # annotations: the session reads these (artifact downloads are blocked there)
        print(f"::notice title=ts405 gate::{out['gate']} paper LS12 pre/post {out['paper_claim']}")
        for sym, X in out["coins"].items():
            for k in ("BH", "BHV", "WF", "LF1", "LF3", "LF6", "LF12", "LS1", "LS3", "LS6", "LS12"):
                row = X["table"][k]
                txt = " ; ".join(f"{p} " + (f"S{v['sharpe']} {v['ret']}% dd{v['mdd']} cagr{v['cagr']}" if v else "-") for p, v in row.items())
                print(f"::notice title=ts405 {sym} {k}::{txt}")
            print(f"::notice title=ts405 {sym} now::boot p {X['wf_boot_p_L2Y']} ; first {X['first']} last {X['last']} {X['last_close']} ; "
                  + ", ".join(f"{k} {v}" for k, v in X["signal_now"].items())
                  + " ; picks " + ", ".join(f"{p['test']}:{p['pick']}" for p in X["wf_picks"][-10:]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
