"""Backlog 376 (07.12.2026) — do «critical slowing down» early-warning signals lead our BTC cascades?

Source idea: «Where does the criticality live?» (arXiv 2607.27070) — rising variance / lag-1 autocorrelation before liquidation
cascades on perpetuals are heterogeneous and do not warn on an individual crash. Question for us: would they improve the
price-velocity watchdog (config/velocity_watch.json, T1 ≈ 0.40 alarms/day)? If not — record that the watchdog should NOT be
"improved" with these features.

RULES — fixed in this file BEFORE the first run (07.12.2026 13:30 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 15m klines BTCUSDT (ETHUSDT as description), 2024-11-01 .. today−2 d; evaluation from 2024-12-01
  event   : cascade = first 15m close with close / max(close of the previous 16 bars, i.e. 4 h) − 1 ≤ −3.5 %;
            a new event only ≥ 24 h after the previous one
  features: on 15m log returns, trailing window 96 bars (24 h): F1 = variance, F2 = lag-1 autocorrelation (AR1)
            each turned into its percentile vs the feature's own trailing 30 days (2 880 bars, past only)
  alarm   : percentile ≥ q (q ∈ {0.90, 0.95}); an ONSET = first bar in alarm with no onset in the previous 6 h (24 bars)
  hit     : an onset in the lead window [event − 24 h, event − 6 h] (lead ≥ 6 h — the drop itself cannot be the warning)
  null    : p0 = share of ALL evaluation bars that have an onset in their own [−24 h, −6 h] window (same alarm frequency, random timing)
  tests   : 2 features × 2 thresholds = 4, one-sided binomial (hits > n·p0), Bonferroni ×4.
            PASS: n ≥ 20, hit rate − p0 ≥ +15 p.p., p·4 < 0.05, hit rate > p0 in both halves (A before 2025-12-01, B after),
            onsets per day ≤ 0.40 (no noisier than T1).
  also (description): the same for up-cascades (+3.5 %/4 h); ETH down-cascades; median lead of the last onset before each event.

usage: python scripts/research/ews_cascade376.py docs/research/ews_cascade376.md docs/research/ews_cascade376.json
"""
import bisect, json, math, os, sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402  (fetch / rows / pool / months / days — public files only)

BASE = M.BASE
START = date(2024, 11, 1)
EVAL0 = datetime(2024, 12, 1, tzinfo=timezone.utc)
SPLIT = datetime(2025, 12, 1, tzinfo=timezone.utc)
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
B = 900000  # 15 min
DROP, LOOK, GAP = 3.5, 16, 96
WIN, HIST, COOL = 96, 2880, 24
LEAD0, LEAD1 = 96, 24  # window [event−96 bars, event−24 bars]
QS, NTESTS = (0.90, 0.95), 4


def load(sym):
    K = {}
    urls = [f"{BASE}/monthly/klines/{sym}/15m/{sym}-15m-{y}-{m:02d}.zip" for y, m in M.months(START, END)]
    urls += [f"{BASE}/daily/klines/{sym}/15m/{sym}-15m-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            try:
                t = int(r[0])
            except ValueError:
                continue
            t = t // 1000 if t > 10**14 else t
            K[t] = float(r[4])
    ts = sorted(K)
    return ts, [K[t] for t in ts]


def features(C):
    n = len(C)
    r = [0.0] + [math.log(C[i] / C[i - 1]) for i in range(1, n)]
    var, ar = [None] * n, [None] * n
    for i in range(WIN + 1, n):
        w = r[i - WIN + 1:i + 1]
        m = sum(w) / WIN
        d = [x - m for x in w]
        v = sum(x * x for x in d) / WIN
        var[i] = v
        ar[i] = (sum(d[k] * d[k - 1] for k in range(1, WIN)) / (WIN * v)) if v > 0 else 0.0
    return var, ar


def pctl(F):
    out, srt, buf = [None] * len(F), [], []
    for i, x in enumerate(F):
        if x is None:
            continue
        if len(buf) >= HIST // 4:
            out[i] = bisect.bisect_left(srt, x) / len(srt)
        buf.append(x)
        bisect.insort(srt, x)
        if len(buf) > HIST:
            srt.pop(bisect.bisect_left(srt, buf.pop(0)))
    return out


def events(ts, C, sign):
    ev, last = [], None
    e0 = EVAL0.timestamp() * 1000
    for i in range(LOOK, len(C)):
        if ts[i] < e0 or ts[i] - ts[i - LOOK] != LOOK * B:
            continue
        ref = max(C[i - LOOK:i]) if sign < 0 else min(C[i - LOOK:i])
        mv = (C[i] / ref - 1) * 100
        if (mv <= -DROP if sign < 0 else mv >= DROP) and (last is None or i - last >= GAP):
            ev.append(i)
            last = i
    return ev


def onsets(P, q):
    on, last = [], -10**9
    for i, p in enumerate(P):
        if p is not None and p >= q and i - last >= COOL:
            on.append(i)
            last = i
    return on


def binom_sf(k, n, p):  # P(X >= k)
    if k <= 0:
        return 1.0
    return min(1.0, sum(math.comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(k, n + 1)))


def evaluate(ts, ev, on, i0):
    hit_ix = [0] * (len(ts) + LEAD0 + 2)
    for o in on:  # bar t is "covered" if an onset lies in [t−96, t−24]
        hit_ix[o + LEAD1] += 1
        hit_ix[min(len(hit_ix) - 1, o + LEAD0 + 1)] -= 1
    cov, s = [], 0
    for i in range(len(ts)):
        s += hit_ix[i]
        cov.append(s > 0)
    p0 = sum(cov[i0:]) / max(1, len(ts) - i0)
    split = SPLIT.timestamp() * 1000
    res = {"n": len(ev), "hits": sum(cov[e] for e in ev), "p0": p0}
    for nm, sel in (("A", [e for e in ev if ts[e] < split]), ("B", [e for e in ev if ts[e] >= split])):
        res[nm] = {"n": len(sel), "hits": sum(cov[e] for e in sel)}
    days = (ts[-1] - ts[i0]) / 86400000
    res["per_day"] = sum(1 for o in on if o >= i0) / days
    res["rate"] = res["hits"] / res["n"] if res["n"] else 0
    res["p"] = binom_sf(res["hits"], res["n"], p0) if res["n"] else 1.0
    leads = []
    for e in ev:
        prev = [o for o in on if e - LEAD0 <= o <= e - LEAD1]
        if prev:
            leads.append((e - prev[-1]) * 0.25)
    res["median_lead_h"] = sorted(leads)[len(leads) // 2] if leads else None
    for nm in ("A", "B"):
        x = res[nm]
        x["rate"] = x["hits"] / x["n"] if x["n"] else None
    res["pass"] = bool(res["n"] >= 20 and res["rate"] - p0 >= 0.15 and res["p"] * NTESTS < 0.05
                       and all(res[h]["rate"] is not None and res[h]["rate"] > p0 for h in "AB") and res["per_day"] <= 0.40)
    return res


def run(sym):
    ts, C = load(sym)
    i0 = bisect.bisect_left(ts, EVAL0.timestamp() * 1000)
    var, ar = features(C)
    P = {"var": pctl(var), "ar1": pctl(ar)}
    out = {"bars": len(ts), "from": ts[0], "to": ts[-1], "tests": {}}
    for side, sg in (("down", -1), ("up", 1)):
        ev = events(ts, C, sg)
        out[side + "_events"] = [datetime.fromtimestamp(ts[e] / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M") for e in ev]
        for f in ("var", "ar1"):
            for q in QS:
                out["tests"][f"{side}|{f}|{q}"] = evaluate(ts, ev, onsets(P[f], q), i0)
    return out


def fmt(r):
    pp = lambda x: "—" if x is None else f"{100 * x:.0f} %"  # noqa: E731
    return (f"{r['n']} | {r['hits']} ({pp(r['rate'])}) | {pp(r['p0'])} | {100 * (r['rate'] - r['p0']):+.0f} | "
            f"{min(1, r['p'] * NTESTS):.3f} | {pp(r['A']['rate'])} / {pp(r['B']['rate'])} | {r['per_day']:.2f} | "
            f"{r['median_lead_h'] if r['median_lead_h'] is not None else '—'} | {'да' if r['pass'] else 'нет'}")


def main(md, js):
    R = {s: run(s) for s in ("BTCUSDT", "ETHUSDT")}
    json.dump(R, open(js, "w"), ensure_ascii=False, indent=1)
    L = ["# П. 376 — признаки «критического замедления» перед каскадами (дисперсия / AR(1))", "",
         f"Сгенерировано {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC скриптом `scripts/research/ews_cascade376.py` "
         "(правила записаны в нём до прогона). Данные: data.binance.vision 15м, оценка с 01.12.2024.", "",
         "Каскад: закрытие 15м ≤ −3.5 % от максимума закрытий 4 ч (вверх — зеркально), разнос ≥ 24 ч. Попадание: начало тревоги "
         "за 24…6 ч до каскада. p0 — доля всех баров, у которых в таком же окне есть начало тревоги (случайное время).", "",
         "Проверки: только BTC вниз (4 шт., Бонферрони ×4). Остальное — описание.", ""]
    hdr = "| монета · сторона · признак · порог | каскадов | попаданий | p0 | разница п.п. | p×4 | A / B | тревог в день | медиана опережения, ч | ворота |"
    L += [hdr, "|" + "---|" * 10]
    for s, o in R.items():
        for k, r in o["tests"].items():
            side, f, q = k.split("|")
            L.append(f"| {s[:3]} · {'вниз' if side == 'down' else 'вверх'} · {f} · {q} | " + fmt(r) + " |")
    btc = [r for k, r in R["BTCUSDT"]["tests"].items() if k.startswith("down")]
    ok = [k for k, r in R["BTCUSDT"]["tests"].items() if k.startswith("down") and r["pass"]]
    L += ["", f"Итог: {len(ok)} из {len(btc)} проверок BTC прошли" + (f" ({', '.join(ok)})." if ok else "."), "",
          "Каскады BTC вниз: " + ", ".join(R["BTCUSDT"]["down_events"]), ""]
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(*sys.argv[1:3])
