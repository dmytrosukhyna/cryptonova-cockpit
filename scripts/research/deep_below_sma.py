"""«Направление рынка» daily study 08.12.2026 — price far below its 4h SMA50: does the bear regime keep pushing (momentum) or snap back?

Question (the analyst's own 72 h reason on 08.12 07:30 UTC): BTC 47 460 is ~10 % under the 4h SMA50 (≈ SMA of the last 200 hourly
closes, 52 590); the 72 h lean is «short» largely because of that regime. Did being that far below the average predict the next 24 / 72 h?

RULES — fixed in this file BEFORE the first run (08.12.2026 07:35 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT, 2024-12-01 .. today−2 d (last 2 years)
  feature : dev = close / mean(last 200 hourly closes incl. this one) − 1
  event X : an hour with dev ≤ −X (X ∈ {8 %, 12 %}); samples taken with a 72 h lockout (first qualifying hour, then the next qualifying
            hour ≥ 72 h later, and so on) so samples of the same horizon barely overlap
  trade   : long from the event close; horizons 24 h, 72 h; costs 0.10 % round trip (funding ignored). Short = minus that.
  base    : mean 24 h / 72 h long return from EVERY hour in the same period — edge = mean − base
  tests   : 2 thresholds × 2 horizons = 4, TWO-sided (momentum OR snap-back), Bonferroni ×4.
            PASS (BTC): n ≥ 15, net mean of the same sign in both halves (A = before 2025-12-01, B = after), p2·4 < 0.05,
            ETH net mean of the same sign.
  also (description, not a test): share of samples whose 72 h path makes a new low ≥ 3 % below the event close.

usage: python scripts/research/deep_below_sma.py docs/research/deep_below_sma_2026-12-08.md docs/research/deep_below_sma_2026-12-08.json
"""
import json, os, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import post_flush_stabilization as P  # noqa: E402  (load / tstat / dates)

H, COST, NTESTS, N = P.H, 0.10, 4, 200
EVAL0, SPLIT = P.EVAL0, P.SPLIT


def p2(x):
    t, p = P.tstat(x)
    if t is None:
        return None, None
    return t, min(1.0, 2 * min(p, 1 - p))


def study(K):
    ts = sorted(K)
    idx = {t: i for i, t in enumerate(ts)}
    e0 = int(EVAL0.timestamp() * 1000)
    C = lambda i: K[ts[i]][2]  # noqa: E731

    def ret(t, h):
        j = idx[t] + h
        if j >= len(ts) or ts[j] - t != h * H:
            return None
        return (K[ts[j]][2] / K[t][2] - 1) * 100

    base = {h: [r for t in ts if t >= e0 and (r := ret(t, h)) is not None] for h in (24, 72)}
    base = {h: sum(v) / len(v) for h, v in base.items()}
    # rolling SMA200 of closes
    dev, s = {}, 0.0
    for i in range(len(ts)):
        s += C(i)
        if i >= N:
            s -= C(i - N)
        if i >= N - 1 and ts[i] - ts[i - N + 1] == (N - 1) * H:
            dev[ts[i]] = C(i) / (s / N) - 1
    out = {"base": base, "setups": {}, "now_note": "BTC 08.12 07:25 UTC: dev ≈ −9.8 %"}
    mean = lambda v: round(sum(v) / len(v), 2) if v else None  # noqa: E731
    for X in (8, 12):
        events, last = [], None
        for t in ts:
            if t < e0 or t not in dev or dev[t] > -X / 100:
                continue
            if last is None or t - last >= 72 * H:
                events.append(t)
                last = t
        for h in (24, 72):
            eps = []
            for ev in events:
                r = ret(ev, h)
                if r is None:
                    continue
                i = idx[ev]
                fut = [C(k) for k in range(i + 1, min(len(ts), i + 73))]
                d = datetime.fromtimestamp(ev / 1000, timezone.utc)
                eps.append({"ev": d.strftime("%Y-%m-%d %H:%M"), "B": ev >= SPLIT.timestamp() * 1000, "dev": round(dev[ev] * 100, 1),
                            "r": round(r, 2), "net": round(r - COST, 2),
                            "newlow3": bool(fut) and min(fut) <= C(i) * 0.97})
            x = [e["net"] for e in eps]
            t_, pp = p2(x)
            A = [e["net"] for e in eps if not e["B"]]
            B = [e["net"] for e in eps if e["B"]]
            out["setups"][f"X{X}_{h}h"] = {
                "n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - base[h], 2) if x else None,
                "A": [len(A), mean(A)], "B": [len(B), mean(B)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                "t": round(t_, 2) if t_ else None, "p2x4": round(min(1, pp * NTESTS), 3) if pp is not None else None,
                "newlow3_pct": round(sum(e["newlow3"] for e in eps) / len(eps) * 100) if eps else None,
                "episodes": eps}
    return out


def main(md, js):
    R = {sym[:3]: study(P.load(sym)[0]) for sym in ("BTCUSDT", "ETHUSDT")}
    res = {}
    sg = lambda v: 0 if not v else (1 if v > 0 else -1)  # noqa: E731
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        s = sg(b["mean"])
        res[k] = bool(b["n"] >= 15 and s != 0 and sg(b["A"][1]) == s and sg(b["B"][1]) == s and b["p2x4"] is not None
                      and b["p2x4"] < 0.05 and sg(e["mean"]) == s)
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "end": str(P.END), "results": R, "pass": res}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# Цена глубоко под 4ч-SMA50 (−8 / −12 %): спад продолжается или цена возвращается? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/deep_below_sma.py`, правила записаны в нём до прогона (08.12 07:35 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT, {EVAL0:%Y-%m-%d}..{P.END}. Признак: закрытие часа ≤ −8 / −12 % от средней 200 часовых закрытий "
         "(≈ SMA50 на 4ч); выборки с паузой 72 ч. Лонг от закрытия (шорт = обратный знак), издержки 0.10 %, 4 двусторонние проверки (поправка ×4).", "",
         f"База BTC: 24 ч {R['BTC']['base'][24]:+.2f} %, 72 ч {R['BTC']['base'][72]:+.2f} %. Сейчас (08.12 07:30 UTC) BTC ≈ −9.8 % от средней.", "",
         "| Сетап | BTC n | Нетто лонга, % | Против базы | A / B (n, %) | Лонг в плюсе | p·4 | Новый минимум −3 % за 72 ч | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | "
                 f"{b['newlow3_pct']}% | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "## Эпизоды BTC X8_72h", "", "| Событие (UTC) | Откл., % | 72 ч, % | Новый минимум −3 % |", "|---|---|---|---|"]
    for e in R["BTC"]["setups"]["X8_72h"]["episodes"]:
        L.append(f"| {e['ev']} | {e['dev']} | {e['r']} | {'да' if e['newlow3'] else 'нет'} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
