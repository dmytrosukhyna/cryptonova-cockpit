"""Setup 1 re-proof (coordinator 04.12 ~17:20 Kyiv): the LIVE detector (cn_system.detect_retest_low) with the study's event merging
(crash days < 3 days apart = one event) and the funding of the signal bar, on all 4 years; exit A (half at 2R, the rest trails 1.5 ATR,
floored at entry + fees). Re-arm gate: avg R ≥ +0.10, n ≥ 50, t ≥ 1.5 (the coordinator decides). Top-10 and all 30 lab coins.
Usage: setup1_reproof.py lab.npz OUT.json"""
import json, sys

import numpy as np

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import exit_ladder as EX  # noqa: E402


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    names = [str(x) for x in D["coins"]]
    tb, ob, hb, lb, cb, vb, fb = EX.hourly(D, names.index("BTC"))
    day = tb // 86_400_000
    ends = np.nonzero(np.diff(day) > 0)[0]
    ev, last = [], -10 ** 15
    for a_, b_ in zip(ends[:-1], ends[1:]):
        te = int(tb[b_]) + EX.H
        if cb[b_] / cb[a_] - 1 <= -0.05 and te - last >= 3 * 86_400_000:
            ev.append(te)
            last = te
    res = {}
    for uni, coins in (("top10", [c for c in EX.TOP if c in names]), ("all30", names)):
        L = []
        for coin in coins:
            t, o, h, l, c, v, f = EX.hourly(D, names.index(coin))
            for (i, e, stop, tgt) in EX.entries_setup1(t, o, h, l, c, v, f, ev):
                r = EX.sim(h, l, c, i, e, stop, tgt, EX.atr_at(h, l, c, i - 1), "A")
                if r:
                    L.append((int(t[i]), r[0], r[1], r[2]))
        s12 = EX.summ([x for x in L if x[0] >= 1764547200000])
        s12["gate_12m"] = bool(s12.get("n", 0) >= 50 and (s12.get("exp_R") or -9) >= 0.10 and (s12.get("t") or 0) >= 1.5)
        res[uni + "_12m"] = s12
        s = EX.summ(L)
        L.sort()
        R = [x[1] for x in L]
        s["halves"] = [round(float(np.mean(R[:len(R) // 2])), 3), round(float(np.mean(R[len(R) // 2:])), 3)] if len(R) > 3 else None
        g, l_ = sum(r for r in R if r > 0), -sum(r for r in R if r < 0)
        s["pf"] = round(g / l_, 2) if l_ else None
        s["gate"] = bool(s.get("n", 0) >= 50 and (s.get("exp_R") or -9) >= 0.10 and (s.get("t") or 0) >= 1.5)
        res[uni] = s
    print(f"::notice title=setup 1 re-proof (events {len(ev)})::" + "%0A".join(f"{k}: {json.dumps(v)}" for k, v in res.items()), flush=True)
    json.dump(res, open(outp, "w"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
