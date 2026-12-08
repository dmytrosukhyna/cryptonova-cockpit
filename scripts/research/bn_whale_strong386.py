"""Backlog 386 (08.12.2026): do not short a coin that is stronger than the market? — on the Binance history book (book T)
compare SHORT copies where the coin was stronger than BTC at entry with all other SHORT copies.
Research only; real rules and money are not touched (copies are paused anyway: fut_pause_1203).

Why: 07.12 XMR short copy -$58 (XMR +5.4 % on the day while BTC -1 %), ETH short (weaker than BTC) +$26.

Pre-registered (written before any result was seen):
 Book and per-copy simulation exactly as backlog 375/379 (ws_trips src 'bn', decisions merged within 4 h per coin+side,
   live 60-day bar >= 20 prior decisions, win >= 70 %, PF >= 2, net > 0; copy +2 min; exit = trader exit +2 min or our
   stop -16 %; costs 0.11 % + funding; return in % of notional).  Only SHORT copies.
 Relative strength at the copy time t (5m closes, no look-ahead): rs24 = coin(t)/coin(t-24h) - BTC(t)/BTC(t-24h),
   rs7 = the same over 7 days, in p.p.
 STRONG = rs24 >= +3 AND rs7 >= +3 (primary).  OTHER = every other SHORT copy with both values known.
 Gate (+3 p.p. of margin at 5x = 0.6 p.p. of notional): n(STRONG) >= 30 and n(OTHER) >= 30;
   mean(STRONG) - mean(OTHER) <= -0.6 with Welch t <= -2; gap <= 0 in both halves (median entry time); PF(STRONG) < 1.
   Candidate «paper filter: skip shorts on coins stronger than BTC» only if all hold.  Otherwise nothing.
 Reported, not decisive: rs24 alone, rs7 alone, share of copies ending near our stop (ret <= -15), LONG copies on coins
   weaker than BTC (the mirror), top-10 pool.
Usage: bn_whale_strong386.py DB OUT.json"""
import bisect, json, math, os, sqlite3, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_stops as B
import bn_whale_fastexit as FE
import bn_whale_m7side375 as M

DAY, H, MIN = 86_400_000, 3_600_000, 60_000
THR, RS = -0.6, 3.0


def px(S, t):
    i = bisect.bisect_right(S["t"], t - 5 * MIN) - 1
    if i < 0 or t - S["t"][i] > 30 * MIN:
        return None
    return S["k"][S["t"][i]][3]


def ret_pp(S, t, back):
    a, b = px(S, t - back), px(S, t)
    return (b / a - 1) * 100 if a and b else None


def stats(xs):
    o = M.stats(xs)
    if xs:
        o["near_stop"] = round(sum(x <= -15 for x in xs) / len(xs), 3)
    return o


def cmp(a_rows, o_rows):
    A = [r["ret"] for r in a_rows]; O = [r["ret"] for r in o_rows]
    return {"strong": stats(A), "other": stats(O),
            "diff": round(st.mean(A) - st.mean(O), 3) if A and O else None, "t": M.welch(A, O)}


def analyse(rows, tag, side="SHORT"):
    rows = sorted([r for r in rows if r["side"] == side and r["rs24"] is not None and r["rs7"] is not None], key=lambda r: r["t"])
    sg = 1 if side == "SHORT" else -1           # mirror for LONG: «weaker than BTC»
    strong = lambda r, k24=True, k7=True: (not k24 or sg * r["rs24"] >= RS) and (not k7 or sg * r["rs7"] >= RS)
    A = [r for r in rows if strong(r)]; O = [r for r in rows if not strong(r)]
    R = {"copies": len(rows), "traders": len({r["w"] for r in rows}), "all": cmp(A, O),
         "rs24_only": cmp([r for r in rows if strong(r, True, False)], [r for r in rows if not strong(r, True, False)]),
         "rs7_only": cmp([r for r in rows if strong(r, False, True)], [r for r in rows if not strong(r, False, True)])}
    if rows:
        mid = rows[len(rows) // 2]["t"]
        R["h1"] = cmp([r for r in A if r["t"] < mid], [r for r in O if r["t"] < mid])
        R["h2"] = cmp([r for r in A if r["t"] >= mid], [r for r in O if r["t"] >= mid])
    a = R["all"]
    g = (a["strong"]["n"] >= 30 and a["other"]["n"] >= 30 and a["diff"] is not None and a["diff"] <= THR
         and a["t"] is not None and a["t"] <= -2 and a["strong"].get("pf") is not None and a["strong"]["pf"] < 1
         and all(R[h]["diff"] is not None and R[h]["diff"] <= 0 for h in ("h1", "h2")))
    R["candidate"] = bool(g)
    print(f"::notice title=strong386 {tag} {side}::copies {len(rows)} traders {R['traders']} | STRONG {a['strong']} | OTHER {a['other']} | "
          f"diff {a['diff']} t {a['t']} | h1 {R.get('h1', {}).get('diff')} t {R.get('h1', {}).get('t')} | "
          f"h2 {R.get('h2', {}).get('diff')} t {R.get('h2', {}).get('t')}")
    for k in ("rs24_only", "rs7_only"):
        x = R[k]
        print(f"::notice title=strong386 {tag} {side} {k}::STRONG {x['strong']} OTHER {x['other']} diff {x['diff']} t {x['t']}")
    print(f"::notice title=strong386 {tag} {side} verdict::candidate {R['candidate']}")
    return R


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
            done.append((t0, e["close_t"], e["pnl"]))
            status.setdefault(tr, []).append((t0, bar, sum(d[2] for d in pri)))
            if bar and e["close_t"] - t0 > 2 * MIN:
                cand.append(e)
    print(f"bn bar-passing decisions: {len(cand)}", flush=True)
    syms = defaultdict(list)
    for e in cand:
        syms[e["coin"] + "USDT"].append(e)
    lo = min(x["open_t"] for x in cand) - 8 * DAY; hi = max(x["close_t"] for x in cand) + DAY
    data = {sym: B.load_sym(sym, min(x["open_t"] for x in es) - 8 * DAY, max(x["close_t"] for x in es) + DAY) for sym, es in syms.items()}
    btc = data.get("BTCUSDT") or B.load_sym("BTCUSDT", lo, hi)
    trades = []
    for e in cand:
        S = data.get(e["coin"] + "USDT")
        if not S:
            continue
        t = e["open_t"] + 2 * MIN
        v = FE.copy2(S, e["side"], t, e["close_t"] + 2 * MIN)
        if v is None or not math.isfinite(v[2]):
            continue
        rs = {}
        for k, back in (("rs24", DAY), ("rs7", 7 * DAY)):
            a, b = ret_pp(S, t, back), ret_pp(btc, t, back)
            rs[k] = a - b if a is not None and b is not None else None
        trades.append({"w": e["w"], "coin": e["coin"], "side": e["side"], "t_in": t, "t": t, "t_out": v[1], "ret": v[2], **rs})
    if not trades:
        print("::notice title=strong386::no trades"); json.dump({}, open(out, "w")); return
    t0 = min(t["t_in"] for t in trades); t1 = max(t["t_out"] for t in trades)
    print(f"::notice title=strong386 book::copies {len(trades)} traders {len({t['w'] for t in trades})} span {t0} .. {t1}")
    import daystop_sim as D
    top = D.top_n(trades, status, 10)
    O = {"trades": len(trades), "span": [t0, t1], "short_all": analyse(trades, "all-bar"),
         "long_mirror": analyse(trades, "all-bar", "LONG"), "short_top10": analyse(top, "top10")}
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
