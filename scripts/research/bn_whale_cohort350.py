"""Backlog 350 (04.12.2026 09:20 Athens): «when to stop copying a wallet» — exit signals from the cohort layer
(Coinmarketman blog: loss streak, size growth against the trader's own history, a fall out of the profitable cohort).
Is a copy taken AFTER such a signal worse than the other copies? Research only; real rules and the desk are not touched.

Pre-registered before any result was seen (signals use only the trader's trips CLOSED before the entry t0):
 Book T (Binance lead traders, ws_trips + data/whale_trades, known leverage, closed >= 10 min ago), only copies where the
   trader passes the bar AT the moment of entry (same pit() as backlog 334/341/346) — i.e. the trader is still on the list
   between reviews. Copy mechanics as 341/346: in at the first 5m bar >= open + 2 min, out at the first bar >= close + 2 min,
   stop -16 % from our entry, costs 0.20 %.
 S1 loss streak  = the trader's last 3 closed trips (by close time) all have trip return <= 0.
 S2 size growth  = this trip's notional > 2 x the median notional of his trips closed in [t0 - 60 d, t0) (>= 10 such trips).
 S3 cohort drop  = sum of trip returns of his trips closed in [t0 - 14 d, t0) < 0 (>= 3 such trips).
 Group A (signal) = S1 or S2 or S3; group B = none.
 MAIN (both sides): A vs B ONLY inside cells side x BTC regime x ISO week (clusters trader x coin x day).
   PASS = D < 0 in BOTH halves (median entry time, each half >= 15 A-copies inside used cells) AND t <= -2 on all
   AND the sign survives dropping the trader with the most A-copies AND within-trader D < 0. 1 test.
   Only then a demo variant «signal on = half size / skip» on the desk is considered.
 Info only: S1, S2, S3 each alone vs B; each side; naive means.
Usage: bn_whale_cohort350.py DB OUT.json"""
import bisect, json, os, statistics as st, sys, time
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from bn_whale_disp334 import pit, tret, DAY
from bn_whale_stop337 import stop_px
from regime_cells import Regime
from bn_whale_fear341 import test
from bn_whale_novel346 import within_trader


def ok(O, wt):
    try:
        return bool(all(O[h]["cells_used"] and O[h]["nA"] >= 15 and O[h]["D"] < 0 for h in ("h1", "h2"))
                    and O["all"]["t"] <= -2 and O["drop_top"]["D"] < 0 and (wt.get("D") or 0) < 0)
    except (KeyError, TypeError):
        return False


def signals(lst, k):
    r = lst[k]; t0 = r[5]
    closed = sorted((p for p in lst[:k] if p[6] < t0), key=lambda p: p[6])
    s1 = len(closed) >= 3 and all(tret(p) <= 0 for p in closed[-3:])
    w60 = [p for p in closed if p[6] >= t0 - 60 * DAY and p[9]]
    s2 = False
    if len(w60) >= 10 and r[9]:
        med = st.median(float(p[9]) for p in w60)
        s2 = med > 0 and float(r[9]) > 2 * med
    w14 = [tret(p) for p in closed if p[6] >= t0 - 14 * DAY]
    s3 = len(w14) >= 3 and sum(w14) < 0
    return s1, s2, s3


def main():
    db, out = sys.argv[1], sys.argv[2]
    reg = Regime(".")
    now = time.time() * 1000
    rows = [r for r in L.lev_trips(db) if r[6] <= now - 10 * L.MIN and r[8]]
    by = defaultdict(list)
    for r in rows:
        by[r[1]].append(r)
    okk, sig = {}, {}
    for tr, lst in by.items():
        lst.sort(key=lambda r: r[5])
        for k, (r, x) in enumerate(zip(lst, pit(lst))):
            okk[(r[0], r[1], r[2])] = x[0]
            if x[0]:
                sig[(r[0], r[1], r[2])] = signals(lst, k)
    pop = [r for r in rows if okk[(r[0], r[1], r[2])]]
    print(f"book T trips {len(rows)}, traders {len(by)}, bar-at-entry {len(pop)}", flush=True)
    for r in pop:
        L.want(r[3], r[5] - L.H, r[6] + L.H)
    res = []
    for r in sorted(pop, key=lambda r: r[3]):
        S = L.ser(r[3])
        if not S:
            continue
        t_in, t_out = r[5] + L.DELAY, r[6] + L.DELAY
        i = L.B.bar_at(S, t_in)
        if i is None:
            continue
        e = S["k"][S["t"][i]][0]
        x = L.one(S, r[4], e, t_in, t_out, r[7], float(r[10]), stop_px(e, r[4], 16.0))
        if not x or reg(t_in) is None:
            continue
        s1, s2, s3 = sig[(r[0], r[1], r[2])]
        res.append({"tr": r[1], "coin": r[3], "day": int(t_in // DAY), "side": r[4], "t": t_in, "ret": x["a"] / 100,
                    "s1": s1, "s2": s2, "s3": s3, "grp": bool(s1 or s2 or s3)})
    print(f"copies with candles+regime {len(res)}", flush=True)
    O = {"copies": len(res), "naive": {}}
    for side in ("ALL", "LONG", "SHORT"):
        for name, f in (("A", lambda r: r["grp"]), ("B", lambda r: not r["grp"]), ("S1", lambda r: r["s1"]),
                        ("S2", lambda r: r["s2"]), ("S3", lambda r: r["s3"])):
            xs = [r["ret"] * 100 for r in res if f(r) and side in ("ALL", r["side"])]
            O["naive"][f"{side} {name}"] = {"n": len(xs), "mean": round(sum(xs) / len(xs), 3) if xs else None,
                                            "win": round(sum(v > 0 for v in xs) / len(xs), 3) if xs else None}
    O["main"] = test(res, reg)
    O["within_trader"] = within_trader(res)
    O["info_long"] = test([r for r in res if r["side"] == "LONG"], reg)
    O["info_short"] = test([r for r in res if r["side"] == "SHORT"], reg)
    for s in ("s1", "s2", "s3"):
        O["info_" + s] = test([{**r, "grp": r[s]} for r in res if r[s] or not r["grp"]], reg)
    O["pass"] = ok(O["main"], O["within_trader"])

    def f(o):
        if "all" not in o:
            return f"n {o.get('n')}"
        a, h1, h2 = o["all"], o["h1"], o["h2"]
        d = o.get("drop_top") or {}
        return (f"D {a['D']} t {a['t']} cells {a['cells_used']}/{a['cells']} nA {a['nA']} nB {a['nB']} naive {a['naive_d']} "
                f"| h1 D {h1['D']} t {h1['t']} nA {h1['nA']} | h2 D {h2['D']} t {h2['t']} nA {h2['nA']} "
                f"| drop top D {d.get('D')} t {d.get('t')} ({o['from']}..{o['mid']}..{o['to']})")
    print(f"::notice title=cohort350 SUMMARY::pass {O['pass']} | MAIN signal (S1|S2|S3) vs none in cells: "
          f"{f(O['main'])} | within-trader {O['within_trader']}")
    for s, nm in (("s1", "S1 loss streak 3"), ("s2", "S2 size > 2x median"), ("s3", "S3 14d sum < 0")):
        print(f"::notice title=cohort350 {nm}::{f(O['info_' + s])}")
    print(f"::notice title=cohort350 LONGS::{f(O['info_long'])}")
    print(f"::notice title=cohort350 SHORTS::{f(O['info_short'])}")
    print("::notice title=cohort350 NAIVE::" + " | ".join(f"{k}: n {v['n']} mean {v['mean']} win {v['win']}"
                                                         for k, v in O["naive"].items()))
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
