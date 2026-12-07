"""«Направление рынка» daily study 07.12.2026 — after a capitulation, a fast big rebound off the low: continuation or give-back?

Question (the analyst's own call on 07.12 07:30 UTC): BTC fell 52 736 → 40 762 (05.12) and has bounced to ~48 000 (+18 % off the low)
in ~2 days, with negative funding and rising OI. Is «already +12 / +18 % off a capitulation low» a reason to stay long for 24 / 72 h,
or does the price usually give part of it back?

RULES — fixed in this file BEFORE the first run (07.12.2026 07:40 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT, 2024-12-01 .. today−2 d (last 2 years)
  context : capitulation — the lowest close of the last 72 h is ≤ 0.85 × the highest close of the 168 h before those 72 h
  event X : first 1h close ≥ (1 + X) × that 72 h lowest close (X ∈ {12 %, 18 %}); a new event only ≥ 72 h after the previous one (same X)
  trade   : long from the event close; horizons 24 h, 72 h; costs 0.10 % round trip (funding ignored)
  base    : mean 24 h / 72 h long return from EVERY hour in the same period — edge = mean − base
  tests   : 2 thresholds × 2 horizons = 4, TWO-sided (continuation OR give-back), Bonferroni ×4.
            PASS (BTC): n ≥ 15, net mean of the same sign in both halves (A = before 2025-12-01, B = after), p2·4 < 0.05,
            ETH net mean of the same sign.
  also (description, not a test): max give-back within 72 h (lowest close vs event close); share that revisits the +6 % level
  (event close / (1+X) × 1.06) within 72 h.

usage: python scripts/research/capit_rebound.py docs/research/capit_rebound_2026-12-07.md docs/research/capit_rebound_2026-12-07.json
"""
import json, os, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402,F401
import post_flush_stabilization as P  # noqa: E402  (load / tstat / dates)

H, COST, NTESTS = P.H, 0.10, 4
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
    out = {"base": base, "setups": {}}
    mean = lambda v: round(sum(v) / len(v), 2) if v else None  # noqa: E731
    for X in (12, 18):
        events, last = [], None
        for i, t in enumerate(ts):
            if t < e0 or i < 240 or ts[i] - ts[i - 240] != 240 * H:
                continue
            lo72 = min(C(k) for k in range(i - 71, i + 1))
            hi168 = max(C(k) for k in range(i - 239, i - 71))
            if lo72 > 0.85 * hi168:
                continue
            if C(i) >= (1 + X / 100) * lo72 and (last is None or t - last >= 72 * H):
                events.append((t, lo72))
                last = t
        for h in (24, 72):
            eps = []
            for ev, lo in events:
                r = ret(ev, h)
                if r is None:
                    continue
                i = idx[ev]
                fut = [C(k) for k in range(i + 1, min(len(ts), i + 73))]
                gb = (min(fut) / C(i) - 1) * 100 if fut else None
                lvl = lo * 1.06
                d = datetime.fromtimestamp(ev / 1000, timezone.utc)
                eps.append({"ev": d.strftime("%Y-%m-%d %H:%M"), "B": ev >= SPLIT.timestamp() * 1000, "r": round(r, 2),
                            "net": round(r - COST, 2), "giveback72": round(gb, 2) if gb is not None else None,
                            "revisit6": any(c <= lvl for c in fut)})
            x = [e["net"] for e in eps]
            t_, pp = p2(x)
            A = [e["net"] for e in eps if not e["B"]]
            B = [e["net"] for e in eps if e["B"]]
            gbs = sorted(e["giveback72"] for e in eps if e["giveback72"] is not None)
            out["setups"][f"X{X}_{h}h"] = {
                "n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - base[h], 2) if x else None,
                "A": [len(A), mean(A)], "B": [len(B), mean(B)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                "t": round(t_, 2) if t_ else None, "p2x4": round(min(1, pp * NTESTS), 3) if pp is not None else None,
                "giveback72_median": gbs[len(gbs) // 2] if gbs else None,
                "revisit6_pct": round(sum(e["revisit6"] for e in eps) / len(eps) * 100) if eps else None,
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
    L = [f"# После капитуляции: быстрый отскок +12 / +18 % от минимума — продолжение или откат? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/capit_rebound.py`, правила записаны в нём до прогона (07.12 07:40 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT, {EVAL0:%Y-%m-%d}..{P.END}. Контекст: минимум закрытий 72 ч ≤ 85 % максимума предыдущих 7 дней. "
         "Событие: первое закрытие часа ≥ +12 / +18 % к этому минимуму. Лонг от закрытия, издержки 0.10 %, 4 двусторонние проверки (поправка ×4).", "",
         f"База BTC: 24 ч {R['BTC']['base'][24]:+.2f} %, 72 ч {R['BTC']['base'][72]:+.2f} %.", "",
         "| Сетап | BTC n | Нетто, % | Против базы | A / B (n, %) | Попаданий | p·4 | Медиана отката 72 ч, % | Возврат к +6 % | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | "
                 f"{b['giveback72_median']} | {b['revisit6_pct']}% | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "## Эпизоды BTC X12_72h", "", "| Событие (UTC) | 72 ч, % | Откат 72 ч, % | Возврат к +6 % |", "|---|---|---|---|"]
    for e in R["BTC"]["setups"]["X12_72h"]["episodes"]:
        L.append(f"| {e['ev']} | {e['r']} | {e['giveback72']} | {'да' if e['revisit6'] else 'нет'} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
