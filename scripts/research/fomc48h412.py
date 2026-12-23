"""Backlog 412 (23.12.2026): «BTC weakens within 48 h after FOMC meetings» (CryptoSlate scouting note 19.12).
Opposite hint in 359: BTC 24 h after FOMC drifted +1.31 % in the direction of the first reaction. Research only.

RULES — fixed in this file BEFORE the first run (23.12.2026 01:30 UTC), no tuning afterwards:
  data     : data.binance.vision USDT-M futures 1h klines BTCUSDT / ETHUSDT / SOLUSDT, 2021-01 .. END (END = today − 2 d)
  events   : scripts/macro_events.json, type FOMC (statement 14:00 ET, 'utc'), status released OR scheduled-in-the-past,
             t0 ∈ [2021-01-01, END − 3 d]
  prices   : P0 = open of the 1h bar starting at t0; P1 = close of that bar (t0 + 1 h);
             Pk = close of the 1h bar ending at t0 + k (k = 24 h, 48 h); pre48 = P0 / open(t0 − 48 h) − 1 (reference)
             r48 = P48 / P0 − 1 (PRIMARY), r24 = P24 / P0 − 1, r1_48 = P48 / P1 − 1 (after the first hour = tradable)
  trade    : SHORT at P1, exit at P48: net = −r1_48 − 0.16 % (0.10 % fees + slippage, 0.06 % ≈ 6 funding stamps)
  placebo  : same weekday and same UTC clock time as every event, every week in the same window, keeping only timestamps
             with NO event of any type in the file (CPI, NFP, FOMC, FOMC_PRESSER, …) within ± 72 h; identical arithmetic
  stats    : mean, t, share > 0; Welch t vs placebo; halves H1 / H2 by event date (median); per calendar year (reference)
  PRIMARY  : BTC r48
  GATE     : PASS (DEMO note only, nothing real) iff ALL:
             (a) BTC mean r48 < 0 with t ≤ −2.0 AND Welch t vs placebo ≤ −2.0
             (b) BTC mean r48 < 0 in both halves H1 and H2
             (c) ETH mean r48 < 0
             (d) SHORT trade (P1 → P48) BTC mean net > 0 after 0.16 %
             Anything else = not passed. Rolling fit/test is not used: ≈ 8 events a year, nothing is fitted (no parameters);
             halves + years are the stability check (stated limitation).

Public files only, no keys, no trading. Nothing touches the real account.
usage: python scripts/research/fomc48h412.py out.md out.json
"""
import json, math, os, statistics as st, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/f412cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402

FUT = "https://data.binance.vision/data/futures/um"
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
START = date(2021, 1, 1)
COINS = ("BTC", "ETH", "SOL")
COST = 0.0016
H = 3600 * 1000
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def bars(sym):
    urls = [f"{FUT}/monthly/klines/{sym}/1h/{sym}-1h-{y}-{m:02d}.zip" for y, m in M.months(START, END) if (y, m) < (END.year, END.month)]
    urls += [f"{FUT}/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    B = {}
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            try:
                t = int(float(r[0]))
                t = t // 1000 if t >= 10**14 else t
                B[t] = (float(r[1]), float(r[4]))
            except (ValueError, IndexError, TypeError):
                pass
    return B


def ms(s):
    return int(datetime.strptime(s, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc).timestamp() * 1000)


def measure(B, t0):
    a = B.get(t0)
    if not a:
        return None
    p0, p1 = a
    out = {"t": t0}
    pre = B.get(t0 - 48 * H)
    out["pre48"] = p0 / pre[0] - 1 if pre else None
    for k in (24, 48):
        e = B.get(t0 + (k - 1) * H)
        out[f"r{k}"] = e[1] / p0 - 1 if e else None
    e = B.get(t0 + 47 * H)
    out["r1_48"] = e[1] / p1 - 1 if e else None
    return out if out["r48"] is not None else None


def sstats(x):
    x = [v for v in x if v is not None]
    n = len(x)
    if n < 2:
        return {"n": n, "mean": (x[0] if x else None), "t": None, "pos": None}
    m, sd = st.mean(x), st.stdev(x)
    return {"n": n, "mean": m, "t": (m / (sd / math.sqrt(n)) if sd > 0 else None), "pos": sum(v > 0 for v in x) / n}


def welch(a, b):
    a = [v for v in a if v is not None]
    b = [v for v in b if v is not None]
    if len(a) < 2 or len(b) < 2:
        return None
    va, vb = st.variance(a) / len(a), st.variance(b) / len(b)
    return (st.mean(a) - st.mean(b)) / math.sqrt(va + vb) if va + vb > 0 else None


def main(md, js):
    E = json.load(open(os.path.join(ROOT, "scripts", "macro_events.json")))["events"]
    allev = sorted(ms(e["utc"]) for e in E)
    w0 = int(datetime(START.year, START.month, START.day, tzinfo=timezone.utc).timestamp() * 1000)
    w1 = int(datetime(END.year, END.month, END.day, tzinfo=timezone.utc).timestamp() * 1000) - 3 * 86400000
    ev = sorted(ms(e["utc"]) for e in E if e["type"] == "FOMC" and e.get("status") in ("released", "scheduled") and w0 <= ms(e["utc"]) <= w1)
    med = ev[len(ev) // 2]
    plac = set()
    for t in ev:
        for k in range(-320, 321):
            u = t + k * 7 * 86400000
            if k and w0 <= u <= w1 and all(abs(u - z) > 72 * H for z in allev):
                plac.add(u)
    plac = sorted(plac)
    R = {"rules": "see docstring", "window": [str(START), str(END)], "n_events": len(ev), "n_placebo": len(plac), "coins": {}}
    for c in COINS:
        B = bars(c + "USDT")
        rows = [m for m in (measure(B, t) for t in ev) if m]
        prow = [m for m in (measure(B, u) for u in plac) if m]
        C = {"n": len(rows), "n_placebo": len(prow)}
        for k in ("r24", "r48", "r1_48", "pre48"):
            x, p = [r[k] for r in rows], [r[k] for r in prow]
            C[k] = {"s": sstats(x), "placebo": sstats(p), "welch": welch(x, p),
                    "H1": sstats([r[k] for r in rows if r["t"] < med]), "H2": sstats([r[k] for r in rows if r["t"] >= med])}
        C["short_net"] = sstats([-r["r1_48"] - COST for r in rows if r["r1_48"] is not None])
        C["long_net"] = sstats([r["r1_48"] - COST for r in rows if r["r1_48"] is not None])
        yrs = sorted({datetime.fromtimestamp(r["t"] / 1000, timezone.utc).year for r in rows})
        C["by_year"] = {y: sstats([r["r48"] for r in rows if datetime.fromtimestamp(r["t"] / 1000, timezone.utc).year == y]) for y in yrs}
        C["by_year_placebo"] = {y: sstats([r["r48"] for r in prow if datetime.fromtimestamp(r["t"] / 1000, timezone.utc).year == y]) for y in yrs}
        C["last"] = [{"utc": datetime.fromtimestamp(r["t"] / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M"), "r24": r["r24"], "r48": r["r48"]} for r in rows[-8:]]
        R["coins"][c] = C

    b = R["coins"]["BTC"]["r48"]
    tb, wb, mb = b["s"]["t"], b["welch"], b["s"]["mean"]
    gate = {
        "a": bool(mb is not None and mb < 0 and tb is not None and tb <= -2 and wb is not None and wb <= -2),
        "b": bool(b["H1"]["mean"] is not None and b["H2"]["mean"] is not None and b["H1"]["mean"] < 0 and b["H2"]["mean"] < 0),
        "c": bool(R["coins"]["ETH"]["r48"]["s"]["mean"] is not None and R["coins"]["ETH"]["r48"]["s"]["mean"] < 0),
        "d": bool(R["coins"]["BTC"]["short_net"]["mean"] is not None and R["coins"]["BTC"]["short_net"]["mean"] > 0),
    }
    R["gate"], R["pass"] = gate, all(gate.values())

    def f(x, p=2, pct=True):
        return "—" if x is None else (f"{x * 100:+.{p}f} %" if pct else f"{x:+.{p}f}")
    L = [f"# П. 412 — «BTC слабеет 48 ч после FOMC»? (прогон {datetime.now(timezone.utc):%d.%m.%Y %H:%M} UTC)", "",
         f"Окно {START} … {END}, Binance USDT-M 1ч; заседаний FOMC {len(ev)}, плацебо {len(plac)} (тот же день недели и час, ±72 ч без событий). "
         "Шорт после первого часа до 48 ч, издержки 0.16 %.", "",
         f"**Итог: {'ПРОШЛО (только ДЕМО-пометка)' if R['pass'] else 'не прошло'}** — ворота {gate}", "",
         "| монета | мера | n | средн. | t | в плюсе | плацебо | Welch t | H1 | H2 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for c in COINS:
        for k in ("pre48", "r24", "r48", "r1_48"):
            x = R["coins"][c][k]
            L.append(f"| {c} | {k} | {x['s']['n']} | {f(x['s']['mean'])} | {f(x['s']['t'], 2, False)} | {(x['s']['pos'] or 0) * 100:.0f} % | "
                     f"{f(x['placebo']['mean'])} | {f(x['welch'], 2, False)} | {f(x['H1']['mean'])} | {f(x['H2']['mean'])} |")
    L += ["", "| монета | шорт P1→P48 нетто (t, в плюсе) | лонг P1→P48 нетто |", "|---|---|---|"]
    for c in COINS:
        s, l = R["coins"][c]["short_net"], R["coins"][c]["long_net"]
        L.append(f"| {c} | {f(s['mean'])} ({f(s['t'], 2, False)}, {(s['pos'] or 0) * 100:.0f} %) | {f(l['mean'])} |")
    L += ["", "BTC r48 по годам (FOMC / плацебо):", ""]
    for y, x in R["coins"]["BTC"]["by_year"].items():
        p = R["coins"]["BTC"]["by_year_placebo"][y]
        L.append(f"- {y}: n {x['n']}, {f(x['mean'])} (в плюсе {(x['pos'] or 0) * 100:.0f} %) / плацебо {f(p['mean'])} n {p['n']}")
    L += ["", "Последние заседания BTC:", ""]
    for r in R["coins"]["BTC"]["last"]:
        L.append(f"- {r['utc']}: 24 ч {f(r['r24'])}, 48 ч {f(r['r48'])}")
    open(md, "w").write("\n".join(L) + "\n")
    json.dump(R, open(js, "w"), ensure_ascii=False, indent=1, default=str)
    print("\n".join(L))
    print(f"::notice title=f412 gate::pass={R['pass']} {gate} BTC r48 n={b['s']['n']} mean={mb} t={tb} welch={wb} H1={b['H1']['mean']} H2={b['H2']['mean']} short={R['coins']['BTC']['short_net']['mean']}")
    for c in COINS:
        C = R["coins"][c]
        print(f"::notice title=f412 {c}::r48 {C['r48']['s']['mean']} t {C['r48']['s']['t']} w {C['r48']['welch']} | r24 {C['r24']['s']['mean']} | short {C['short_net']['mean']} | plac {C['r48']['placebo']['mean']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
