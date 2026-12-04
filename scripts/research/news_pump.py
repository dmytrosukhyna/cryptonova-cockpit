"""«Новостной импульс» (narrative pump) study — owner/coordinator 04.12.2026, PAPER ONLY. Rules fixed before the run.
Universe: the top-50 OKX USDT perps by 24 h turnover now + STRK; history: Binance USDT-M 1h (data.binance.vision monthly archives),
the last 24 full months (survivorship: today's top-50 — noted). BTC for the market filter.
Event: at a 1h close the coin is ≥ +25 % over the previous 24 h while BTC over the same 24 h is ≤ +1 % (flat or down); one event per
coin per 72 h (the first hour that qualifies). Descriptive: the close-to-close return +1d / +3d / +7d from the event close.
Trades (costs 0.2 % a round trip, in R; ATR = ATR(1h, 14) at the signal; a bar touching the stop counts as stopped):
  L_now     long at the next 1h open; stop 1.5 ATR below; out after 1d / 3d / 7d
  L_pull    long on the first pullback: within 72 h the price trades 8 % below the highest high since the event → a fill at that price
            (skipped if the bar opens already > 12 % below the high); stop 1.5 ATR below the fill; out after 1d / 3d / 7d
  S_exh     short after exhaustion: within 72 h the first 4h close (UTC-aligned 4h bars) below the previous 4h bar's low → short at the
            next 1h open; stop = the highest high of those two 4h bars + 0.25 ATR (skipped if > 15 % away); out after 1d / 3d / 7d
Metrics per variant: n, avg R, PF (in R), t, win. A paper desk is made only from a variant with n ≥ 30 and avg R > 0.
Usage: news_pump.py OUT.json"""
import datetime as dt
import json
import math
import statistics
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), ".."))
import fetch_alt100 as FA  # noqa: E402

H = 3_600_000
COST = 0.002
HOLDS = {"1d": 24, "3d": 72, "7d": 168}


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def universe():
    try:
        with urllib.request.urlopen(urllib.request.Request("https://www.okx.com/api/v5/market/tickers?instType=SWAP",
                                                           headers={"User-Agent": "cnq-research"}), timeout=20) as r:
            d = json.loads(r.read().decode()).get("data") or []
    except Exception:  # noqa: BLE001
        d = []
    rows = [(float(x.get("volCcy24h") or 0) * float(x.get("last") or 0), x["instId"].split("-")[0]) for x in d
            if str(x.get("instId", "")).endswith("-USDT-SWAP")]
    top = [c for _, c in sorted(rows, reverse=True) if c not in ("USDC", "BTC")][:50]
    return top + (["STRK"] if "STRK" not in top else [])


def months(n=24):
    d = dt.date.today().replace(day=1)
    out = []
    for _ in range(n):
        d = (d - dt.timedelta(days=1)).replace(day=1)
        out.append(d.strftime("%Y-%m"))
    return sorted(out)


def hourly(coin):
    sym = f"{coin}USDT"
    out = {}

    def one(mo):
        s, b = FA.http(f"{FA.VISION}/monthly/klines/{sym}/1h/{sym}-1h-{mo}.zip", binary=True)
        return FA.read_zip_csv(b) if s == 200 else []
    with ThreadPoolExecutor(6) as ex:
        for rows in ex.map(one, months()):
            for x in rows:
                try:
                    t = int(x[0])
                    t = t // 1000 if t > 10 ** 14 else t
                    out[t] = (t, float(x[1]), float(x[2]), float(x[3]), float(x[4]))
                except (ValueError, IndexError):
                    pass
    return [out[k] for k in sorted(out)]


def atr(rows, i, n=14):
    tr = [max(rows[j][2] - rows[j][3], abs(rows[j][2] - rows[j - 1][4]), abs(rows[j][3] - rows[j - 1][4])) for j in range(max(1, i - n + 1), i + 1)]
    return sum(tr) / len(tr) if tr else 0.0


def hold(rows, i, e, stop, n, long=True):
    """enter at e on bar i (its open or a fill inside it), out at the close of bar i + n − 1 or the stop → net R"""
    risk = (e - stop) if long else (stop - e)
    if risk <= 0:
        return None
    end = min(len(rows), i + n)
    for j in range(i, end):
        if (long and rows[j][3] <= stop) or (not long and rows[j][2] >= stop):
            return -1.0 - COST * e / risk
    x = rows[end - 1][4]
    return ((x - e) if long else (e - x)) / risk - COST * e / risk


def study(rows, btc):
    bmap = {r[0]: r[4] for r in btc}
    ev, last = [], -10 ** 15
    for i in range(24, len(rows) - 170):
        t = rows[i][0]
        b0, b1 = bmap.get(t - 24 * H), bmap.get(t)
        if not (b0 and b1) or rows[i - 24][4] <= 0:
            continue
        if rows[i][4] / rows[i - 24][4] - 1 >= 0.25 and b1 / b0 - 1 <= 0.01 and t - last >= 72 * H:
            ev.append(i)
            last = t
    out = {"desc": {k: [] for k in HOLDS}, "trades": {}}
    for i in ev:
        c0 = rows[i][4]
        for k, n in HOLDS.items():
            out["desc"][k].append(rows[min(len(rows) - 1, i + n)][4] / c0 - 1)
        a = atr(rows, i)
        if not a:
            continue
        e = rows[i + 1][1]                                            # L_now
        for k, n in HOLDS.items():
            r = hold(rows, i + 1, e, e - 1.5 * a, n)
            if r is not None:
                out["trades"].setdefault(f"L_now|{k}", []).append((rows[i][0], r))
        hi = rows[i][2]                                               # L_pull
        for j in range(i + 1, min(len(rows) - 170, i + 73)):
            if rows[j][1] < hi * 0.88:
                break
            px = hi * 0.92
            if rows[j][3] <= px:
                for k, n in HOLDS.items():
                    r = hold(rows, j, px, px - 1.5 * a, n)
                    if r is not None:
                        out["trades"].setdefault(f"L_pull|{k}", []).append((rows[j][0], r))
                break
            hi = max(hi, rows[j][2])
        b4 = {}                                                       # S_exh: UTC-aligned 4h bars from the 1h bars after the event
        for j in range(i - 8, min(len(rows), i + 80)):
            k4 = rows[j][0] // (4 * H)
            x = b4.setdefault(k4, [rows[j][0], rows[j][1], rows[j][2], rows[j][3], rows[j][4], j])
            x[2], x[3], x[4], x[5] = max(x[2], rows[j][2]), min(x[3], rows[j][3]), rows[j][4], j
        ks = sorted(b4)
        for p, q in zip(ks, ks[1:]):
            P_, Q = b4[p], b4[q]
            if Q[5] <= i or Q[0] > rows[i][0] + 72 * H or q != p + 1:
                continue
            if rows[Q[5]][0] != Q[0] + 3 * H:
                continue                                              # the 4h bar must be complete
            if Q[4] < P_[3]:
                jj = Q[5] + 1
                if jj >= len(rows) - 170:
                    break
                e = rows[jj][1]
                stop = max(P_[2], Q[2]) + 0.25 * a
                if (stop - e) / e <= 0.15:
                    for k, n in HOLDS.items():
                        r = hold(rows, jj, e, stop, n, long=False)
                        if r is not None:
                            out["trades"].setdefault(f"S_exh|{k}", []).append((rows[jj][0], r))
                break
    return len(ev), out


def summ(xs):
    R = [r for _, r in sorted(xs) if math.isfinite(r)]
    if len(R) < 3:
        return {"n": len(R)}
    g, l_ = sum(r for r in R if r > 0), -sum(r for r in R if r < 0)
    sd = statistics.stdev(R)
    eq = pk = dd = 0.0
    for r in R:
        eq += r
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    return {"n": len(R), "avg_R": round(statistics.mean(R), 3), "pf": round(g / l_, 2) if l_ else None, "max_dd_R": round(dd, 1),
            "t": round(statistics.mean(R) / (sd / math.sqrt(len(R))), 2) if sd else 0.0, "win": round(sum(1 for r in R if r > 0) / len(R), 2)}


def main(outp):
    U = universe()
    btc = hourly("BTC")
    n_ev, desc, trades, per_coin, miss = 0, {k: [] for k in HOLDS}, {}, {}, []
    for coin in U:
        rows = hourly(coin)
        if len(rows) < 500:
            miss.append(coin)
            continue
        n, o = study(rows, btc)
        n_ev += n
        per_coin[coin] = n
        for k in HOLDS:
            desc[k] += o["desc"][k]
        for v, xs in o["trades"].items():
            trades.setdefault(v, []).extend(xs)
    D = {k: {"n": len(x), "mean_pct": round(100 * statistics.mean(x), 2) if x else None, "median_pct": round(100 * statistics.median(x), 2) if x else None,
             "up": round(sum(1 for r in x if r > 0) / len(x), 2) if x else None} for k, x in desc.items()}
    T = {v: summ(xs) for v, xs in sorted(trades.items())}
    T12 = {v: summ([x for x in xs if x[0] >= 1764547200000]) for v, xs in sorted(trades.items())}   # 04.12 (owner 17:17): the last 12 months
    note("news pump — trades, last 12 months (R)", "\n".join(f"{v}: {json.dumps(s)}" for v, s in T12.items()))
    ok = [(v, s) for v, s in T.items() if s.get("n", 0) >= 30 and (s.get("avg_R") or -9) > 0]
    best = max(ok, key=lambda x: x[1]["avg_R"])[0] if ok else None
    note("news pump — data", f"{len(U)} coins ({', '.join(U[:12])}…), no Binance history: {', '.join(miss) or '—'}; events {n_ev}; "
         f"most: {sorted(per_coin.items(), key=lambda x: -x[1])[:8]}")
    note("news pump — what happened next (from the event close)", "\n".join(f"+{k}: {json.dumps(v)}" for k, v in D.items()))
    note("news pump — trades (R)", "\n".join(f"{v}: {json.dumps(s)}" for v, s in T.items()) + f"\nbest (n ≥ 30, avg R > 0): {best or 'нет'}")
    json.dump({"universe": U, "missing": miss, "events": n_ev, "per_coin": per_coin, "desc": D, "trades": T, "trades_12m": T12, "best": best}, open(outp, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
