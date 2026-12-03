"""Pattern history (owner 03.12.2026 15:34): on the 4h of BTC / ETH / SOL over the last 2 years (lab.npz, Binance 15m → 4h), every
pattern of cnq/agents/patterns.detect is followed bar by bar; at its FIRST break (a 4h close beyond the level / the line): which way it
broke, the move after 1 / 4 days, and whether the measured target was reached within 10 days. Honest n, no gate (a risk flag only).
Plus today's case on OKX 4h bars (history-candles). Usage: patterns_hist.py lab.npz OUT.json"""
import json, math, os, statistics, sys, time, urllib.request

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from cnq.agents import patterns as P

T0 = 1733011200000


def note(title, msg):
    print(f"::notice title={title}::" + msg.replace("%", "%25").replace("\n", "%0A"), flush=True)


def bars4h(D, coin):
    k = list(D["coins"]).index(coin)
    T, X = D["T"], D["P"][k]
    i0 = int(np.searchsorted(T, T0))
    i0 += (-(int(T[i0]) // 900_000)) % 16
    n = (len(T) - i0) // 16
    o = X[0, i0:i0 + n * 16].reshape(n, 16)[:, 0]
    h = X[1, i0:i0 + n * 16].reshape(n, 16).max(1)
    l = X[2, i0:i0 + n * 16].reshape(n, 16).min(1)
    c = X[3, i0:i0 + n * 16].reshape(n, 16)[:, -1]
    t = T[i0:i0 + n * 16].reshape(n, 16)[:, 0]
    return [(int(t[j]), float(o[j]), float(h[j]), float(l[j]), float(c[j])) for j in range(n) if c[j] == c[j]]


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def study(rows, coin):
    seen, ev = {}, []
    for j in range(60, len(rows) - 1):
        for p in P.detect(rows[:j + 1], "4h", coin):
            key = (p["kind"], int(math.log(p["level"]) / math.log(1.01)))          # one pattern per kind and ~1% level bucket
            if p["status"] in ("broken_down", "broken_up"):
                if key in seen and j - seen[key] < 60:
                    continue
                seen[key] = j
                c0 = rows[j][4]
                d = -1 if p["status"] == "broken_down" else 1
                fut = rows[j + 1:j + 61]
                r1 = (rows[min(j + 6, len(rows) - 1)][4] / c0 - 1) * 100
                r4 = (rows[min(j + 24, len(rows) - 1)][4] / c0 - 1) * 100
                if p["kind"] == "ascending_triangle":
                    tgt = p["target"] if d > 0 else p["level"] - p["height"]
                else:
                    tgt = p["target"] if d < 0 else p["line_now"] + p["height"] if p.get("line_now") else None
                hit = any((d < 0 and r[3] <= tgt) or (d > 0 and r[2] >= tgt) for r in fut) if tgt else None
                ev.append({"coin": coin, "kind": p["kind"], "dir": "down" if d < 0 else "up", "t": rows[j][0], "level": p["level"],
                           "r1d": round(r1, 2), "r4d": round(r4, 2), "target_hit_10d": hit, "height_pct": round(p["height"] / c0 * 100, 2)})
    return ev


def okx4h(coin, n=300):
    rows, after = [], ""
    for _ in range(4):
        u = f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar=4H&limit=100" + (f"&after={after}" if after else "")
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "cnq-research"}), timeout=20) as r:
            d = json.loads(r.read().decode()).get("data") or []
        if not d:
            break
        rows += d
        after = d[-1][0]
        time.sleep(0.2)
    return sorted({int(r[0]): (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in rows if str(r[8]) == "1"}.values())[-n:]


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    allev = []
    for coin in ("BTC", "ETH", "SOL"):
        allev += study(bars4h(D, coin), coin)
    res = {}
    for kind in ("descending_triangle", "ascending_triangle", "weakening_support"):
        e = [x for x in allev if x["kind"] == kind]
        dn, up = [x for x in e if x["dir"] == "down"], [x for x in e if x["dir"] == "up"]
        res[kind] = {"n": len(e), "down": len(dn), "up": len(up),
                     "down_r1d_med": med([x["r1d"] for x in dn]), "down_r4d_med": med([x["r4d"] for x in dn]),
                     "up_r1d_med": med([x["r1d"] for x in up]), "up_r4d_med": med([x["r4d"] for x in up]),
                     "down_target_hit": f"{sum(1 for x in dn if x['target_hit_10d'])}/{len(dn)}",
                     "up_target_hit": f"{sum(1 for x in up if x['target_hit_10d'])}/{len(up)}",
                     "height_pct_med": med([x["height_pct"] for x in e]),
                     "by_coin": {c: f"{sum(1 for x in e if x['coin'] == c and x['dir'] == 'down')}↓/{sum(1 for x in e if x['coin'] == c and x['dir'] == 'up')}↑" for c in ("BTC", "ETH", "SOL")}}
    note("patterns history 4h (2y, BTC/ETH/SOL)", "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in res.items()))
    today = {}
    try:
        rows = okx4h("BTC")
        hits = []
        for j in range(len(rows) - 60, len(rows)):
            for p in P.detect(rows[:j + 1], "4h", "BTC"):
                if p["kind"] == "descending_triangle" and (not hits or hits[-1]["status"] != p["status"]):
                    hits.append({k: p[k] for k in ("status", "level", "touches", "line_now", "height", "target", "close")} |
                                {"bar": time.strftime("%d.%m %H:%M", time.gmtime(rows[j][0] / 1000)), "since": time.strftime("%d.%m", time.gmtime(p["since"] / 1000))})
        today = {"btc_4h_desc_triangle_timeline": hits[-8:], "low_since": min(r[3] for r in rows[-12:])}
        note("patterns today BTC 4h", json.dumps(today, ensure_ascii=False)[:3800])
    except Exception as e:  # noqa: BLE001
        note("patterns today BTC 4h", f"failed: {type(e).__name__} {e}")
    json.dump({"summary": res, "events": allev, "today": today}, open(outp, "w"))
    note("patterns events (last 12)", "\n".join(json.dumps(x) for x in allev[-12:]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
