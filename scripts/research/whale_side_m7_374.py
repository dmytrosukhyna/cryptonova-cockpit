"""П. 374 — лонг- и шорт-копии по БЫСТРОМУ режиму: 7-дневный импульс BTC (M7) на вчерашнем закрытии.

Предрегистрация (записано до расчёта, 06.12.2026 21:20 Киев; ворота — из строки п. 374 бэклога):
- Набор: СТОЛ — закрытые копии стола «Киты» (web/whales_live.json desk.closed, итог pnl_pct, % маржи).
- Цена BTC: дневные снимки 21:00 UTC из docs/research/btc_bull_daily_370.json (только с 17.10 — раньше файл недостоверен).
- M7 копии = P(последний снимок строго до открытия) / P(снимок на 7 дней раньше) − 1. Без снимка 7 дней назад — копия
  не считается. Один разрез, заранее: M7 < 0 («падение») против M7 > 0 («рост»).
- Ворота «лонги хуже именно в падении»: в M7<0 n ≥ 30 в обеих сторонах, лонги − шорты ≤ −5 п.п. маржи, |t| ≥ 2
  в ОБЕИХ половинах по времени (и в целом), а в M7>0 разница НЕ ≤ −5 п.п. Иначе — ничего не предлагать.
- Книга T (Binance, Actions) этим прогоном не считается — отдельный шаг.
Деньги и правила не меняются: копии на паузе (fut_pause_1203); результат — только запись в бэклог.
Usage: whale_side_m7_374.py [OUT.json]"""
import datetime as dt, json, math, statistics as st, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAY = 86_400_000


def stats(xs):
    n = len(xs)
    if not n:
        return {"n": 0}
    m = st.mean(xs); sd = st.pstdev(xs) if n > 1 else 0
    gp = sum(x for x in xs if x > 0); gl = -sum(x for x in xs if x < 0)
    return {"n": n, "mean": round(m, 2), "pf": round(gp / gl, 2) if gl else None,
            "win": round(100 * sum(x > 0 for x in xs) / n), "t": round(m / (sd / math.sqrt(n)), 2) if sd else None}


def diff(a, b):
    if len(a) < 2 or len(b) < 2:
        return None, None
    d = st.mean(a) - st.mean(b)
    se = math.sqrt(st.pvariance(a) / len(a) + st.pvariance(b) / len(b))
    return round(d, 2), (round(d / se, 2) if se else None)


def main():
    raw = json.load(open(ROOT / "docs/research/btc_bull_daily_370.json"))
    px = {}
    for day, v in raw.items():
        if day < "2026-10-17" or not v.get("price"):
            continue
        ts = int(dt.datetime.fromisoformat(day + "T21:00:00+00:00").timestamp() * 1000)
        px[ts] = float(v["price"])
    snaps = sorted(px)
    desk = json.load(open(ROOT / "web/whales_live.json"))["desk"]["closed"]
    rows, skipped = [], 0
    for c in desk:
        prev = [s for s in snaps if s < c["opened_t"]]
        if not prev or (prev[-1] - 7 * DAY) not in px:
            skipped += 1; continue
        m7 = px[prev[-1]] / px[prev[-1] - 7 * DAY] - 1
        rows.append((c["opened_t"], c["side"], m7, float(c["pnl_pct"])))
    rows.sort()
    out = {"skipped_no_m7": skipped, "n": len(rows), "cells": {}}
    for reg, f in (("down", lambda m: m < 0), ("up", lambda m: m > 0)):
        part = [r for r in rows if f(r[2])]
        L = [r[3] for r in part if r[1] == "LONG"]; S = [r[3] for r in part if r[1] == "SHORT"]
        h = len(part) // 2
        halves = []
        for p in (part[:h], part[h:]):
            halves.append({"nL": sum(r[1] == "LONG" for r in p), "nS": sum(r[1] == "SHORT" for r in p),
                           "diff_t": diff([r[3] for r in p if r[1] == "LONG"], [r[3] for r in p if r[1] == "SHORT"])})
        d, t = diff(L, S)
        out["cells"][reg] = {"LONG": stats(L), "SHORT": stats(S), "long_minus_short": d, "t": t, "halves": halves,
                             "days": len({(r[0] // DAY) for r in part})}
    dn, up = out["cells"]["down"], out["cells"]["up"]
    ok = (dn["LONG"]["n"] >= 30 and dn["SHORT"]["n"] >= 30 and dn["long_minus_short"] is not None
          and dn["long_minus_short"] <= -5 and dn["t"] is not None and dn["t"] <= -2
          and all(h["diff_t"][0] is not None and h["diff_t"][0] <= -5 and h["diff_t"][1] is not None
                  and h["diff_t"][1] <= -2 for h in dn["halves"])
          and not (up["long_minus_short"] is not None and up["long_minus_short"] <= -5))
    out["passed"] = ok
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if len(sys.argv) > 1:
        json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
