"""Backlog 302 (28.11.2026, research only): the 11 «fast exit» copies of the live «Киты» desk since 04.11 — what if we had held
to the trader's real exit instead (same protective stop the copy had, costs 0.20 % a round trip)?

Pre-registered (backlog 302): the fast exit is judged useful only if the counterfactual «hold to the trader's exit» is worse in sum AND
in >= 2 of 3 clusters (A = bn:5217… 14–16.11, B = bn:5221… 23.11, C = the other two copies). One variant, no fitting. Rules unchanged.

Data: web/whales_live.json desk.closed (our copies: entry, exit, notional, stop, times); ws_trips (src 'bn') in data/agents.sqlite for
the trader's real close; Binance USDT-M 5m candles + monthly funding from data.binance.vision (bn_whale_stops.py helpers; the current
month has daily candles only and no funding file — funding is left out for days of the current month and that is reported).
Trader exit = the first closed trip of the same trader, coin and side with open_t <= our close and close_t >= our close − 5 min.
Exit of the counterfactual = open of the first 5m bar >= trader close + 2 min, unless the copy's stop is touched first on 5m bars.
Usage: bn_whale_fx302.py DB OUT.json"""
import json, os, sqlite3, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_stops as B

MIN, DAY = 60_000, 86_400_000
COST = 0.20
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def cluster(c):
    w = c["whale"]
    if w.startswith("bn:5217"): return "A"
    if w.startswith("bn:5221"): return "B"
    return "C"


def ann(msg):
    print(f"::notice title=fx302::{msg}", flush=True)


def main():
    db, out = sys.argv[1], sys.argv[2]
    desk = json.load(open(os.path.join(ROOT, "web/whales_live.json")))["desk"]
    cps = [c for c in desk["closed"] if "быстрый выход" in str(c.get("why", ""))]
    conn = sqlite3.connect(db)
    res = []
    for c in sorted(cps, key=lambda x: x["opened_t"]):
        tid = c["whale"].split(":", 1)[1]
        rows = conn.execute("SELECT trader, open_t, close_t, entry, exit FROM ws_trips WHERE src='bn' AND (trader=? OR trader=?) AND "
                            "coin=? AND side=? AND close_t >= ? ORDER BY close_t", (tid, c["whale"], c["coin"], c["side"],
                                                                                   c["closed_t"] - 5 * MIN)).fetchall()
        rows = [r for r in rows if not r[1] or r[1] <= c["closed_t"]]
        s = 1 if c["side"] == "LONG" else -1
        r = {"coin": c["coin"], "side": c["side"], "whale": c["whale"][:8], "cl": cluster(c), "opened": c["opened_t"],
             "closed": c["closed_t"], "entry": c["entry"], "our_exit": c["exit"], "notional": c["notional"], "stop": c.get("stop"),
             "desk_pnl": round(c["pnl"], 2)}
        r["act"] = round(c["notional"] * (s * (c["exit"] / c["entry"] - 1) * 100 - COST) / 100, 2)
        if not rows:
            r["note"] = "no trader trip covering our close (trader still open or not in ws_trips)"
            n_trader = conn.execute("SELECT COUNT(*), MAX(close_t) FROM ws_trips WHERE src='bn' AND (trader=? OR trader=?)",
                                    (tid, c["whale"])).fetchone()
            r["trader_rows"] = list(n_trader)
            res.append(r); continue
        tx = rows[0][2]
        r["trader_close"], r["trader_exit_px"] = tx, rows[0][4]
        S = B.load_sym(c["coin"] + "USDT", c["closed_t"] - DAY, max(tx, c["closed_t"]) + DAY)
        if not S:
            r["note"] = "no candles"; res.append(r); continue
        i, j = B.bar_at(S, c["closed_t"]), B.bar_at(S, tx + 2 * MIN)
        if i is None or j is None:
            r["note"] = "candles end before the trader exit"; res.append(r); continue
        lvl = c.get("stop") or c["entry"] * (1 - s * 0.16)
        b, te, mae = S["k"][S["t"][j]][0], S["t"][j], 0.0
        for q in range(i, j):
            o, h, l, cc = S["k"][S["t"][q]]
            mae = min(mae, s * ((l if s > 0 else h) / c["entry"] - 1) * 100)
            if (s > 0 and l <= lvl) or (s < 0 and h >= lvl):
                b = o if q > i and ((s > 0 and o < lvl) or (s < 0 and o > lvl)) else lvl
                te = S["t"][q]; r["stopped"] = True; break
        f = sum(x for tt, x in S["fund"] if c["opened_t"] < tt <= te) * 100 * s
        r["funding_pct"] = round(f, 3)
        r["cf_exit_px"], r["cf_exit_t"] = b, te
        r["cf"] = round(c["notional"] * (s * (b / c["entry"] - 1) * 100 - COST - f) / 100, 2)
        r["mae_pct"] = round(mae, 2)
        r["hold_h"] = round((te - c["closed_t"]) / 3_600_000, 1)
        res.append(r)
    ok = [r for r in res if "cf" in r]
    summ = {"n": len(res), "with_cf": len(ok), "act": round(sum(r["act"] for r in ok), 2), "cf": round(sum(r["cf"] for r in ok), 2),
            "desk_pnl_all": round(sum(r["desk_pnl"] for r in res), 2)}
    by = {}
    for k in "ABC":
        g = [r for r in ok if r["cl"] == k]
        by[k] = {"n": len(g), "act": round(sum(r["act"] for r in g), 2), "cf": round(sum(r["cf"] for r in g), 2)}
    worse = sum(1 for k in "ABC" if by[k]["n"] and by[k]["cf"] < by[k]["act"])
    summ["clusters"] = by
    summ["fast_exit_useful"] = bool(summ["cf"] < summ["act"] and worse >= 2)
    json.dump({"made": int(time.time() * 1000), "copies": res, "summary": summ}, open(out, "w"), ensure_ascii=False, indent=1)
    for r in res:
        ann(json.dumps({k: r.get(k) for k in ("coin", "side", "cl", "act", "cf", "stopped", "mae_pct", "hold_h", "note", "trader_rows")},
                       ensure_ascii=False))
    ann(json.dumps(summ, ensure_ascii=False))


if __name__ == "__main__":
    main()
