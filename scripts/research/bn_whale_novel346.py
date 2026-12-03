"""Backlog 346 (03.12.2026 03:20 Athens): is a copy worse when the coin is NEW for the trader (no trips in that coin in
the 60 days before the entry) than when it is the trader's FAMILIAR coin (>= 3 trips in that coin in those 60 days)?
Research only; real rules and the desk are not touched.

Pre-registered before any result was seen:
 Book T (Binance lead traders, ws_trips + data/whale_trades, known leverage, closed >= 10 min ago), only copies where the
   trader passes the bar AT the moment of entry (same pit() as backlog 334/341). Copy mechanics as 341: in at the first
   5m bar >= open + 2 min, out at the first bar >= close + 2 min, stop -16 % from our entry, costs 0.20 %.
 Familiarity k = the trader's trips in the SAME coin opened in [t0 - 60 d, t0) and closed before t0.
   Group A (new) = k == 0; group B (familiar) = k >= 3; k in 1..2 is left out of the main test.
 MAIN (both sides together): A vs B ONLY inside cells side x BTC regime x ISO week (regime_cells.within_cell, clusters
   trader x coin x day). PASS = D < 0 in BOTH halves (median entry time, each half >= 15 A-copies inside used cells)
   AND t <= -2 on all AND the sign survives dropping the trader with the most A-copies. 1 test.
   Only then a demo variant «new coin for the trader = half size» on the desk is considered.
 Info only: each side separately; within-trader difference (traders with both groups, weight nA*nB/(nA+nB), t over
   traders); naive means for k = 0 / 1-2 / >= 3.
Usage: bn_whale_novel346.py DB OUT.json"""
import bisect, json, math, os, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from bn_whale_disp334 import pit, DAY
from bn_whale_stop337 import stop_px
from regime_cells import Regime, within_cell
from bn_whale_fear341 import test


def ok(O):
    try:
        return bool(all(O[h]["cells_used"] and O[h]["nA"] >= 15 and O[h]["D"] < 0 for h in ("h1", "h2"))
                    and O["all"]["t"] <= -2 and O["drop_top"]["D"] < 0)
    except (KeyError, TypeError):
        return False


def within_trader(rows):
    by = defaultdict(lambda: ([], []))
    for r in rows:
        by[r["tr"]][0 if r["grp"] else 1].append(r["ret"] * 100)
    ds, ws = [], []
    for A, B in by.values():
        if A and B:
            ds.append(sum(A) / len(A) - sum(B) / len(B)); ws.append(len(A) * len(B) / (len(A) + len(B)))
    if len(ds) < 3:
        return {"traders": len(ds)}
    W = sum(ws); m = sum(d * w for d, w in zip(ds, ws)) / W
    v = sum(w * (d - m) ** 2 for d, w in zip(ds, ws)) / W
    se = math.sqrt(v / (len(ds) - 1)) if v else float("nan")
    return {"traders": len(ds), "D": round(m, 3), "t": round(m / se, 2) if se else None,
            "neg": sum(d < 0 for d in ds)}


def main():
    db, out = sys.argv[1], sys.argv[2]
    reg = Regime(".")
    now = time.time() * 1000
    rows = [r for r in L.lev_trips(db) if r[6] <= now - 10 * L.MIN and r[8]]
    by = defaultdict(list)
    for r in rows:
        by[r[1]].append(r)
    okk, fam = {}, {}
    for tr, lst in by.items():
        lst.sort(key=lambda r: r[5])
        opens = [p[5] for p in lst]
        for k, (r, x) in enumerate(zip(lst, pit(lst))):
            okk[(r[0], r[1], r[2])] = x[0]
            lo = bisect.bisect_left(opens, r[5] - 60 * DAY)
            fam[(r[0], r[1], r[2])] = sum(1 for p in lst[lo:k] if p[3] == r[3] and p[6] < r[5])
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
        k = fam[(r[0], r[1], r[2])]
        res.append({"tr": r[1], "coin": r[3], "day": int(t_in // DAY), "side": r[4], "t": t_in, "ret": x["a"] / 100,
                    "k": k, "b": "0" if k == 0 else ("1-2" if k <= 2 else ">=3"), "grp": k == 0})
    print(f"copies with candles+regime {len(res)}", flush=True)
    O = {"copies": len(res), "naive": {}}
    for side in ("ALL", "LONG", "SHORT"):
        for b in ("0", "1-2", ">=3"):
            xs = [r["ret"] * 100 for r in res if r["b"] == b and side in ("ALL", r["side"])]
            O["naive"][f"{side} k{b}"] = {"n": len(xs), "mean": round(sum(xs) / len(xs), 3) if xs else None,
                                          "win": round(sum(v > 0 for v in xs) / len(xs), 3) if xs else None}
    main_rows = [r for r in res if r["b"] != "1-2"]
    O["main"] = test(main_rows, reg)
    O["info_long"] = test([r for r in main_rows if r["side"] == "LONG"], reg)
    O["info_short"] = test([r for r in main_rows if r["side"] == "SHORT"], reg)
    O["within_trader"] = within_trader(main_rows)
    O["pass"] = ok(O["main"])

    def f(o):
        if "all" not in o:
            return f"n {o.get('n')}"
        a, h1, h2 = o["all"], o["h1"], o["h2"]
        d = o.get("drop_top") or {}
        return (f"D {a['D']} t {a['t']} cells {a['cells_used']}/{a['cells']} nA {a['nA']} nB {a['nB']} naive {a['naive_d']} "
                f"| h1 D {h1['D']} t {h1['t']} nA {h1['nA']} | h2 D {h2['D']} t {h2['t']} nA {h2['nA']} "
                f"| drop top D {d.get('D')} t {d.get('t')} ({o['from']}..{o['mid']}..{o['to']})")
    print(f"::notice title=novel346 SUMMARY::pass {O['pass']} | MAIN new coin (k=0) vs familiar (k>=3) in cells: "
          f"{f(O['main'])} | within-trader {O['within_trader']}")
    print(f"::notice title=novel346 LONGS::{f(O['info_long'])}")
    print(f"::notice title=novel346 SHORTS::{f(O['info_short'])}")
    print("::notice title=novel346 NAIVE::" + " | ".join(f"{k}: n {v['n']} mean {v['mean']} win {v['win']}"
                                                         for k, v in O["naive"].items()))
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
