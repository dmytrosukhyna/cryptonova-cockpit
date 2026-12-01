"""Backlog 328 (01.12.2026): «встречный трейдер» on book T, only traders that pass the bar AT the moment of entry.

Follow-up of 321: on data/whale_trades 04-30.11 a copy is worse when another study trader holds the opposite side
(-1.06 pp, t -7.0 inside cells) on the whole pool, but not on bar-passing traders (953 copies, t -0.7).
Here: the longer book T and the point-in-time bar. Research only; real rules and the desk are not touched.

Pre-registered before any result was seen:
 Book T exactly as in 271/303 (ws_trips + data/whale_trades, known leverage, closed >= 10 min ago).
 Point-in-time bar of trader X at the open t0 of a trip: X's trips closed before t0 and opened in [t0 - 60 d, t0):
   >= 20 of them, win >= 70 %, PF >= 2, sum > 0 (trip return = side * (exit / entry - 1) * 100 - 0.20).
 Population = trips of X while X passes that bar.
 Copy = in at the first 5m bar >= open + 2 min, out at the first bar >= close + 2 min, stop -16 %, costs 0.20 % a
   round trip (bn_whale_liq271.one, variant a).
 Flag OPP = at t0 some OTHER trader of the book holds the same coin on the opposite side (his open < t0 < his close).
   Info only (not the test): OPP_BAR = such a trader also passes his own point-in-time bar; per side; source bn only.
 Measure: scripts/research/regime_cells.within_cell (cells side x BTC regime SMA50 x ISO week; clusters trader x coin x
   day), grp = OPP, so D = OPP - rest in pp per copy.
 Halves by the median entry time.
 Pass (only then a DEMO variant «half size when opposed» may be proposed): D < 0 in BOTH halves and t <= -2 on all.
 1 test (OPP on the bar population); everything else is reported as info.
Usage: bn_whale_opp328.py DB OUT.json"""
import bisect, json, os, sys, time
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from regime_cells import Regime, within_cell

DAY = 86_400_000


def tret(r):
    return (1 if r[4] == "LONG" else -1) * (r[8] / r[7] - 1) * 100 - L.RT


def pit_bar(lst):
    """lst of one trader sorted by open_t -> list of bools (passes the 60-day bar at each open)"""
    out, opens = [], [p[5] for p in lst]
    for k, r in enumerate(lst):
        t0 = r[5]
        lo = bisect.bisect_left(opens, t0 - 60 * DAY)
        xs = [tret(p) for p in lst[lo:k] if p[6] < t0]
        if len(xs) < 20:
            out.append(False)
            continue
        pos, neg = sum(x for x in xs if x > 0), -sum(x for x in xs if x < 0)
        out.append(sum(x > 0 for x in xs) / len(xs) >= 0.70 and (neg == 0 or pos / neg >= 2) and pos - neg > 0)
    return out


def cell(name, rows, reg, key):
    if len(rows) < 20:
        print(f"::notice title=opp328 {name}::few rows {len(rows)}")
        return {"n": len(rows)}
    rows = sorted(rows, key=lambda r: r["t"])
    mid = rows[len(rows) // 2]["t"]
    O = {"n": len(rows), "flag_share": round(sum(r[key] for r in rows) / len(rows), 3),
         "from": time.strftime("%Y-%m-%d", time.gmtime(rows[0]["t"] / 1000)),
         "mid": time.strftime("%Y-%m-%d", time.gmtime(mid / 1000)),
         "to": time.strftime("%Y-%m-%d", time.gmtime(rows[-1]["t"] / 1000))}
    for h, sel in (("all", lambda r: True), ("h1", lambda r: r["t"] < mid), ("h2", lambda r: r["t"] >= mid)):
        rs = [dict(r, grp=r[key]) for r in rows if sel(r)]
        O[h] = within_cell(rs, reg)
        a = [r["ret"] * 100 for r in rs if r[key]]
        b = [r["ret"] * 100 for r in rs if not r[key]]
        O[h]["mean_flag"] = round(sum(a) / len(a), 3) if a else None
        O[h]["mean_rest"] = round(sum(b) / len(b), 3) if b else None
        x = O[h]
        print(f"::notice title=opp328 {name} {h}::n {len(rs)} flag {len(a)} (mean {x['mean_flag']}) rest {len(b)} (mean {x['mean_rest']}) | "
              f"naive {x.get('naive_d')} t {x.get('naive_t')} | in cells D {x.get('D')} t {x.get('t')} "
              f"cells {x.get('cells_used')}/{x.get('cells')} nA {x.get('nA')} nB {x.get('nB')}")
    return O


def main():
    db, out = sys.argv[1], sys.argv[2]
    reg = Regime(".")
    now = time.time() * 1000
    rows = [r for r in L.lev_trips(db) if r[6] <= now - 10 * L.MIN and r[8]]
    by = defaultdict(list)
    for r in rows:
        by[r[1]].append(r)
    by_coin = defaultdict(list)
    for lst in by.values():
        lst.sort(key=lambda r: r[5])
    barflag = {}
    for tr, lst in by.items():
        for r, b in zip(lst, pit_bar(lst)):
            barflag[(r[0], r[1], r[2])] = b
            by_coin[r[3]].append(r)
    copen, cmax = {}, {}
    for c, lst in by_coin.items():
        lst.sort(key=lambda r: r[5])
        copen[c] = [r[5] for r in lst]
        cmax[c] = max(r[6] - r[5] for r in lst)
    pop = [r for r in rows if barflag[(r[0], r[1], r[2])]]
    print(f"book T trips {len(rows)}, traders {len(by)}, bar-at-entry trips {len(pop)} "
          f"of {len({r[1] for r in pop})} traders", flush=True)
    for r in pop:
        L.want(r[3], r[5] - L.H, r[6] + L.H)
    res = []
    for n, r in enumerate(sorted(pop, key=lambda r: r[3])):
        S = L.ser(r[3])
        if not S:
            continue
        x = L.one(S, r[4], None, r[5] + L.DELAY, r[6] + L.DELAY, r[7], float(r[10]))
        if not x:
            continue
        t0 = r[5]
        cl = by_coin[r[3]]
        lo, hi = bisect.bisect_left(copen[r[3]], t0 - cmax[r[3]] - 1), bisect.bisect_left(copen[r[3]], t0)
        peers = [p for p in cl[lo:hi] if p[1] != r[1] and p[5] < t0 < p[6] and p[4] != r[4]]
        res.append({"tr": r[1], "coin": r[3], "day": t0 // DAY, "side": r[4], "t": t0 + L.DELAY, "ret": x["a"] / 100,
                    "src": r[0], "opp": bool(peers), "opp_bar": any(barflag[(p[0], p[1], p[2])] for p in peers)})
    print(f"copies with candles {len(res)}", flush=True)
    O = {"main": cell("OPP bar-pop", res, reg, "opp"),
         "info_opp_bar": cell("OPP_BAR bar-pop", res, reg, "opp_bar"),
         "info_long": cell("OPP longs", [r for r in res if r["side"] == "LONG"], reg, "opp"),
         "info_short": cell("OPP shorts", [r for r in res if r["side"] == "SHORT"], reg, "opp"),
         "info_bn": cell("OPP src bn", [r for r in res if r["src"] == "bn"], reg, "opp")}
    m = O["main"]
    ok = bool(m.get("h1") and all(m[h].get("D") is not None and m[h]["D"] < 0 for h in ("h1", "h2"))
              and m["all"].get("t") is not None and m["all"]["t"] <= -2)
    O["pass"] = ok
    print(f"::notice title=opp328 verdict::pass {ok} (D<0 both halves and t<=-2 on all, cells side x regime x week)")
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
