"""Backlog 311 (29.11.2026): is the FAST EXIT (rotation: a trader's copies lost > 10 % of his share -> he leaves A and
his open copies are closed at once) harmful for one side of copies only?  Research only; real rules are not touched.

Why: item 302 (desk journal 04.11-28.11) — the fast exit helped on longs and hurt only in the cluster of bn:5221... shorts
23.11 (they came back within 3 h).  One cluster is anecdote; this is the check on the Binance history book.

Pre-registered (written before any result was seen):
 Book, trades and simulation exactly as backlog 165 (bn_whale_fastexit.py + lock_sim.simulate mode 'live'): ws_trips src 'bn',
   decisions merged within 4 h per coin+side, live 60-day bar walk-forward, copy +2 min, stop -16 %, costs 0.11 % + funding,
   risk 3 % at the stop, daily stop 3 %, <= 15 open, share threshold -10 %, reviews every 3 days.
 For every copy closed by the fast exit: d = (its own exit: trader exit +2 min or our stop) - (the cut), in % of notional.
 Primary pool: ALL bar-passing traders (more cut copies); top-10 pool reported for reference.
 The ONE cut: side of the copy (LONG / SHORT).  Halves by the median cut time.
 Verdict per side g:  «fast exit harms g»  if mean d > 0 in BOTH halves and t(d) >= 2.0 in BOTH halves;
                      «fast exit helps g»  if mean d < 0 in BOTH halves and t(d) <= -2.0 in BOTH halves;  otherwise «no proof».
   A rule change is a candidate for the owner only if one side «harms» and the other does not.
 Reported, not decisive: BTC regime at the cut (daily close vs its 50-day SMA, days before the cut), side x regime cells,
   the worst own exit, the share of copies that ran to the -16 % stop.
Usage: bn_whale_side311.py DB OUT.json"""
import bisect, json, math, os, sqlite3, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_stops as B
import bn_whale_fastexit as FE
import daystop_sim as D
import lock_sim as K

DAY, H, MIN = 86_400_000, 3_600_000, 60_000


def tstat(xs):
    if len(xs) < 3 or not st.pstdev(xs):
        return None
    return round(st.mean(xs) / (st.pstdev(xs) / math.sqrt(len(xs))), 2)


def cell(ds):
    return {"n": len(ds), "mean": round(st.mean(ds), 3) if ds else None, "t": tstat(ds),
            "own_better": round(sum(d > 0 for d in ds) / len(ds), 3) if ds else None}


def verdict(h1, h2):
    if h1["n"] >= 3 and h2["n"] >= 3 and h1["t"] is not None and h2["t"] is not None:
        if h1["mean"] > 0 and h2["mean"] > 0 and h1["t"] >= 2 and h2["t"] >= 2:
            return "harms"
        if h1["mean"] < 0 and h2["mean"] < 0 and h1["t"] <= -2 and h2["t"] <= -2:
            return "helps"
    return "no proof"


def regime_fn(btc):
    """daily closes -> f(t) = 'up' if the last close before t's day is above its 50-day SMA, else 'down' (None if unknown)"""
    if not btc:
        return lambda t: None
    closes = {}
    for ts in btc["t"]:
        closes[ts // DAY] = btc["k"][ts][3]
    days = sorted(closes)

    def f(t):
        d = t // DAY
        i = bisect.bisect_left(days, d) - 1
        if i < 49:
            return None
        w = [closes[x] for x in days[i - 49:i + 1]]
        return "up" if closes[days[i]] > sum(w) / 50 else "down"
    return f


def analyse(trades, mark, reg, tag):
    rec = []
    orig = K.Bk._cut

    def spy(p, t, mark_, cost_):
        r = orig(p, t, mark_, cost_)
        if r is not None and math.isfinite(r):
            rec.append((p, t))
        return r
    K.Bk._cut = spy
    try:
        S = K.simulate(trades, mark, B.COST, "live")
    finally:
        K.Bk._cut = orig
    rows = []
    for (p, t), c, o in zip(rec, S["cut_ret"], S["own_ret"]):
        rows.append({"side": p["side"], "t": t, "cut": c, "own": o, "d": o - c, "reg": reg(t), "w": p["w"], "coin": p["coin"]})
    rows.sort(key=lambda r: r["t"])
    O = {"cut_copies": len(rows), "drops": S["drops"]}
    if not rows:
        print(f"::notice title=side311 {tag}::no cut copies")
        return O
    mid = rows[len(rows) // 2]["t"]
    for g in ("LONG", "SHORT"):
        gs = [r for r in rows if r["side"] == g]
        h1 = cell([r["d"] for r in gs if r["t"] < mid]); h2 = cell([r["d"] for r in gs if r["t"] >= mid])
        al = cell([r["d"] for r in gs])
        own = [r["own"] for r in gs]
        O[g] = {"all": al, "h1": h1, "h2": h2, "verdict": verdict(h1, h2),
                "traders": len({r["w"] for r in gs}), "drop_days": len({r["t"] // DAY for r in gs}),
                "worst_own": round(min(own), 2) if own else None, "own_stopped": sum(x <= -16.0 for x in own)}
        for rg in ("up", "down"):
            O[g]["btc_" + rg] = cell([r["d"] for r in gs if r["reg"] == rg])
        print(f"::notice title=side311 {tag} {g}::all {al} | h1 {h1} | h2 {h2} | verdict {O[g]['verdict']} | "
              f"up {O[g]['btc_up']} | down {O[g]['btc_down']} | traders {O[g]['traders']} days {O[g]['drop_days']} "
              f"worst_own {O[g]['worst_own']} stopped {O[g]['own_stopped']}")
    v = {g: O[g]["verdict"] for g in ("LONG", "SHORT")}
    O["candidate"] = bool(("harms" in v.values()) and not all(x == "harms" for x in v.values()))
    print(f"::notice title=side311 {tag} verdict::{v} candidate {O['candidate']}")
    return O


def main():
    db, out = sys.argv[1], sys.argv[2]
    c = sqlite3.connect(db)
    rows = c.execute("SELECT trader, coin, side, open_t, close_t, pnl FROM ws_trips WHERE src='bn' AND close_t > 0 ORDER BY trader, open_t").fetchall()
    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r)
    cand, status = [], {}
    for tr, lst in by.items():           # the same decision book as bn_whale_fastexit.py (backlog 165)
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
        trades.append({"w": e["w"], "coin": e["coin"], "side": e["side"], "t_in": e["open_t"] + 2 * MIN, "t_out": v[1], "a": v[0], "ret": v[2]})
    if not trades:
        print("::notice title=side311::no trades"); json.dump({}, open(out, "w")); return

    def mark(coin, t):
        S = data.get(coin + "USDT")
        if not S:
            return None
        i = bisect.bisect_right(S["t"], t) - 1
        return S["k"][S["t"][i]][3] if i >= 0 else None

    t0 = min(t["t_in"] for t in trades); t1 = max(t["t_out"] for t in trades)
    btc = data.get("BTCUSDT")
    if not btc or btc["t"][0] > t0 - 55 * DAY:
        btc = B.load_sym("BTCUSDT", t0 - 60 * DAY, t1 + DAY)
    reg = regime_fn(btc)
    O = {"trades": len(trades), "traders": len({t["w"] for t in trades}),
         "all_bar": analyse(trades, mark, reg, "all-bar"),
         "top10": analyse(D.top_n(trades, status, 10), mark, reg, "top10")}
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
