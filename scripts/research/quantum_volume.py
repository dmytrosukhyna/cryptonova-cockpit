"""«Квант-объём» backtest (owner 04.12.2026 17:53): ZEC, STRK, ALGO, IOTA, Binance USDT-M 15m (data.binance.vision monthly archives),
the full history available and the last 12 months (2025-12 → 2026-11). Rules = cnq/agents/quantum.spike / vol_step: a 15m bar with
quote volume ≥ M × the median of the previous 96 bars and ≥ +2 % closing in its upper third → long at the next open (≤ −2 %, lower third
→ short, mirrored); stop beyond the spike bar ± 0.2 ATR(15m); half at 2R, the rest trails 1.5 ATR(15m) with the break-even floor;
out after 24 h; one trade per coin at a time; costs 0.2 % a round trip. M = 3 / 4 / 6. Usage: quantum_volume.py OUT.json"""
import datetime as dt, json, math, statistics, sys

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), ".."))
import fetch_alt100 as FA  # noqa: E402

T12 = 1764547200000
COINS = ["ZEC", "STRK", "ALGO", "IOTA"]


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def bars(coin):
    sym = f"{coin}USDT"
    out = {}
    d = dt.date(2020, 1, 1)
    end = dt.date.today().replace(day=1)
    while d < end:
        mo = d.strftime("%Y-%m")
        s, b = FA.http(f"{FA.VISION}/monthly/klines/{sym}/15m/{sym}-15m-{mo}.zip", binary=True)
        if s == 200:
            for x in FA.read_zip_csv(b):
                try:
                    t = int(x[0])
                    t = t // 1000 if t > 10 ** 14 else t
                    out[t] = (t, float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[7]))
                except (ValueError, IndexError):
                    pass
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return [out[k] for k in sorted(out)]


def atr(rows, i, n=14):
    tr = [max(rows[j][2] - rows[j][3], abs(rows[j][2] - rows[j - 1][4]), abs(rows[j][3] - rows[j - 1][4])) for j in range(i - n + 1, i + 1)]
    return sum(tr) / len(tr)


def run(rows, mult):
    out, busy = [], -1
    vols = [r[5] for r in rows]
    for i in range(97, len(rows) - 98):
        if i <= busy:
            continue
        r = rows[i]
        med = statistics.median(vols[i - 96:i])
        if not med or r[5] < mult * med or r[1] <= 0:
            continue
        rng, chg = r[2] - r[3], r[4] / r[1] - 1
        if rng <= 0:
            continue
        if chg >= 0.02 and r[4] >= r[3] + 2 / 3 * rng:
            lg = True
        elif chg <= -0.02 and r[4] <= r[3] + 1 / 3 * rng:
            lg = False
        else:
            continue
        a = atr(rows, i)
        e = rows[i + 1][1]
        stop = r[3] - 0.2 * a if lg else r[2] + 0.2 * a
        risk = (e - stop) if lg else (stop - e)
        if risk <= 0:
            continue
        half, s, best, res = False, stop, e, None
        for j in range(i + 1, i + 1 + 96):
            x = rows[j]
            if (lg and x[3] <= s) or (not lg and x[2] >= s):
                res = (0.5 if half else 1.0) * ((s - e) if lg else (e - s)) / risk + (1.0 if half else 0.0)
                break
            tp = e + 2 * risk if lg else e - 2 * risk
            if not half and ((lg and x[2] >= tp) or (not lg and x[3] <= tp)):
                half = True
            best = max(best, x[4]) if lg else min(best, x[4])
            if half:
                s = max(s, e * 1.0012, best - 1.5 * a) if lg else min(s, e * 0.9988, best + 1.5 * a)
        if res is None:
            x = rows[i + 96]
            res = (0.5 if half else 1.0) * ((x[4] - e) if lg else (e - x[4])) / risk + (1.0 if half else 0.0)
        out.append((rows[i + 1][0], res - 0.002 * e / risk, lg))
        busy = j
    return out


def summ(xs):
    R = [r for _, r, _ in sorted(xs) if math.isfinite(r)]
    if len(R) < 3:
        return {"n": len(R)}
    g, l_ = sum(r for r in R if r > 0), -sum(r for r in R if r < 0)
    sd = statistics.stdev(R)
    eq = pk = dd = 0.0
    for r in R:
        eq += r
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    return {"n": len(R), "avg_R": round(statistics.mean(R), 3), "pf": round(g / l_, 2) if l_ else None,
            "t": round(statistics.mean(R) / (sd / math.sqrt(len(R))), 2) if sd else 0.0, "max_dd_R": round(dd, 1)}


def main(outp):
    data = {c: bars(c) for c in COINS}
    span = {c: (dt.datetime.fromtimestamp(v[0][0] / 1000, dt.timezone.utc).strftime("%m.%Y") if v else "—") for c, v in data.items()}
    res = {}
    for m in (3, 4, 6):
        T = []
        for c, rows in data.items():
            T += [(t, r, lg) for t, r, lg in run(rows, m)] if rows else []
        for side, f in (("long", lambda x: x[2]), ("short", lambda x: not x[2])):
            res[f"{m}x {side} all"] = summ([x for x in T if f(x)])
            res[f"{m}x {side} 12m"] = summ([x for x in T if f(x) and x[0] >= T12])
    note("quantum volume — data", f"bars from: {span}")
    note("quantum volume — results", "\n".join(f"{k}: {json.dumps(v)}" for k, v in res.items()))
    json.dump({"span": span, "res": res}, open(outp, "w"))


if __name__ == "__main__":
    main(sys.argv[1])
