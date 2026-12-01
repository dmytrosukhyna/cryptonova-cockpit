"""Backlog 334 (01.12.2026): «disposition effect» on book T (Schatzmann & Haslhofer, arXiv 2010.12415 — BTC investors
hold losing positions longer than winning ones). Only traders that pass the bar AT the moment of entry.
Research only; real rules and the desk are not touched.

Pre-registered before any result was seen:
 Book T, point-in-time bar, copy mechanics exactly as backlog 328/332 (bn_whale_rev332.py):
   ws_trips + data/whale_trades, known leverage, closed >= 10 min ago; bar = X's trips closed before t0 and opened in
   [t0 - 60 d, t0): >= 20, win >= 70 %, PF >= 2, sum > 0 (trip return after 0.20 %); copy in at first 5m bar >= open + 2 min,
   out at first bar >= close + 2 min, stop -16 %, costs 0.20 % (bn_whale_liq271.one, variant a).
 Point-in-time hold medians of the trader (same 60-day window, closed before t0): W = median hold of winning trips,
   Lm = median hold of losing trips; needs >= 5 wins and >= 3 losses, else the copy is skipped.
 GATE (the premise): median over copies of Lm / W >= 2.
 TEST: T* = t0 + 2 x W. A copy is a «survivor» if the trader still holds at T* and our copy was not stopped before T*.
   R = (return holding to the trader's exit) - (return exiting at the first bar >= T* + 2 min), same costs both ways,
   so R is the value of holding on (R < 0 means a time exit at 2 x W would have helped).
   Clusters trader x coin x day (mean R per cluster), t over clusters; halves by the median entry time.
 PASS (only then a DEMO variant «time exit at 2 x the trader's median winning hold»): GATE and
   mean R < 0 in BOTH halves and t <= -2 on all. 1 test.
 Info only: survivors vs the rest on the full copy return inside cells side x BTC regime x week (regime_cells);
   R per side; R at 1.5 x W and 3 x W.
Usage: bn_whale_disp334.py DB OUT.json"""
import bisect, json, math, os, statistics as st, sys, time
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from regime_cells import Regime, within_cell

DAY = 86_400_000
LINES = []


def tret(r):
    return (1 if r[4] == "LONG" else -1) * (r[8] / r[7] - 1) * 100 - L.RT


def pit(lst):
    """lst of one trader sorted by open_t -> list of (bar_ok, W, Lm) at each open"""
    out, opens = [], [p[5] for p in lst]
    for k, r in enumerate(lst):
        t0 = r[5]
        lo = bisect.bisect_left(opens, t0 - 60 * DAY)
        ps = [p for p in lst[lo:k] if p[6] < t0]
        xs = [tret(p) for p in ps]
        if len(xs) < 20:
            out.append((False, None, None))
            continue
        pos, neg = sum(x for x in xs if x > 0), -sum(x for x in xs if x < 0)
        ok = sum(x > 0 for x in xs) / len(xs) >= 0.70 and (neg == 0 or pos / neg >= 2) and pos - neg > 0
        hw = [p[6] - p[5] for p, x in zip(ps, xs) if x > 0]
        hl = [p[6] - p[5] for p, x in zip(ps, xs) if x <= 0]
        if len(hw) < 5 or len(hl) < 3:
            out.append((ok, None, None))
            continue
        out.append((ok, st.median(hw), st.median(hl)))
    return out


def ctest(rows, key):
    """cluster t-test of mean(key) vs 0; clusters trader x coin x day"""
    cl = defaultdict(list)
    for r in rows:
        cl[(r["tr"], r["coin"], r["day"])].append(r[key])
    xs = [sum(v) / len(v) for v in cl.values()]
    if len(xs) < 5:
        return {"n": len(rows), "clusters": len(xs), "mean": None, "t": None}
    m = sum(xs) / len(xs)
    sd = st.stdev(xs)
    return {"n": len(rows), "clusters": len(xs), "mean": round(m, 3),
            "t": round(m / (sd / math.sqrt(len(xs))), 2) if sd else None,
            "mean_copy": round(sum(r[key] for r in rows) / len(rows), 3)}


def halves(name, rows, key):
    if len(rows) < 20:
        LINES.append((True, f"title=disp334 {name}::few rows {len(rows)}"))
        return {"n": len(rows)}
    rows = sorted(rows, key=lambda r: r["t"])
    mid = rows[len(rows) // 2]["t"]
    O = {"mid": time.strftime("%Y-%m-%d", time.gmtime(mid / 1000)),
         "from": time.strftime("%Y-%m-%d", time.gmtime(rows[0]["t"] / 1000)),
         "to": time.strftime("%Y-%m-%d", time.gmtime(rows[-1]["t"] / 1000))}
    for h, sel in (("all", lambda r: True), ("h1", lambda r: r["t"] < mid), ("h2", lambda r: r["t"] >= mid)):
        O[h] = ctest([r for r in rows if sel(r)], key)
    return O


def main():
    db, out = sys.argv[1], sys.argv[2]
    reg = Regime(".")
    now = time.time() * 1000
    rows = [r for r in L.lev_trips(db) if r[6] <= now - 10 * L.MIN and r[8]]
    by = defaultdict(list)
    for r in rows:
        by[r[1]].append(r)
    info = {}
    for tr, lst in by.items():
        lst.sort(key=lambda r: r[5])
        for r, x in zip(lst, pit(lst)):
            info[(r[0], r[1], r[2])] = x
    pop = [r for r in rows if info[(r[0], r[1], r[2])][0]]
    usable = [r for r in pop if info[(r[0], r[1], r[2])][1]]
    print(f"book T trips {len(rows)}, traders {len(by)}, bar-at-entry {len(pop)}, with W/Lm {len(usable)} "
          f"of {len({r[1] for r in usable})} traders", flush=True)
    for r in usable:
        L.want(r[3], r[5] - L.H, r[6] + L.H)
    res = []
    for r in sorted(usable, key=lambda r: r[3]):
        S = L.ser(r[3])
        if not S:
            continue
        _, W, Lm = info[(r[0], r[1], r[2])]
        t_in, t_out = r[5] + L.DELAY, r[6] + L.DELAY
        x = L.one(S, r[4], None, t_in, t_out, r[7], float(r[10]))
        if not x:
            continue
        d = {"tr": r[1], "coin": r[3], "day": r[5] // DAY, "side": r[4], "t": t_in, "ret": x["a"] / 100,
             "full": x["a"], "W_h": W / 3.6e6, "ratio": Lm / W if W else None}
        for k, mult in (("s2", 2.0), ("s15", 1.5), ("s3", 3.0)):
            ts = r[5] + mult * W
            d[k] = False
            if r[6] > ts:
                y = L.one(S, r[4], None, t_in, int(ts) + L.DELAY, r[7], float(r[10]))
                if y and y["a"] > -L.STOP + 0.01 and int(ts) + L.DELAY < t_out:
                    d[k] = True
                    d["R" + k[1:]] = x["a"] - y["a"]
        res.append(d)
    print(f"copies with candles {len(res)}", flush=True)
    ratios = [r["ratio"] for r in res if r["ratio"]]
    gmed = st.median(ratios) if ratios else None
    gate = bool(gmed and gmed >= 2)
    O = {"copies": len(res), "gate_median_ratio": round(gmed, 2) if gmed else None, "gate": gate,
         "share_ratio_ge2": round(sum(x >= 2 for x in ratios) / len(ratios), 3) if ratios else None,
         "median_W_hours": round(st.median(r["W_h"] for r in res), 2) if res else None}
    tr_ratio = {}
    for r in res:
        tr_ratio.setdefault(r["tr"], []).append(r["ratio"])
    O["traders_median_ratio"] = round(st.median(st.median(v) for v in tr_ratio.values()), 2) if tr_ratio else None
    surv = [r for r in res if r["s2"]]
    O["main"] = halves("R@2W survivors", surv, "R2")
    O["info_R15"] = halves("R@1.5W", [r for r in res if r["s15"]], "R15")
    O["info_R3"] = halves("R@3W", [r for r in res if r["s3"]], "R3")
    O["info_long"] = halves("R@2W longs", [r for r in surv if r["side"] == "LONG"], "R2")
    O["info_short"] = halves("R@2W shorts", [r for r in surv if r["side"] == "SHORT"], "R2")
    O["info_cells"] = within_cell([dict(r, grp=r["s2"]) for r in res], reg)
    m = O["main"]
    ok = bool(gate and m.get("h1") and all(m[h].get("mean") is not None and m[h]["mean"] < 0 for h in ("h1", "h2"))
              and m["all"].get("t") is not None and m["all"]["t"] <= -2)
    O["pass"] = ok

    def f(o):
        if "all" not in o:
            return f"n {o.get('n')}"
        a, h1, h2 = o["all"], o["h1"], o["h2"]
        return (f"n {a['n']} cl {a['clusters']} R {a['mean']} t {a['t']} | h1 {h1['mean']} t {h1['t']} | "
                f"h2 {h2['mean']} t {h2['t']} ({o['from']}..{o['mid']}..{o['to']})")
    c = O["info_cells"]
    print(f"::notice title=disp334 SUMMARY::pass {ok} | gate median Lm/W {O['gate_median_ratio']} (traders "
          f"{O['traders_median_ratio']}, share>=2 {O['share_ratio_ge2']}, W med {O['median_W_hours']} h) | "
          f"MAIN R@2W {f(m)} | R@1.5W {f(O['info_R15'])} | R@3W {f(O['info_R3'])} | "
          f"longs {f(O['info_long'])} | shorts {f(O['info_short'])} | cells surv-vs-rest D {c.get('D')} t {c.get('t')} "
          f"nA {c.get('nA')} nB {c.get('nB')}")
    for imp, ln in LINES:
        print(("::notice " if imp else "") + ln)
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
