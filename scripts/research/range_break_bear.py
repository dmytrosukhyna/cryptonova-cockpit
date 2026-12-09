"""«Направление рынка» daily study 09.12.2026 — breakout of the 24 h range upward inside a downtrend: continuation or a fade?

Question (the analyst's own 24 h reason on 09.12 07:30 UTC): after a night under 47.1k, BTC squeezed shorts at 07:00 UTC to 48 580 and is
trading ~48.2k — above the high of the previous 24 h (48 163) while still ~−30 % under the daily SMA200. Does an hourly close above the
previous 24 h high, in a downtrend, predict the next 24 / 72 h (continuation up) or a fade back (a bear-market rally that fails)?

RULES — fixed in this file BEFORE the first run (09.12.2026 07:45 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT, 2024-12-01 .. today−2 d (last 2 years; P.load)
  event U : hour close > max(high of the previous 24 hours)  (24 h range breakout up)
  regime  : DOWN = hour close < mean of the last 720 hourly closes (≈ 30-day average); ALL = no regime filter
  samples : 24 h lockout (first qualifying hour, then the next one ≥ 24 h later)
  trade   : long from the event close; horizons 24 h, 72 h; costs 0.10 % round trip (funding ignored). Short (fade) = minus that.
  base    : mean 24 h / 72 h long return from EVERY hour of the same regime in the same period — edge = mean − base
  tests   : 2 regimes (DOWN, ALL) × 2 horizons = 4, TWO-sided (continuation OR fade), Bonferroni ×4.
            PASS (BTC): n ≥ 30, net mean of the same sign in both halves (A = before 2025-12-01, B = after), p2·4 < 0.05,
            ETH net mean of the same sign.
  also (description, not a test): share of samples whose 24 h path closes back under the broken 24 h high («false breakout»).

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/range_break_bear.py docs/research/range_break_bear_2026-12-09.md docs/research/range_break_bear_2026-12-09.json
"""
import json, os, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import post_flush_stabilization as P  # noqa: E402  (load / tstat / dates)

H, COST, NTESTS, LB, NREG = P.H, 0.10, 4, 24, 720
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

    sma, s = {}, 0.0
    for i in range(len(ts)):
        s += C(i)
        if i >= NREG:
            s -= C(i - NREG)
        if i >= NREG - 1 and ts[i] - ts[i - NREG + 1] == (NREG - 1) * H:
            sma[ts[i]] = s / NREG
    reg = {t: ("DOWN" if K[t][2] < m else "UP") for t, m in sma.items()}
    hi24 = {}
    for i in range(LB, len(ts)):
        if ts[i] - ts[i - LB] == LB * H:
            hi24[ts[i]] = max(K[ts[k]][0] for k in range(i - LB, i))
    mean = lambda v: round(sum(v) / len(v), 3) if v else None  # noqa: E731
    out = {"base": {}, "setups": {}, "now_note": "BTC 09.12 07:30 UTC ≈ 48 200 > 24 h high 48 163, под 30-дн. средней"}
    for R in ("DOWN", "ALL"):
        ok = lambda t: t in reg and (R == "ALL" or reg[t] == "DOWN")  # noqa: E731
        base = {h: [r for t in ts if t >= e0 and ok(t) and (r := ret(t, h)) is not None] for h in (24, 72)}
        out["base"][R] = {h: mean(v) for h, v in base.items()}
        events, last = [], None
        for t in ts:
            if t < e0 or not ok(t) or t not in hi24 or K[t][2] <= hi24[t]:
                continue
            if last is None or t - last >= LB * H:
                events.append(t)
                last = t
        for h in (24, 72):
            eps = []
            for ev in events:
                r = ret(ev, h)
                if r is None:
                    continue
                i = idx[ev]
                fut = [C(k) for k in range(i + 1, min(len(ts), i + 25))]
                d = datetime.fromtimestamp(ev / 1000, timezone.utc)
                eps.append({"ev": d.strftime("%Y-%m-%d %H:%M"), "B": ev >= SPLIT.timestamp() * 1000, "r": round(r, 2),
                            "net": round(r - COST, 2), "false": bool(fut) and min(fut) < hi24[ev]})
            x = [e["net"] for e in eps]
            t_, pp = p2(x)
            A = [e["net"] for e in eps if not e["B"]]
            B = [e["net"] for e in eps if e["B"]]
            out["setups"][f"{R}_{h}h"] = {
                "n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - out["base"][R][h], 3) if x else None,
                "A": [len(A), mean(A)], "B": [len(B), mean(B)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                "t": round(t_, 2) if t_ else None, "p2x4": round(min(1, pp * NTESTS), 3) if pp is not None else None,
                "false_pct": round(sum(e["false"] for e in eps) / len(eps) * 100) if eps else None,
                "episodes": eps}
    return out


def main(md, js):
    R = {sym[:3]: study(P.load(sym)[0]) for sym in ("BTCUSDT", "ETHUSDT")}
    res = {}
    sg = lambda v: 0 if not v else (1 if v > 0 else -1)  # noqa: E731
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        s = sg(b["mean"])
        res[k] = bool(b["n"] >= 30 and s != 0 and sg(b["A"][1]) == s and sg(b["B"][1]) == s and b["p2x4"] is not None
                      and b["p2x4"] < 0.05 and sg(e["mean"]) == s)
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "end": str(P.END), "results": R, "pass": res}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    b0 = R["BTC"]["base"]
    L = [f"# Пробой 24-часового максимума в нисходящем рынке: продолжение или откат? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/range_break_bear.py`, правила записаны в нём до прогона (09.12 07:45 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT, {EVAL0:%Y-%m-%d}..{P.END}. Событие: закрытие часа выше максимума предыдущих 24 ч; режим DOWN — закрытие ниже "
         "средней 720 часовых закрытий (≈ 30 дней), ALL — без фильтра; выборки с паузой 24 ч. Лонг от закрытия (откат = обратный знак), "
         "издержки 0.10 %, 4 двусторонние проверки (поправка ×4).", "",
         f"База BTC (лонг из любого часа режима): DOWN 24 ч {b0['DOWN'][24]} %, 72 ч {b0['DOWN'][72]} %; ALL 24 ч {b0['ALL'][24]} %, 72 ч {b0['ALL'][72]} %.", "",
         "| Сетап | BTC n | Нетто лонга, % | Против базы | A / B (n, %) | Лонг в плюсе | p·4 | Ложный пробой за 24 ч | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | "
                 f"{b['false_pct']}% | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "## Эпизоды BTC DOWN_72h", "", "| Событие (UTC) | 72 ч, % | Ложный пробой за 24 ч |", "|---|---|---|"]
    for e in R["BTC"]["setups"]["DOWN_72h"]["episodes"]:
        L.append(f"| {e['ev']} | {e['r']} | {'да' if e['false'] else 'нет'} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
