"""The loop's tester (cnq/agents/research_loop): every hypothesis in the ledger without a result → tested on lab.npz (Binance 15m, 30
coins, to 2026-11-30) by its pre-registered template; three windows: «2y» = the two years before the holdout, «12m» = the last 12
months before the holdout, «holdout» = the last 90 days of the data (the author never saw them: hypotheses are written from live
events, and the generator gets no history). Exit A (half at 2R, the rest trails 1.5 ATR with the break-even floor, ≤ 72 h), costs
0.2 % a round trip. Then Benjamini–Hochberg over every tested row of the family → the verdict; the passes go to paper.
Usage: loop_test.py lab.npz"""
import json, math, statistics, sys, time

import numpy as np

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", ".."))
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import exit_ladder as EX  # noqa: E402
from cnq.agents import research_loop as RL  # noqa: E402

H, DAY = 3_600_000, 86_400_000


def sim_side(o, h, l, c, i, long, stop, a):
    e = o[i]
    if long:
        if stop >= e:
            return None
        r = EX.sim(h, l, c, i, e, stop, e + 2 * (e - stop), a, "A")
    else:
        if stop <= e:
            return None
        K = 2 * e
        r = EX.sim(K - l, K - h, K - c, i, e, K - stop, K - (e - 2 * (stop - e)), a, "A")
    return r[0] if r else None


def run(D, hyp):
    p = hyp.get("params") or {}
    names = [str(x) for x in D["coins"]]
    coin = p.get("coin", "BTC")
    if coin not in names:
        return None
    t, o, h, l, c, v, f = EX.hourly(D, names.index(coin))
    tb, ob, hb, lb, cb, vb, fb = EX.hourly(D, names.index("BTC"))
    bmap = {int(x): j for j, x in enumerate(tb)}
    out, busy = [], -1
    tpl = hyp.get("template")
    hold = int(p.get("hold", 72))
    for i in range(200, len(c) - 75):
        if i <= busy:
            continue
        long = None
        if tpl in ("move_follow", "move_fade"):
            j = bmap.get(int(t[i]))
            w = int(p.get("win", 1))
            if j is None or j < w + 1:
                continue
            r_now, r_prev = cb[j] / cb[j - w] - 1, cb[j - 1] / cb[j - 1 - w] - 1
            thr = float(p.get("pct", 2)) / 100
            down = p.get("dir") == "down"
            hit = (r_now <= -thr and r_prev > -thr) if down else (r_now >= thr and r_prev < thr)
            if not hit:
                continue
            long = (not down) if tpl == "move_follow" else down
        elif tpl == "breakdown_follow":
            n = int(p.get("days", 30)) * 24
            if i < n + 1:
                continue
            lo = float(np.min(l[i - n:i]))
            if not (c[i] < lo and c[i - 1] >= lo):
                continue
            long = False
        else:
            return None
        a = EX.atr_at(h, l, c, i)
        stop = (o[i + 1] - 1.5 * a) if long else (o[i + 1] + 1.5 * a)
        r = sim_side(o, h, l, c, i + 1, long, stop, a)
        if r is not None and math.isfinite(r):
            out.append((int(t[i + 1]), r))
            busy = i + min(hold, 72)
    return out


def stats(xs):
    R = [r for _, r in xs]
    if len(R) < 3:
        return {"n": len(R), "avg_r": round(statistics.mean(R), 3) if R else None, "t": None}
    sd = statistics.stdev(R)
    g, l_ = sum(r for r in R if r > 0), -sum(r for r in R if r < 0)
    return {"n": len(R), "avg_r": round(statistics.mean(R), 3), "t": round(statistics.mean(R) / (sd / math.sqrt(len(R))), 2) if sd else 0.0,
            "pf": round(g / l_, 2) if l_ else None, "sd": round(sd, 3)}


def main(path):
    D = dict(np.load(path, allow_pickle=True))
    t_end = int(D["T"][-1])
    t_hold = t_end - RL.HOLDOUT_DAYS * DAY
    t_2y, t_12 = t_hold - 730 * DAY, t_hold - 365 * DAY
    L = RL.load()
    cur = RL.latest(L)
    todo = [h for h in cur.values() if h.get("template") and h.get("t") is None and not h.get("tested") and h.get("verdict") != "дубль"]
    new = []
    for h in todo:
        xs = run(D, h)
        if xs is None:
            new.append({"id": h["id"], "tested": int(time.time() * 1000), "verdict": "нет данных для истории"})
            continue
        w = {"2y": stats([x for x in xs if t_2y <= x[0] < t_hold]), "12m": stats([x for x in xs if t_12 <= x[0] < t_hold]),
             "holdout": stats([x for x in xs if x[0] >= t_hold])}
        new.append({"id": h["id"], "tested": int(time.time() * 1000), "n": w["2y"]["n"], "avg_r": w["2y"]["avg_r"], "t": w["2y"]["t"],
                    "sd": w["2y"].get("sd"), "windows": w, **({"verdict": "мало сделок"} if w["2y"]["t"] is None else {})})
    RL.append(new)
    RL.append(RL.mark_dups(list(RL.latest(RL.load()).values())))
    rows = list(RL.latest(RL.load()).values())
    passed = RL.bh_pass(rows)
    fin = []
    for r in rows:
        if r.get("template") and r.get("t") is not None and r.get("verdict") != "дубль":
            v = RL.verdict(r, passed)
            if v != r.get("verdict"):
                fin.append({"id": r["id"], "verdict": v, **({"state": "paper"} if v == "прошла" and not r.get("state") else {})})
    RL.append(fin)
    doc = RL.publish(RL.load())
    print(f"::notice title=loop tests::tested {len(new)}, verdict changes {len(fin)}; {doc['line_ru']}", flush=True)
    for r in new:
        print(f"::notice title=loop {r['id']}::" + json.dumps(r, ensure_ascii=False)[:900], flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
