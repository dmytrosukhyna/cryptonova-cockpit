"""Researcher deep study 05.12.2026 16:20 Kyiv — the V-bounce after an intraday capitulation: buy it or wait for the retest?

Today: BTC 45 415 (07 UTC) -> 40 762 (13 UTC, -10.2 % in 6 h) -> 42 678 within 2 h (+4.7 % off the low). The real account holds
spot BTC (~86 % of equity) WITHOUT an exchange stop, so the practical question is: after such a V-bounce, how often is the
low undercut again within 24 / 72 h, and is the bounce itself a long edge?

RULES — fixed in this file BEFORE the first run (05.12.2026 14:25 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT (via post_flush_stabilization.load), 2024-12-01 .. today-2 d
  event   : first 1h bar t where low_t / max(high over the 12 bars t-11..t) - 1 <= -T   (T in {7 %, 9 %});
            a new event only >= 72 h after the previous one
  run low : min of 1h lows from the event bar on (updated every bar)
  entry V : within the 6 bars after the event (t+1..t+6) the first bar whose close >= run_low * 1.03 -> long at that close
            (events with no such bounce are counted separately as «no V»)
  horizons: 24 h, 72 h from the entry close; costs 0.10 % round trip; funding ignored
  base    : mean 24 / 72 h return of a long from every hour in the same period
  tests   : 2 thresholds x 2 horizons = 4 (Bonferroni x4). PASS (BTC): n >= 15, net mean > 0 in both halves
            (A = before 2025-12-01, B = after), one-sided t p*4 < 0.05, ETH net mean > 0
  description (not a test): share of V entries where the run low (at entry) is undercut within 24 h / 72 h («retest»),
            median max drawdown from entry inside 72 h, and the same retest shares for «no V» events (from event + 6 h).

usage: python scripts/research/capitulation_bounce.py docs/research/capitulation_bounce368.md docs/research/capitulation_bounce368.json
"""
import json, os, sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import post_flush_stabilization as P  # load(sym) -> (K{t_ms: (high, low, close)}, OI), tstat

H, COST, NTESTS = P.H, 0.10, 4
EVAL0, SPLIT, END = P.EVAL0, P.SPLIT, P.END


def fmt(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")


def mean(v):
    return round(sum(v) / len(v), 2) if v else None


def study(K):
    ts = sorted(K)
    idx = {t: i for i, t in enumerate(ts)}
    e0 = int(EVAL0.timestamp() * 1000)
    sp = int(SPLIT.timestamp() * 1000)

    def ret(t, h):
        j = idx[t] + h
        if j >= len(ts) or ts[j] - t != h * H:
            return None
        return (K[ts[j]][2] / K[t][2] - 1) * 100

    def path(t, h):
        i = idx[t]
        return [K[ts[k]] for k in range(i + 1, min(len(ts), i + h + 1))]

    base = {}
    for h in (24, 72):
        v = [r for t in ts if t >= e0 and (r := ret(t, h)) is not None]
        base[h] = sum(v) / len(v)
    out = {"base": base, "setups": {}, "noV": {}}
    for T in (7, 9):
        events, last = [], None
        for i, t in enumerate(ts):
            if t < e0 or i < 11:
                continue
            hi12 = max(K[ts[k]][0] for k in range(i - 11, i + 1))
            if K[t][1] / hi12 - 1 <= -T / 100 and (last is None or t - last >= 72 * H):
                events.append(t)
                last = t
        V, noV = [], []
        for ev in events:
            i = idx[ev]
            low, entry = K[ev][1], None
            for k in range(i + 1, min(len(ts), i + 7)):
                low = min(low, K[ts[k]][1])
                if K[ts[k]][2] >= low * 1.03:
                    entry = ts[k]
                    break
            if entry is None:
                j = min(len(ts) - 1, i + 6)
                low6 = min(K[ts[k]][1] for k in range(i, j + 1))
                p24, p72 = path(ts[j], 24), path(ts[j], 72)
                noV.append({"ev": fmt(ev), "retest24": any(b[1] < low6 for b in p24), "retest72": any(b[1] < low6 for b in p72),
                            "r72": round(ret(ts[j], 72), 2) if ret(ts[j], 72) is not None else None})
                continue
            p24, p72 = path(entry, 24), path(entry, 72)
            V.append({"ev": fmt(ev), "entry": fmt(entry), "B": entry >= sp,
                      "bounce": round((K[entry][2] / low - 1) * 100, 2),
                      "r24": ret(entry, 24), "r72": ret(entry, 72),
                      "retest24": any(b[1] < low for b in p24), "retest72": any(b[1] < low for b in p72),
                      "dd72": round((min(b[1] for b in p72) / K[entry][2] - 1) * 100, 2) if p72 else None})
        for h in (24, 72):
            eps = [e for e in V if e[f"r{h}"] is not None]
            x = [e[f"r{h}"] - COST for e in eps]
            t_, p_ = P.tstat(x)
            A = [e[f"r{h}"] - COST for e in eps if not e["B"]]
            B = [e[f"r{h}"] - COST for e in eps if e["B"]]
            dds = sorted(e["dd72"] for e in eps if e["dd72"] is not None)
            out["setups"][f"V_T{T}_{h}h"] = {
                "n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - base[h], 2) if x else None,
                "A": [len(A), mean(A)], "B": [len(B), mean(B)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                "t": round(t_, 2) if t_ is not None else None, "p4": round(min(1, p_ * NTESTS), 3) if p_ is not None else None,
                "retest24_pct": round(sum(e["retest24"] for e in eps) / len(eps) * 100) if eps else None,
                "retest72_pct": round(sum(e["retest72"] for e in eps) / len(eps) * 100) if eps else None,
                "dd72_median": dds[len(dds) // 2] if dds else None}
        out["noV"][f"T{T}"] = {"n": len(noV),
                               "retest24_pct": round(sum(e["retest24"] for e in noV) / len(noV) * 100) if noV else None,
                               "retest72_pct": round(sum(e["retest72"] for e in noV) / len(noV) * 100) if noV else None,
                               "r72_mean": mean([e["r72"] for e in noV if e["r72"] is not None])}
        out[f"episodes_T{T}"] = [{**e, "r24": round(e["r24"], 2) if e["r24"] is not None else None,
                                  "r72": round(e["r72"], 2) if e["r72"] is not None else None} for e in V]
    return out


def main(md, js):
    R = {sym[:3]: study(P.load(sym)[0]) for sym in ("BTCUSDT", "ETHUSDT")}
    res = {}
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        res[k] = bool(b["n"] >= 15 and (b["A"][1] or 0) > 0 and (b["B"][1] or 0) > 0 and b["p4"] is not None and b["p4"] < 0.05
                      and (e["mean"] or 0) > 0)
    gen = datetime.now(timezone.utc).isoformat(timespec="minutes")
    json.dump({"generated": gen, "end": str(END), "results": R, "pass": res}, open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# V-отскок после капитуляции: покупать или ждать повтора минимума? ({gen[:16]} UTC)", "",
         "Скрипт `scripts/research/capitulation_bounce.py`, правила записаны в нём до прогона (05.12 14:25 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT, {EVAL0:%Y-%m-%d}..{END}. Событие — минимум часа на ≥ T ниже максимума последних 12 ч; вход — первое закрытие "
         "≥ +3 % от минимума в следующие 6 ч. Издержки 0.10 %. 4 проверки (поправка ×4).", "",
         f"База BTC: 24 ч {R['BTC']['base'][24]:+.2f} %, 72 ч {R['BTC']['base'][72]:+.2f} %.", "",
         "| Сетап | BTC n | Нетто, % | Против базы | A / B (n, %) | Попаданий | p·4 | Повтор минимума 24 ч / 72 ч | Мед. просадка 72 ч | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p4']} | "
                 f"{b['retest24_pct']}% / {b['retest72_pct']}% | {b['dd72_median']} | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "## Без V-отскока (для сравнения)", "", "| Порог | BTC n | Повтор минимума 24 ч / 72 ч | 72 ч, % | ETH n | ETH повтор 72 ч |", "|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["noV"].items():
        e = R["ETH"]["noV"][k]
        L.append(f"| {k} | {b['n']} | {b['retest24_pct']}% / {b['retest72_pct']}% | {b['r72_mean']} | {e['n']} | {e['retest72_pct']}% |")
    L += ["", "## Эпизоды BTC V_T7", "", "| Событие | Вход | Отскок, % | 24 ч, % | 72 ч, % | Повтор 24 / 72 ч | Просадка, % |", "|---|---|---|---|---|---|---|"]
    for e in R["BTC"]["episodes_T7"]:
        L.append(f"| {e['ev']} | {e['entry']} | {e['bounce']} | {e['r24']} | {e['r72']} | "
                 f"{'да' if e['retest24'] else 'нет'} / {'да' if e['retest72'] else 'нет'} | {e['dd72']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
