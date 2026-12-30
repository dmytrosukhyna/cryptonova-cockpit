"""«Направление рынка» daily study 30.12.2026 (backlog 445) — a single-hour pop in a falling market: follow it or fade it 1–3 days?

Question (the analyst's own reason on 30.12 07:30 UTC): BTC 47 900 → 48 857 in one hour (30.12 05:00 UTC, +1.6 %, about 3× the usual
hourly move), $0.85 M of shorts liquidated on OKX in 4 h, while the daily trend is down (−30 % under SMA200) and the 3-day box
47 650–49 300 still holds. The analyst moved 24 h «short 52» → «neutral» on it (a rule written on 30.12 03:28: «> 48 630 → neutral»).
Does a sharp one-hour pop predict the next 24 / 72 h, and does it matter whether it came on aggressive market buying?

RULES — fixed in this file BEFORE the first run (30.12.2026 07:45 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines, BTCUSDT / ETHUSDT / SOLUSDT, the last 24 full months (monthly archives)
  pop     : at a 1h close t: r = close(t)/close(t−1) − 1; sd = stdev of the 720 previous hourly returns (only the past);
            event if r ≥ 2.5·sd AND r ≥ +1.0 %; lockout 72 h per coin
  regime  : DOWN = close(t) below the mean of the previous 720 hourly closes (≈ 30 days); ALL = no filter
  trade   : long from close(t); horizons 24 h and 72 h; costs 0.10 % round trip (funding ignored); a negative mean = fading wins
  base    : mean 24 / 72 h long return over every hour of the same coin / regime (edge = net − base)
  tests   : pooled BTC+ETH+SOL, 2 regimes × 2 horizons = 4, TWO-sided t on (net − base), Bonferroni ×4.
            PASS: n ≥ 30, p2·4 < 0.05, the edge of the same sign in both halves (split at the middle hour) AND for BTC alone.
  also (description, not a test): split by the taker-buy share of the pop hour (kline col 9 / col 5) ≥ 60 % (AGG) / < 60 % (PASS);
            whether the next 2 h close above the pop's midpoint (HOLD) or not; the mirror (a −2.5·sd dump hour → long).

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: PYTHONPATH=scripts python scripts/research/hour_pop445.py OUT.md OUT.json
"""
import datetime as dt
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fetch_alt100 as FA  # noqa: E402

H = 3600
COST, NT, LOCK, K, MINR, WIN = 0.10, 4, 72, 2.5, 1.0, 720
COINS = ("BTC", "ETH", "SOL")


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
                    t //= 1000
                    v = float(x[5])
                    tb = float(x[9]) / v if v > 0 else None
                    out[t] = (t, float(x[1]), float(x[2]), float(x[3]), float(x[4]), tb)
                except (ValueError, IndexError):
                    pass
    return [out[k] for k in sorted(out)]


def tstat(x):
    n = len(x)
    if n < 3:
        return None, None
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-9
    t = m / (sd / math.sqrt(n))
    p1 = 0.5 * math.erfc(t / math.sqrt(2))
    return round(t, 2), min(1.0, 2 * min(p1, 1 - p1))


def mean(v):
    v = [a for a in v if a is not None]
    return round(sum(v) / len(v), 3) if v else None


def study(rows, up=True):
    idx = {r[0]: i for i, r in enumerate(rows)}
    n = len(rows)
    ret = [None] + [(rows[i][4] / rows[i - 1][4] - 1) * 100 if rows[i - 1][0] == rows[i][0] - H else None for i in range(1, n)]
    # rolling sums for sd of returns and mean of closes over the previous WIN hours
    down, sdv = [None] * n, [None] * n
    s = s2 = cnt = 0.0
    cs = 0.0
    for i in range(n):
        if i >= WIN:
            down[i] = rows[i][4] < cs / WIN
            if cnt >= WIN * 0.9:
                m = s / cnt
                sdv[i] = math.sqrt(max(s2 / cnt - m * m, 0))
        cs += rows[i][4]
        if ret[i] is not None:
            s += ret[i]; s2 += ret[i] ** 2; cnt += 1
        if i >= WIN:
            cs -= rows[i - WIN][4]
            r0 = ret[i - WIN]
            if r0 is not None:
                s -= r0; s2 -= r0 ** 2; cnt -= 1

    def fwd(i, h):
        j = idx.get(rows[i][0] + h * H)
        return None if j is None else (rows[j][4] / rows[i][4] - 1) * 100

    ev, last = [], -10 ** 12
    for i in range(WIN + 1, n):
        r, sd = ret[i], sdv[i]
        if r is None or sd is None or rows[i][0] - last < LOCK * H:
            continue
        if up and not (r >= K * sd and r >= MINR):
            continue
        if not up and not (r <= -K * sd and r <= -MINR):
            continue
        last = rows[i][0]
        mid = (rows[i - 1][4] + rows[i][4]) / 2
        nxt = [rows[j][4] for j in (i + 1, i + 2) if j < n]
        hold = len(nxt) == 2 and all((c > mid) if up else (c < mid) for c in nxt)
        tb = rows[i][5]
        ev.append({"t": rows[i][0], "r": round(r, 2), "z": round(r / sd, 2), "down": down[i], "tb": None if tb is None else round(tb, 3),
                   "hold": hold, "r24": fwd(i, 24), "r72": fwd(i, 72),
                   "r24h": fwd(i + 2, 24) if i + 2 < n else None, "r72h": fwd(i + 2, 72) if i + 2 < n else None})
    base = {}
    for R in ("ALL", "DOWN"):
        for h in (24, 72):
            v = [x for i in range(WIN, n) if (R == "ALL" or down[i]) and (x := fwd(i, h)) is not None]
            base[(R, h)] = mean(v) or 0.0
    return {"events": ev, "base": base}


def main(md, js):
    data = {c: hourly(c) for c in COINS}
    rng = {c: (dt.datetime.utcfromtimestamp(data[c][0][0]).date().isoformat(), dt.datetime.utcfromtimestamp(data[c][-1][0]).date().isoformat())
           for c in COINS if data[c]}
    res = {c: study(data[c], True) for c in COINS if data[c]}
    mir = {c: study(data[c], False) for c in COINS if data[c]}
    t0 = min(data[c][WIN][0] for c in res)
    t1 = max(data[c][-1][0] for c in res)
    split = t0 + (t1 - t0) // 2
    tests = []
    for R in ("ALL", "DOWN"):
        for h in (24, 72):
            k = f"r{h}"
            ex, A, B, btc, raw = [], [], [], [], []
            for c, r in res.items():
                b = r["base"][(R, h)]
                for e in r["events"]:
                    if e[k] is None or (R == "DOWN" and not e["down"]):
                        continue
                    x = e[k] - COST - b
                    ex.append(x)
                    raw.append(e[k] - COST)
                    (A if e["t"] < split else B).append(x)
                    if c == "BTC":
                        btc.append(x)
            t, p = tstat(ex)
            me = mean(ex)
            same = me is not None and all(v is not None and (v > 0) == (me > 0) for v in (mean(A), mean(B), mean(btc)))
            ok = len(ex) >= 30 and p is not None and p * NT < 0.05 and same
            tests.append({"regime": R, "h": h, "n": len(ex), "net_long": mean(raw), "edge": me, "t": t,
                          "p4": None if p is None else round(min(1, p * NT), 3), "half_A": mean(A), "half_B": mean(B),
                          "btc_n": len(btc), "btc_edge": mean(btc),
                          "win_long": round(100 * sum(1 for v in raw if v > 0) / len(raw)) if raw else None, "pass": ok})
    desc = {}
    allev = [(c, e) for c, r in res.items() for e in r["events"]]
    groups = {
        "AGG (покупки по рынку ≥ 60 %)": [e for _, e in allev if e["tb"] is not None and e["tb"] >= 0.6],
        "PASS (< 60 %)": [e for _, e in allev if e["tb"] is not None and e["tb"] < 0.6],
        "DOWN·AGG": [e for _, e in allev if e["down"] and e["tb"] is not None and e["tb"] >= 0.6],
        "DOWN·PASS": [e for _, e in allev if e["down"] and e["tb"] is not None and e["tb"] < 0.6],
        "BTC·DOWN": [e for c, e in allev if c == "BTC" and e["down"]],
    }
    for name, lst in groups.items():
        for h in (24, 72):
            v = [e[f"r{h}"] - COST for e in lst if e[f"r{h}"] is not None]
            desc[f"{name} {h} ч"] = {"n": len(v), "net_long": mean(v), "t": tstat(v)[0]}
    for name, hold in (("HOLD (2 ч выше середины), лонг через 2 ч", True), ("не удержал, лонг через 2 ч", False)):
        for h in (24, 72):
            v = [e[f"r{h}h"] - COST for _, e in allev if e["down"] and e["hold"] == hold and e[f"r{h}h"] is not None]
            desc[f"DOWN·{name} {h} ч"] = {"n": len(v), "net_long": mean(v), "t": tstat(v)[0]}
    for h in (24, 72):
        v = [e[f"r{h}"] - COST for r in mir.values() for e in r["events"] if e[f"r{h}"] is not None]
        vd = [e[f"r{h}"] - COST for r in mir.values() for e in r["events"] if e["down"] and e[f"r{h}"] is not None]
        desc[f"зеркало (обвал часа → лонг) {h} ч"] = {"n": len(v), "net_long": mean(v), "t": tstat(v)[0]}
        desc[f"зеркало DOWN {h} ч"] = {"n": len(vd), "net_long": mean(vd), "t": tstat(vd)[0]}
    nev = {c: len(r["events"]) for c, r in res.items()}
    base = {c: {f"{R}_{h}": r["base"][(R, h)] for R in ("ALL", "DOWN") for h in (24, 72)} for c, r in res.items()}
    out = {"study": "hour_pop445", "date": "2026-12-30", "range": rng, "events_per_coin": nev, "base": base, "tests": tests,
           "desc": desc, "passed": sum(1 for x in tests if x["pass"])}
    os.makedirs(os.path.dirname(js) or ".", exist_ok=True)
    with open(js, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = ["# П. 445 — резкий часовой рывок вверх (≥ 2.5σ и ≥ +1 %) в падающем рынке: за ним идти или против 24 / 72 ч", "",
             "Правила записаны в `scripts/research/hour_pop445.py` до прогона (30.12.2026 07:45 UTC). Данные — data.binance.vision 1h, "
             f"BTC/ETH/SOL, диапазон {rng}. Издержки 0.10 %, поправка ×4, n ≥ 30, знак края одинаковый в обеих половинах и у BTC.", "",
             f"События: {nev}. База лонга (любой час): {base}.", "",
             "| Режим | Срок | n | Лонг нетто, % | Край к базе, % | t | p·4 | Половина A | Половина B | BTC (n / край) | Лонг в плюсе | Прошло |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in tests:
        lines.append(f"| {x['regime']} | {x['h']} ч | {x['n']} | {x['net_long']} | {x['edge']} | {x['t']} | {x['p4']} | {x['half_A']} | "
                     f"{x['half_B']} | {x['btc_n']} / {x['btc_edge']} | {x['win_long']}% | {'да' if x['pass'] else 'нет'} |")
    lines += ["", "Описание (не тест):", ""] + [f"- {k}: n {v['n']}, лонг нетто {v['net_long']} %, t {v['t']}" for k, v in desc.items()]
    lines += ["", f"Итог: прошло {out['passed']} из 4. Прошедшее — только ДЕМО-стол."]
    with open(md, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("::notice title=hour_pop445::" + json.dumps({"passed": out["passed"], "tests": tests, "nev": nev}, ensure_ascii=False)[:3900])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
