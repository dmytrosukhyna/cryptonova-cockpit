"""Backlog 359 (19.12.2026): US macro releases (CPI / NFP / FOMC) — does the FIRST 30-MINUTE move continue or revert over 4 h / 24 h?
Idea: Kroner, Mohammed, Vega (Fed, 03.2026) — crypto reacts to NFP/CPI/FOMC within minutes, the reaction lasts ~30 min, ETH > BTC.
Earlier study docs/research/macro_events.md (17.10) tested direction before/after and volatility, NOT the 30-min follow-through.
Needed for the «no entries ±30 min» window (reentry_auto_1203, cn_system) and «Ситуация сейчас». Research only.

RULES — fixed in this file BEFORE the first run (19.12.2026 07:30 UTC), no tuning afterwards:
  data     : data.binance.vision USDT-M futures 15m klines BTCUSDT / ETHUSDT / SOLUSDT, months 2024-11 .. END (END = today − 2 d)
  events   : scripts/macro_events.json, status released OR scheduled-in-the-past (file built 17.10; Nov–Dec 2026 dates from the
             BLS / Fed schedules, count reported separately), type in {CPI, NFP, FOMC} (FOMC = statement 14:00 ET), t0 = 'utc',
             t0 ∈ [END − 730 d, END − 2 d]
  prices   : P0 = open of the 15m bar starting at t0; P30 = close of the bar starting t0 + 15 min (= price at t0 + 30 min);
             m30 = P30 / P0 − 1; Pk = close of the bar ending at t0 + 30 min + k (k = 4 h, 24 h); f_k = Pk / P30 − 1
  trade    : CONT = enter at P30 in the direction of m30, exit at Pk: r = sign(m30) × f_k − 0.10 % (fees + slippage, round trip;
             funding not charged — ≤ 3 funding stamps, stated as a limitation). FADE = −CONT before costs, minus 0.10 %.
  subsets  : ALL events; BIG = |m30| ≥ 0.50 %
  placebo  : same weekday and same UTC clock time as every event, every other week in the same 2-year window, keeping only
             timestamps with NO event (any type in the file, incl. FOMC_PRESSER) within ± 48 h; identical arithmetic
  stats    : mean, t (mean / (sd / √n)), share > 0; diff vs placebo by Welch t; halves H1 / H2 split by event date (median)
  PRIMARY  : BTC, ALL events pooled, 4 h horizon, signed continuation s = sign(m30) × f_4h (before costs)
  GATE     : PASS (DEMO note only, nothing real) iff ALL:
             (a) |t(s)| ≥ 2.0 on BTC ALL 4 h, and Welch |t| vs placebo ≥ 2.0 with the same sign
             (b) same sign of mean s in both halves H1 and H2
             (c) ETH ALL 4 h mean s has the same sign
             (d) the implied trade (CONT if s > 0, FADE if s < 0) has mean net > 0 after 0.10 %
             Anything else = not passed. Always reported: 24 h, BIG, per type, SOL, |m30| vs placebo (volatility ratio),
             |move| in the 30 min BEFORE t0 vs placebo (is the pre-window quiet?).

Public files only, no keys, no trading. Nothing touches the real account.
usage: python scripts/research/macro30m359.py out.md out.json
"""
import json, math, os, statistics as st, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/m359cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402

FUT = "https://data.binance.vision/data/futures/um"
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
W0 = END - timedelta(days=730)
COINS = ("BTC", "ETH", "SOL")
TYPES = ("CPI", "NFP", "FOMC")
COST, BIG = 0.0010, 0.005
Q = 15 * 60 * 1000
HZ = {"4h": 4 * 3600 * 1000, "24h": 24 * 3600 * 1000}
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def bars(sym):
    urls = [f"{FUT}/monthly/klines/{sym}/15m/{sym}-15m-{y}-{m:02d}.zip" for y, m in M.months(date(2024, 11, 1), END)]
    urls += [f"{FUT}/daily/klines/{sym}/15m/{sym}-15m-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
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
    """returns dict or None: m30, pre30 (|move| t0−30m..t0), f_4h, f_24h"""
    a, b = B.get(t0), B.get(t0 + Q)
    pre = B.get(t0 - 2 * Q)
    if not a or not b:
        return None
    p0, p30 = a[0], b[1]
    out = {"m30": p30 / p0 - 1, "pre30": (abs(p0 / pre[0] - 1) if pre else None)}
    for k, h in HZ.items():
        e = B.get(t0 + 2 * Q + h - Q)
        out["f_" + k] = (e[1] / p30 - 1) if e else None
    return out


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


def signed(rows, k):
    return [math.copysign(1, r["m30"]) * r["f_" + k] for r in rows if r["m30"] != 0 and r.get("f_" + k) is not None]


def main(md, js):
    E = json.load(open(os.path.join(ROOT, "scripts", "macro_events.json")))["events"]
    allev = sorted(ms(e["utc"]) for e in E)
    w0 = int(datetime(W0.year, W0.month, W0.day, tzinfo=timezone.utc).timestamp() * 1000)
    w1 = int(datetime(END.year, END.month, END.day, tzinfo=timezone.utc).timestamp() * 1000) - 2 * 86400000
    ev = [(e["type"], ms(e["utc"])) for e in E if e.get("status") in ("released", "scheduled") and e["type"] in TYPES and w0 <= ms(e["utc"]) <= w1]
    ev.sort(key=lambda x: x[1])
    n_sched = sum(1 for e in E if e.get("status") == "scheduled" and e["type"] in TYPES and w0 <= ms(e["utc"]) <= w1)
    med = ev[len(ev) // 2][1]
    plac = set()
    for _, t in ev:
        k = -200
        while k <= 200:
            u = t + k * 7 * 86400000
            if k and w0 <= u <= w1 and all(abs(u - z) > 48 * 3600000 for z in allev):
                plac.add(u)
            k += 1
    plac = sorted(plac)
    R = {"rules": "see docstring", "end": str(END), "window": [str(W0), str(END)], "n_events": len(ev),
         "n_by_type": {ty: sum(1 for a, _ in ev if a == ty) for ty in TYPES}, "n_placebo": len(plac), "n_scheduled_past": n_sched, "coins": {}}
    L = [f"# П. 359 — макро-релизы США: первые 30 минут — продолжение или откат? (прогон {datetime.now(timezone.utc):%d.%m.%Y %H:%M} UTC)", "",
         f"Окно {W0} … {END}, Binance USDT-M 15м; событий {len(ev)} ({R['n_by_type']}), из них по расписанию после 17.10: {n_sched}; плацебо {len(plac)} "
         "(тот же день недели и час, ±48 ч без событий). Издержки 0.10 % на сделку.", ""]
    for c in COINS:
        B = bars(c + "USDT")
        rows = []
        for ty, t in ev:
            m = measure(B, t)
            if m:
                m.update(type=ty, t=t)
                rows.append(m)
        prow = [m for m in (measure(B, u) for u in plac) if m]
        C = {"n": len(rows), "n_placebo": len(prow)}
        am = [abs(r["m30"]) for r in rows]
        pm = [abs(r["m30"]) for r in prow]
        C["absm30_mean"], C["absm30_placebo"] = (st.mean(am) if am else None), (st.mean(pm) if pm else None)
        C["vol_ratio"] = C["absm30_mean"] / C["absm30_placebo"] if am and pm and C["absm30_placebo"] else None
        pre = [r["pre30"] for r in rows if r["pre30"] is not None]
        ppre = [r["pre30"] for r in prow if r["pre30"] is not None]
        C["pre30_ratio"] = (st.mean(pre) / st.mean(ppre)) if pre and ppre and st.mean(ppre) > 0 else None
        C["big_share"] = sum(a >= BIG for a in am) / len(am) if am else None
        C["big_share_placebo"] = sum(a >= BIG for a in pm) / len(pm) if pm else None
        for k in HZ:
            for sub, sel in (("ALL", lambda r: True), ("BIG", lambda r: abs(r["m30"]) >= BIG)):
                rs = [r for r in rows if sel(r)]
                ps = [r for r in prow if sel(r)]
                s, sp = signed(rs, k), signed(ps, k)
                h1 = signed([r for r in rs if r["t"] < med], k)
                h2 = signed([r for r in rs if r["t"] >= med], k)
                C[f"{sub}_{k}"] = {"s": sstats(s), "placebo": sstats(sp), "welch": welch(s, sp),
                                   "H1": sstats(h1), "H2": sstats(h2),
                                   "cont_net": sstats([v - COST for v in s]), "fade_net": sstats([-v - COST for v in s])}
            for ty in TYPES:
                C[f"{ty}_{k}"] = sstats(signed([r for r in rows if r["type"] == ty], k))
        # 30-min move itself by type (direction of the shock, for reference)
        C["m30_by_type"] = {ty: sstats([r["m30"] for r in rows if r["type"] == ty]) for ty in TYPES}
        C["last"] = [{"type": r["type"], "utc": datetime.fromtimestamp(r["t"] / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M"),
                      "m30": r["m30"], "f_4h": r["f_4h"], "f_24h": r["f_24h"]} for r in rows[-6:]]
        R["coins"][c] = C

    def g(c, key):
        return R["coins"][c][key]
    b4 = g("BTC", "ALL_4h")
    tb, wb, mb = b4["s"]["t"], b4["welch"], b4["s"]["mean"]
    gate = {
        "a": bool(tb is not None and wb is not None and abs(tb) >= 2 and abs(wb) >= 2 and (tb > 0) == (wb > 0)),
        "b": bool(b4["H1"]["mean"] is not None and b4["H2"]["mean"] is not None and (b4["H1"]["mean"] > 0) == (b4["H2"]["mean"] > 0) == (mb > 0)),
        "c": bool(g("ETH", "ALL_4h")["s"]["mean"] is not None and (g("ETH", "ALL_4h")["s"]["mean"] > 0) == (mb > 0)),
        "d": bool((b4["cont_net"] if mb > 0 else b4["fade_net"])["mean"] > 0),
    }
    R["gate"], R["pass"] = gate, all(gate.values())

    def f(x, p=2, pct=True):
        return "—" if x is None else (f"{x * 100:+.{p}f} %" if pct else f"{x:+.{p}f}")
    L += [f"**Итог: {'ПРОШЛО (только ДЕМО-пометка)' if R['pass'] else 'не прошло'}** — ворота {gate}", ""]
    L += ["| монета | |m30| событие / плацебо | доля |m30| ≥ 0.5 % (соб. / плац.) | 30 мин ДО: отношение |",
          "|---|---|---|---|"]
    for c in COINS:
        C = R["coins"][c]
        L.append(f"| {c} | {f(C['absm30_mean'])} / {f(C['absm30_placebo'])} (×{(C['vol_ratio'] or 0):.2f}) | "
                 f"{(C['big_share'] or 0) * 100:.0f} % / {(C['big_share_placebo'] or 0) * 100:.0f} % | ×{(C['pre30_ratio'] or 0):.2f} |")
    L += ["", "Продолжение s = знак(m30) × ход после 30-й минуты (до издержек). t, Welch t против плацебо, половины.", "",
          "| монета | срез | n | s средн. | t | в плюсе | плацебо s | Welch t | H1 | H2 | CONT нетто | FADE нетто |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in COINS:
        for sub in ("ALL", "BIG"):
            for k in HZ:
                x = R["coins"][c][f"{sub}_{k}"]
                L.append(f"| {c} | {sub} {k} | {x['s']['n']} | {f(x['s']['mean'])} | {f(x['s']['t'], 2, False)} | "
                         f"{(x['s']['pos'] or 0) * 100:.0f} % | {f(x['placebo']['mean'])} | {f(x['welch'], 2, False)} | "
                         f"{f(x['H1']['mean'])} | {f(x['H2']['mean'])} | {f(x['cont_net']['mean'])} | {f(x['fade_net']['mean'])} |")
    L += ["", "По типу (s, 4 ч / 24 ч; и сам ход первых 30 мин):", "", "| монета | тип | n | s 4ч (t) | s 24ч (t) | m30 средн. |", "|---|---|---|---|---|---|"]
    for c in COINS:
        for ty in TYPES:
            a, b, m = R["coins"][c][f"{ty}_4h"], R["coins"][c][f"{ty}_24h"], R["coins"][c]["m30_by_type"][ty]
            L.append(f"| {c} | {ty} | {a['n']} | {f(a['mean'])} ({f(a['t'], 2, False)}) | {f(b['mean'])} ({f(b['t'], 2, False)}) | {f(m['mean'])} |")
    L += ["", "Последние события BTC:", ""]
    for r in R["coins"]["BTC"]["last"]:
        L.append(f"- {r['utc']} {r['type']}: 30 мин {f(r['m30'])}, дальше 4 ч {f(r['f_4h'])}, 24 ч {f(r['f_24h'])}")
    open(md, "w").write("\n".join(L) + "\n")
    json.dump(R, open(js, "w"), ensure_ascii=False, indent=1, default=str)
    print("\n".join(L))
    b = R["coins"]["BTC"]["ALL_4h"]
    print(f"::notice title=m359 gate::pass={R['pass']} {gate} BTC ALL4h n={b['s']['n']} s={b['s']['mean']} t={b['s']['t']} welch={b['welch']} H1={b['H1']['mean']} H2={b['H2']['mean']}")
    for c in COINS:
        C = R["coins"][c]
        print(f"::notice title=m359 {c}::vol×{C['vol_ratio']} pre×{C['pre30_ratio']} big {C['big_share']}/{C['big_share_placebo']} "
              + " ".join(f"{s}{k} s={C[s + '_' + k]['s']['mean']:.5f} t={C[s + '_' + k]['s']['t'] or 0:.2f} w={C[s + '_' + k]['welch'] or 0:.2f} cont={C[s + '_' + k]['cont_net']['mean']:.5f}"
                         for s in ("ALL", "BIG") for k in HZ if C[s + '_' + k]['s']['n'] > 1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
