"""Backlog 312 (29.11.2026): share risk instead of skipping when one trader stacks same-side copies.

Follow-up of 303 (the limit "<= 2 same-side copies" cut 71 % of T-bar copies and the skipped ones were BETTER).
Research only; real rules are not touched.

Pre-registered before any result was seen:
 Book T exactly as in 271/275/303 (ws_trips + whale_trades, known leverage), traders with >= 20 closed decisions;
   T-bar = those with win >= 70 % and PF >= 2 over their book.
 Copy = in 2 min after the trader, out 2 min after him, stop -16 %, costs 0.20 % a round trip.
 A: every copy weight 1.
 S (the only candidate): when a new copy of trader X on side S arrives and n = (open copies of X on side S) + 1 >= 3,
   the new copy gets weight 2/n; copies already open keep their weight (no resizing). Open = from the trader's entry
   +2 min to his exit +2 min. Every copy is taken (nothing skipped).
 Metrics: weighted sum of %, worst day (weighted sum by UTC entry day), ratio sum / |worst day|, info: max drawdown of
   the cumulative daily curve, t of the paired daily difference (S - A) per unit of risk.
 Halves by median entry time.
 Pass (a candidate for the owner only): in T-bar, sum/|worst day| of S > A in BOTH halves AND the worst day of S over
   all days is milder than A's. 1 candidate x 2 groups (T-bar, T all) noted.
Usage: bn_whale_share312.py DB OUT.json"""
import json, math, statistics as st, sys, time, os
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L

DAY = 86_400_000


def tday(d):
    if len(d) < 2 or not st.pstdev(d):
        return None
    return round(st.mean(d) / (st.pstdev(d) / math.sqrt(len(d))), 2)


def share_weights(rows):
    """rows of one trader sorted by t_in -> list of weights under the 2/n rule"""
    w, openl = [], {"LONG": [], "SHORT": []}
    for r in rows:
        lst = openl[r["side"]]
        lst[:] = [x for x in lst if x > r["t_in"]]
        n = len(lst) + 1
        w.append(2.0 / n if n >= 3 else 1.0)
        lst.append(r["t_out"])
    return w


def stats(rows, key):
    days = defaultdict(float)
    s = 0.0
    for r in rows:
        v = r["ret"] * r[key]
        s += v
        days[r["t_in"] // DAY] += v
    worst = min(days.values()) if days else 0.0
    cum, peak, mdd = 0.0, 0.0, 0.0
    for d in sorted(days):
        cum += days[d]
        peak = max(peak, cum)
        mdd = min(mdd, cum - peak)
    return {"sum": round(s, 1), "worst_day": round(worst, 1), "ratio": round(s / abs(worst), 2) if worst < 0 else None,
            "mdd": round(mdd, 1), "w_total": round(sum(r[key] for r in rows), 1)}


def report(name, rows):
    rows = sorted(rows, key=lambda r: r["t_in"])
    if not rows:
        print(f"::notice title=share312 {name}::empty")
        return {"n": 0}
    mid = rows[len(rows) // 2]["t_in"]
    O = {"n": len(rows), "reduced": sum(r["S"] < 1 for r in rows),
         "reduced_mean": round(st.mean([r["ret"] for r in rows if r["S"] < 1]), 3) if any(r["S"] < 1 for r in rows) else None,
         "full_mean": round(st.mean([r["ret"] for r in rows if r["S"] == 1]), 3)}
    for half, sel in (("h1", lambda r: r["t_in"] < mid), ("h2", lambda r: r["t_in"] >= mid), ("all", lambda r: True)):
        hs = [r for r in rows if sel(r)]
        H = {"n": len(hs), "A": stats(hs, "A"), "S": stats(hs, "S")}
        # per unit of risk: daily return scaled by the day's total weight
        dd = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
        for r in hs:
            x = dd[r["t_in"] // DAY]
            x[0] += r["ret"]; x[1] += r["ret"] * r["S"]; x[2] += 1; x[3] += r["S"]
        H["t_S_minus_A_per_risk"] = tday([b / ws - a / wa for a, b, wa, ws in dd.values()])
        H["days"] = len(dd)
        O[half] = H
    h1, h2, al = O["h1"], O["h2"], O["all"]
    ok_half = all(h["S"]["ratio"] is not None and h["A"]["ratio"] is not None and h["S"]["ratio"] > h["A"]["ratio"]
                  for h in (h1, h2))
    O["pass_S"] = bool(ok_half and al["S"]["worst_day"] > al["A"]["worst_day"])
    print(f"::notice title=share312 {name}::n {O['n']} reduced {O['reduced']} reduced_mean {O['reduced_mean']} full_mean {O['full_mean']}")
    for h in ("h1", "h2", "all"):
        x = O[h]
        print(f"::notice title=share312 {name} {h}::days {x['days']} n {x['n']} | A sum {x['A']['sum']} worst {x['A']['worst_day']} "
              f"ratio {x['A']['ratio']} mdd {x['A']['mdd']} | S sum {x['S']['sum']} worst {x['S']['worst_day']} ratio {x['S']['ratio']} "
              f"mdd {x['S']['mdd']} w {x['S']['w_total']} | t per risk {x['t_S_minus_A_per_risk']}")
    print(f"::notice title=share312 {name} verdict::pass S {O['pass_S']}")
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
                         "A": 1.0})
        mine.sort(key=lambda r: r["t_in"])
        for r, w in zip(mine, share_weights(mine)):
            r["S"] = w
        T.extend(mine)
    OUT = {"T_bar": report("T_bar %", [r for r in T if r["bar"]]), "T": report("T %", T)}
    print(f"::notice title=share312 verdict::S passes T-bar: {OUT['T_bar'].get('pass_S')}; T all: {OUT['T'].get('pass_S')}")
    json.dump(OUT, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
