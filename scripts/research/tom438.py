"""Researcher deep run 28.12.2026 (backlog 438) — the turn-of-month (and turn-of-year) effect in crypto: is BTC / ETH stronger from
the last days of a month to the first days of the next one? On stocks it is a known effect (backlog 4 / 34: S&P 500 since 1931,
Sharpe 0.66, weakening). Crypto trades 24/7, salary / fund flows still arrive on month turns, and the DCA pilot / «Уровни» open
longs every day — if the window is real it is a cheap filter (no longs outside / bigger size inside), if not, we say so.

Why today: 28.12 is three days before the month AND the year turn (01.01 also the annual Deribit expiry), BTC at a fresh 72 h low.

RULES — fixed in this file BEFORE the first run (28.12.2026 07:25 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT (monthly + daily archives) → daily bars at 00:00 UTC
  window  : W(N, M) = long from the 00:00 UTC open of the N-th last calendar day of month m to the 00:00 UTC open of day M+1 of m+1
            (hold N + M days); N ∈ {1, 2, 3, 4}, M ∈ {1, 2, 3, 4} → 16 windows; classic W(1, 3) (Lakonishok–Smidt) fixed in advance
  costs   : 0.10 % round trip per window (funding ignored — it is paid every day by any long, also outside the window)
  base    : the mean return of ALL (N+M)-day long holds that start on any day of the same period → edge = mean − base
  honest  : test period = the last 2 years: months whose turn is in 2024-12 … the last full turn; halves A < 2025-12, B ≥ 2025-12
            walk-forward: every 3 months, fit on the previous 6 turns → pick the (N, M) with the best mean edge per day held,
            trade it on the next 3 turns; the OOS series is the concatenation (one honest series, ≈ 24 turns)
  tests   : (1) WF-OOS edge (BTC), (2) classic W(1, 3) edge on the 2-year period (BTC) → 2 TWO-sided tests, Bonferroni ×2
            PASS: net edge > 0 in both halves, p2·2 < 0.05, ETH net edge > 0 (same rule). n ≈ 24 is small — a pass is only a DEMO filter.
  also (description, not a test): W(1, 3) and all 16 windows on 2020-01 … 2024-11 (the older history, out of the 2-year test);
            the turn-of-YEAR turns only (12 → 1) — n ≤ 6, a story, not a rule; the episode list for the last 2 years.

Public files only, no keys, no trading. A pass goes to the DEMO desk only; real money — only the owner's yes.
usage: python scripts/research/tom438.py docs/research/tom438_2026-12-28.md docs/research/tom438_2026-12-28.json
"""
import json, os, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/tom438cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from failed_retest429 import hourly as _hourly, tstat, mean  # noqa: E402
import failed_retest429 as FR  # noqa: E402

END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
START = date(2020, 1, 1)
FR.START, FR.END = START, END
T0, SPLIT = date(2024, 12, 1), date(2025, 12, 1)
COST, NTESTS = 0.10, 2
NS, MS = (1, 2, 3, 4), (1, 2, 3, 4)
H = 3600 * 1000


def daily(B):
    """{date: open at 00:00 UTC} from the hourly map (t in ms → (o, h, l, c))"""
    out = {}
    for t, v in B.items():
        if t % (24 * H) == 0:
            out[datetime.fromtimestamp(t / 1000, timezone.utc).date()] = v[0]
    return out


def turns():
    """[(turn date = the 1st of month m+1)]"""
    d, out = date(START.year, START.month, 1), []
    while d <= END:
        out.append(d)
        d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return out[1:]


def wret(O, first, n, m):
    a, b = first - timedelta(days=n), first + timedelta(days=m)
    if a in O and b in O:
        return (O[b] / O[a] - 1) * 100
    return None


def base_mean(O, lo, hi, k):
    v = []
    d = lo
    while d <= hi:
        e = d + timedelta(days=k)
        if d in O and e in O:
            v.append((O[e] / O[d] - 1) * 100)
        d += timedelta(days=1)
    return sum(v) / len(v) if v else 0.0


def stats(rows):
    x = [r["edge"] for r in rows]
    t_, p = tstat(x)
    A = [r["edge"] for r in rows if r["turn"] < SPLIT]
    B = [r["edge"] for r in rows if r["turn"] >= SPLIT]
    return {"n": len(x), "net": mean([r["net"] for r in rows]), "edge": mean(x), "A": [len(A), mean(A)], "B": [len(B), mean(B)],
            "hit": round(sum(r["net"] > 0 for r in rows) / len(rows) * 100) if rows else None,
            "t": round(t_, 2) if t_ is not None else None, "p2x2": round(min(1, p * NTESTS), 3) if p is not None else None}


def study(sym):
    O = daily(_hourly(sym))
    TS = [f for f in turns() if wret(O, f, 4, 4) is not None]
    BASE = {}

    def base(lo, hi, k):
        key = (lo, hi, k)
        if key not in BASE:
            BASE[key] = base_mean(O, lo, hi, k)
        return BASE[key]

    def row(f, n, m, lo, hi):
        r = wret(O, f, n, m)
        if r is None:
            return None
        net = r - COST
        return {"turn": f, "N": n, "M": m, "ret": round(r, 3), "net": round(net, 3), "edge": round(net - base(lo, hi, n + m), 3)}

    test = [f for f in TS if f >= T0]
    old = [f for f in TS if f < T0]
    tlo, thi = T0 - timedelta(days=5), END
    olo, ohi = START, T0 - timedelta(days=1)
    out = {"turns_test": len(test), "turns_old": len(old), "fixed": {}, "grid_test": {}, "grid_old": {}, "wf": {}, "year": {}}
    out["fixed"]["W13_test"] = stats([r for f in test if (r := row(f, 1, 3, tlo, thi))])
    out["fixed"]["W13_old"] = stats([r for f in old if (r := row(f, 1, 3, olo, ohi))])
    for n in NS:
        for m in MS:
            out["grid_test"][f"W{n}{m}"] = stats([r for f in test if (r := row(f, n, m, tlo, thi))])
            out["grid_old"][f"W{n}{m}"] = stats([r for f in old if (r := row(f, n, m, olo, ohi))])
    # walk-forward: blocks of 3 turns from T0, fit on the 6 turns before the block
    oos, picks = [], []
    i0 = TS.index(test[0]) if test else len(TS)
    for b in range(i0, len(TS), 3):
        fit = TS[max(0, b - 6):b]
        blk = TS[b:b + 3]
        if len(fit) < 6:
            continue
        flo, fhi = fit[0] - timedelta(days=5), fit[-1] + timedelta(days=5)
        best, bv = None, None
        for n in NS:
            for m in MS:
                rs = [r for f in fit if (r := row(f, n, m, flo, fhi))]
                if len(rs) < 5:
                    continue
                v = sum(r["edge"] for r in rs) / len(rs) / (n + m)
                if bv is None or v > bv:
                    best, bv = (n, m), v
        if not best:
            continue
        picks.append({"block": str(blk[0]), "pick": f"W{best[0]}{best[1]}", "fit_edge_per_day": round(bv, 3)})
        for f in blk:
            r = row(f, best[0], best[1], tlo, thi)
            if r:
                oos.append(r)
    out["wf"] = {"oos": stats(oos), "picks": picks}
    yt = [f for f in TS if f.month == 1]
    out["year"] = {"W13": [{"turn": str(f), **{k: v for k, v in (row(f, 1, 3, START, END) or {}).items() if k != "turn"}} for f in yt],
                   "W44": [{"turn": str(f), **{k: v for k, v in (row(f, 4, 4, START, END) or {}).items() if k != "turn"}} for f in yt]}
    out["episodes"] = [{**r, "turn": str(r["turn"])} for f in test if (r := row(f, 1, 3, tlo, thi))]
    return out


def passed(b, e):
    return bool(b["n"] >= 15 and b["A"][1] is not None and b["B"][1] is not None and b["A"][1] > 0 and b["B"][1] > 0
                and b["p2x2"] is not None and b["p2x2"] < 0.05 and e["edge"] is not None and e["edge"] > 0)


def main(md, js):
    R = {s[:3]: study(s) for s in ("BTCUSDT", "ETHUSDT")}
    b, e = R["BTC"], R["ETH"]
    res = {"WF_OOS": passed(b["wf"]["oos"], e["wf"]["oos"]), "W13_test": passed(b["fixed"]["W13_test"], e["fixed"]["W13_test"])}
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "end": str(END), "results": R, "pass": res}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1, default=str)

    def line(name, x, y, ok=None):
        s = f"| {name} | {x['n']} | {x['net']} | {x['edge']} | {x['A']} / {x['B']} | {x['hit']}% | {x['t']} | {x['p2x2']} | {y['n']} / {y['edge']} |"
        return s + (f" {'ДА' if ok else 'нет'} |" if ok is not None else " |")

    L = [f"# Смена месяца в крипте: сильнее ли BTC/ETH с последних дней месяца по первые? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/tom438.py`, правила записаны в нём до прогона (28.12 07:25 UTC). Данные: data.binance.vision, 1h "
         f"BTCUSDT/ETHUSDT → дневные открытия 00:00 UTC, {START}..{END}. Окно W(N,M): лонг с открытия N-го с конца дня месяца до "
         "открытия дня M+1 следующего месяца; издержки 0.10 %; «против базы» = минус средний ход любого лонга той же длины за период. "
         "Проверка — последние 2 года (смены месяца с 12.2024), половины до / после 01.12.2025; 2 двусторонние проверки (поправка ×2): "
         "walk-forward (подбор окна на 6 прошлых сменах → 3 следующие) и классическое окно W(1,3).", "",
         "| Проверка | BTC n | Нетто, % | Против базы, % | A / B (n, %) | В плюсе | t | p·2 | ETH n / против базы | Прошло |",
         "|---|---|---|---|---|---|---|---|---|---|",
         line("Walk-forward OOS", b["wf"]["oos"], e["wf"]["oos"], res["WF_OOS"]),
         line("W(1,3) 2 года", b["fixed"]["W13_test"], e["fixed"]["W13_test"], res["W13_test"]), "",
         "Выбор окна walk-forward (BTC): " + ", ".join(f"{p['block']} → {p['pick']}" for p in b["wf"]["picks"]), "",
         "## Описание (не проверка)", "", "| Срез | BTC n | Нетто, % | Против базы, % | A / B | В плюсе | t | p·2 | ETH n / против базы |",
         "|---|---|---|---|---|---|---|---|---|",
         line("W(1,3) 2020-01…2024-11", b["fixed"]["W13_old"], e["fixed"]["W13_old"])]
    for k in b["grid_old"]:
        L.append(line(f"{k} старое", b["grid_old"][k], e["grid_old"][k]))
    for k in b["grid_test"]:
        L.append(line(f"{k} 2 года", b["grid_test"][k], e["grid_test"][k]))
    L += ["", "## Смена года (декабрь → январь), BTC — история, не правило", "", "| Смена | W(1,3) ход, % | W(4,4) ход, % |", "|---|---|---|"]
    for x, y in zip(b["year"]["W13"], b["year"]["W44"]):
        L.append(f"| {x['turn']} | {x.get('ret')} | {y.get('ret')} |")
    L += ["", "## Эпизоды BTC W(1,3), последние 2 года", "", "| Смена | Ход, % | Нетто, % | Против базы, % |", "|---|---|---|---|"]
    for r in b["episodes"]:
        L.append(f"| {r['turn']} | {r['ret']} | {r['net']} | {r['edge']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"::notice title=tom438::pass {res} | BTC WF {b['wf']['oos']} | W13 {b['fixed']['W13_test']} | ETH WF {e['wf']['oos']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
