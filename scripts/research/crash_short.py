"""Short after a crash, continuation (coordinator 04.12.2026): BTC / ETH / SOL, the first 1h close below the 30-day low (the lowest low of
the previous 720 1h bars) → short at the next 1h open; stop = the breakdown bar's high + 0.3 × ATR(1h, 14); exit A (half at 2R, the rest
trails 1.5 ATR, floored at entry − fees); ≤ 72 h; costs 0.2 % a round trip. One trade at a time per coin. The last 12 months
(2025-12 → 2026-11) and the last 2 years. Rules fixed before the run. Usage: crash_short.py lab.npz OUT.json"""
import json, sys

import numpy as np

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import exit_ladder as EX  # noqa: E402

T12, T2Y = 1764547200000, 1733011200000


def main(path, outp):
    D = dict(np.load(path, allow_pickle=True))
    names = [str(x) for x in D["coins"]]
    L = []
    for coin in ("BTC", "ETH", "SOL"):
        t, o, h, l, c, v, f = EX.hourly(D, names.index(coin))
        busy = -1
        for i in range(721, len(c) - 75):
            if t[i] < T2Y or i <= busy:
                continue
            lo30 = float(np.min(l[i - 720:i]))
            if not (c[i] < lo30 and c[i - 1] >= lo30):
                continue
            a = EX.atr_at(h, l, c, i)
            e = o[i + 1]
            stop = h[i] + 0.3 * a
            if stop <= e:
                continue
            K = 2 * e                                                     # the short as a long on 2e − price
            r = EX.sim(K - l, K - h, K - c, i + 1, e, K - stop, K - (e - 2 * (stop - e)), a, "A")
            if r:
                L.append((int(t[i + 1]), r[0], r[1], r[2], coin))
                busy = i + 72
    res = {}
    for name, since in (("12m", T12), ("2y", T2Y)):
        xs = [x for x in L if x[0] >= since]
        s = EX.summ([x[:4] for x in xs])
        s["per_coin"] = {cn: EX.summ([x[:4] for x in xs if x[4] == cn]) for cn in ("BTC", "ETH", "SOL")}
        res[name] = s
    print("::notice title=crash short (continuation)::" + "%0A".join(f"{k}: {json.dumps({kk: vv for kk, vv in v.items() if kk != 'per_coin'})} | "
          + "; ".join(f"{cn} n{p.get('n')} {p.get('exp_R')}" for cn, p in v["per_coin"].items()) for k, v in res.items()), flush=True)
    json.dump(res, open(outp, "w"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
