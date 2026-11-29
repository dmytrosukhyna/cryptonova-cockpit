"""Backlog 303 (29.11.2026): a limit on simultaneous same-side copies of ONE trader.

Follow-up of 297: the desk tail is correlated (4 alt longs of Ivan 13-14.11 stopped by one crash, -$932; 4 shorts of
bn:5221... closed together 23.11). Research only; real rules are not touched.

Pre-registered before any result was seen:
 Book T exactly as in 271/275 (ws_trips + whale_trades, known leverage), traders with >= 20 closed decisions;
   T-bar = those with win >= 70 % and PF >= 2 over their book.
 Copy = in 2 min after the trader, out 2 min after him, stop -16 %, costs 0.20 % a round trip; equal size per copy,
   so the sum of % over copies is the money proxy.
 Limit C2 (the only candidate): a new copy of trader X on side S is NOT taken when 2 or more copies of X on side S that
   we did take are still open (open = from the trader's entry +2 min to his exit +2 min). Skipped copies do not hold a
   slot. Info only (not candidates): C1, C3.
 Metrics: sum, mean per taken copy, worst day (sum of copies by UTC entry day), number skipped and their mean.
 Halves by median entry time. t = paired daily difference (C2 - A) over days with any copy.
 Pass (a candidate for the owner only): in T-bar, C2 - A > 0 in BOTH halves, t >= 2 over all days, and the worst day
   of C2 is not worse than A's. 1 candidate x 2 groups (T-bar, T all) noted.
Usage: bn_whale_conc303.py DB OUT.json"""
import json, math, statistics as st, sys, time, os
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L

DAY = 86_400_000


def tday(d):
    if len(d) < 2 or not st.pstdev(d):
        return None
    return round(st.mean(d) / (st.pstdev(d) / math.sqrt(len(d))), 2)


def apply_limit(rows, k):
    """rows of one trader sorted by t_in -> set of indexes taken under limit k (None = no limit)"""
    taken, openl = [], {"LONG": [], "SHORT": []}
    for i, r in enumerate(rows):
        lst = openl[r["side"]]
        lst[:] = [x for x in lst if x > r["t_in"]]
        if k is not None and len(lst) >= k:
            continue
        taken.append(i)
        lst.append(r["t_out"])
    return set(taken)


def stats(rows, flag):
    xs = [r["ret"] for r in rows if r[flag]]
    days = defaultdict(float)
    for r in rows:
        if r[flag]:
            days[r["t_in"] // DAY] += r["ret"]
    return {"n": len(xs), "sum": round(sum(xs), 1), "mean": round(st.mean(xs), 3) if xs else None,
            "worst_day": round(min(days.values()), 1) if days else None}


def report(name, rows):
    rows = sorted(rows, key=lambda r: r["t_in"])
    if not rows:
        print(f"::notice title=conc303 {name}::empty")
        return {"n": 0}
    mid = rows[len(rows) // 2]["t_in"]
    O = {"n": len(rows)}
    for half, sel in (("h1", lambda r: r["t_in"] < mid), ("h2", lambda r: r["t_in"] >= mid), ("all", lambda r: True)):
        hs = [r for r in rows if sel(r)]
        H = {"A": stats(hs, "A")}
        for k in (1, 2, 3):
            H[f"C{k}"] = stats(hs, f"C{k}")
            sk = [r["ret"] for r in hs if not r[f"C{k}"]]
            H[f"C{k}"]["skipped"] = len(sk)
            H[f"C{k}"]["skipped_mean"] = round(st.mean(sk), 3) if sk else None
        dd = defaultdict(lambda: [0.0, 0.0])
        for r in hs:
            dd[r["t_in"] // DAY][0] += r["ret"]
            dd[r["t_in"] // DAY][1] += r["ret"] if r["C2"] else 0.0
        H["t_C2"] = tday([b - a for a, b in dd.values()])
        H["days"] = len(dd)
        O[half] = H
    h1, h2, al = O["h1"], O["h2"], O["all"]
    O["pass_C2"] = bool(h1["C2"]["sum"] > h1["A"]["sum"] and h2["C2"]["sum"] > h2["A"]["sum"]
                        and (al["t_C2"] or 0) >= 2 and al["C2"]["worst_day"] >= al["A"]["worst_day"])
    for h in ("h1", "h2", "all"):
        x = O[h]
        print(f"::notice title=conc303 {name} {h}::days {x['days']} | A n {x['A']['n']} sum {x['A']['sum']} mean {x['A']['mean']} "
              f"worst {x['A']['worst_day']} | " + " | ".join(
                  f"C{k} n {x[f'C{k}']['n']} sum {x[f'C{k}']['sum']} mean {x[f'C{k}']['mean']} worst {x[f'C{k}']['worst_day']} "
                  f"skip {x[f'C{k}']['skipped']} skip_mean {x[f'C{k}']['skipped_mean']}" for k in (1, 2, 3))
              + f" | t C2-A {x['t_C2']}")
    print(f"::notice title=conc303 {name} verdict::pass C2 {O['pass_C2']}")
    return O


def main():
    db, out = sys.argv[1], sys.argv[2]
    rows = L.lev_trips(db)
    now = time.time() * 1000
    by = defaultdict(list)
    for r in rows:
        if r[6] <= now - 10 * L.MIN and r[8]:
            by[r[1]].append(r)
    by = {k: v for k, v in by.items() if len(v) >= 20}
    for lst in by.values():
        for r in lst:
            L.want(r[3], r[5] - L.H, r[6] + L.H)
    print(f"traders {len(by)}, coins to load: {len(L.SPAN)}", flush=True)
    T = []
    for tr, lst in by.items():
        xs = [(1 if r[4] == "LONG" else -1) * (r[8] / r[7] - 1) * 100 - L.RT for r in lst]
        pos, neg = sum(x for x in xs if x > 0), -sum(x for x in xs if x < 0)
        bar = sum(x > 0 for x in xs) / len(xs) >= 0.70 and (neg == 0 or pos / neg >= 2)
        mine = []
        for r in lst:
            S = L.ser(r[3])
            if not S:
                continue
            x = L.one(S, r[4], None, r[5] + L.DELAY, r[6] + L.DELAY, r[7], float(r[10]))
            if not x:
                continue
            mine.append({"who": tr, "side": r[4], "t_in": r[5] + L.DELAY, "t_out": r[6] + L.DELAY, "ret": x["a"], "bar": bar,
                         "A": True})
        mine.sort(key=lambda r: r["t_in"])
        for k in (1, 2, 3):
            tk = apply_limit(mine, k)
            for i, r in enumerate(mine):
                r[f"C{k}"] = i in tk
        T.extend(mine)
    OUT = {"T_bar": report("T_bar %", [r for r in T if r["bar"]]), "T": report("T %", T)}
    # how often the case even happens: share of copies that arrive with >= 2 same-side open
    print(f"::notice title=conc303 verdict::C2 passes T-bar: {OUT['T_bar'].get('pass_C2')}; T all: {OUT['T'].get('pass_C2')}")
    json.dump(OUT, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
