"""Backlog 342 (02.12.2026 21:15 Athens): «imitation penalty» (Luo, Xu, Feng, Liu, arXiv 2601.08641 — in meme copy-trading the
smart wallets make +14 % a trade, their copiers +3 %, because of their own price impact and manipulating bots). Our size is
small, but the desk and the account enter thin coins (USELESS, SKY). Are copies in thin coins worse? Research only; real
rules and the desk are not touched.

Pre-registered before any result was seen:
 Book T (Binance lead traders, ws_trips + data/whale_trades, known leverage, closed >= 10 min ago), only copies where the
   trader passes the bar AT the moment of entry (backlog 334 pit: 60 d, >= 20, win >= 70 %, PF >= 2, sum > 0). Copy
   mechanics as backlog 334/337/341: in at the first 5m bar >= open + 2 min, out at the first bar >= close + 2 min,
   stop -16 % from our entry, costs 0.20 %.
 Liquidity = Binance USDT-M quote turnover of the coin over the 24 h (288 five-minute bars) BEFORE our entry bar; copies
   with < 240 bars of volume in that window are dropped. Terciles fixed over the whole sample (not tuned).
 MAIN: A = bottom tercile (thin), B = the other two, compared ONLY inside cells side x BTC regime x ISO week
   (regime_cells.within_cell, clusters trader x coin x day, t over clusters).
   PASS = D <= -1 p.p. in BOTH halves (split by median entry time, each half >= 15 A-copies in used cells) AND
   t <= -2 on all AND D < 0 after dropping the trader with the most A-copies. 1 test.
   Only then: a note to the owner for a liquidity filter (owner decision; nothing changes automatically).
 Info only: naive mean / win per tercile and side; entry gap (our entry vs the trader's entry, against us = +) per
   tercile in book T (market drift in 2 min, not our impact); the desk's own journal (web/whales_live.json desk.closed):
   our entry vs the trader's entry per tercile of the same 24 h turnover (our real-ish slippage + lateness).
Usage: bn_whale_liqt342.py DB OUT.json"""
import bisect, json, os, statistics as st, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
import bn_whale_stops as B
from bn_whale_disp334 import pit, DAY
from bn_whale_stop337 import stop_px
from regime_cells import Regime, within_cell

# --- capture quote volume (kline column 7) while the shared loader reads the archive -------------------------------------
QV = defaultdict(dict)          # sym -> {bar_t: quote volume}
_get, _rows, _cur = B.get, B.csv_rows, [None]


def _g(url, *a, **k):
    _cur[0] = url.split("/klines/")[1].split("/")[0] if "/klines/" in url else None
    return _get(url, *a, **k)


def _r(blob):
    out = _rows(blob)
    if _cur[0]:
        d = QV[_cur[0]]
        for p in out:
            try:
                d[int(p[0])] = float(p[7])
            except (IndexError, ValueError):
                pass
    return out


B.get, B.csv_rows = _g, _r


def turnover(coin, t_bar):
    import bn_whale_flip245 as F
    sym = F.ALIAS.get(coin, coin) + "USDT"
    d = QV.get(sym)
    if not d:
        return None
    if "_ts" not in d:
        d["_ts"] = sorted(k for k in d if k != "_ts")
    ts = d["_ts"]
    i = bisect.bisect_left(ts, t_bar)
    lo = bisect.bisect_left(ts, t_bar - DAY)
    if i - lo < 240:
        return None
    return sum(d[ts[q]] for q in range(lo, i))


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
        return bool(all(O[h]["cells_used"] and O[h]["nA"] >= 15 and O[h]["D"] <= -1 for h in ("h1", "h2"))
                    and O["all"]["t"] <= -2 and O["drop_top"]["D"] < 0)
    except (KeyError, TypeError):
        return False


def mean(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


def main():
    db, out = sys.argv[1], sys.argv[2]
    reg = Regime(".")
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
    print(f"book T trips {len(rows)}, traders {len(by)}, bar-at-entry {len(pop)}", flush=True)
    for r in pop:
        L.want(r[3], r[5] - DAY - L.H, r[6] + L.H)
    # the desk's own journal: make sure its coins/spans are loaded too
    try:
        desk = [c for c in json.load(open("web/whales_live.json"))["desk"].get("closed", [])
                if c.get("whale_entry") and c.get("entry") and c.get("opened_t")]
    except Exception as e:  # noqa: BLE001
        print(f"desk journal: {e}")
        desk = []
    for c in desk:
        coin = c.get("coin") or str(c.get("id", "W--")).split("-")[1]
        c["_coin"] = coin
        L.want(coin, c["opened_t"] - DAY - L.H, c["opened_t"] + L.H)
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
        tv = turnover(r[3], S["t"][i])
        if not x or tv is None or reg(t_in) is None:
            continue
        s = 1 if r[4] == "LONG" else -1
        gap = s * (e / r[7] - 1) * 100 if r[7] else None
        res.append({"tr": r[1], "coin": r[3], "day": int(t_in // DAY), "side": r[4], "t": t_in, "ret": x["a"] / 100,
                    "tv": tv, "gap": gap})
    print(f"copies with candles+turnover+regime {len(res)}", flush=True)
    O = {"copies": len(res)}
    if len(res) < 60:
        print(f"::warning title=liqt342::too few copies {len(res)}")
        json.dump(O, open(out, "w"), indent=1)
        return
    tvs = sorted(r["tv"] for r in res)
    q1, q2 = tvs[len(tvs) // 3], tvs[2 * len(tvs) // 3]
    O["tercile_usd"] = [round(q1), round(q2)]
    for r in res:
        r["terc"] = 0 if r["tv"] < q1 else (1 if r["tv"] < q2 else 2)
        r["grp"] = r["terc"] == 0
    O["naive"] = {}
    for side in ("ALL", "LONG", "SHORT"):
        for k in range(3):
            g = [r for r in res if r["terc"] == k and (side == "ALL" or r["side"] == side)]
            xs = [r["ret"] * 100 for r in g]
            gp = [r["gap"] for r in g if r["gap"] is not None]
            O["naive"][f"{side} T{k + 1}"] = {"n": len(xs), "mean": mean(xs),
                                              "win": round(sum(v > 0 for v in xs) / len(xs), 3) if xs else None,
                                              "gap_med": round(st.median(gp), 3) if gp else None,
                                              "traders": len({r["tr"] for r in g}), "coins": len({r["coin"] for r in g})}
    O["main"] = test(res, reg)
    O["info_long"] = test([r for r in res if r["side"] == "LONG"], reg)
    O["info_short"] = test([r for r in res if r["side"] == "SHORT"], reg)
    O["pass"] = ok(O["main"])
    # the desk: our entry vs the trader's entry by tercile (same cut points)
    dk = defaultdict(list)
    for c in desk:
        S = L.ser(c["_coin"])
        if not S:
            continue
        i = L.B.bar_at(S, c["opened_t"])
        tv = turnover(c["_coin"], S["t"][i]) if i is not None else None
        if tv is None:
            continue
        s = 1 if str(c.get("side", "")).upper().startswith("L") else -1
        k = 0 if tv < q1 else (1 if tv < q2 else 2)
        dk[k].append((s * (c["entry"] / c["whale_entry"] - 1) * 100, bool(c.get("join"))))
    O["desk_gap"] = {f"T{k + 1}": {"n": len(v), "fresh_n": sum(1 for g, j in v if not j),
                                   "fresh_med": round(st.median([g for g, j in v if not j]), 3) if any(not j for g, j in v) else None,
                                   "all_med": round(st.median([g for g, _ in v]), 3) if v else None}
                     for k, v in sorted(dk.items())}

    def f(o):
        if "all" not in o:
            return f"n {o.get('n')}"
        a, h1, h2 = o["all"], o["h1"], o["h2"]
        d = o.get("drop_top") or {}
        return (f"D {a['D']} t {a['t']} cells {a['cells_used']}/{a['cells']} nA {a['nA']} nB {a['nB']} naive {a['naive_d']} "
                f"| h1 D {h1['D']} t {h1['t']} nA {h1['nA']} | h2 D {h2['D']} t {h2['t']} nA {h2['nA']} "
                f"| drop top D {d.get('D')} t {d.get('t')} ({o['from']}..{o['mid']}..{o['to']})")
    print(f"::notice title=liqt342 SUMMARY::pass {O['pass']} | thin tercile (< ${O['tercile_usd'][0]:,}/24h) vs rest in "
          f"cells: {f(O['main'])}")
    print(f"::notice title=liqt342 LONG::{f(O['info_long'])}")
    print(f"::notice title=liqt342 SHORT::{f(O['info_short'])}")
    print("::notice title=liqt342 NAIVE::" + " | ".join(f"{k}: n {v['n']} mean {v['mean']} win {v['win']} gap {v['gap_med']} "
                                                          f"tr {v['traders']} c {v['coins']}" for k, v in O["naive"].items()))
    print("::notice title=liqt342 DESK::" + " | ".join(f"{k}: n {v['n']} fresh {v['fresh_n']} med gap fresh {v['fresh_med']} "
                                                         f"all {v['all_med']}" for k, v in O["desk_gap"].items()))
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
