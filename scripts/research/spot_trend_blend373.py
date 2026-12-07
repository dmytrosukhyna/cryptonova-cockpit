"""Researcher deep study 07.12.2026 09:30 Kyiv — backlog item 373.

Question (spot core BTC/ETH/SOL, owner rule: no spot sells except exchange stops): does a blend «50 % hold + 50 % EMA trend
(walk-forward chosen windows, Mroziewicz & Slepaczuk, arXiv 2602.10785)» give a smaller drawdown than simply holding with an
exchange-style stop −7 % / −10 %? Informational only — any sell rule on real spot needs the owner's explicit yes.

RULES — fixed in this file BEFORE the first run (07.12.2026 07:35 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT / SOLUSDT (perp closes as a spot proxy),
            2024-01-01 .. today-2 d (warm-up for 200-day EMAs); evaluation 2024-12-01 .. end;
            halves A = before 2025-12-01, B = after
  costs   : 0.05 % per side on traded notional (0.10 % round trip); funding ignored (spot)
  timing  : a signal on the close of hour t sets the position for hour t+1 (no look-ahead)
  H       : hold 100 %
  S7/S10  : hold; trailing stop X % below the running peak close since (re)entry; exit when the hour's low <= stop,
            at the stop price (at the hour's close if the whole bar is below the stop: gap);
            re-entry at the first hourly close >= the exit price («re-buy when the price is back where we sold»)
  E_fix   : long (100 %) when EMA(20 d) > EMA(50 d) of hourly closes (480 / 1200 h spans), else flat
  E_wf    : grid of (fast, slow) in days {(10,30), (20,50), (30,100), (50,200)}; at every quarter start (Dec/Mar/Jun/Sep, from
            2024-12-01) pick the pair with the best Sharpe of hourly net returns over the previous 6 months; use it 3 months
  B_fix / B_wf : weight 0.5 + 0.5 * signal of E_fix / E_wf (half always held, half switched; continuous constant mix)
  metrics : total return %, max drawdown % (hourly equity), worst 30-day return %, switches, time in market %
  GATE    : BTC — B_wf max drawdown smaller than BOTH S7 and S10 by >= 5 p.p. in BOTH halves, AND B_wf total return >= the
            lower of S7/S10 in both halves; ETH — the drawdown part holds in both halves too. Otherwise: no evidence that
            the blend protects better than a stop.
  description: B_fix vs B_wf (does walk-forward add anything), H for reference.

usage: python scripts/research/spot_trend_blend373.py docs/research/spot_trend_blend373.md docs/research/spot_trend_blend373.json
"""
import json, math, os, sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # rows / pool / months / days (public files only)

BASE = "https://data.binance.vision/data/futures/um"
H = 3600 * 1000
START = date(2024, 1, 1)
EVAL0 = datetime(2024, 12, 1, tzinfo=timezone.utc)
SPLIT = datetime(2025, 12, 1, tzinfo=timezone.utc)
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
SIDE = 0.0005
GRID = [(10, 30), (20, 50), (30, 100), (50, 200)]
SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]


def load(sym):
    K = {}
    urls = [f"{BASE}/monthly/klines/{sym}/1h/{sym}-1h-{y}-{m:02d}.zip" for y, m in M.months(START, END)]
    urls += [f"{BASE}/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            try:
                t = int(r[0])
            except (ValueError, TypeError):
                continue
            t = t // 1000 if t > 10**14 else t
            K[t] = (float(r[2]), float(r[3]), float(r[4]))
    ts = sorted(K)
    return ts, [K[t] for t in ts]


def ema(c, span):
    a = 2 / (span + 1)
    out, e = [], c[0]
    for x in c:
        e = a * x + (1 - a) * e
        out.append(e)
    return out


def quarter_starts(ts):
    q, d = [], date(2024, 12, 1)
    while d <= END:
        q.append(int(datetime(d.year, d.month, 1, tzinfo=timezone.utc).timestamp() * 1000))
        m = d.month + 3
        d = date(d.year + (m - 1) // 12, (m - 1) % 12 + 1, 1)
    return q


def run_weights(ts, bars, w):
    """w[i] = weight held during hour i+1 (decided on close i). returns hourly net returns r[i] for i>=1."""
    c = [b[2] for b in bars]
    r = [0.0]
    for i in range(1, len(c)):
        prev_w = w[i - 2] if i >= 2 else 0.0
        cur_w = w[i - 1]
        r.append(cur_w * (c[i] / c[i - 1] - 1) - SIDE * abs(cur_w - prev_w))
    return r


def stop_returns(ts, bars, X):
    c = [b[2] for b in bars]
    r, inpos, peak, exitpx, sw = [0.0], True, c[0], None, 0
    inm = []
    for i in range(1, len(c)):
        hi, lo, cl = bars[i]
        if inpos:
            stop = peak * (1 - X)
            if lo <= stop:
                px = stop if hi >= stop else cl
                r.append(px / c[i - 1] - 1 - SIDE)
                inpos, exitpx, sw = False, px, sw + 1
                inm.append(1)
                continue
            r.append(cl / c[i - 1] - 1)
            peak = max(peak, cl)
            inm.append(1)
        else:
            r.append(0.0)
            inm.append(0)
            if cl >= exitpx:
                inpos, peak, sw = True, cl, sw + 1
                r[-1] -= SIDE
    return r, sw, inm


def signals(c, f, s):
    ef, es = ema(c, f * 24), ema(c, s * 24)
    return [1.0 if a > b else 0.0 for a, b in zip(ef, es)]


def sharpe(v):
    if len(v) < 50:
        return -9
    m = sum(v) / len(v)
    sd = math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1)) or 1e-12
    return m / sd


def metrics(ts, r, lo_t, hi_t, w=None):
    eq, peak, mdd, curve = 1.0, 1.0, 0.0, []
    for t, x in zip(ts, r):
        if t <= lo_t or t > hi_t:
            continue
        eq *= 1 + x
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
        curve.append(eq)
    w30 = 0.0
    for i in range(720, len(curve)):
        w30 = min(w30, curve[i] / curve[i - 720] - 1)
    out = {"ret": round((eq - 1) * 100, 1), "mdd": round(mdd * 100, 1), "worst30": round(w30 * 100, 1)}
    if w is not None:
        sel = [x for t, x in zip(ts, w) if lo_t < t <= hi_t]
        out["in_mkt"] = round(sum(sel) / max(1, len(sel)) * 100)
        out["switches"] = sum(1 for a, b in zip(sel, sel[1:]) if a != b)
    return out


def study(sym):
    ts, bars = load(sym)
    c = [b[2] for b in bars]
    e0, sp = int(EVAL0.timestamp() * 1000), int(SPLIT.timestamp() * 1000)
    end = ts[-1]
    sig = {p: signals(c, *p) for p in GRID}
    res, wts = {}, {}
    res_r = {"H": [0.0] + [c[i] / c[i - 1] - 1 for i in range(1, len(c))]}
    wts["H"] = [1.0] * len(c)
    for X in (0.07, 0.10):
        # stops start fresh at EVAL0 so the trailing peak is not taken from the warm-up
        i0 = ts.index(min(t for t in ts if t >= e0)) - 1
        r2, sw2, inm2 = stop_returns(ts[i0:], bars[i0:], X)
        res_r[f"S{int(X*100)}"] = [0.0] * i0 + r2
        wts[f"S{int(X*100)}"] = [1.0] * i0 + [1] + inm2
    wts["E_fix"] = sig[(20, 50)]
    # walk-forward
    qs = quarter_starts(ts)
    chosen, wf = [], [0.0] * len(c)
    for k, q in enumerate(qs):
        q_end = qs[k + 1] if k + 1 < len(qs) else end + 1
        fit0 = q - 183 * 24 * H
        best, bs = None, -1e9
        for p in GRID:
            rr = run_weights(ts, bars, sig[p])
            v = [x for t, x in zip(ts, rr) if fit0 < t <= q]
            s = sharpe(v)
            if s > bs:
                best, bs = p, s
        chosen.append({"from": datetime.fromtimestamp(q / 1000, timezone.utc).strftime("%Y-%m-%d"), "pair_days": best, "fit_sharpe_h": round(bs, 4)})
        for i, t in enumerate(ts):
            if q <= t < q_end:
                wf[i] = sig[best][i]
    for i, t in enumerate(ts):
        if t < qs[0]:
            wf[i] = sig[(20, 50)][i]
    wts["E_wf"] = wf
    wts["B_fix"] = [0.5 + 0.5 * x for x in wts["E_fix"]]
    wts["B_wf"] = [0.5 + 0.5 * x for x in wf]
    for k in ("E_fix", "E_wf", "B_fix", "B_wf"):
        res_r[k] = run_weights(ts, bars, wts[k])
    for k, r in res_r.items():
        res[k] = {"all": metrics(ts, r, e0, end, wts[k]), "A": metrics(ts, r, e0, sp, wts[k]), "B": metrics(ts, r, sp, end, wts[k])}
    return {"rows": res, "wf_chosen": chosen, "bars": len(ts), "first": ts[0], "last": end}


def gate(R):
    b = R["BTCUSDT"]["rows"]
    e = R["ETHUSDT"]["rows"]
    detail, ok = [], True
    for h in ("A", "B"):
        dd_b = b["B_wf"][h]["mdd"]
        # drawdowns are negative numbers: «smaller by >= 5 p.p.» means mdd(B_wf) >= mdd(S) + 5
        better_both = dd_b >= b["S7"][h]["mdd"] + 5 and dd_b >= b["S10"][h]["mdd"] + 5
        ret_ok = b["B_wf"][h]["ret"] >= min(b["S7"][h]["ret"], b["S10"][h]["ret"])
        eth_ok = e["B_wf"][h]["mdd"] >= e["S7"][h]["mdd"] + 5 and e["B_wf"][h]["mdd"] >= e["S10"][h]["mdd"] + 5
        detail.append({"half": h, "btc_dd_better_5pp": better_both, "btc_ret_ok": ret_ok, "eth_dd_better_5pp": eth_ok})
        ok = ok and better_both and ret_ok and eth_ok
    return ok, detail


def main(md, js):
    R = {s: study(s) for s in SYMS}
    ok, det = gate(R)
    out = {"item": 373, "asof": datetime.now(timezone.utc).isoformat(), "pass": ok, "gate": det, "results": R}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    L = ["# П. 373 — спот ядра: «держать + тренд EMA (walk-forward)» против биржевого стопа −7 / −10 %", "",
         f"Данные: Binance USDⓈ-M 1ч, оценка 2024-12-01 … {END}; половины A < 2025-12-01 ≤ B. Издержки 0.05 % на сторону. "
         "Правила зафиксированы в scripts/research/spot_trend_blend373.py до прогона.", "",
         f"**Ворота: {'ПРОШЛО' if ok else 'не прошло'}** — {json.dumps(det, ensure_ascii=False)}", ""]
    for s in SYMS:
        L += [f"## {s}", "", "| вариант | всего: доход / просадка / худшие 30 дн | A: доход / просадка | B: доход / просадка | в рынке % | переключений |", "|---|---|---|---|---|---|"]
        for k, v in R[s]["rows"].items():
            a, A, B = v["all"], v["A"], v["B"]
            L.append(f"| {k} | {a['ret']} / {a['mdd']} / {a['worst30']} | {A['ret']} / {A['mdd']} | {B['ret']} / {B['mdd']} | {a.get('in_mkt','')} | {a.get('switches','')} |")
        L += ["", "Walk-forward выбор (дни EMA): " + ", ".join(f"{x['from']} {x['pair_days']}" for x in R[s]["wf_chosen"]), ""]
    L += ["Только исследование: любое правило продажи на реальном споте — только с «да» владельца (nospotsell_1123)."]
    open(md, "w").write("\n".join(L) + "\n")
    print("::notice title=item373::pass=" + str(ok) + " " + json.dumps(det, ensure_ascii=False))
    for s in SYMS:
        for k, v in R[s]["rows"].items():
            print(f"::notice title={s} {k}::all {v['all']} | A {v['A']['ret']}/{v['A']['mdd']} | B {v['B']['ret']}/{v['B']['mdd']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
