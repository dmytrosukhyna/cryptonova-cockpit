"""«Направление рынка» daily study 24.12.2026 (backlog 419) — the monthly Deribit expiry: pinned before, released after?

Question (the analyst's own reason on 24.12 03:34 UTC): «tomorrow 08:00 UTC ~$9 bn Deribit expiry — thin market, a break out of the
46 100–47 400 corridor is unlikely before the expiry». The implied claim: price is quieter in the 24 h before a monthly expiry and
moves more (and maybe in a set direction) in the 24 / 72 h after it. Does history support that?

RULES — fixed in this file BEFORE the first run (24.12.2026 07:50 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines, BTCUSDT / ETHUSDT / SOLUSDT, the last 24 full months (monthly archives)
  event   : Deribit monthly expiry = the last Friday of every month, 08:00 UTC; price at T = close of the 1h bar opening 07:00 UTC
  returns : pre24 = close(T) / close(T−24h) − 1;  post24 / post72 = close(T+24h / T+72h) / close(T) − 1
  base    : for every hour t of the same coin: the same quantities (|r24| before t, r24 / r72 after t, |r24| / |r72| after t)
  tests   : pooled BTC+ETH+SOL, 4 tests, TWO-sided t on (event value − coin base), Bonferroni ×4:
            T1 pinning     : |pre24| − base|r24|          (negative = quieter before the expiry)
            T2 release     : |post72| − base|r72|          (positive = moves more after)
            T3 direction24 : post24 − 0.10 % cost − base r24 (long side; negative = short side wins)
            T4 direction72 : post72 − 0.10 % cost − base r72
            PASS: n ≥ 30, p2·4 < 0.05, the sign the same in both halves (split at the middle month) AND for BTC alone.
  also (description, not a test): quarterly expiries only (Mar / Jun / Sep / Dec); the share of events where the 72 h range
            after T broke the 24 h range before T; post72 split by the sign of the 7-day trend into T.

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: PYTHONPATH=scripts python scripts/research/expiry_pin419.py OUT.md OUT.json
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
COST, NT = 0.10, 4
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


def last_fridays(t0, t1):
    out = []
    d = dt.datetime.utcfromtimestamp(t0).date().replace(day=1)
    while True:
        nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        last = nxt - dt.timedelta(days=1)
        while last.weekday() != 4:
            last -= dt.timedelta(days=1)
        ts = int(dt.datetime(last.year, last.month, last.day, 7, tzinfo=dt.timezone.utc).timestamp())  # bar opening 07:00 closes at 08:00
        if ts > t1:
            break
        if ts >= t0:
            out.append((ts, last.month))
        d = nxt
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


def study(rows):
    idx = {r[0]: i for i, r in enumerate(rows)}

    def ret(i, h):
        j = idx.get(rows[i][0] + h * H)
        if j is None or not (0 <= j < len(rows)):
            return None
        return (rows[j][4] / rows[i][4] - 1) * 100 if h > 0 else (rows[i][4] / rows[j][4] - 1) * 100

    base = {k: [] for k in ("pre24a", "post24", "post72", "post72a")}
    for i in range(len(rows)):
        a, b, c = ret(i, -24), ret(i, 24), ret(i, 72)
        if a is not None:
            base["pre24a"].append(abs(a))
        if b is not None:
            base["post24"].append(b)
        if c is not None:
            base["post72"].append(c)
            base["post72a"].append(abs(c))
    base = {k: mean(v) for k, v in base.items()}
    ev = []
    for ts, mo in last_fridays(rows[0][0] + 8 * 86400, rows[-1][0]):
        i = idx.get(ts)
        if i is None:
            continue
        pre, p24, p72, w7 = ret(i, -24), ret(i, 24), ret(i, 72), ret(i, -168)
        broke = None
        j0, j1 = idx.get(ts - 24 * H), idx.get(ts + 72 * H)
        if j0 is not None and j1 is not None:
            hi, lo = max(r[2] for r in rows[j0:i + 1]), min(r[3] for r in rows[j0:i + 1])
            hi2, lo2 = max(r[2] for r in rows[i + 1:j1 + 1]), min(r[3] for r in rows[i + 1:j1 + 1])
            broke = hi2 > hi or lo2 < lo
        ev.append({"t": ts, "q": mo in (3, 6, 9, 12), "pre24": pre, "post24": p24, "post72": p72, "w7": w7, "broke": broke})
    return {"events": ev, "base": base}


def main(md, js):
    data = {c: hourly(c) for c in COINS}
    res = {c: study(data[c]) for c in COINS if data[c]}
    rng = {c: (dt.datetime.utcfromtimestamp(data[c][0][0]).date().isoformat(), dt.datetime.utcfromtimestamp(data[c][-1][0]).date().isoformat())
           for c in res}
    t0 = min(data[c][0][0] for c in res)
    t1 = max(data[c][-1][0] for c in res)
    split = t0 + (t1 - t0) // 2
    spec = (("T1 тишина до экспирации |pre24|", lambda e, b: None if e["pre24"] is None else abs(e["pre24"]) - b["pre24a"]),
            ("T2 размах после |post72|", lambda e, b: None if e["post72"] is None else abs(e["post72"]) - b["post72a"]),
            ("T3 направление 24 ч (лонг нетто)", lambda e, b: None if e["post24"] is None else e["post24"] - COST - b["post24"]),
            ("T4 направление 72 ч (лонг нетто)", lambda e, b: None if e["post72"] is None else e["post72"] - COST - b["post72"]))
    tests = []
    for name, f in spec:
        ex, A, B, btc = [], [], [], []
        for c, r in res.items():
            for e in r["events"]:
                x = f(e, r["base"])
                if x is None:
                    continue
                ex.append(x)
                (A if e["t"] < split else B).append(x)
                if c == "BTC":
                    btc.append(x)
        t, p = tstat(ex)
        m = mean(ex)
        same = m is not None and all(v is not None and (v > 0) == (m > 0) for v in (mean(A), mean(B), mean(btc)))
        tests.append({"test": name, "n": len(ex), "edge": m, "t": t, "p4": None if p is None else round(min(1, p * NT), 3),
                      "half_A": mean(A), "half_B": mean(B), "btc_n": len(btc), "btc_edge": mean(btc),
                      "pass": bool(len(ex) >= 30 and p is not None and p * NT < 0.05 and same)})
    allev = [(c, e) for c, r in res.items() for e in r["events"]]
    desc = {
        "base": {c: r["base"] for c, r in res.items()},
        "events_per_coin": {c: len(r["events"]) for c, r in res.items()},
        "quarterly_post72_net": mean([e["post72"] - COST for _, e in allev if e["q"] and e["post72"] is not None]),
        "quarterly_n": sum(1 for _, e in allev if e["q"]),
        "broke_pre_range_72h_pct": round(100 * sum(1 for _, e in allev if e["broke"]) / max(1, sum(1 for _, e in allev if e["broke"] is not None))),
        "post72_after_up_week": mean([e["post72"] - COST for _, e in allev if e["w7"] is not None and e["w7"] > 0 and e["post72"] is not None]),
        "post72_after_down_week": mean([e["post72"] - COST for _, e in allev if e["w7"] is not None and e["w7"] < 0 and e["post72"] is not None]),
        "btc_events": [{"d": dt.datetime.utcfromtimestamp(e["t"]).date().isoformat(), "pre24": None if e["pre24"] is None else round(e["pre24"], 2),
                        "post24": None if e["post24"] is None else round(e["post24"], 2), "post72": None if e["post72"] is None else round(e["post72"], 2)}
                       for e in res.get("BTC", {}).get("events", [])],
    }
    out = {"study": "expiry_pin419", "date": "2026-12-24", "range": rng, "tests": tests, "desc": desc,
           "passed": sum(1 for x in tests if x["pass"])}
    os.makedirs(os.path.dirname(js) or ".", exist_ok=True)
    with open(js, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = ["# П. 419 — месячная экспирация Deribit: тише до неё, сильнее после?", "",
             "Правила записаны в `scripts/research/expiry_pin419.py` до прогона (24.12.2026 07:50 UTC). Данные — data.binance.vision 1h, "
             f"BTC/ETH/SOL, диапазон {rng}. Событие — последняя пятница месяца, 08:00 UTC. Издержки 0.10 % (направление), поправка ×4, n ≥ 30, "
             "знак одинаковый в обеих половинах и у BTC.", "",
             f"Событий на монету: {desc['events_per_coin']}. База (среднее по всем часам): {desc['base']}.", "",
             "| Проверка | n | Отклонение от базы, п.п. | t | p·4 | Половина A | Половина B | BTC (n / откл.) | Прошло |",
             "|---|---|---|---|---|---|---|---|---|"]
    for x in tests:
        lines.append(f"| {x['test']} | {x['n']} | {x['edge']} | {x['t']} | {x['p4']} | {x['half_A']} | {x['half_B']} | "
                     f"{x['btc_n']} / {x['btc_edge']} | {'да' if x['pass'] else 'нет'} |")
    lines += ["", f"Описание (не тест): квартальные экспирации — {desc['quarterly_n']} случаев, 72 ч лонг нетто {desc['quarterly_post72_net']} %; "
              f"за 72 ч после экспирации цена вышла за суточный диапазон до неё в {desc['broke_pre_range_72h_pct']} % случаев; "
              f"после растущей недели 72 ч {desc['post72_after_up_week']} %, после падающей {desc['post72_after_down_week']} %.", "",
              "BTC по событиям (pre24 / post24 / post72, %): " + "; ".join(f"{e['d']} {e['pre24']}/{e['post24']}/{e['post72']}" for e in desc["btc_events"]),
              "", f"Итог: прошло {out['passed']} из 4. Прошедшее — только ДЕМО-стол."]
    with open(md, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("::notice title=expiry_pin419::" + json.dumps({"passed": out["passed"], "tests": tests}, ensure_ascii=False)[:3900])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
