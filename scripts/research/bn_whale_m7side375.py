"""Backlog 375 (07.12.2026): side of the copy x fast BTC regime M7 on the Binance history book (book T).
Research only; real rules and money are not touched (copies are paused anyway: fut_pause_1203).

Why: item 374 (desk «Киты», 19.10-06.12): in M7 < 0 long copies were -14.4 p.p. of margin worse than shorts, but the desk
window is one fall of BTC (235 of 243 copies at M7 < 0), so «longs worse in a fall» could not be told from «longs worse».
Book T has a long history with rises.

Pre-registered (written before any result was seen):
 Book and per-copy simulation exactly as backlog 165/311 (bn_whale_fastexit.copy2): ws_trips src 'bn', decisions merged
   within 4 h per coin+side, live 60-day bar (>= 20 prior decisions, win rate >= 70 %, PF >= 2, net > 0), copy +2 min,
   exit = trader exit +2 min or our stop -16 %, costs 0.11 % + funding.  Each bar-passing decision = one copy (no portfolio
   limits: the question is per-copy quality by side and regime).  Return in % of notional.
 M7 = BTC daily close of the last full UTC day before the copy / close 7 days earlier - 1 (yesterday's close, no look-ahead).
 Primary pool: ALL bar-passing copies; top-10 pool (daystop_sim.top_n) reported for reference.
 Gate on the threshold: the desk's -5 p.p. of margin at its max leverage 5x = -1.0 p.p. of notional.
   G1 (M7 < 0): n >= 30 in both sides; mean(long) - mean(short) <= -1.0 p.p.; Welch t <= -2 overall AND in both halves
       (halves by the median entry time of the M7 < 0 copies).
   G2 (M7 > 0): n >= 30 in both sides; and NOT (diff <= -1.0 and Welch t <= -2) — i.e. the same gap is not there in rises.
   Candidate «long copies half size when M7 < 0» only if G1 and G2 both hold.  Otherwise nothing is proposed.
 Reported, not decisive: per-cell n / mean / PF / win share, the diff with t clustered by day (daily means), M7 > 0 halves.
Usage: bn_whale_m7side375.py DB OUT.json"""
import bisect, json, math, os, sqlite3, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_stops as B
import bn_whale_fastexit as FE
import daystop_sim as D

DAY, H, MIN = 86_400_000, 3_600_000, 60_000
THR = -1.0


def welch(a, b):
    if len(a) < 3 or len(b) < 3:
        return None
    va, vb = st.pvariance(a), st.pvariance(b)
    se = math.sqrt(va / len(a) + vb / len(b))
    return round((st.mean(a) - st.mean(b)) / se, 2) if se else None


def stats(xs):
    if not xs:
        return {"n": 0}
    gp = sum(x for x in xs if x > 0); gl = -sum(x for x in xs if x < 0)
    return {"n": len(xs), "mean": round(st.mean(xs), 3), "pf": round(gp / gl, 2) if gl else None,
            "win": round(sum(x > 0 for x in xs) / len(xs), 3)}


def diff(rows):
    L = [r["ret"] for r in rows if r["side"] == "LONG"]; S = [r["ret"] for r in rows if r["side"] == "SHORT"]
    d = round(st.mean(L) - st.mean(S), 3) if L and S else None
    return {"long": stats(L), "short": stats(S), "diff": d, "t": welch(L, S)}


def day_t(rows):
    """diff of daily-mean returns (clustering by entry day), Welch t over days"""
    by = {"LONG": defaultdict(list), "SHORT": defaultdict(list)}
    for r in rows:
        by[r["side"]][r["t"] // DAY].append(r["ret"])
    L = [st.mean(v) for v in by["LONG"].values()]; S = [st.mean(v) for v in by["SHORT"].values()]
    return {"days_long": len(L), "days_short": len(S),
            "diff": round(st.mean(L) - st.mean(S), 3) if L and S else None, "t": welch(L, S)}


def m7_fn(btc):
    closes = {}
    for ts in btc["t"]:
        closes[ts // DAY] = btc["k"][ts][3]
    days = sorted(closes)

    def f(t):
        i = bisect.bisect_left(days, t // DAY) - 1      # last full day before t's day
        if i < 7 or days[i] - days[i - 7] != 7:
            return None
        return closes[days[i]] / closes[days[i - 7]] - 1
    return f


def gate_ok(cell, halves):
    ok = (cell["long"]["n"] >= 30 and cell["short"]["n"] >= 30 and cell["diff"] is not None and cell["diff"] <= THR
          and cell["t"] is not None and cell["t"] <= -2)
    if halves is not None:
        ok = ok and all(h["diff"] is not None and h["diff"] <= THR and h["t"] is not None and h["t"] <= -2 for h in halves)
    return ok


def analyse(trades, m7, tag):
    rows = [dict(r, m7=m7(r["t"])) for r in trades]
    rows = [r for r in rows if r["m7"] is not None]
    neg = sorted([r for r in rows if r["m7"] < 0], key=lambda r: r["t"])
    pos = sorted([r for r in rows if r["m7"] > 0], key=lambda r: r["t"])
    O = {"copies": len(rows), "days": len({r["t"] // DAY for r in rows})}
    for name, g in (("neg", neg), ("pos", pos)):
        c = diff(g)
        if g:
            mid = g[len(g) // 2]["t"]
            c["h1"] = diff([r for r in g if r["t"] < mid]); c["h2"] = diff([r for r in g if r["t"] >= mid])
            c["by_day"] = day_t(g)
            c["span"] = [g[0]["t"], g[-1]["t"]]; c["days"] = len({r["t"] // DAY for r in g})
        O[name] = c
        print(f"::notice title=m7side375 {tag} M7{'<' if name == 'neg' else '>'}0::long {c['long']} | short {c['short']} | "
              f"diff {c['diff']} t {c['t']} | h1 {c.get('h1', {}).get('diff')} t {c.get('h1', {}).get('t')} | "
              f"h2 {c.get('h2', {}).get('diff')} t {c.get('h2', {}).get('t')} | by_day {c.get('by_day')}")
    g1 = bool(neg) and gate_ok(O["neg"], [O["neg"]["h1"], O["neg"]["h2"]])
    g2 = bool(pos) and O["pos"]["long"]["n"] >= 30 and O["pos"]["short"]["n"] >= 30 and not gate_ok(O["pos"], None)
    O["G1"], O["G2"], O["candidate"] = g1, g2, bool(g1 and g2)
    print(f"::notice title=m7side375 {tag} verdict::G1 {g1} G2 {g2} candidate {O['candidate']}")
    return O


def main():
    db, out = sys.argv[1], sys.argv[2]
    c = sqlite3.connect(db)
    rows = c.execute("SELECT trader, coin, side, open_t, close_t, pnl FROM ws_trips WHERE src='bn' AND close_t > 0 ORDER BY trader, open_t").fetchall()
    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    cand, status = [], {}
    for tr, lst in by.items():           # the same decision book as bn_whale_fastexit.py (backlog 165) / side311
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
            status.setdefault(tr, []).append((t0, bar, sum(d[2] for d in pri)))
            if bar and e["close_t"] - t0 > 2 * MIN:
                cand.append(e)
    print(f"bn bar-passing decisions: {len(cand)}", flush=True)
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
        trades.append({"w": e["w"], "coin": e["coin"], "side": e["side"], "t_in": e["open_t"] + 2 * MIN, "t": e["open_t"] + 2 * MIN,
                       "t_out": v[1], "a": v[0], "ret": v[2]})
    if not trades:
        print("::notice title=m7side375::no trades"); json.dump({}, open(out, "w")); return
    t0 = min(t["t_in"] for t in trades); t1 = max(t["t_out"] for t in trades)
    btc = B.load_sym("BTCUSDT", t0 - 15 * DAY, t1 + DAY)
    m7 = m7_fn(btc)
    print(f"::notice title=m7side375 book::copies {len(trades)} traders {len({t['w'] for t in trades})} "
          f"span {t0} .. {t1}")
    O = {"trades": len(trades), "traders": len({t["w"] for t in trades}), "span": [t0, t1],
         "all_bar": analyse(trades, m7, "all-bar"),
         "top10": analyse(D.top_n(trades, status, 10), m7, "top10")}
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
