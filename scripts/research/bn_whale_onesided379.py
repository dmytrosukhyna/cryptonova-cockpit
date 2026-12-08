"""Backlog 379 (08.12.2026): one-sided traders at reversals — copy result when BTC's fast regime M7 is AGAINST the
trader's dominant side vs WITH it, on the Binance history book (book T).
Research only; real rules and money are not touched (copies are paused anyway: fut_pause_1203).

Why: baliangjiadi (entered list A 06.12) is ~97 % shorts at 50x and holds ~10 days.  Item 375 looked at side x M7 over
ALL traders and found no regime effect; this asks the narrower question for one-sided traders only.

Pre-registered (written before any result was seen):
 Book and per-copy simulation exactly as backlog 375 (bn_whale_m7side375 / 165 copy2): ws_trips src 'bn', decisions merged
   within 4 h per coin+side, live 60-day bar (>= 20 prior decisions, win rate >= 70 %, PF >= 2, net > 0), copy +2 min,
   exit = trader exit +2 min or our stop -16 %, costs 0.11 % + funding.  Return in % of notional.
 One-sided (no look-ahead): among the trader's decisions OPENED in the 60 days before this one (the same >= 20 that the
   bar uses), share of one side >= 90 %.  The copy is counted only if it is on that dominant side (a rare off-side
   decision is reported separately).  Dominant side LONG / SHORT.
 M7 = BTC daily close of the last full UTC day before the copy / close 7 days earlier - 1.
 AGAINST = (dominant SHORT and M7 > 0) or (dominant LONG and M7 < 0); WITH = the opposite sign.
 Gate (threshold of the desk, -5 p.p. of margin at 5x = -1.0 p.p. of notional):
   n(AGAINST) >= 30 and n(WITH) >= 30; PF(AGAINST) < 1; mean(AGAINST) - mean(WITH) <= -1.0 with Welch t <= -2;
   the same sign of the gap (<= 0) in both halves (halves by median entry time of the one-sided copies) and t by day <= -1.
   Candidate «copy one-sided traders only when M7 is not against their side» only if all hold.  Otherwise nothing.
 Reported, not decisive: per-side-of-dominance breakdown, number of one-sided traders, off-side copies, top-10 pool.
Usage: bn_whale_onesided379.py DB OUT.json"""
import json, math, os, sqlite3, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_stops as B
import bn_whale_fastexit as FE
import bn_whale_m7side375 as M

DAY, H, MIN = 86_400_000, 3_600_000, 60_000
THR, SHARE = -1.0, 0.90


def cmp(a_rows, w_rows):
    A = [r["ret"] for r in a_rows]; W = [r["ret"] for r in w_rows]
    return {"against": M.stats(A), "with": M.stats(W),
            "diff": round(st.mean(A) - st.mean(W), 3) if A and W else None, "t": M.welch(A, W)}


def day_t(a_rows, w_rows):
    da, dw = defaultdict(list), defaultdict(list)
    for r in a_rows:
        da[r["t"] // DAY].append(r["ret"])
    for r in w_rows:
        dw[r["t"] // DAY].append(r["ret"])
    A = [st.mean(v) for v in da.values()]; W = [st.mean(v) for v in dw.values()]
    return {"days_a": len(A), "days_w": len(W), "diff": round(st.mean(A) - st.mean(W), 3) if A and W else None,
            "t": M.welch(A, W)}


def analyse(rows, tag):
    rows = sorted([r for r in rows if r["m7"] is not None and r["m7"] != 0], key=lambda r: r["t"])
    on = [r for r in rows if r["side"] == r["dom"]]
    off = [r for r in rows if r["side"] != r["dom"]]
    ag = lambda r: (r["dom"] == "SHORT" and r["m7"] > 0) or (r["dom"] == "LONG" and r["m7"] < 0)
    A = [r for r in on if ag(r)]; W = [r for r in on if not ag(r)]
    O = {"copies": len(on), "off_side": M.stats([r["ret"] for r in off]),
         "traders": len({r["w"] for r in on}), "all": cmp(A, W), "by_day": day_t(A, W)}
    if on:
        mid = on[len(on) // 2]["t"]
        O["h1"] = cmp([r for r in A if r["t"] < mid], [r for r in W if r["t"] < mid])
        O["h2"] = cmp([r for r in A if r["t"] >= mid], [r for r in W if r["t"] >= mid])
    for d in ("LONG", "SHORT"):
        O["dom_" + d] = cmp([r for r in A if r["dom"] == d], [r for r in W if r["dom"] == d])
        O["dom_" + d]["traders"] = len({r["w"] for r in on if r["dom"] == d})
    a = O["all"]
    g = (a["against"]["n"] >= 30 and a["with"]["n"] >= 30 and a["against"].get("pf") is not None and a["against"]["pf"] < 1
         and a["diff"] is not None and a["diff"] <= THR and a["t"] is not None and a["t"] <= -2
         and all(O[h]["diff"] is not None and O[h]["diff"] <= 0 for h in ("h1", "h2"))
         and O["by_day"]["t"] is not None and O["by_day"]["t"] <= -1)
    O["candidate"] = bool(g)
    print(f"::notice title=onesided379 {tag}::copies {len(on)} traders {O['traders']} | AGAINST {a['against']} | WITH {a['with']} | "
          f"diff {a['diff']} t {a['t']} | h1 {O.get('h1', {}).get('diff')} t {O.get('h1', {}).get('t')} | "
          f"h2 {O.get('h2', {}).get('diff')} t {O.get('h2', {}).get('t')} | by_day {O['by_day']} | off-side {O['off_side']}")
    for d in ("LONG", "SHORT"):
        x = O["dom_" + d]
        print(f"::notice title=onesided379 {tag} dom {d}::traders {x['traders']} AGAINST {x['against']} WITH {x['with']} diff {x['diff']} t {x['t']}")
    print(f"::notice title=onesided379 {tag} verdict::candidate {O['candidate']}")
    return O


def main():
    db, out = sys.argv[1], sys.argv[2]
    c = sqlite3.connect(db)
    rows = c.execute("SELECT trader, coin, side, open_t, close_t, pnl FROM ws_trips WHERE src='bn' AND close_t > 0 ORDER BY trader, open_t").fetchall()
    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    cand, status = [], {}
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
            opened = [d for d in done if d[0] >= t0 - 60 * DAY]          # side share: decisions opened in the last 60 d
            dom = None
            if len(opened) >= 20:
                sh = sum(1 for d in opened if d[3] == "SHORT") / len(opened)
                dom = "SHORT" if sh >= SHARE else ("LONG" if sh <= 1 - SHARE else None)
            done.append((t0, e["close_t"], e["pnl"], e["side"]))
            status.setdefault(tr, []).append((t0, bar, sum(d[2] for d in pri)))
            if bar and dom and e["close_t"] - t0 > 2 * MIN:
                e["dom"] = dom; cand.append(e)
    print(f"bn bar-passing one-sided decisions: {len(cand)}", flush=True)
    syms = defaultdict(list)
    for e in cand:
        syms[e["coin"] + "USDT"].append(e)
    data = {sym: B.load_sym(sym, min(x["open_t"] for x in es) - DAY, max(x["close_t"] for x in es) + DAY) for sym, es in syms.items()}
    trades = []
    for e in cand:
        S = data.get(e["coin"] + "USDT")
        if not S:
            continue
        v = FE.copy2(S, e["side"], e["open_t"] + 2 * MIN, e["close_t"] + 2 * MIN)
        if v is None or not math.isfinite(v[2]):
            continue
        trades.append({"w": e["w"], "coin": e["coin"], "side": e["side"], "dom": e["dom"], "t_in": e["open_t"] + 2 * MIN,
                       "t": e["open_t"] + 2 * MIN, "t_out": v[1], "a": v[0], "ret": v[2]})
    if not trades:
        print("::notice title=onesided379::no trades"); json.dump({}, open(out, "w")); return
    t0 = min(t["t_in"] for t in trades); t1 = max(t["t_out"] for t in trades)
    m7 = M.m7_fn(B.load_sym("BTCUSDT", t0 - 15 * DAY, t1 + DAY))
    for t in trades:
        t["m7"] = m7(t["t"])
    print(f"::notice title=onesided379 book::copies {len(trades)} traders {len({t['w'] for t in trades})} span {t0} .. {t1}")
    import daystop_sim as D
    O = {"trades": len(trades), "span": [t0, t1], "all_bar": analyse(trades, "all-bar"),
         "top10": analyse(D.top_n(trades, status, 10), "top10")}
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
