"""Backlog 341 (02.12.2026 10:20 Athens): are SHORT copies worse when the Fear & Greed index is extreme (<= 15)?
Research only; real rules and the desk are not touched.

Why: on the real account since 23.11 (index 10-19) 10 short copies after Binance/OKX traders - 0 in profit, -$18.49;
longs in the same days 18, 8 in profit, -$1.49 (journal 02.12). One week of one regime is an anecdote; this is the check
on the history book.

Pre-registered (written before any result was seen):
 Book T, point-in-time bar, copy mechanics exactly as backlog 337 (bn_whale_stop337.py / bn_whale_liq271.one):
   ws_trips + data/whale_trades, known leverage, closed >= 10 min ago; bar = trader's trips closed before t0 and opened in
   [t0 - 60 d, t0): >= 20, win >= 70 %, PF >= 2, sum > 0; copy in at the first 5m bar >= open + 2 min, out at the first
   bar >= close + 2 min, stop -16 % from our entry, costs 0.20 %. Return a = % of notional.
 Fear index: alternative.me daily value of the UTC day of entry (published 00:00 UTC, so known at entry).
   Buckets <= 15 / 16-30 / > 30.
 MAIN (1 test): SHORT copies, group A = index <= 15, group B = index > 15, compared INSIDE cells side x BTC regime
   (SMA50) x ISO week (regime_cells.within_cell; clusters trader x coin x day).
   PASS  if D < 0 on all with t <= -2, D < 0 in BOTH halves (split at the median entry time of the short copies),
         and D stays < 0 when the trader with the most A-clusters is dropped ("not from one trader").
   Only then: candidate demo variant "short copies at fear <= 15 - half size" on the desk (owner decides; nothing here).
 Info only (not decisive): the same for LONG copies; raw means per side x bucket; Binance-only rows; naive (no cells) gap.
Usage: bn_whale_fear341.py DB OUT.json"""
import json, os, sys, time, urllib.request
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from bn_whale_disp334 import pit, DAY
from regime_cells import Regime, within_cell


def fng():
    err = None
    for i in range(4):
        try:
            req = urllib.request.Request("https://api.alternative.me/fng/?limit=0&format=json", headers={"User-Agent": "cnq-research"})
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read())["data"]
            return {int(x["timestamp"]) * 1000 // DAY: int(x["value"]) for x in d}
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(2 + 3 * i)
    raise RuntimeError(f"fng: {err}")


def bucket(v):
    return "le15" if v <= 15 else ("16_30" if v <= 30 else "gt30")


def mean(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


def test(name, rows, reg):
    if len(rows) < 20:
        print(f"::notice title=fear341 {name}::few rows {len(rows)}")
        return {"n": len(rows)}
    rows = sorted(rows, key=lambda r: r["t"])
    mid = rows[len(rows) // 2]["t"]
    O = {"n": len(rows), "from": time.strftime("%Y-%m-%d", time.gmtime(rows[0]["t"] / 1000)),
         "mid": time.strftime("%Y-%m-%d", time.gmtime(mid / 1000)),
         "to": time.strftime("%Y-%m-%d", time.gmtime(rows[-1]["t"] / 1000))}
    for h, sel in (("all", lambda r: True), ("h1", lambda r: r["t"] < mid), ("h2", lambda r: r["t"] >= mid)):
        rs = [r for r in rows if sel(r)]
        O[h] = within_cell(rs, reg)
        O[h]["mean_A"] = mean([r["ret"] * 100 for r in rs if r["grp"]])
        O[h]["mean_B"] = mean([r["ret"] * 100 for r in rs if not r["grp"]])
        O[h]["nA_rows"] = sum(1 for r in rs if r["grp"])
        O[h]["tradersA"] = len({r["tr"] for r in rs if r["grp"]})
    top = Counter((r["tr"]) for r in {(r["tr"], r["coin"], r["day"]): r for r in rows if r["grp"]}.values()).most_common(1)
    if top:
        O["drop_top"] = {"trader": top[0][0][:12], "clusters": top[0][1],
                         **within_cell([r for r in rows if r["tr"] != top[0][0]], reg)}
    x = O
    print(f"::notice title=fear341 {name}::n {x['n']} ({x['from']}..{x['mid']}..{x['to']}) | all D {x['all'].get('D')} t {x['all'].get('t')} "
          f"cells {x['all'].get('cells_used')}/{x['all'].get('cells')} nA {x['all'].get('nA')} nB {x['all'].get('nB')} "
          f"raw A {x['all']['mean_A']} B {x['all']['mean_B']} naive {x['all'].get('naive_d')} t {x['all'].get('naive_t')} | "
          f"h1 D {x['h1'].get('D')} t {x['h1'].get('t')} nA {x['h1'].get('nA')} | h2 D {x['h2'].get('D')} t {x['h2'].get('t')} nA {x['h2'].get('nA')} | "
          f"drop top {x.get('drop_top', {}).get('trader')} ({x.get('drop_top', {}).get('clusters')} cl) D {x.get('drop_top', {}).get('D')} "
          f"t {x.get('drop_top', {}).get('t')} | tradersA {x['all']['tradersA']}")
    return O


def main():
    db, out = sys.argv[1], sys.argv[2]
    reg = Regime(".")
    F = fng()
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
    print(f"book T trips {len(rows)}, traders {len(by)}, bar-at-entry {len(pop)}, fng days {len(F)}", flush=True)
    for r in pop:
        L.want(r[3], r[5] - L.H, r[6] + L.H)
    res = []
    for r in sorted(pop, key=lambda r: r[3]):
        S = L.ser(r[3])
        if not S:
            continue
        t_in, t_out = r[5] + L.DELAY, r[6] + L.DELAY
        v = F.get(t_in // DAY)
        if v is None:
            continue
        x = L.one(S, r[4], None, t_in, t_out, r[7], float(r[10]))
        if not x:
            continue
        res.append({"src": r[0], "tr": r[1], "coin": r[3], "day": t_in // DAY, "side": r[4], "t": t_in,
                    "ret": x["a"] / 100, "fng": v, "b": bucket(v)})
    print(f"copies with candles and index {len(res)}", flush=True)
    O = {"copies": len(res), "buckets": {}}
    for side in ("SHORT", "LONG"):
        for b in ("le15", "16_30", "gt30"):
            xs = [r for r in res if r["side"] == side and r["b"] == b]
            O["buckets"][f"{side}_{b}"] = {"n": len(xs), "traders": len({r["tr"] for r in xs}), "days": len({r["day"] for r in xs}),
                                           "mean": mean([r["ret"] * 100 for r in xs]),
                                           "win": round(sum(r["ret"] > 0 for r in xs) / len(xs), 3) if xs else None}
    print("::notice title=fear341 BUCKETS::" + " | ".join(f"{k} {v['n']} tr{v['traders']} d{v['days']} mean {v['mean']} win {v['win']}"
                                                         for k, v in O["buckets"].items()))
    sh = [dict(r, grp=r["fng"] <= 15) for r in res if r["side"] == "SHORT"]
    lo = [dict(r, grp=r["fng"] <= 15) for r in res if r["side"] == "LONG"]
    O["main"] = m = test("MAIN shorts le15 vs gt15", sh, reg)
    O["info_longs"] = test("info longs le15 vs gt15", lo, reg)
    O["info_bn_shorts"] = test("info bn-only shorts", [r for r in sh if r["src"] == "bn"], reg)
    O["pass"] = bool(m.get("all") and all(m[h].get("D") is not None and m[h]["D"] == m[h]["D"] and m[h]["D"] < 0 for h in ("all", "h1", "h2"))
                     and m["all"].get("t") is not None and m["all"]["t"] <= -2
                     and m.get("drop_top", {}).get("D") is not None and m["drop_top"]["D"] < 0)
    print(f"::notice title=fear341 VERDICT::pass {O['pass']} (1 pre-registered test)")
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
