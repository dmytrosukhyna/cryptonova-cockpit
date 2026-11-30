"""Backlog 317 (30.11.2026): where do copies far beyond the -16 % stop come from in the Binance history book?
Research only (housekeeping of the research tools); real rules and the engine are not touched.

Why: item 311 found one LONG copy with «own exit» -87.9 % although the stop is -16 %.  copy2 (bn_whale_fastexit.py)
fills a stop at the OPEN of the first 5-min bar beyond the stop when that open already gapped through it.  A real gap is
possible, but -88 % on a USDT-M perpetual in one 5-min bar is far more likely an archive artefact (missing days, a symbol
re-listed with a new price scale, a month file spliced with another contract).

Pre-registered (written before any result was seen):
 Book: exactly as backlog 165/311 (ws_trips src 'bn', decisions merged within 4 h per coin+side, 60-day bar walk-forward,
   copy +2 min, stop -16 %, costs 0.11 % + funding) — every bar-passing decision, no lock/sizing simulation.
 For each copy: price part p = s*(b/a-1)*100, funding part f.  OUTLIER = p < -(16+5) (more than 5 p.p. beyond the stop)
   or |f| > 10.
 For every outlier, at the stop bar q: previous bar close pc, open o, time gap to the previous bar (dt), and the price one
   day later (c1d).  Class:
   «hole»    — dt > 1 h (bars missing in the archive: the fill is not observable);
   «spike»   — |o/pc-1| > 15 % and c1d is back within 5 % of pc (a one-bar artefact or a squeeze that fully reverted);
   «rescale» — |o/pc-1| > 50 % and it does NOT revert (contract re-listed / redenominated);
   «real»    — everything else (a genuine gap; kept as is).
 Decision rule (fixed now): if any outlier is hole/spike/rescale, propose a guard for copy2: when the stop bar starts > 1 h
   after the previous bar, or |o/pc-1| > 50 %, fill at the stop level and mark the copy «data» (counted, reported).  Report
   the book's mean copy return and the LONG/SHORT means with and without that guard, so the effect on 165/271/302/311
   conclusions is visible.  No conclusion of an earlier item is rewritten here; the numbers are added beside them.
Usage: bn_whale_gap317.py DB OUT.json"""
import bisect, json, math, os, sqlite3, statistics as st, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_stops as B

DAY, H, MIN = 86_400_000, 3_600_000, 60_000
STOP = 16.0


def copy_parts(S, side, t_in, t_out, guard=False):
    i, j = B.bar_at(S, t_in), B.bar_at(S, t_out)
    if i is None or j is None or j <= i:
        return None
    s = 1 if side == "LONG" else -1
    ts = S["t"]
    a = S["k"][ts[i]][0]; b = S["k"][ts[j]][0]; te = ts[j]; q_hit = None; flag = None
    lvl = a * (1 - s * STOP / 100)
    for q in range(i, j):
        o, h, l, c = S["k"][ts[q]]
        if (s > 0 and l <= lvl) or (s < 0 and h >= lvl):
            gapped = q > i and ((s > 0 and o < lvl) or (s < 0 and o > lvl))
            b = o if gapped else lvl
            if gapped and guard:
                pc = S["k"][ts[q - 1]][3]
                if ts[q] - ts[q - 1] > H or abs(o / pc - 1) > 0.5:
                    b = lvl; flag = "data"
            te = ts[q]; q_hit = q; break
    f = sum(r for tt, r in S["fund"] if ts[i] < tt <= te) * 100 * s
    return {"a": a, "b": b, "te": te, "q": q_hit, "i": i, "j": j, "p": s * (b / a - 1) * 100, "f": f,
            "ret": s * (b / a - 1) * 100 - B.COST - f, "flag": flag}


def candidates(db):
    c = sqlite3.connect(db)
    rows = c.execute("SELECT trader, coin, side, open_t, close_t, pnl FROM ws_trips WHERE src='bn' AND close_t > 0 ORDER BY trader, open_t").fetchall()
    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    cand = []
    for tr, lst in by.items():
        cur, mine = {}, []
        for r in lst:
            k = (r[1], r[2]); e = cur.get(k)
            if e and r[3] - e["open_t"] <= 4 * H:
                e["g"].append(r)
            else:
                e = {"w": tr, "coin": r[1], "side": r[2], "open_t": r[3], "g": [r]}; cur[k] = e; mine.append(e)
        for e in mine:
            e["close_t"] = max(x[4] for x in e["g"]); e["pnl"] = sum(x[5] or 0 for x in e["g"])
        mine.sort(key=lambda e: e["open_t"])
        done = []
        for e in mine:
            t0 = e["open_t"]
            pri = [d for d in done if d[1] < t0 and d[0] >= t0 - 60 * DAY]
            bar = False
            if len(pri) >= 20:
                wins = sum(1 for d in pri if d[2] > 0); gp = sum(d[2] for d in pri if d[2] > 0); gl = -sum(d[2] for d in pri if d[2] < 0)
                bar = wins / len(pri) >= 0.70 and (gp / gl if gl > 0 else 99) >= 2 and gp - gl > 0
            done.append((t0, e["close_t"], e["pnl"]))
            if bar and e["close_t"] - t0 > 2 * MIN:
                cand.append(e)
    return cand


def iso(t):
    return time.strftime("%Y-%m-%d %H:%M", time.gmtime(t / 1000))


def summ(xs):
    if not xs:
        return {"n": 0}
    sd = st.pstdev(xs) if len(xs) > 1 else 0
    return {"n": len(xs), "mean": round(st.mean(xs), 3), "t": round(st.mean(xs) / (sd / math.sqrt(len(xs))), 2) if sd else None,
            "min": round(min(xs), 2)}


def main():
    db, out = sys.argv[1], sys.argv[2]
    cand = candidates(db)
    print(f"bn bar-passing decisions: {len(cand)}", flush=True)
    syms = defaultdict(list)
    for e in cand:
        syms[e["coin"] + "USDT"].append(e)
    data = {sym: B.load_sym(sym, min(x["open_t"] for x in es) - DAY, max(x["close_t"] for x in es) + 2 * DAY) for sym, es in syms.items()}
    rows, outl = [], []
    for e in cand:
        S = data.get(e["coin"] + "USDT")
        if not S:
            continue
        v = copy_parts(S, e["side"], e["open_t"] + 2 * MIN, e["close_t"] + 2 * MIN)
        g = copy_parts(S, e["side"], e["open_t"] + 2 * MIN, e["close_t"] + 2 * MIN, guard=True)
        if v is None or not math.isfinite(v["ret"]):
            continue
        ts = S["t"]
        # holes inside the holding window (any, not only at the stop)
        holes = [(ts[q - 1], ts[q]) for q in range(v["i"] + 1, (v["q"] if v["q"] is not None else v["j"]) + 1) if ts[q] - ts[q - 1] > H]
        r = {"w": e["w"][-6:], "coin": e["coin"], "side": e["side"], "t_in": iso(e["open_t"] + 2 * MIN), "t_out": iso(v["te"]),
             "p": round(v["p"], 2), "f": round(v["f"], 2), "ret": round(v["ret"], 3), "ret_g": round(g["ret"], 3), "flag": g["flag"],
             "stopped": v["q"] is not None, "holes": len(holes), "hole_h": round(max((b - a for a, b in holes), default=0) / H, 1)}
        rows.append(r)
        if v["p"] < -(STOP + 5) or abs(v["f"]) > 10:
            q = v["q"]; d = dict(r)
            if q is not None and q > 0:
                pc = S["k"][ts[q - 1]][3]; o = S["k"][ts[q]][0]
                k1 = bisect.bisect_left(ts, ts[q] + DAY)
                c1d = S["k"][ts[min(k1, len(ts) - 1)]][3]
                dt = ts[q] - ts[q - 1]
                jump = o / pc - 1
                if dt > H:
                    cls = "hole"
                elif abs(jump) > 0.15 and abs(c1d / pc - 1) <= 0.05:
                    cls = "spike"
                elif abs(jump) > 0.5:
                    cls = "rescale"
                else:
                    cls = "real"
                d.update({"stop_bar": iso(ts[q]), "prev_bar": iso(ts[q - 1]), "dt_h": round(dt / H, 2), "prev_close": pc, "open": o,
                          "jump_pct": round(jump * 100, 2), "close_1d": c1d, "back_1d_pct": round((c1d / pc - 1) * 100, 2),
                          "entry": v["a"], "class": cls})
            else:
                d.update({"class": "funding" if abs(v["f"]) > 10 else "no-stop-bar"})
            outl.append(d)
    by_side = lambda key: {sd: summ([r[key] for r in rows if r["side"] == sd]) for sd in ("LONG", "SHORT")}
    O = {"decisions": len(cand), "copies": len(rows), "symbols": len(data), "symbols_missing": sum(1 for v in data.values() if not v),
         "outliers": outl, "classes": Counter(o["class"] for o in outl),
         "guard_changed": sum(1 for r in rows if r["flag"]),
         "copies_with_hole": sum(1 for r in rows if r["holes"]), "hole_h_max": max((r["hole_h"] for r in rows), default=0),
         "all": {"as_is": summ([r["ret"] for r in rows]), "guard": summ([r["ret_g"] for r in rows])},
         "side_as_is": by_side("ret"), "side_guard": by_side("ret_g"),
         "worst10": sorted(rows, key=lambda r: r["ret"])[:10]}
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)
    print(f"::notice title=gap317 summary::copies {len(rows)}, outliers {len(outl)} {dict(O['classes'])}, guard changed {O['guard_changed']}, "
          f"copies with >1h hole {O['copies_with_hole']} (max {O['hole_h_max']} h); all as-is {O['all']['as_is']} guard {O['all']['guard']}")
    print(f"::notice title=gap317 sides::as-is {O['side_as_is']} | guard {O['side_guard']}")
    for o in outl[:12]:
        print(f"::notice title=gap317 outlier::{json.dumps(o, ensure_ascii=False, default=str)[:900]}")


if __name__ == "__main__":
    main()
