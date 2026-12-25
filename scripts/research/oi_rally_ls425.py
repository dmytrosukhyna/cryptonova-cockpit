"""«Направление рынка» daily study 25.12.2026 (backlog 425) — a rally on NEW open interest while the crowd of accounts turns
LESS long: are the new positions shorts that later get squeezed (continuation up), or is it just a fading bear-market bounce?

Question (the analyst's own case, 25.12 07:30 UTC): BTC +4.5 % in 24 h (47.0k → 49.7k), OKX BTC OI +6.1 % in 24 h, while the account
long/short ratio fell 2.23 → 1.48 and funding is ≈ 0 / slightly negative. Reading A: «new money is shorting the rally → squeeze fuel → up».
Reading B: «a bounce in a falling market on new positions fades» (408: strong days in the DOWN regime fade). Which one held?
Overlap: backlog 400 (crowd unloads on a rally, no OI condition) did not pass; this adds the «OI grows» condition and the opposite split.

RULES — fixed in this file BEFORE the first run (25.12.2026 07:45 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M BTCUSDT / ETHUSDT daily (market_view_history.load, book=False): 1d close; oi = open interest at
            the last 5-min print of the day; ls = day-mean global account long/short ratio; fund = day-mean funding (8h prints)
  period  : events from 2024-12-01 to the last day with data; halves A = before 2025-12-01, B = from 2025-12-01
  event   : day return close(d)/close(d−1) − 1 ≥ +2 %  AND  oi(d)/oi(d−1) − 1 ≥ +3 %   (rally on new positions; any regime)
  split   : SQZ  = ls(d) < ls(d−1)   (accounts turned less long → new positions skew short)
            FOMO = ls(d) ≥ ls(d−1)   (accounts turned more long)          days without oi or ls are dropped
  samples : 3-day lockout inside each split
  trade   : long from close(d); horizons 1 d (24 h) and 3 d (72 h); costs 0.10 % round trip (funding ignored)
  base    : mean long return over every day of the period — edge = mean − base
  tests   : 2 splits × 2 horizons = 4, TWO-sided, Bonferroni ×4.
            PASS (BTC): n ≥ 30, net mean of the same sign in both halves, p2·4 < 0.05, ETH net mean of the same sign.
  also (description, not a test): the same splits only in the DOWN regime (close(d−1) < mean of 30 daily closes ending d−1);
            and SQZ with day-mean funding ≤ 0 (the closest copy of today).

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/oi_rally_ls425.py docs/research/oi_rally_ls425_2026-12-25.md docs/research/oi_rally_ls425_2026-12-25.json
"""
import json, os, sys
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402
import post_flush_stabilization as P  # noqa: E402  (tstat)

COST, NTESTS, LOCK, THR, OI_THR = 0.10, 4, 3, 2.0, 3.0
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
        if i < 1 or (d - ds[i - 1]).days != 1:
            return None
        p = ds[i - 1]
        a, b = D[d], D[p]
        if not (a.get("oi") and b.get("oi") and a.get("ls") and b.get("ls")):
            return None
        r = (a["close"] / b["close"] - 1) * 100
        oi = (a["oi"] / b["oi"] - 1) * 100
        dls = (a["ls"] / b["ls"] - 1) * 100
        return {"r": r, "oi": oi, "dls": dls, "reg": reg.get(p), "fund": a.get("fund")}

    base = {h: mean([r for d in ds if d >= E0 and (r := ret(d, h)) is not None]) for h in (1, 3)}
    base_dn = {h: mean([r for d in ds if d >= E0 and reg.get(d) == "DOWN" and (r := ret(d, h)) is not None]) for h in (1, 3)}

    def run(cond, b):
        ev, last = [], None
        for d in ds:
            if d < E0 or (f := feat(d)) is None or not (f["r"] >= THR and f["oi"] >= OI_THR and cond(f)):
                continue
            if last is None or (d - last).days >= LOCK:
                ev.append((d, f))
                last = d
        res = {}
        for h in (1, 3):
            eps = [{"d": str(d), "B": d >= SPLIT, "day": round(f["r"], 2), "oi": round(f["oi"], 2), "dls": round(f["dls"], 2),
                    "fund": round(f["fund"] * 100, 4) if f["fund"] is not None else None, "reg": f["reg"],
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

    out = {"base": base, "base_down": base_dn, "setups": {}, "desc": {}}
    for name, c in (("SQZ", lambda f: f["dls"] < 0), ("FOMO", lambda f: f["dls"] >= 0)):
        for h, row in run(c, base).items():
            out["setups"][f"{name}_{h}"] = row
    for name, c, b in (("SQZ_DOWN", lambda f: f["dls"] < 0 and f["reg"] == "DOWN", base_dn),
                       ("FOMO_DOWN", lambda f: f["dls"] >= 0 and f["reg"] == "DOWN", base_dn),
                       ("SQZ_fund_le0", lambda f: f["dls"] < 0 and f["fund"] is not None and f["fund"] <= 0, base)):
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
    b0 = R["BTC"]["base"]
    L = [f"# Рост на новом OI, а толпа счетов становится менее «лонговой»: вынос шортов или затухающий отскок? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/oi_rally_ls425.py`, правила записаны в нём до прогона (25.12 07:45 UTC). Данные: data.binance.vision, "
         f"дневные BTCUSDT/ETHUSDT, события {E0}..{M.END}. Событие: день ≥ +2 % И OI за день ≥ +3 %. Разделение: L/S счетов за день упал "
         "(SQZ — новые позиции скорее шорты) / не упал (FOMO). Пауза 3 дня; лонг от закрытия дня на 24 / 72 ч, издержки 0.10 %, "
         "4 двусторонние проверки (поправка ×4), n ≥ 30, знак в обеих половинах (до / после 01.12.2025) и на ETH.", "",
         f"База BTC (лонг из любого дня): 24 ч {b0[1]} %, 72 ч {b0[3]} %.", "",
         "| Сетап | BTC n | Нетто лонга, % | Против базы | A / B (n, %) | В плюсе | p·4 | ETH n / нетто | Прошло |", "|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "Описание (не проверка): те же разделения только в спаде (база спада) и SQZ при фандинге дня ≤ 0.", "",
          "| Сетап | BTC n | Нетто лонга, % | Против базы | В плюсе | ETH n / нетто |", "|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["desc"].items():
        e = R["ETH"]["desc"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['hit']}% | {e['n']} / {e['mean']} |")
    L += ["", "## Эпизоды BTC SQZ 72h", "", "| День | День, % | OI, % | L/S, % | Фандинг, % | Режим | 72 ч, % |", "|---|---|---|---|---|---|---|"]
    for e in R["BTC"]["setups"]["SQZ_72h"]["episodes"]:
        L.append(f"| {e['d']} | {e['day']} | {e['oi']} | {e['dls']} | {e['fund']} | {e['reg']} | {e['r']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
