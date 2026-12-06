"""«Направление рынка» daily study 06.12.2026 — after a deep drawdown, does BREAKING the last lower high predict more upside?

Question (the analyst's own 24 h call on 06.12 03:31): overnight Sunday BTC closed above the last of four lower highs (44 032) after the
−27 % week. The call moved short → neutral. Does «the lower-high ladder is broken» actually predict a rise over the next 24 / 72 h?

RULES — fixed in this file BEFORE the first run (06.12.2026 07:50 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT, 2024-12-01 .. today−2 d (last 2 years)
  context : deep drawdown — at the event hour, the lowest close of the last 48 h is ≤ 0.85 × the highest close of the 168 h before it
  event W : first 1h close above the highest high of the previous W hours (W ∈ {12, 24}) while in context;
            a new event only ≥ 48 h after the previous one (same W)
  trade   : long from the event close; horizons 24 h, 72 h; costs 0.10 % round trip (funding ignored)
  base    : mean 24 h / 72 h long return from EVERY hour in the same period — edge = mean − base
  tests   : 2 windows × 2 horizons = 4 (Bonferroni ×4). PASS (BTC): n ≥ 15, net mean > 0 in both halves
            (A = before 2025-12-01, B = after), one-sided t p·4 < 0.05, ETH net mean > 0.
  also (description, not a test): weekend events (Sat/Sun UTC) vs weekdays; share where the price fell back below the event-hour
  low within 24 h («false break»).

usage: python scripts/research/lower_high_break.py docs/research/lower_high_break_2026-12-06.md docs/research/lower_high_break_2026-12-06.json
"""
import json, os, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402
import post_flush_stabilization as P  # noqa: E402  (load / tstat / dates)

H, COST, NTESTS = P.H, 0.10, 4
EVAL0, SPLIT = P.EVAL0, P.SPLIT


def study(K):
    ts = sorted(K)
    idx = {t: i for i, t in enumerate(ts)}
    e0 = int(EVAL0.timestamp() * 1000)

    def ret(t, h):
        j = idx[t] + h
        if j >= len(ts) or ts[j] - t != h * H:
            return None
        return (K[ts[j]][2] / K[t][2] - 1) * 100

    base = {h: [r for t in ts if t >= e0 and (r := ret(t, h)) is not None] for h in (24, 72)}
    base = {h: sum(v) / len(v) for h, v in base.items()}
    out = {"base": base, "setups": {}}
    mean = lambda v: round(sum(v) / len(v), 2) if v else None  # noqa: E731
    for W in (12, 24):
        events, last = [], None
        for i, t in enumerate(ts):
            if t < e0 or i < 216 or ts[i] - ts[i - 216] != 216 * H:
                continue
            lo48 = min(K[ts[k]][2] for k in range(i - 47, i + 1))
            hi168 = max(K[ts[k]][2] for k in range(i - 215, i - 47))
            if lo48 > 0.85 * hi168:
                continue
            prev_hi = max(K[ts[k]][0] for k in range(i - W, i))
            if K[t][2] > prev_hi and (last is None or t - last >= 48 * H):
                events.append(t)
                last = t
        for h in (24, 72):
            eps = []
            for ev in events:
                r = ret(ev, h)
                if r is None:
                    continue
                i = idx[ev]
                fb = any(K[ts[k]][2] < K[ev][1] for k in range(i + 1, min(len(ts), i + 25)))
                d = datetime.fromtimestamp(ev / 1000, timezone.utc)
                eps.append({"ev": d.strftime("%Y-%m-%d %H:%M"), "wkd": d.weekday() >= 5, "B": ev >= SPLIT.timestamp() * 1000,
                            "r": round(r, 2), "net": round(r - COST, 2), "false_break24": fb})
            x = [e["net"] for e in eps]
            t_, p_ = P.tstat(x)
            A = [e["net"] for e in eps if not e["B"]]
            B = [e["net"] for e in eps if e["B"]]
            we = [e["net"] for e in eps if e["wkd"]]
            wd = [e["net"] for e in eps if not e["wkd"]]
            out["setups"][f"W{W}_{h}h"] = {
                "n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - base[h], 2) if x else None,
                "A": [len(A), mean(A)], "B": [len(B), mean(B)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                "t": round(t_, 2) if t_ else None, "p4": round(min(1, p_ * NTESTS), 3) if p_ is not None else None,
                "weekend": [len(we), mean(we)], "weekday": [len(wd), mean(wd)],
                "false_break24_pct": round(sum(e["false_break24"] for e in eps) / len(eps) * 100) if eps else None,
                "episodes": eps}
    return out


def main(md, js):
    R = {sym[:3]: study(P.load(sym)[0]) for sym in ("BTCUSDT", "ETHUSDT")}
    res = {}
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        res[k] = bool(b["n"] >= 15 and (b["A"][1] or 0) > 0 and (b["B"][1] or 0) > 0 and b["p4"] is not None and b["p4"] < 0.05
                      and (e["mean"] or 0) > 0)
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "end": str(P.END), "results": R, "pass": res}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# После глубокой просадки: пробой последнего понижающегося максимума — продолжение вверх? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/lower_high_break.py`, правила записаны в нём до прогона (06.12 07:50 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT, {EVAL0:%Y-%m-%d}..{P.END}. Контекст: минимум закрытий 48 ч ≤ 85 % максимума предыдущих 7 дней. "
         "Событие: закрытие часа выше максимума предыдущих 12 / 24 ч. Издержки 0.10 %, 4 проверки (поправка ×4).", "",
         f"База BTC: 24 ч {R['BTC']['base'][24]:+.2f} %, 72 ч {R['BTC']['base'][72]:+.2f} %.", "",
         "| Сетап | BTC n | Нетто, % | Против базы | A / B (n, %) | Попаданий | p·4 | Выходные (n, %) | Будни (n, %) | Ложный пробой 24 ч | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p4']} | {b['weekend']} | "
                 f"{b['weekday']} | {b['false_break24_pct']}% | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "## Эпизоды BTC W12_72h", "", "| Событие (UTC) | Выходной | 72 ч, % | Ложный пробой 24 ч |", "|---|---|---|---|"]
    for e in R["BTC"]["setups"]["W12_72h"]["episodes"]:
        L.append(f"| {e['ev']} | {'да' if e['wkd'] else ''} | {e['r']} | {'да' if e['false_break24'] else 'нет'} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
