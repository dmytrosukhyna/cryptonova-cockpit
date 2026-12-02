"""Backlog 341 (02.12.2026 09:20 Athens): are SHORT copies worse when the market is in extreme fear? On the account since
23.11 (Fear & Greed 10-19) 10 short copies, 0 in profit, -$18.49; 18 longs, 8 in profit, -$1.49. Research only; real rules and
the desk are not touched.

Pre-registered before any result was seen:
 Book T (Binance lead traders, ws_trips + data/whale_trades, known leverage, closed >= 10 min ago), only copies where the
   trader passes the bar AT the moment of entry (trips closed before t0 and opened in [t0 - 60 d, t0): >= 20, win >= 70 %,
   PF >= 2, sum > 0). Copy mechanics as backlog 334/337: in at the first 5m bar >= open + 2 min, out at the first bar
   >= close + 2 min, stop -16 % from our entry, costs 0.20 %.
 Fear & Greed (alternative.me, daily, UTC day value published at 00:00 UTC) of the UTC day of our entry. Buckets
   <= 15 / 16-30 / > 30.
 MAIN: SHORT copies, group A = F&G <= 15, group B = F&G > 15, compared ONLY inside cells side x BTC regime (close vs
   SMA50, regime_cells.Regime) x ISO week (regime_cells.within_cell: clusters trader x coin x day, weighted within-cell
   difference, t over clusters). PASS = D < 0 in BOTH halves (split by median entry time, each half needs >= 15 copies in
   A inside used cells) AND t <= -2 on all AND the sign survives dropping the trader with the most A-copies.
   Only then a demo variant «short at F&G <= 15 = half size» on the desk is considered. 1 test.
 Info only: the same for LONG copies; naive mean per side x bucket (no cell control); count of usable cells.
Usage: bn_whale_fear341.py DB OUT.json"""
import json, os, sys, time, urllib.request
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from bn_whale_disp334 import pit, DAY
from bn_whale_stop337 import stop_px
from regime_cells import Regime, within_cell


def fng():
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://api.alternative.me/fng/?limit=0&format=json",
                                                               headers={"User-Agent": "cnq-research"}), timeout=30) as r:
                d = json.load(r)["data"]
            return {int(x["timestamp"]) * 1000 // DAY: int(x["value"]) for x in d}
        except Exception as e:  # noqa: BLE001
            print(f"fng attempt {k + 1}: {e}", flush=True)
            time.sleep(10)
    raise SystemExit("::error title=fear341::Fear & Greed history unavailable")


def bucket(v):
    return "<=15" if v <= 15 else ("16-30" if v <= 30 else ">30")


def test(rows, reg):
    rows = sorted(rows, key=lambda r: r["t"])
    if len(rows) < 20:
        return {"n": len(rows)}
    mid = rows[len(rows) // 2]["t"]
    O = {"mid": time.strftime("%Y-%m-%d", time.gmtime(mid / 1000)),
         "from": time.strftime("%Y-%m-%d", time.gmtime(rows[0]["t"] / 1000)),
         "to": time.strftime("%Y-%m-%d", time.gmtime(rows[-1]["t"] / 1000))}
    O["all"] = within_cell(rows, reg)
    O["h1"] = within_cell([r for r in rows if r["t"] < mid], reg)
    O["h2"] = within_cell([r for r in rows if r["t"] >= mid], reg)
    a = Counter(r["tr"] for r in rows if r["grp"])
    if a:
        top = a.most_common(1)[0][0]
        O["drop_top"] = {"trader": top, "A_copies": a[top], **within_cell([r for r in rows if r["tr"] != top], reg)}
    return O


def ok(O):
    try:
        return bool(all(O[h]["cells_used"] and O[h]["nA"] >= 15 and O[h]["D"] < 0 for h in ("h1", "h2"))
                    and O["all"]["t"] <= -2 and O["drop_top"]["D"] < 0)
    except (KeyError, TypeError):
        return False


def main():
    db, out = sys.argv[1], sys.argv[2]
    reg, F = Regime("."), fng()
    now = time.time() * 1000
    rows = [r for r in L.lev_trips(db) if r[6] <= now - 10 * L.MIN and r[8]]
    by = defaultdict(list)
    for r in rows:
        by[r[1]].append(r)
    okk = {}
    for tr, lst in by.items():
        lst.sort(key=lambda r: r[5])
        for r, x in zip(lst, pit(lst)):
            okk[(r[0], r[1], r[2])] = x[0]
    pop = [r for r in rows if okk[(r[0], r[1], r[2])]]
    print(f"book T trips {len(rows)}, traders {len(by)}, bar-at-entry {len(pop)}, fng days {len(F)}", flush=True)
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
        f = F.get(int(t_in // DAY))
        if not x or f is None or reg(t_in) is None:
            continue
        res.append({"tr": r[1], "coin": r[3], "day": int(t_in // DAY), "side": r[4], "t": t_in, "ret": x["a"] / 100,
                    "fng": f, "b": bucket(f), "grp": f <= 15})
    print(f"copies with candles+fng+regime {len(res)}", flush=True)
    O = {"copies": len(res), "naive": {}}
    for side in ("SHORT", "LONG"):
        for b in ("<=15", "16-30", ">30"):
            xs = [r["ret"] * 100 for r in res if r["side"] == side and r["b"] == b]
            O["naive"][f"{side} {b}"] = {"n": len(xs), "mean": round(sum(xs) / len(xs), 3) if xs else None,
                                         "win": round(sum(v > 0 for v in xs) / len(xs), 3) if xs else None,
                                         "traders": len({r["tr"] for r in res if r["side"] == side and r["b"] == b})}
    O["main_short"] = test([r for r in res if r["side"] == "SHORT"], reg)
    O["info_long"] = test([r for r in res if r["side"] == "LONG"], reg)
    O["pass"] = ok(O["main_short"])

    def f(o):
        if "all" not in o:
            return f"n {o.get('n')}"
        a, h1, h2 = o["all"], o["h1"], o["h2"]
        d = o.get("drop_top") or {}
        return (f"D {a['D']} t {a['t']} cells {a['cells_used']}/{a['cells']} nA {a['nA']} nB {a['nB']} naive {a['naive_d']} "
                f"| h1 D {h1['D']} t {h1['t']} nA {h1['nA']} | h2 D {h2['D']} t {h2['t']} nA {h2['nA']} "
                f"| drop top D {d.get('D')} t {d.get('t')} ({o['from']}..{o['mid']}..{o['to']})")
    print(f"::notice title=fear341 SUMMARY::pass {O['pass']} | MAIN shorts F&G<=15 vs >15 in cells: {f(O['main_short'])}")
    print(f"::notice title=fear341 LONGS::{f(O['info_long'])}")
    print("::notice title=fear341 NAIVE::" + " | ".join(f"{k}: n {v['n']} mean {v['mean']} win {v['win']} tr {v['traders']}"
                                                         for k, v in O["naive"].items()))
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
