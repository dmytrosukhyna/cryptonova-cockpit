"""Backlog 349 (04.12.2026 03:20 Athens): placebo control for backlog 348.
348 found «hold a hidden trader's copy blind to the −16 % stop or 24 h» beat «close at once» by +1.08 pp (t 9.6). The gain
could be plain market drift (shorts on a falling market), not the trader's information. Pre-registered before any result:
 Same population and hide moment th as bn_whale_hide348.py (book T, bar-at-entry, trip >= 1 h, copies stopped before th
   dropped). H24 = hold from th to the stop or th + 24 h (exactly as 348).
 Placebo: same coin, same side, same stop distance (stop / price at th), but a moment tp = th + d, d = ±1…7 days from a fixed
   hash of (trip id, try), where the trader holds NO position in that coin during [tp, tp + 24 h] (his own trips, any side);
   tp + 24 h must be closed (<= now − 1 h) and covered by candles. Up to 40 tries for 5 valid placebos; copies with < 3 valid
   placebos are dropped. P24 = mean of the placebo holds (stop or 24 h).
 Per copy D = H24 − P24. Unit = cluster trader x coin x day (mean). PASS = mean D > 0 in BOTH halves (median th, each >= 15
   clusters) AND t >= 2 on all (1 check) AND mean D > 0 without the trader with the most clusters.
   Only then: proposal to the owner «скрыл позиции → держать до стопа −16 % или 24 ч» (real exits, his decision).
 Info: each side; P24 alone (how much of 348's gain the market gave anyway).
Usage: bn_whale_hide349.py DB OUT.json"""
import hashlib, json, os, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from bn_whale_disp334 import pit, DAY
from bn_whale_stop337 import stop_px
from bn_whale_hide348 import u_of, walk, test as test224, tstat, clusters

H = 3_600_000
NP, TRIES, MINP = 5, 40, 3


def test(rows, key):
    O = test224(rows, key)
    if "all" in O:  # same as 348 but the pre-registered single-check bar t >= 2
        O["pass"] = bool(O["h1"].get("n", 0) >= 15 and O["h2"].get("n", 0) >= 15 and O["h1"]["mean"] > 0
                         and O["h2"]["mean"] > 0 and (O["all"].get("t") or 0) >= 2.0 and (O["drop_top"].get("mean") or 0) > 0)
    return O


def d_of(key, k):
    x = int(hashlib.sha1(f"{key}#{k}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    sign = 1 if x >= 0.5 else -1
    return sign * int((1 + 6 * ((x * 2) % 1)) * DAY)


def main():
    db, out = sys.argv[1], sys.argv[2]
    now = time.time() * 1000
    rows = [r for r in L.lev_trips(db) if r[6] <= now - 10 * L.MIN and r[8]]
    by = defaultdict(list)
    held = defaultdict(list)  # (trader, coin) -> [(t0, t1)]
    for r in rows:
        by[r[1]].append(r)
        held[(r[1], r[3])].append((r[5], r[6]))
    okk = {}
    for tr, lst in by.items():
        lst.sort(key=lambda r: r[5])
        for r, x in zip(lst, pit(lst)):
            okk[(r[0], r[1], r[2])] = x[0]
    pop = [r for r in rows if okk[(r[0], r[1], r[2])] and r[6] - r[5] >= H]
    print(f"book T trips {len(rows)}, bar-at-entry & >=1h {len(pop)}", flush=True)
    for r in pop:
        L.want(r[3], r[5] - 8 * DAY, max(r[6], r[5] + int(0.9 * (r[6] - r[5])) + 25 * H) + 8 * DAY)
    res, drop = [], Counter()
    for r in sorted(pop, key=lambda r: r[3]):
        S = L.ser(r[3])
        if not S:
            drop["no candles"] += 1; continue
        key = f"{r[0]}|{r[1]}|{r[2]}"
        t_in, t_out = r[5] + L.DELAY, r[6] + L.DELAY
        th = int(t_in + u_of(key) * (t_out - t_in))
        i, ih, jo = L.B.bar_at(S, t_in), L.B.bar_at(S, th), L.B.bar_at(S, t_out)
        j24 = L.B.bar_at(S, th + 24 * H)
        if None in (i, ih, jo, j24) or not (i < ih < jo):
            drop["window"] += 1; continue
        side = r[4]; s = 1 if side == "LONG" else -1
        e = S["k"][S["t"][i]][0]
        sp = stop_px(e, side, 16.0)
        _, hit = walk(S, side, i, ih, sp)
        if hit:
            drop["stopped before hide"] += 1; continue
        ph = S["k"][S["t"][ih]][0]
        px, _ = walk(S, side, ih, j24, sp)
        h24 = s * (px / ph - 1) * 100
        ratio = sp / ph
        pl = []
        for k in range(TRIES):
            if len(pl) >= NP:
                break
            tp = th + d_of(key, k)
            if tp + 25 * H > now:
                continue
            if any(a < tp + 24 * H and b > tp for a, b in held[(r[1], r[3])]):
                continue
            a, b = L.B.bar_at(S, tp), L.B.bar_at(S, tp + 24 * H)
            if a is None or b is None or b <= a:
                continue
            pp = S["k"][S["t"][a]][0]
            qx, _ = walk(S, side, a, b, pp * ratio)
            pl.append(s * (qx / pp - 1) * 100)
        if len(pl) < MINP:
            drop["placebo < 3"] += 1; continue
        p24 = sum(pl) / len(pl)
        res.append({"tr": r[1], "coin": r[3], "side": side, "day": int(th // DAY), "th": th,
                    "H24": h24, "P24": p24, "D": h24 - p24, "np": len(pl)})
    print(f"copies with placebo {len(res)}; dropped {dict(drop)}", flush=True)
    O = {"copies": len(res), "dropped": dict(drop),
         "mean_placebos": round(sum(x["np"] for x in res) / max(1, len(res)), 2)}
    for v in ("D", "H24", "P24"):
        O[v] = test(res, v)
        for side in ("LONG", "SHORT"):
            O[f"{v}_{side}"] = test([x for x in res if x["side"] == side], v)
    O["pass"] = O["D"].get("pass", False)

    def f(o):
        if "all" not in o:
            return f"n {o.get('n')}"
        return (f"all {o['all']} | h1 {o['h1']} | h2 {o['h2']} | drop top {o['drop_top'].get('mean')} "
                f"t {o['drop_top'].get('t')} (mid {o['mid']})")
    print(f"::notice title=hide349 SUMMARY::pass {O['pass']} | copies {len(res)} | D = H24 − placebo %: {f(O['D'])}")
    for v in ("D", "H24", "P24"):
        print(f"::notice title=hide349 {v} sides::LONG {f(O[v + '_LONG'])} || SHORT {f(O[v + '_SHORT'])}")
    print(f"::notice title=hide349 H24 / P24 all::H24 {f(O['H24'])} || P24 {f(O['P24'])}")
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
