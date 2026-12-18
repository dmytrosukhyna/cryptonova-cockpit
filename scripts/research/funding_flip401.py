"""«Направление рынка» daily study 18.12.2026 — BTC funding flips negative after a positive week: bounce (squeeze fuel) or continuation?

Question (the analyst's own reason on 18.12 07:30 UTC): after the Bank of Japan hike BTC fell 45.5k → 44.3k; OKX BTC 8h funding turned
negative (−0.0003 %, 7-day mean +0.0014 %), ETH funding −0.0057 %. Classic reading: «shorts now pay — fuel for a squeeze». Does the
first day with a negative day-average funding after a positive week predict the next 1 / 3 days?

RULES — fixed in this file BEFORE the first run (18.12.2026 07:45 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M BTCUSDT / ETHUSDT daily (market_view_history.load, book=False):
            1d close; fund = day mean of the 8h funding prints (monthly files — the current month is not published yet)
  period  : events from 2024-12-01 to the last day with funding; halves A = before 2025-12-01, B = from 2025-12-01
  event   : fund(d) < 0  AND  mean fund(d−7..d−1) > 0 with all 7 days present   (known at the close of day d)
  regime  : DOWN = close(d) < mean of the last 30 daily closes; ALL = no filter
  samples : 3-day lockout (first qualifying day, the next one ≥ 3 days later)
  trade   : long from close(d); horizons 1 d (24 h) and 3 d (72 h); costs 0.10 % round trip (funding ignored)
  base    : mean long return over every day of the same regime and period — edge = mean − base
  tests   : 2 regimes × 2 horizons = 4, TWO-sided, Bonferroni ×4.
            PASS (BTC): n ≥ 30, net mean of the same sign in both halves, p2·4 < 0.05, ETH net mean of the same sign.
  also (description, not a test): the mirror «funding flips positive after a negative week», same horizons.

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/funding_flip401.py docs/research/funding_flip401_2026-12-18.md docs/research/funding_flip401_2026-12-18.json
"""
import json, os, sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402  (load: daily close + ls)
import post_flush_stabilization as P  # noqa: E402  (tstat)

COST, NTESTS, LOCK = 0.10, 4, 3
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

    reg = {}
    for i in range(29, len(ds)):
        if (ds[i] - ds[i - 29]).days == 29:
            reg[ds[i]] = "DOWN" if D[ds[i]]["close"] < sum(D[ds[k]]["close"] for k in range(i - 29, i + 1)) / 30 else "UP"

    def feat(d):
        i = idx[d]
        if i < 7 or (d - ds[i - 7]).days != 7 or "fund" not in D[d]:
            return None
        prev = [D[ds[k]].get("fund") for k in range(i - 7, i)]
        if any(v is None for v in prev):
            return None
        return D[d]["fund"] * 1e4, sum(prev) / 7 * 1e4  # basis points per 8h

    out = {"base": {}, "setups": {}, "mirror": {}}
    for R in ("DOWN", "ALL"):
        ok = lambda d: d >= E0 and d in reg and (R == "ALL" or reg[d] == "DOWN")  # noqa: E731
        out["base"][R] = {h: mean([r for d in ds if ok(d) and (r := ret(d, h)) is not None]) for h in (1, 3)}
        for kind, cond in (("flip_neg", lambda f: f[0] < 0 and f[1] > 0), ("flip_pos", lambda f: f[0] > 0 and f[1] < 0)):
            ev, last = [], None
            for d in ds:
                if not ok(d) or (f := feat(d)) is None or not cond(f):
                    continue
                if last is None or (d - last).days >= LOCK:
                    ev.append((d, f))
                    last = d
            for h in (1, 3):
                eps = [{"d": str(d), "B": d >= SPLIT, "f": round(f[0], 3), "f7": round(f[1], 3), "r": round(r, 2), "net": round(r - COST, 2)}
                       for d, f in ev if (r := ret(d, h)) is not None]
                x = [e["net"] for e in eps]
                t_, pp = p2(x)
                A = [e["net"] for e in eps if not e["B"]]
                B = [e["net"] for e in eps if e["B"]]
                row = {"n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - out["base"][R][h], 3) if x else None,
                       "A": [len(A), mean(A)], "B": [len(B), mean(B)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                       "t": round(t_, 2) if t_ else None, "p2x4": round(min(1, pp * NTESTS), 3) if pp is not None else None,
                       "episodes": eps}
                (out["setups"] if kind == "flip_neg" else out["mirror"])[f"{R}_{h * 24}h"] = row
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
    b0 = R["BTC"]["base"]
    L = [f"# Фандинг BTC перевернулся в минус после плюсовой недели: отскок или продолжение? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/funding_flip401.py`, правила записаны в нём до прогона (18.12 07:45 UTC). Данные: data.binance.vision, "
         f"дневные BTCUSDT/ETHUSDT, события {E0}..последний день с фандингом (месячные файлы). Событие: средний фандинг дня < 0 И средний за 7 "
         "предыдущих дней > 0; режим DOWN — закрытие ниже средней 30 дневных закрытий; пауза 3 дня. Лонг от закрытия дня на 24 / 72 ч, "
         "издержки 0.10 %, 4 двусторонние проверки (поправка ×4), n ≥ 30, знак в обеих половинах (до / после 01.12.2025) и на ETH.", "",
         f"База BTC (лонг из любого дня режима): DOWN 24 ч {b0['DOWN'][1]} %, 72 ч {b0['DOWN'][3]} %; ALL 24 ч {b0['ALL'][1]} %, 72 ч {b0['ALL'][3]} %.", "",
         "| Сетап | BTC n | Нетто лонга, % | Против базы | A / B (n, %) | В плюсе | p·4 | ETH n / нетто | Прошло |", "|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "Зеркало (описание, не проверка): фандинг перевернулся в плюс после минусовой недели.", "",
          "| Сетап | BTC n | Нетто лонга, % | Против базы | В плюсе | ETH n / нетто |", "|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["mirror"].items():
        e = R["ETH"]["mirror"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['hit']}% | {e['n']} / {e['mean']} |")
    L += ["", "## Эпизоды BTC ALL_72h (переворот в минус)", "", "| День | Фандинг дня, б.п. | Средний 7 дн., б.п. | 72 ч, % |", "|---|---|---|---|"]
    for e in R["BTC"]["setups"]["ALL_72h"]["episodes"]:
        L.append(f"| {e['d']} | {e['f']} | {e['f7']} | {e['r']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
