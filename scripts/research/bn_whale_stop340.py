"""Backlog 340 (02.12.2026): pre-registered check of the side result of backlog 295 — a 12 % stop at EQUAL money at risk
(size × 16/12, results in risk units R = copy % / stop %) for the whole selection bar except Q1 looked better than −16 % on the
second half of 270 (+0.019 R, t 4.2 by day sum), while 275/337 said the opposite for a wide stop. Information only; rules untouched.

Rows exactly as bn_whale_q1tail270.py (ws_trips + data/whale_trades → decisions, reviews every 3 days, bar proxy win ≥ 70 %,
PF ≥ 2, sum > 0, copy60 > 0, quintiles by copy60; copy = Binance USD-M 5m bars +2 min, 0.10 % round trip + funding). After the
fix of backlog 339 (monthly archive fallback) the rows should reach late November — the span is printed first.

Pre-registered (written before any result was seen), FRESH window only: copies opened on or after 2026-11-01, group REST (bar, not Q1):
- paired difference d = R(12) − R(16) per copy;
- PASS only if all hold: mean d > 0; t over days of the DAY SUM of d ≥ 2.0; mean d > 0 in both halves of the fresh window
  (split at the median open time); and mean d > 0 after dropping the trader with the largest sum of d.
Reported for reference (no verdict): the same for Q1, for all bar copies, and the window before 01.11.
Usage: bn_whale_stop340.py DB OUT.json"""
import calendar, json, math, os, statistics as st, sys, time
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_stops as B
import bn_whale_flip245 as F
import bn_whale_rank253 as R
from bn_whale_curse255 import buckets

B.COST = 0.10
D, STEP, S0, S1 = R.D, R.STEP, 16.0, 12.0
FRESH = calendar.timegm((2026, 11, 1, 0, 0, 0)) * 1000


def t_sum(rows):
    by = defaultdict(float)
    for t, x, _ in rows:
        by[t // D] += x
    ds = list(by.values())
    if len(ds) < 3 or not st.pstdev(ds):
        return None, len(ds)
    return round(st.mean(ds) / (st.pstdev(ds) / math.sqrt(len(ds))), 2), len(ds)


def measure(rows):
    """rows: [(open_t, d, trader)]"""
    if len(rows) < 3:
        return {"n": len(rows)}
    rows = sorted(rows)
    mid = rows[len(rows) // 2][0]
    h1 = [x for t, x, _ in rows if t < mid]
    h2 = [x for t, x, _ in rows if t >= mid]
    tot = defaultdict(float)
    for _, x, tr in rows:
        tot[tr] += x
    top = max(tot, key=tot.get)
    rest = [x for _, x, tr in rows if tr != top]
    t, nd = t_sum(rows)
    o = {"n": len(rows), "days": nd, "traders": len(tot), "mean": round(st.mean(x for _, x, _ in rows), 4), "t_sum": t,
         "h1": round(st.mean(h1), 4) if h1 else None, "h2": round(st.mean(h2), 4) if h2 else None,
         "mid": time.strftime("%Y-%m-%d", time.gmtime(mid / 1000)),
         "top_trader_share": round(tot[top] / sum(tot.values()), 2) if sum(tot.values()) else None,
         "mean_wo_top": round(st.mean(rest), 4) if rest else None}
    o["verdict"] = "pass" if (o["mean"] > 0 and (t or 0) >= 2.0 and (o["h1"] or 0) > 0 and (o["h2"] or 0) > 0
                              and (o["mean_wo_top"] or 0) > 0) else "no"
    return o


def main():
    db, out = sys.argv[1], sys.argv[2]
    Dd = F.decisions(F.trips(db))
    Dd = {k: v for k, v in Dd.items() if len(v) >= 6}
    allx = [e for mine in Dd.values() for e in mine]
    syms = defaultdict(list)
    for e in allx:
        syms[F.ALIAS.get(e["coin"], e["coin"]) + "USDT"].append(e)
    for n, (sym, es) in enumerate(sorted(syms.items(), key=lambda kv: -len(kv[1]))):
        S = B.load_sym(sym, min(e["open_t"] for e in es) - F.H, max(e["close_t"] for e in es) + F.H)
        if n % 25 == 0:
            print(f"candles {n + 1}/{len(syms)} {sym} {'ok' if S else 'none'}", flush=True)
        for e in es:
            a, b = e["open_t"] + F.DELAY, e["close_t"] + F.DELAY
            e["r16"] = e["fw"] = B.copy_ret(S, e["side"], a, b, S0) if S else None   # "fw" feeds copy60 in R.snap
            e["r12"] = B.copy_ret(S, e["side"], a, b, S1) if S and e["r16"] is not None else None
    t0 = (min(e["open_t"] for e in allx) // D) * D
    t_end = max(e["open_t"] for e in allx)
    rows, T, nrev = [], t0 + 20 * D, 0
    while T < t_end:
        stats = {tr: s for tr, mine in Dd.items() if (s := R.snap(mine, T))}
        bar = {tr: s["copy"] for tr, s in stats.items() if s["copy"] is not None and s["win"] >= 0.70 and s["pf"] >= 2.0
               and s["sum"] > 0 and s["copy"] > 0}
        if len(bar) >= 10:
            nrev += 1
            quin = buckets(bar, 5)
            for tr in bar:
                for e in Dd[tr]:
                    if T <= e["open_t"] < T + STEP and e.get("r16") is not None and e.get("r12") is not None:
                        rows.append((e["open_t"], "Q1" if quin[tr] == 1 else "REST", e["r12"] / S1 - e["r16"] / S0, tr))
        T += STEP
    if not rows:
        json.dump({"error": "no rows"}, open(out, "w")); print("::error::no rows"); return
    rows.sort(key=lambda r: r[0])
    last = max(e["open_t"] for e in allx)
    O = {"reviews": nrev, "rows": len(rows), "from": time.strftime("%Y-%m-%d", time.gmtime(rows[0][0] / 1000)),
         "to": time.strftime("%Y-%m-%d", time.gmtime(rows[-1][0] / 1000)),
         "last_decision": time.strftime("%Y-%m-%d", time.gmtime(last / 1000)),
         "fresh_rows": sum(1 for r in rows if r[0] >= FRESH)}
    print(f"::notice title=stop340 span::reviews {nrev} rows {len(rows)} {O['from']}→{O['to']} (last decision {O['last_decision']}), "
          f"fresh ≥ 01.11: {O['fresh_rows']}", flush=True)
    pick = lambda g, fresh: [(t, d, tr) for t, gg, d, tr in rows if (g is None or gg == g) and ((t >= FRESH) == fresh)]
    O["TEST_fresh_REST"] = measure(pick("REST", True))
    O["info_fresh_Q1"] = measure(pick("Q1", True))
    O["info_fresh_ALL"] = measure(pick(None, True))
    O["info_old_REST"] = measure(pick("REST", False))
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1)
    for k in ("TEST_fresh_REST", "info_fresh_Q1", "info_fresh_ALL", "info_old_REST"):
        print(f"::notice title=stop340 {k}::{json.dumps(O[k], ensure_ascii=False)}")


if __name__ == "__main__":
    main()
