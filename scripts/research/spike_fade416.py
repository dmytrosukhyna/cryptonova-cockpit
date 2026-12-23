"""«Направление рынка» daily study 23.12.2026 (backlog 416) — a fast spike that is half given back: what next 1–3 days?

Question (the analyst's own reason on 23.12 03:29 UTC): BTC jumped 45 426 → 49 578 (+9 % in ~3 h, a news spike — the Anthropic
quantum notes) and within ~6 h gave back about half (47.2k). The analyst kept 72 h «short 53» on «a spike on news, not on money,
half already given back». Does «fast spike, then half of it retraced» predict the next 24 / 72 h?

RULES — fixed in this file BEFORE the first run (23.12.2026 07:40 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines, BTCUSDT / ETHUSDT / SOLUSDT, the last 24 full months (monthly archives)
  spike   : at a 1h close t: close(t) / close(t−6) − 1 ≥ +5 %  (a fast rise within 6 h); lockout 72 h per coin
            peak = the highest high from t−6 to t+6; base = close(t−6); mid = (base + peak) / 2
  fade    : the first 1h close in (t, t+12] below mid  → event at that close (known in real time); no close below mid → no event
  regime  : DOWN = the event close below the mean of the last 30 daily closes (built from 1h closes at 00:00 UTC); ALL = no filter
  trade   : long from the event close; horizons 24 h and 72 h; costs 0.10 % round trip (funding ignored);
            a negative mean = the short side wins
  base    : mean 24 / 72 h long return over every hour of the same coin / regime / period (edge = mean − base)
  tests   : pooled BTC+ETH+SOL, 2 regimes × 2 horizons = 4, TWO-sided t on (net return − base), Bonferroni ×4.
            PASS: n ≥ 30, p2·4 < 0.05, the edge of the same sign in both halves (split at the middle month) AND for BTC alone.
  also (description, not a test): spikes without the fade (held up), and the mirror «drop ≥ 5 % in 6 h, half regained».

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: PYTHONPATH=scripts python scripts/research/spike_fade416.py OUT.md OUT.json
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
COST, NT, LOCK, UP, LOOK, FADE = 0.10, 4, 72, 5.0, 6, 12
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
                    out[t] = (t, float(x[1]), float(x[2]), float(x[3]), float(x[4]))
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
    return round(sum(v) / len(v), 3) if v else None


def regime_map(rows):
    daily = [(r[0], r[4]) for r in rows if r[0] % 86400 == 0]
    reg = {}
    for i in range(29, len(daily)):
        m = sum(c for _, c in daily[i - 29:i + 1]) / 30
        reg[daily[i][0] // 86400] = m
    return reg


def study(rows, up=True):
    idx = {r[0]: i for i, r in enumerate(rows)}
    reg = regime_map(rows)

    def fwd(i, h):
        t = rows[i][0] + h * H
        j = idx.get(t)
        return None if j is None else (rows[j][4] / rows[i][4] - 1) * 100

    def is_down(i):
        m = reg.get(rows[i][0] // 86400 - 1)
        return None if m is None else rows[i][4] < m

    ev, held, last = [], [], -10 ** 12
    for i in range(LOOK, len(rows) - FADE - 1):
        t = rows[i][0]
        if rows[i - LOOK][0] != t - LOOK * H or t - last < LOCK * H:
            continue
        r6 = (rows[i][4] / rows[i - LOOK][4] - 1) * 100
        if (up and r6 < UP) or (not up and r6 > -UP):
            continue
        last = t
        seg = rows[i - LOOK:i + LOOK + 1]
        peak = max(r[2] for r in seg) if up else min(r[3] for r in seg)
        mid = (rows[i - LOOK][4] + peak) / 2
        hit = None
        for j in range(i + 1, min(len(rows), i + FADE + 1)):
            if (up and rows[j][4] < mid) or (not up and rows[j][4] > mid):
                hit = j
                break
        (ev if hit is not None else held).append(hit if hit is not None else i + FADE)
    base = {}
    for R in ("ALL", "DOWN"):
        for h in (24, 72):
            v = [x for i in range(len(rows)) if (R == "ALL" or is_down(i)) and (x := fwd(i, h)) is not None]
            base[(R, h)] = mean(v) or 0.0
    out = {"events": [], "held": []}
    for kind, lst in (("events", ev), ("held", held)):
        for i in lst:
            out[kind].append({"t": rows[i][0], "down": is_down(i), "r24": fwd(i, 24), "r72": fwd(i, 72)})
    out["base"] = base
    return out


def main(md, js):
    data = {c: hourly(c) for c in COINS}
    rng = {c: (dt.datetime.utcfromtimestamp(data[c][0][0]).date().isoformat(), dt.datetime.utcfromtimestamp(data[c][-1][0]).date().isoformat())
           for c in COINS if data[c]}
    res = {c: study(data[c], True) for c in COINS if data[c]}
    mir = {c: study(data[c], False) for c in COINS if data[c]}
    t0 = min(data[c][0][0] for c in res)
    t1 = max(data[c][-1][0] for c in res)
    split = t0 + (t1 - t0) // 2
    tests, lines = [], []
    for R in ("ALL", "DOWN"):
        for h in (24, 72):
            k = f"r{h}"
            ex, A, B, btc = [], [], [], []
            raw = []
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
            same = bool(ex) and all(v is not None and (v > 0) == (mean(ex) > 0) for v in (mean(A), mean(B), mean(btc)))
            ok = len(ex) >= 30 and p is not None and p * NT < 0.05 and same
            tests.append({"regime": R, "h": h, "n": len(ex), "net_long": mean(raw), "edge": mean(ex), "t": t,
                          "p4": None if p is None else round(min(1, p * NT), 3), "half_A": mean(A), "half_B": mean(B),
                          "btc_n": len(btc), "btc_edge": mean(btc), "win_long": round(100 * sum(1 for v in raw if v > 0) / len(raw)) if raw else None,
                          "pass": ok})
    desc = {}
    for name, src, key in (("held", res, "held"), ("mirror", mir, "events")):
        for h in (24, 72):
            v = [e[f"r{h}"] - COST for r in src.values() for e in r[key] if e[f"r{h}"] is not None]
            desc[f"{name}_{h}"] = {"n": len(v), "net_long": mean(v), "t": tstat(v)[0]}
    nev = {c: len(r["events"]) for c, r in res.items()}
    out = {"study": "spike_fade416", "date": "2026-12-23", "range": rng, "events_per_coin": nev, "tests": tests, "desc": desc,
           "passed": sum(1 for x in tests if x["pass"])}
    os.makedirs(os.path.dirname(js) or ".", exist_ok=True)
    with open(js, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines += ["# П. 416 — быстрый рывок ≥ +5 % за 6 ч, половина отдана за 12 ч: что дальше 24 / 72 ч", "",
              "Правила записаны в `scripts/research/spike_fade416.py` до прогона (23.12.2026 07:40 UTC). Данные — data.binance.vision 1h, "
              f"BTC/ETH/SOL, диапазон {rng}. Издержки 0.10 %, поправка ×4, n ≥ 30, знак одинаковый в обеих половинах и у BTC.", "",
              f"События (рывок + откат ниже середины): {nev}.", "",
              "| Режим | Срок | n | Лонг нетто, % | Край к базе, % | t | p·4 | Половина A | Половина B | BTC (n / край) | Лонг в плюсе | Прошло |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in tests:
        lines.append(f"| {x['regime']} | {x['h']} ч | {x['n']} | {x['net_long']} | {x['edge']} | {x['t']} | {x['p4']} | {x['half_A']} | "
                     f"{x['half_B']} | {x['btc_n']} / {x['btc_edge']} | {x['win_long']}% | {'да' if x['pass'] else 'нет'} |")
    lines += ["", "Описание (не тест): " + "; ".join(f"{k}: n {v['n']}, лонг {v['net_long']} %, t {v['t']}" for k, v in desc.items()),
              "", f"Итог: прошло {out['passed']} из 4. Прошедшее — только ДЕМО-стол."]
    with open(md, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("::notice title=spike_fade416::" + json.dumps({"passed": out["passed"], "tests": tests, "desc": desc, "nev": nev}, ensure_ascii=False)[:3900])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
