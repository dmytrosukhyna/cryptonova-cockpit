"""«Направление рынка» daily study 19.12.2026 — a strong up day inside a falling market: continuation or fade over 1 / 3 days,
and does it matter whether the rally came on NEW leverage (open interest up) or on short covering (open interest down)?

Question (the analyst's own case, 19.12 07:30 UTC): BTC +5 % on 18.12 (44.4k → 47.0k) below the daily SMA50/200, OKX BTC OI +2.1 % in 4 h,
almost no short liquidations ($3.8k vs $344k longs), funding 3.4× the weekly mean. Classic reading: «a rally on new longs in a bear market
fades». Does it?

RULES — fixed in this file BEFORE the first run (19.12.2026 07:40 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M BTCUSDT / ETHUSDT daily (market_view_history.load, book=False): 1d close; oi = open interest at
            the last 5-min print of the day (daily metrics files)
  period  : events from 2024-12-01 to the last day with data; halves A = before 2025-12-01, B = from 2025-12-01
  event   : day return close(d)/close(d−1) − 1 ≥ +3 %  AND  DOWN regime: close(d−1) < mean of the 30 daily closes ending d−1
            (regime known before the rally day, so the rally itself does not decide it)
  split   : LEV = oi(d)/oi(d−1) − 1 > 0 (new leverage)   ·   COVER = ≤ 0 (short covering); days without oi are dropped from both
  samples : 3-day lockout inside each split
  trade   : long from close(d); horizons 1 d (24 h) and 3 d (72 h); costs 0.10 % round trip (funding ignored)
  base    : mean long return over every DOWN day of the period — edge = mean − base
  tests   : 2 splits × 2 horizons = 4, TWO-sided, Bonferroni ×4.
            PASS (BTC): n ≥ 30, net mean of the same sign in both halves, p2·4 < 0.05, ETH net mean of the same sign.
  also (description, not a test): the same ≥ +3 % days in the UP regime; and all DOWN rally days without the OI split.

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/bear_rally408.py docs/research/bear_rally408_2026-12-19.md docs/research/bear_rally408_2026-12-19.json
"""
import json, os, sys
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402
import post_flush_stabilization as P  # noqa: E402  (tstat)

COST, NTESTS, LOCK, THR = 0.10, 4, 3, 3.0
E0, SPLIT = date(2024, 12, 1), date(2025, 12, 1)


def p2(x):
    t, p = P.tstat(x)
    if t is None:
        return None, None
    return t, min(1.0, 2 * min(p, 1 - p))


def mean(v):
    return round(sum(v) / len(v), 3) if v else None


def study(D):
    ds = sorted(d for d in D if "close" in D[d])
    idx = {d: i for i, d in enumerate(ds)}

    def ret(d, h):
        j = idx[d] + h
        if j >= len(ds) or (ds[j] - d).days != h:
            return None
        return (D[ds[j]]["close"] / D[d]["close"] - 1) * 100

    reg = {}  # regime of day i = known at close of day i
    for i in range(29, len(ds)):
        if (ds[i] - ds[i - 29]).days == 29:
            reg[ds[i]] = "DOWN" if D[ds[i]]["close"] < sum(D[ds[k]]["close"] for k in range(i - 29, i + 1)) / 30 else "UP"

    def feat(d):
        i = idx[d]
        if i < 1 or (d - ds[i - 1]).days != 1 or ds[i - 1] not in reg:
            return None
        p = ds[i - 1]
        r = (D[d]["close"] / D[p]["close"] - 1) * 100
        oi = (D[d]["oi"] / D[p]["oi"] - 1) * 100 if D[d].get("oi") and D[p].get("oi") else None
        return r, oi, reg[p]

    base = {h: mean([r for d in ds if d >= E0 and reg.get(d) == "DOWN" and (r := ret(d, h)) is not None]) for h in (1, 3)}
    base_up = {h: mean([r for d in ds if d >= E0 and reg.get(d) == "UP" and (r := ret(d, h)) is not None]) for h in (1, 3)}

    def run(cond, b):
        ev, last = [], None
        for d in ds:
            if d < E0 or (f := feat(d)) is None or not cond(f):
                continue
            if last is None or (d - last).days >= LOCK:
                ev.append((d, f))
                last = d
        res = {}
        for h in (1, 3):
            eps = [{"d": str(d), "B": d >= SPLIT, "day": round(f[0], 2), "oi": round(f[1], 2) if f[1] is not None else None,
                    "r": round(r, 2), "net": round(r - COST, 2)} for d, f in ev if (r := ret(d, h)) is not None]
            x = [e["net"] for e in eps]
            t_, pp = p2(x)
            A = [e["net"] for e in eps if not e["B"]]
            B = [e["net"] for e in eps if e["B"]]
            res[f"{h * 24}h"] = {"n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - b[h], 3) if x else None,
                                 "A": [len(A), mean(A)], "B": [len(B), mean(B)],
                                 "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                                 "t": round(t_, 2) if t_ else None, "p2x4": round(min(1, pp * NTESTS), 3) if pp is not None else None,
                                 "episodes": eps}
        return res

    out = {"base_down": base, "base_up": base_up, "setups": {}, "desc": {}}
    for name, c in (("LEV", lambda f: f[2] == "DOWN" and f[0] >= THR and f[1] is not None and f[1] > 0),
                    ("COVER", lambda f: f[2] == "DOWN" and f[0] >= THR and f[1] is not None and f[1] <= 0)):
        for h, row in run(c, base).items():
            out["setups"][f"{name}_{h}"] = row
    for name, c, b in (("DOWN_all", lambda f: f[2] == "DOWN" and f[0] >= THR, base), ("UP_all", lambda f: f[2] == "UP" and f[0] >= THR, base_up)):
        for h, row in run(c, b).items():
            out["desc"][f"{name}_{h}"] = row
    return out


def main(md, js):
    R = {sym[:3]: study(M.load(sym, book=False)) for sym in ("BTCUSDT", "ETHUSDT")}
    sg = lambda v: 0 if not v else (1 if v > 0 else -1)  # noqa: E731
    res = {}
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        s = sg(b["mean"])
        res[k] = bool(b["n"] >= 30 and s != 0 and sg(b["A"][1]) == s and sg(b["B"][1]) == s and b["p2x4"] is not None
                      and b["p2x4"] < 0.05 and sg(e["mean"]) == s)
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "end": str(M.END), "results": R, "pass": res}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    b0 = R["BTC"]["base_down"]
    L = [f"# Сильный день вверх в падающем рынке: продолжение или откат? Новое плечо против закрытия шортов ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/bear_rally408.py`, правила записаны в нём до прогона (19.12 07:40 UTC). Данные: data.binance.vision, "
         f"дневные BTCUSDT/ETHUSDT, события {E0}..{M.END}. Событие: день ≥ +3 % И накануне закрытие ниже средней 30 дневных закрытий (спад). "
         "Разделение: OI за день вырос (LEV, новое плечо) / не вырос (COVER, закрытие шортов). Пауза 3 дня; лонг от закрытия дня на 24 / 72 ч, "
         "издержки 0.10 %, 4 двусторонние проверки (поправка ×4), n ≥ 30, знак в обеих половинах (до / после 01.12.2025) и на ETH.", "",
         f"База BTC (лонг из любого дня спада): 24 ч {b0[1]} %, 72 ч {b0[3]} %.", "",
         "| Сетап | BTC n | Нетто лонга, % | Против базы | A / B (n, %) | В плюсе | p·4 | ETH n / нетто | Прошло |", "|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "Описание (не проверка): все дни ≥ +3 % в спаде без разделения и те же дни в росте (база роста).", "",
          "| Сетап | BTC n | Нетто лонга, % | Против базы | В плюсе | ETH n / нетто |", "|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["desc"].items():
        e = R["ETH"]["desc"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['hit']}% | {e['n']} / {e['mean']} |")
    L += ["", "## Эпизоды BTC DOWN_all 72h", "", "| День | День, % | OI за день, % | 72 ч, % |", "|---|---|---|---|"]
    for e in R["BTC"]["desc"]["DOWN_all_72h"]["episodes"]:
        L.append(f"| {e['d']} | {e['day']} | {e['oi']} | {e['r']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
