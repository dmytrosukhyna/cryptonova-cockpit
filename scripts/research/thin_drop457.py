"""«Направление рынка» daily study 02.01.2027 (backlog 457) — a drop in a THIN market (weekend / US holiday / Friday night): bounce or more?

Question (the analyst's own case, 02.01.2027 07:30 UTC): US–Israel strikes on Iran hit on Friday night 01.01 (US holiday, then a weekend
with US markets shut until Monday 04.01). BTC −5 % in 24 h (49.6k → 46.4k), the night low was bought back, then drifted lower again.
Does a ≥4 % 24h drop that happens while US markets are closed behave differently over the next 24 / 72 h than the same drop on a US trading day?

RULES — fixed in this file BEFORE the first run (02.01.2027 07:45 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines, BTCUSDT / ETHUSDT / SOLUSDT, the last 24 full months; 4h bars on UTC 00/04/08/… from
            four complete hours (same loader as 452)
  drop    : at a 4h close t: close(t) / close(t − 24 h) − 1 ≤ −4 %
  thin    : the 4h bar ending at t lies in Fri 20:00 UTC … Mon 12:00 UTC, or on a NYSE full-day holiday (list below, UTC date)
  event   : drop AND thin; lockout 72 h per coin (one episode per 3 days — both horizons independent)
  trade   : long from close(t); horizons 24 h and 72 h; costs 0.10 % round trip (funding ignored)
  base    : the same drop with lockout 72 h on NOT-thin bars (US open days) — the question is what «thin market» adds
  regime  : DOWN = close(t) below the mean of the previous 180 4h closes (≈ 30 days); ALL = no filter
  tests   : pooled BTC+ETH+SOL, 2 regimes × 2 horizons = 4, TWO-sided Welch t on (thin − base), Bonferroni ×4.
            PASS: n_thin ≥ 30, p·4 < 0.05, the difference of the same sign in both halves (split at the middle time) AND for BTC alone.
  also (description, not a test): every 4h bar; a milder drop (≤ −2.5 %); thin events alone per coin.

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/thin_drop457.py OUT.md OUT.json
"""
import datetime as dt
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fetch_alt100 as FA  # noqa: E402

H4 = 4 * 3600
COST, NT, LOCK, DROP, DROP2, WIN = 0.10, 4, 72 * 3600, -4.0, -2.5, 180
COINS = ("BTC", "ETH", "SOL")


def months(n=24):
    d = dt.date.today().replace(day=1)
    out = []
    for _ in range(n):
        d = (d - dt.timedelta(days=1)).replace(day=1)
        out.append(d.strftime("%Y-%m"))
    return sorted(out)


def bars4(coin):
    sym = f"{coin}USDT"
    hrs = {}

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
                    hrs[t] = (float(x[1]), float(x[4]), float(x[5]), float(x[9]))
                except (ValueError, IndexError):
                    pass
    out = []
    for b0 in sorted({t - t % H4 for t in hrs}):
        hs = [hrs.get(b0 + k * 3600) for k in range(4)]
        if any(h is None for h in hs):
            continue
        v = sum(h[2] for h in hs)
        out.append((b0 + H4, hs[3][1], (sum(h[3] for h in hs) / v) if v > 0 else None))  # (close time, close, taker share)
    return out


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


HOLI = {"2025-01-01", "2025-01-09", "2025-01-20", "2025-02-17", "2025-04-18", "2025-05-26", "2025-06-19", "2025-07-04", "2025-09-01",
        "2025-11-27", "2025-12-25", "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03",
        "2026-09-07", "2026-11-26", "2026-12-25", "2027-01-01"}


def thin(t_close):
    t0 = t_close - H4  # bar start
    d = dt.datetime.utcfromtimestamp(t0)
    if d.strftime("%Y-%m-%d") in HOLI:
        return True
    wd, h = d.weekday(), d.hour  # Mon=0
    return (wd == 4 and h >= 20) or wd in (5, 6) or (wd == 0 and h < 12)


def welch(a, b):
    if len(a) < 3 or len(b) < 3:
        return None, None
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    se = math.sqrt(va / len(a) + vb / len(b)) or 1e-9
    t = (ma - mb) / se
    p = math.erfc(abs(t) / math.sqrt(2))
    return round(t, 2), min(1.0, p)


def study(rows):
    idx = {r[0]: i for i, r in enumerate(rows)}

    def back(i, h):
        j = idx.get(rows[i][0] - h * 3600)
        return None if j is None else (rows[i][1] / rows[j][1] - 1) * 100

    def fwd(i, h):
        j = idx.get(rows[i][0] + h * 3600)
        return None if j is None else (rows[j][1] / rows[i][1] - 1) * 100
    info, cs = [], 0.0
    for i in range(len(rows)):
        down = (rows[i][1] < cs / WIN) if i >= WIN else None
        cs += rows[i][1]
        if i >= WIN:
            cs -= rows[i - WIN][1]
        info.append({"t": rows[i][0], "ch24": back(i, 24), "thin": thin(rows[i][0]), "down": down, "r24": fwd(i, 24), "r72": fwd(i, 72)})
    info = info[WIN:]

    def events(cond):
        ev, last = [], -10 ** 12
        for x in info:
            if x["ch24"] is None or x["t"] - last < LOCK:
                continue
            if cond(x):
                ev.append(x)
                last = x["t"]
        return ev
    return {"thin": events(lambda x: x["ch24"] <= DROP and x["thin"]), "open": events(lambda x: x["ch24"] <= DROP and not x["thin"]),
            "thin2": events(lambda x: x["ch24"] <= DROP2 and x["thin"]), "open2": events(lambda x: x["ch24"] <= DROP2 and not x["thin"]),
            "any": info}


def main(md, js):
    data = {c: bars4(c) for c in COINS}
    rng = {c: (dt.datetime.utcfromtimestamp(data[c][0][0]).date().isoformat(), dt.datetime.utcfromtimestamp(data[c][-1][0]).date().isoformat())
           for c in COINS if data[c]}
    res = {c: study(data[c]) for c in COINS if len(data[c]) > WIN + 10}
    t0 = min(data[c][WIN][0] for c in res)
    t1 = max(data[c][-1][0] for c in res)
    split = t0 + (t1 - t0) // 2

    def pick(kind, R, k, coin=None, half=None):
        v = []
        for c, r in res.items():
            if coin and c != coin:
                continue
            for e in r[kind]:
                if e[k] is None or (R == "DOWN" and not e["down"]):
                    continue
                if half == "A" and e["t"] >= split or half == "B" and e["t"] < split:
                    continue
                v.append(e[k] - COST)
        return v
    tests = []
    for R in ("ALL", "DOWN"):
        for h in (24, 72):
            k = f"r{h}"
            a, b = pick("thin", R, k), pick("open", R, k)
            t, p = welch(a, b)
            d = None if mean(a) is None or mean(b) is None else round(mean(a) - mean(b), 3)
            parts = []
            for kw in ({"half": "A"}, {"half": "B"}, {"coin": "BTC"}):
                x, y = mean(pick("thin", R, k, **kw)), mean(pick("open", R, k, **kw))
                parts.append(None if x is None or y is None else round(x - y, 3))
            same = d is not None and all(v is not None and (v > 0) == (d > 0) for v in parts)
            ok = len(a) >= 30 and p is not None and p * NT < 0.05 and same
            tests.append({"regime": R, "h": h, "n_thin": len(a), "n_open": len(b), "long_thin": mean(a), "long_open": mean(b), "diff": d,
                          "t": t, "p4": None if p is None else round(min(1, p * NT), 3), "half_A": parts[0], "half_B": parts[1],
                          "btc_n": len(pick("thin", R, k, coin="BTC")), "btc_diff": parts[2],
                          "win_thin": round(100 * sum(1 for v in a if v > 0) / len(a)) if a else None, "pass": ok})
    desc = {}
    for h in (24, 72):
        k = f"r{h}"
        desc[f"любой 4ч-бар {h} ч, лонг (валовой)"] = {c: mean([x[k] for x in r["any"]]) for c, r in res.items()}
        desc[f"мягкий пролив ≤ −2.5 %: тонкий / открытый {h} ч, лонг нетто"] = {"thin": [len(pick("thin2", "ALL", k)), mean(pick("thin2", "ALL", k))],
                                                                           "open": [len(pick("open2", "ALL", k)), mean(pick("open2", "ALL", k))]}
        desc[f"тонкий ≤ −4 % по монетам {h} ч, лонг нетто"] = {c: [len(pick("thin", "ALL", k, coin=c)), mean(pick("thin", "ALL", k, coin=c))] for c in res}
    nev = {c: {"thin": len(r["thin"]), "open": len(r["open"])} for c, r in res.items()}
    out = {"study": "thin_drop457", "date": "2027-01-02", "range": rng, "events_per_coin": nev, "tests": tests, "desc": desc,
           "passed": sum(1 for x in tests if x["pass"])}
    os.makedirs(os.path.dirname(js) or ".", exist_ok=True)
    with open(js, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = ["# П. 457 — пролив в тонком рынке (выходные / праздник США / ночь пятницы): отскок или продолжение (24 / 72 ч)", "",
             "Правила записаны в `scripts/research/thin_drop457.py` до прогона (02.01.2027 07:45 UTC). Данные — data.binance.vision 1h → 4h, "
             f"BTC/ETH/SOL, диапазон {rng}. Событие: 24 ч ≤ −4 % на 4ч-баре, когда биржи США закрыты (пт 20:00 – пн 12:00 UTC или праздник NYSE); "
             "база — такой же пролив в будни США. Пауза 72 ч, издержки 0.10 %, поправка ×4, n ≥ 30, знак разницы одинаков в обеих половинах и у BTC.", "",
             f"События: {nev}.", "",
             "| Режим | Срок | n тонк. | n будни | Лонг тонк., % | Лонг будни, % | Разница | t | p·4 | Половина A | Половина B | BTC (n / разн.) | Лонг тонк. в плюсе | Прошло |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in tests:
        lines.append(f"| {x['regime']} | {x['h']} ч | {x['n_thin']} | {x['n_open']} | {x['long_thin']} | {x['long_open']} | {x['diff']} | {x['t']} | "
                     f"{x['p4']} | {x['half_A']} | {x['half_B']} | {x['btc_n']} / {x['btc_diff']} | {x['win_thin']}% | {'да' if x['pass'] else 'нет'} |")
    lines += ["", "Описание (не тест):", ""] + [f"- {k}: {v}" for k, v in desc.items()]
    lines += ["", f"Итог: прошло {out['passed']} из 4. Прошедшее — только ДЕМО-стол."]
    with open(md, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("::notice title=thin_drop457::" + json.dumps({"passed": out["passed"], "tests": tests, "nev": nev}, ensure_ascii=False)[:3900])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
