"""The loop's tester (cnq/agents/research_loop): every hypothesis in the ledger without a result → tested on lab.npz (Binance 15m, 30
coins, rebuilt twice a week by research-loop-data.yml) by its pre-registered template; three windows: «2y» = the two years before the
holdout, «12m» = the last 12 months before the holdout, «holdout» = the last 90 days of the data (the author never saw them:
hypotheses are written from live events, and the generator gets no history). Exit A (half at 2R, the rest trails 1.5 ATR with the
break-even floor, ≤ 72 h), costs 0.2 % a round trip. Then Benjamini–Hochberg over every tested row of the family → the verdict; the
passes go to paper (state «paper», paper_since = now; scripts/research/loop_paper.py follows them on live OKX candles).
The rule code (trades()) is shared with the paper runner, so paper trades are the SAME rule as the test.
Usage: loop_test.py lab.npz"""
import json, math, statistics, sys, time

import numpy as np

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", ".."))
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import exit_ladder as EX  # noqa: E402
from cnq.agents import research_loop as RL  # noqa: E402

H, DAY, M15 = 3_600_000, 86_400_000, 900_000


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


def spikes(m15, mult, up):
    """15m bars whose volume ≥ mult × the median of the previous 96 bars and whose body moved ≥ 2 % in the move's direction"""
    t, o, h, l, c, v = m15
    if len(v) < 100:
        return []
    from numpy.lib.stride_tricks import sliding_window_view
    med = np.median(sliding_window_view(v[:-1], 96), axis=1)          # med[k] = median of v[k .. k+95] → compared with v[k+96]
    j = np.arange(96, len(v))
    mv = c[j] / o[j] - 1
    ok = (v[j] >= mult * med) & np.isfinite(mv) & ((mv >= 0.02) if up else (mv <= -0.02)) & (med > 0)
    return [(int(t[k]), float(h[k]), float(l[k])) for k in j[ok]]


def trades(hyp, h1, b1, m15=None):
    """the pre-registered rule on arrays → [(entry time, R)]; h1 = (t, o, h, l, c) hourly of the coin, b1 = (t, c) hourly BTC,
    m15 = (t, o, h, l, c, v) 15m of the coin (volume_spike only). Entries need 72 h after them (completed trades only)."""
    p = hyp.get("params") or {}
    t, o, h, l, c = h1
    tb, cb = b1
    bmap = {int(x): j for j, x in enumerate(tb)}
    tpl = hyp.get("template")
    hold = int(p.get("hold", 72))
    out, busy = [], -1
    sig = {}                                    # hourly index → (long, stop) for the volume template
    if tpl == "volume_spike":
        if m15 is None:
            return None
        up = p.get("dir") in ("up", "≥", "вверх")
        long = (p.get("side") == "лонг") if p.get("side") in ("лонг", "шорт") else up
        hidx = {int(x): k for k, x in enumerate(t)}
        for ts, hi, lo in spikes(m15, float(p.get("mult", 4)), up):
            k = hidx.get(((ts + M15) // H + (1 if (ts + M15) % H else 0)) * H)      # the first full hour after the spike bar closed
            if k is None or k < 1:
                continue
            sig.setdefault(k - 1, (long, hi, lo))
    elif tpl not in ("move_follow", "move_fade", "breakdown_follow"):
        return None
    for i in range(200, len(c) - 75):
        if i <= busy:
            continue
        a = EX.atr_at(h, l, c, i)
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
            stop = (o[i + 1] - 1.5 * a) if long else (o[i + 1] + 1.5 * a)
        elif tpl == "breakdown_follow":
            n = int(p.get("days", 30)) * 24
            if i < n + 1:
                continue
            lo = float(np.min(l[i - n:i]))
            if not (c[i] < lo and c[i - 1] >= lo):
                continue
            long = False
            stop = h[i] + 0.3 * a                       # the pre-registered text: «стоп над свечой + 0,3 ATR»
        else:
            if i not in sig:
                continue
            long, hi, lo = sig[i]
            stop = (lo - 0.2 * a) if long else (hi + 0.2 * a)       # «стоп за свечой ± 0,2 ATR» (the spike bar)
        r = sim_side(o, h, l, c, i + 1, long, stop, a)
        if r is not None and math.isfinite(r):
            out.append((int(t[i + 1]), r))
            busy = i + min(hold, 72)
    return out


def run(D, hyp):
    p = hyp.get("params") or {}
    names = [str(x) for x in D["coins"]]
    coin = p.get("coin", "BTC")
    if coin not in names or "BTC" not in names:
        return None
    t, o, h, l, c, v, f = EX.hourly(D, names.index(coin))
    tb, ob, hb, lb, cb, vb, fb = EX.hourly(D, names.index("BTC"))
    m15 = None
    if hyp.get("template") == "volume_spike":
        X = D["P"][names.index(coin)]
        T = D["T"].astype(np.int64)
        ok = np.isfinite(X[3]) & np.isfinite(X[0]) & np.isfinite(X[4])
        m15 = (T[ok], X[0][ok].astype(float), X[1][ok].astype(float), X[2][ok].astype(float), X[3][ok].astype(float), X[4][ok].astype(float))
    return trades(hyp, (t, o, h, l, c), (tb, cb), m15)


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
    print(f"::notice title=loop data::lab.npz ends {time.strftime('%Y-%m-%d %H:%M', time.gmtime(t_end / 1000))} UTC; holdout from "
          f"{time.strftime('%Y-%m-%d', time.gmtime(t_hold / 1000))}", flush=True)
    L = RL.load()
    cur = RL.latest(L)
    todo = [h for h in cur.values() if h.get("template") and h.get("t") is None and not h.get("tested") and h.get("verdict") != "дубль"
            and not str(h.get("template")).startswith(("crowd_", "onchain_", "orb_"))]                  # the crowd rules: scripts/research/crowd_test.py
    new = []
    for h in todo:
        xs = run(D, h)
        if xs is None:
            new.append({"id": h["id"], "tested": int(time.time() * 1000), "verdict": "нет данных для истории"})
            continue
        w = {"2y": stats([x for x in xs if t_2y <= x[0] < t_hold]), "12m": stats([x for x in xs if t_12 <= x[0] < t_hold]),
             "holdout": stats([x for x in xs if x[0] >= t_hold])}
        new.append({"id": h["id"], "tested": int(time.time() * 1000), "n": w["2y"]["n"], "avg_r": w["2y"]["avg_r"], "t": w["2y"]["t"],
                    "sd": w["2y"].get("sd"), "windows": w, "data_end": t_end, **({"verdict": "мало сделок"} if w["2y"]["t"] is None else {})})
    RL.append(new)
    RL.append(RL.mark_dups(list(RL.latest(RL.load()).values())))
    rows = list(RL.latest(RL.load()).values())
    passed = RL.bh_pass(rows)
    fin = []
    now = int(time.time() * 1000)
    for r in rows:
        if r.get("template") and r.get("t") is not None and r.get("verdict") != "дубль":
            v = RL.verdict(r, passed)
            if v != r.get("verdict"):
                fin.append({"id": r["id"], "verdict": v, **({"state": "paper", "paper_since": now} if v == "прошла" and not r.get("state") else {})})
    RL.append(fin)
    doc = RL.publish(RL.load())
    print(f"::notice title=loop tests::tested {len(new)}, verdict changes {len(fin)}; {doc['line_ru']}", flush=True)
    for r in new:
        print(f"::notice title=loop {r['id']}::" + json.dumps(r, ensure_ascii=False)[:900], flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
