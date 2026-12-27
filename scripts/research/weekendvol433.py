"""Backlog 433 (scout 27.12.2026, deep run 27.12 ~14:20 UTC): does the weekend's volatility of BTC predict MONDAY's volatility of BTC
beyond a HAR model?

Source idea: Ebadollahyvahed & Umeorah «Weekend Crypto Volatility and Monday Market Risk» (arXiv 2610.35702) — crypto Sat–Sun
volatility predicts Monday volatility of S&P 500 / gold / bonds out of sample. Here we only ask the cheap in-house version: does it
predict Monday for crypto itself, beyond the usual HAR terms? If yes it is an input for Monday widths of DCA safety orders and sleeve
limits (paper only; real changes need the owner's yes).

RULES — fixed in this file BEFORE the first run (27.12.2026 14:25 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT (monthly + daily archives)
  RV(d)   : realized Garman-Klass variance of UTC day d = Σ over its 24 hourly bars of 0.5·ln(H/L)² − (2ln2 − 1)·ln(C/O)²;
            a day with < 24 bars is missing
  target  : y = ln RV(Monday)
  T1 «weekday HAR + weekend» (the paper's framing — weekend info beyond the working week):
            base x = [1, ln RV(Fri), ln mean RV(Mon..Fri of the previous week), ln mean RV(previous 20 weekdays)]
            aug  x = base + [ln mean(RV Sat, RV Sun)]
  T2 «crypto HAR + weekend» (the practical one — beyond the standard all-days HAR that already contains Sunday):
            base x = [1, ln RV(Sun), ln mean RV(7 days to Sun), ln mean RV(28 days to Sun)]
            aug  x = base + [ln mean(RV Sat, RV Sun)]
  fit/test: rolling — OLS fitted on the Mondays of the 6 months before each 3-month test block, blocks start 2024-12-01, 2025-03-01, …
            up to the last Monday with data; forecast F = exp(ŷ + s²/2), s² = residual variance of the fit
  loss    : QLIKE = RV/F − ln(RV/F) − 1 per test Monday
  test    : d = QLIKE_base − QLIKE_aug, one-sided t-test mean(d) > 0 (direction fixed by the paper), Bonferroni ×2
  PASS    : (per T, BTC) n ≥ 60 test Mondays, mean(d) ≥ 5 % of mean QLIKE_base, p1·2 < 0.05, mean(d) > 0 in both halves
            (A = before 2025-12-01, B = from 2025-12-01), and ETH mean(d) > 0
  also (description, not a test): corr(ln weekend RV, ln Monday RV); median Monday RV / weekend RV; the same T1/T2 with Tuesday as
            target (does the weekend still matter a day later); Monday split into 00–08 UTC (Asia) and 08–24 UTC.

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/weekendvol433.py docs/research/weekendvol433_2026-12-27.md docs/research/weekendvol433_2026-12-27.json
"""
import json, math, os, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/wv433cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import failed_retest429 as FR  # noqa: E402
from failed_retest429 import hourly as _hourly  # noqa: E402

END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
START = date(2024, 4, 1)  # warm-up: 28 days of HAR + 6 months of fit before the first block
FR.START, FR.END = START, END
B0, SPLIT, NT = date(2024, 12, 1), date(2025, 12, 1), 2
H = 3600 * 1000
K = 2 * math.log(2) - 1


def daily_rv(B):
    acc = {}
    for t, (o, h, l, c) in B.items():
        if t % H or min(o, h, l, c) <= 0:
            continue
        d = datetime.fromtimestamp(t / 1000, timezone.utc).date()
        g = 0.5 * math.log(h / l) ** 2 - K * math.log(c / o) ** 2
        hr = datetime.fromtimestamp(t / 1000, timezone.utc).hour
        a = acc.setdefault(d, [0, 0.0, 0.0, 0.0])
        a[0] += 1
        a[1] += g
        a[2 if hr < 8 else 3] += g
    rv = {d: a[1] for d, a in acc.items() if a[0] == 24 and a[1] > 0}
    asia = {d: a[2] for d, a in acc.items() if a[0] == 24 and a[2] > 0}
    rest = {d: a[3] for d, a in acc.items() if a[0] == 24 and a[3] > 0}
    return rv, asia, rest


def solve(X, y):
    k = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) for j in range(k)] + [sum(r[i] * v for r, v in zip(X, y))] for i in range(k)]
    for i in range(k):
        p = max(range(i, k), key=lambda r: abs(A[r][i]))
        A[i], A[p] = A[p], A[i]
        if abs(A[i][i]) < 1e-12:
            return None
        for r in range(k):
            if r != i:
                f = A[r][i] / A[i][i]
                A[r] = [a - f * b for a, b in zip(A[r], A[i])]
    return [A[i][k] / A[i][i] for i in range(k)]


def feats(rv, target_day, kind):
    """x for the model; target_day is a Monday (or Tuesday for the description — then the 'weekend' is the one before)."""
    mon = target_day - timedelta(days=target_day.weekday())  # Monday of that week
    sat, sun, fri = mon - timedelta(days=2), mon - timedelta(days=1), mon - timedelta(days=3)
    last = target_day - timedelta(days=1)

    def g(d):
        return rv.get(d)

    def m(ds):
        v = [g(d) for d in ds]
        return None if None in v else sum(v) / len(v)
    wk = m([sat, sun])
    if kind == "T1":
        wdays = []
        d = last
        while len(wdays) < 20:
            if d.weekday() < 5:
                wdays.append(d)
            d -= timedelta(days=1)
        # for a Tuesday target the most recent weekday is Monday itself: use it as the «day» term
        dterm = g(last if last.weekday() < 5 else fri)
        prevweek = [fri - timedelta(days=k) for k in range(5)]
        base = [dterm, m(prevweek), m(wdays)]
    else:
        base = [g(last), m([last - timedelta(days=k) for k in range(7)]), m([last - timedelta(days=k) for k in range(28)])]
    if None in base or wk is None:
        return None
    b = [1.0] + [math.log(v) for v in base]
    return b, b + [math.log(wk)]


def run(rv, kind, wd=0, yrv=None):
    yrv = yrv or rv
    days = sorted(d for d in yrv if d.weekday() == wd and d >= START)
    rows = []
    for d in days:
        f = feats(rv, d, kind)
        if f is not None:
            rows.append((d, f[0], f[1], math.log(yrv[d]), yrv[d]))
    blocks, b = [], B0
    while b <= END:
        e = date(b.year + (b.month + 2) // 12, (b.month + 2) % 12 + 1, 1)
        blocks.append((b, e))
        b = e
    test = []
    for b, e in blocks:
        fs = date(b.year - (1 if b.month <= 6 else 0), (b.month - 7) % 12 + 1, 1)
        fit = [r for r in rows if fs <= r[0] < b]
        tst = [r for r in rows if b <= r[0] < e]
        if len(fit) < 20 or not tst:
            continue
        out = {}
        for j, name in ((1, "base"), (2, "aug")):
            X = [r[j] for r in fit]
            y = [r[3] for r in fit]
            beta = solve(X, y)
            if beta is None:
                break
            res = [v - sum(a * c for a, c in zip(x, beta)) for x, v in zip(X, y)]
            s2 = sum(r * r for r in res) / max(1, len(res) - len(beta))
            out[name] = (beta, s2)
        if len(out) < 2:
            continue
        for r in tst:
            q = {}
            for j, name in ((1, "base"), (2, "aug")):
                beta, s2 = out[name]
                F = math.exp(sum(a * c for a, c in zip(r[j], beta)) + s2 / 2)
                u = r[4] / F
                q[name] = u - math.log(u) - 1
            test.append({"d": str(r[0]), "B": r[0] >= SPLIT, "qb": q["base"], "qa": q["aug"], "diff": q["base"] - q["aug"]})
    return test


def summary(test):
    if len(test) < 3:
        return {"n": len(test)}
    d = [t["diff"] for t in test]
    n = len(d)
    m = sum(d) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in d) / (n - 1)) or 1e-9
    tt = m / (sd / math.sqrt(n))
    p1 = 0.5 * math.erfc(tt / math.sqrt(2))
    qb = sum(t["qb"] for t in test) / n
    A = [t["diff"] for t in test if not t["B"]]
    Bb = [t["diff"] for t in test if t["B"]]
    return {"n": n, "qlike_base": round(qb, 4), "qlike_aug": round(sum(t["qa"] for t in test) / n, 4), "gain_pct": round(m / qb * 100, 1),
            "t": round(tt, 2), "p1x2": round(min(1, p1 * NT), 3), "A": [len(A), round(sum(A) / len(A), 4) if A else None],
            "B": [len(Bb), round(sum(Bb) / len(Bb), 4) if Bb else None], "mean_diff": round(m, 4)}


def corr(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    sa = math.sqrt(sum((x - ma) ** 2 for x in a))
    sb = math.sqrt(sum((x - mb) ** 2 for x in b))
    return round(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb), 3) if sa and sb else None


def study(sym):
    rv, asia, rest = daily_rv(_hourly(sym))
    out = {"days": len(rv), "tests": {}, "desc": {}}
    for kind in ("T1", "T2"):
        out["tests"][kind] = summary(run(rv, kind))
        out["desc"][kind + "_tuesday"] = summary(run(rv, kind, wd=1))
        out["desc"][kind + "_mon_asia_00_08"] = summary(run(rv, kind, yrv=asia))
        out["desc"][kind + "_mon_08_24"] = summary(run(rv, kind, yrv=rest))
    pairs = []
    for d in sorted(rv):
        if d.weekday() == 0 and d >= B0:
            sat, sun = d - timedelta(days=2), d - timedelta(days=1)
            if sat in rv and sun in rv:
                pairs.append((math.log((rv[sat] + rv[sun]) / 2), math.log(rv[d]), rv[d] / ((rv[sat] + rv[sun]) / 2)))
    ratios = sorted(p[2] for p in pairs)
    out["desc"]["corr_ln_weekend_ln_monday"] = corr([p[0] for p in pairs], [p[1] for p in pairs]) if pairs else None
    out["desc"]["median_monday_over_weekend"] = round(ratios[len(ratios) // 2], 2) if ratios else None
    out["desc"]["mondays"] = len(pairs)
    last = sorted(d for d in rv if d.weekday() in (5, 6))[-2:]
    out["desc"]["last_weekend_daily_vol_pct"] = {str(d): round(math.sqrt(rv[d]) * 100, 2) for d in last}
    return out


def main(md, js):
    R = {s[:3]: study(s) for s in ("BTCUSDT", "ETHUSDT")}
    res = {}
    for k, b in R["BTC"]["tests"].items():
        e = R["ETH"]["tests"][k]
        res[k] = bool(b.get("n", 0) >= 60 and b["mean_diff"] > 0 and b["gain_pct"] >= 5 and b["p1x2"] < 0.05
                      and b["A"][1] is not None and b["B"][1] is not None and b["A"][1] > 0 and b["B"][1] > 0
                      and e.get("mean_diff") is not None and e["mean_diff"] > 0)
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "end": str(END), "results": R, "pass": res}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# Волатильность выходных → понедельник: лучше ли HAR? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/weekendvol433.py`, правила записаны в нём до прогона (27.12 14:25 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT, RV дня = Σ часовых Garman-Klass; тест-понедельники {B0}..{END}, скользящее окно fit-6m / test-3m. "
         "T1: «будничный» HAR (пт, прошлая неделя пн–пт, 20 будних дней) + ln RV выходных; T2: обычный HAR (вс, 7 дн, 28 дн) + ln RV "
         "выходных. Потери QLIKE, односторонний t-тест улучшения, поправка ×2; ПРОШЛО = n ≥ 60, выигрыш ≥ 5 %, p·2 < 0.05, плюс в обеих "
         "половинах (до / после 01.12.2025) и на ETH.", "",
         "| Тест | BTC n | QLIKE база | QLIKE +выходные | Выигрыш, % | p·2 | A / B (n, Δ) | ETH n / выигрыш % | Прошло |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["tests"].items():
        e = R["ETH"]["tests"][k]
        L.append(f"| {k} | {b.get('n')} | {b.get('qlike_base')} | {b.get('qlike_aug')} | {b.get('gain_pct')} | {b.get('p1x2')} | "
                 f"{b.get('A')} / {b.get('B')} | {e.get('n')} / {e.get('gain_pct')} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "Описание (не проверка):", "", "| Срез | BTC n | Выигрыш, % | p·2 | ETH n / выигрыш % |", "|---|---|---|---|---|"]
    for k, b in R["BTC"]["desc"].items():
        if isinstance(b, dict) and "n" in b and "gain_pct" in b:
            e = R["ETH"]["desc"][k]
            L.append(f"| {k} | {b['n']} | {b['gain_pct']} | {b['p1x2']} | {e.get('n')} / {e.get('gain_pct')} |")
    for s in ("BTC", "ETH"):
        D = R[s]["desc"]
        L.append(f"\n{s}: корреляция ln RV выходных и ln RV понедельника {D['corr_ln_weekend_ln_monday']} (понедельников {D['mondays']}); "
                 f"медиана RV пн / RV выходных {D['median_monday_over_weekend']}; последние выходные, дневная вол. %: "
                 f"{D['last_weekend_daily_vol_pct']}")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
