"""Backlog 337 (01.12.2026 21:15 Athens): does our protective stop -16 % hurt SHORT copies? Book T, only traders that
pass the bar AT the moment of entry. Research only; real rules and the desk are not touched (reference for backlog 275).

Pre-registered before any result was seen:
 Book T, point-in-time bar, copy mechanics exactly as backlog 334 (bn_whale_disp334.py / bn_whale_liq271.one):
   ws_trips + data/whale_trades, known leverage, closed >= 10 min ago; bar = X's trips closed before t0 and opened in
   [t0 - 60 d, t0): >= 20, win >= 70 %, PF >= 2, sum > 0; copy in at the first 5m bar >= open + 2 min, out at the first
   bar >= close + 2 min, costs 0.20 %.
 For every SHORT copy: a16 = return with stop +16 % above our entry (today's rule), a25 = return with stop +25 %.
   Sizing is risk-based (3 % of budget per stop distance), so at EQUAL RISK the -25 % copy is 16/25 = 0.64 the size:
   D = 0.64 * a25 - a16 (p.p. of the -16 %-sized notional, per copy). D > 0 means the wider stop earns more at equal risk.
   Clusters trader x coin x day (mean D per cluster), t over clusters; halves by the median entry time.
 PASS (only a reference for backlog 275, no rule change): mean D > 0 in BOTH halves and t >= 2 on all. 1 test.
 Descriptive: share of short copies stopped at -16 % before the trader's exit; among those the share where the trader's
   own trip closed in profit; the same for longs (info). Info only: D at the same size (a25 - a16); D for longs;
   D inside BTC regime (via regime_cells.Regime, bull/bear split).
Usage: bn_whale_stop337.py DB OUT.json"""
import json, os, sys, time
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from bn_whale_disp334 import pit, halves, tret, LINES, DAY
from regime_cells import Regime


def stop_px(entry, side, pct):
    s = 1 if side == "LONG" else -1
    return entry * (1 - s * pct / 100)


def main():
    db, out = sys.argv[1], sys.argv[2]
    reg = Regime(".")
    now = time.time() * 1000
    rows = [r for r in L.lev_trips(db) if r[6] <= now - 10 * L.MIN and r[8]]
    by = defaultdict(list)
    for r in rows:
        by[r[1]].append(r)
    ok = {}
    for tr, lst in by.items():
        lst.sort(key=lambda r: r[5])
        for r, x in zip(lst, pit(lst)):
            ok[(r[0], r[1], r[2])] = x[0]
    pop = [r for r in rows if ok[(r[0], r[1], r[2])]]
    print(f"book T trips {len(rows)}, traders {len(by)}, bar-at-entry {len(pop)}", flush=True)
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
        x16 = L.one(S, r[4], e, t_in, t_out, r[7], float(r[10]), stop_px(e, r[4], 16.0))
        x25 = L.one(S, r[4], e, t_in, t_out, r[7], float(r[10]), stop_px(e, r[4], 25.0))
        x0 = L.one(S, r[4], e, t_in, t_out, r[7], float(r[10]), stop_px(e, r[4], 1e6 if r[4] == "SHORT" else 99.99))
        if not (x16 and x25 and x0):
            continue
        a16, a25 = x16["a"], x25["a"]
        try:
            rg = reg(t_in)
        except Exception:  # noqa: BLE001
            rg = None
        res.append({"tr": r[1], "coin": r[3], "day": r[5] // DAY, "side": r[4], "t": t_in, "a16": a16, "a25": a25,
                    "a0": x0["a"], "D": 0.64 * a25 - a16, "Dsame": a25 - a16, "stopped16": a16 <= -16.0 + 0.01,
                    "stopped25": a25 <= -25.0 + 0.01, "whale_win": tret(r) > 0, "reg": str(rg)})
    print(f"copies with candles {len(res)}", flush=True)
    O = {"copies": len(res)}
    for side in ("SHORT", "LONG"):
        xs = [r for r in res if r["side"] == side]
        st16 = [r for r in xs if r["stopped16"]]
        O[side] = {"n": len(xs), "stopped16": len(st16), "stopped25": sum(r["stopped25"] for r in xs),
                   "share_stopped16": round(len(st16) / len(xs), 4) if xs else None,
                   "stopped16_whale_win": round(sum(r["whale_win"] for r in st16) / len(st16), 3) if st16 else None,
                   "sum_a16": round(sum(r["a16"] for r in xs), 1), "sum_a25_x064": round(sum(0.64 * r["a25"] for r in xs), 1),
                   "sum_a25": round(sum(r["a25"] for r in xs), 1), "sum_nostop": round(sum(r["a0"] for r in xs), 1)}
    sh = [r for r in res if r["side"] == "SHORT"]
    O["main"] = halves("D shorts equal risk", sh, "D")
    O["info_same_size"] = halves("D shorts same size", sh, "Dsame")
    O["info_longs"] = halves("D longs equal risk", [r for r in res if r["side"] == "LONG"], "D")
    regs = sorted({r["reg"] for r in sh})
    O["info_regime"] = {g: halves(f"D shorts reg {g}", [r for r in sh if r["reg"] == g], "D") for g in regs}
    m = O["main"]
    O["pass"] = bool(m.get("h1") and all(m[h].get("mean") is not None and m[h]["mean"] > 0 for h in ("h1", "h2"))
                     and m["all"].get("t") is not None and m["all"]["t"] >= 2)

    def f(o):
        if "all" not in o:
            return f"n {o.get('n')}"
        a, h1, h2 = o["all"], o["h1"], o["h2"]
        return (f"n {a['n']} cl {a['clusters']} D {a['mean']} t {a['t']} | h1 {h1['mean']} t {h1['t']} | "
                f"h2 {h2['mean']} t {h2['t']} ({o['from']}..{o['mid']}..{o['to']})")
    print(f"::notice title=stop337 SUMMARY::pass {O['pass']} | MAIN shorts equal-risk {f(m)} | same size "
          f"{f(O['info_same_size'])} | longs equal-risk {f(O['info_longs'])}")
    print(f"::notice title=stop337 DESCR::SHORT {json.dumps(O['SHORT'])} | LONG {json.dumps(O['LONG'])}")
    print("::notice title=stop337 REGIME::" + " | ".join(f"{g}: {f(v)}" for g, v in O["info_regime"].items()))
    for imp, ln in LINES:
        print(("::notice " if imp else "") + ln)
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
