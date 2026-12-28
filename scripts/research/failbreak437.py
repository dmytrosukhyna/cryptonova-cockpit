"""Researcher deep run 28.12.2026 (backlog 437) — a failed breakout of the 24 h box: after a 4h close ABOVE the high of the previous
24 h, the price closes back below that high within the next 12 h. Fade it (short 24 / 72 h)? And the mirror at the low (long).

Question (27.12 case, BTC): the 24 h box 26.12 08:00 – 27.12 08:00 UTC topped at 49 727; 27.12 08:00 4h bar closed 49 987 (break),
12:00 49 918, 16:00 50 176 (wick 50 440), then 20:00 closed 49 256 — back inside, −1.8 % in one bar. The analyst called the break
«ложный выход». Reading A: «a failed breakout traps late longs — fade it». Reading B: «it is just noise inside a wider range».
Backlog 434 (27.12) found that following a break out of a SQUEEZED box earns nothing; this asks the opposite side, for all boxes.

RULES — fixed in this file BEFORE the first run (28.12.2026 01:30 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT (monthly + daily archives), built into 4h bars aligned to 00:00 UTC
  period  : events from 2024-12-01 to the last day with data; halves A = before 2025-12-01, B = from 2025-12-01
  break   : bar b closes above HI(b) = max high of the 6 4h bars ending with bar b−1, and bar b−1 did NOT close above HI(b−1)
            (first close out of the box); level L = HI(b)
  fail    : the first bar t in b+1 … b+3 (within 12 h) with close(t) < L  → short from close(t)      (FAIL_UP)
            mirror: first close below LO(b) = min low of the 6 bars before b, then a close back above LO(b) within 3 bars → long (FAIL_DN)
  samples : 72 h lockout per setup (counted from t)
  costs   : 0.10 % round trip (funding ignored)
  base    : mean return of the same side from every 4h close of the period — edge = mean − base
  tests   : 2 setups × 2 horizons (24 / 72 h) = 4, TWO-sided, Bonferroni ×4.
            PASS (BTC): n ≥ 30, net mean > 0 in both halves, p2·4 < 0.05, ETH net mean > 0.
  also (description, not a test): split by regime (DOWN = close < mean of the last 180 4h closes, else UP); weekend fail bar (UTC
            Sat/Sun); «deep fail» — close(t) also below the box midpoint; breaks that did NOT fail (follow-through) for comparison.

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/failbreak437.py docs/research/failbreak437_2026-12-28.md docs/research/failbreak437_2026-12-28.json
"""
import json, os, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/fb437cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from failed_retest429 import hourly as _hourly, four, tstat, mean, day  # noqa: E402
import failed_retest429 as FR  # noqa: E402

END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
START = date(2024, 9, 1)  # warm-up for the 30-day regime mean
FR.START, FR.END = START, END
E0, SPLIT = date(2024, 12, 1), date(2025, 12, 1)
COST, NTESTS, LOCK, BOX, WAIT, REG = 0.10, 4, 18, 6, 3, 180
H = 3600 * 1000


def ts(F, i):
    return datetime.fromtimestamp(F[i][0] / 1000 + 4 * 3600, timezone.utc)  # bar close time


def study(sym):
    F = four(_hourly(sym))
    n = len(F)

    def cont(i, k):
        return i - k >= 0 and F[i][0] - F[i - k][0] == k * 4 * H

    HI, LO = {}, {}
    for i in range(BOX, n):
        if cont(i, BOX):
            W = F[i - BOX:i]
            HI[i], LO[i] = max(b[2] for b in W), min(b[3] for b in W)
    reg = {}
    for i in range(REG - 1, n):
        if cont(i, REG - 1):
            reg[i] = "DOWN" if F[i][4] < sum(F[k][4] for k in range(i - REG + 1, i + 1)) / REG else "UP"

    def fwd(i, h):
        j = i + h // 4
        if j >= n or F[j][0] - F[i][0] != h * H:
            return None
        return (F[j][4] / F[i][4] - 1) * 100

    allidx = [i for i in range(n) if day(F[i][0]) >= E0]
    base = {h: mean([r for i in allidx if (r := fwd(i, h)) is not None]) for h in (24, 72)}

    ev = {"FAIL_UP": [], "FAIL_DN": []}
    hold = {"HOLD_UP": [], "HOLD_DN": []}  # breaks that did not fail: entry at the 3rd bar after the break (b+3), same side
    deep = {"FAIL_UP": set(), "FAIL_DN": set()}
    last = {k: None for k in list(ev) + list(hold)}
    for b in allidx:
        if b not in HI or (b - 1) not in HI or not cont(b, 1):
            continue
        for side in ("UP", "DN"):
            if side == "UP":
                brk = F[b][4] > HI[b] and not F[b - 1][4] > HI[b - 1]
                L, mid = HI[b], (HI[b] + LO[b]) / 2
            else:
                brk = F[b][4] < LO[b] and not F[b - 1][4] < LO[b - 1]
                L, mid = LO[b], (HI[b] + LO[b]) / 2
            if not brk:
                continue
            t = None
            for k in range(1, WAIT + 1):
                j = b + k
                if j >= n or not cont(j, k):
                    break
                if (side == "UP" and F[j][4] < L) or (side == "DN" and F[j][4] > L):
                    t = j
                    break
            if t is not None:
                key = "FAIL_" + side
                if last[key] is None or t - last[key] >= LOCK:
                    ev[key].append(t)
                    last[key] = t
                    if (side == "UP" and F[t][4] < mid) or (side == "DN" and F[t][4] > mid):
                        deep[key].add(t)
            else:
                j = b + WAIT
                key = "HOLD_" + side
                if j < n and cont(j, WAIT) and (last[key] is None or j - last[key] >= LOCK):
                    hold[key].append(j)
                    last[key] = j

    def row(idx, sgn, h, b):
        eps = [{"t": ts(F, i).strftime("%Y-%m-%d %H:%M"), "B": day(F[i][0]) >= SPLIT, "reg": reg.get(i),
                "wk": datetime.fromtimestamp(F[i][0] / 1000, timezone.utc).weekday() >= 5, "close": F[i][4],
                "r": round(r, 2), "net": round(sgn * r - COST, 2)} for i in idx if (r := fwd(i, h)) is not None]
        x = [e["net"] for e in eps]
        t_, p = tstat(x)
        A = [e["net"] for e in eps if not e["B"]]
        Bb = [e["net"] for e in eps if e["B"]]
        bb = sgn * b if b is not None else None
        return {"n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - bb, 3) if x and bb is not None else None,
                "A": [len(A), mean(A)], "B": [len(Bb), mean(Bb)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                "t": round(t_, 2) if t_ is not None else None, "p2x4": round(min(1, p * NTESTS), 3) if p is not None else None, "episodes": eps}

    SG = {"FAIL_UP": -1, "FAIL_DN": 1, "HOLD_UP": 1, "HOLD_DN": -1}
    out = {"bars4h": n, "base_long": base, "setups": {}, "desc": {}}
    for key, idx in ev.items():
        for h in (24, 72):
            out["setups"][f"{key}_{h}h"] = row(idx, SG[key], h, base[h])
            for rg in ("DOWN", "UP"):
                out["desc"][f"{key}_REG{rg}_{h}h"] = row([i for i in idx if reg.get(i) == rg], SG[key], h, base[h])
            out["desc"][f"{key}_WEEKEND_{h}h"] = row([i for i in idx if datetime.fromtimestamp(F[i][0] / 1000, timezone.utc).weekday() >= 5],
                                                     SG[key], h, base[h])
            out["desc"][f"{key}_DEEP_{h}h"] = row(sorted(deep[key]), SG[key], h, base[h])
    for key, idx in hold.items():
        for h in (24, 72):
            out["desc"][f"{key}_follow_{h}h"] = row(idx, SG[key], h, base[h])
    for k in out["setups"].values():
        k["episodes"] = k["episodes"][-40:]
    for k in out["desc"].values():
        k.pop("episodes", None)
    return out


def main(md, js):
    R = {s[:3]: study(s) for s in ("BTCUSDT", "ETHUSDT")}
    res = {}
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        res[k] = bool(b["n"] >= 30 and b["A"][1] is not None and b["B"][1] is not None and b["A"][1] > 0 and b["B"][1] > 0
                      and b["p2x4"] is not None and b["p2x4"] < 0.05 and e["mean"] is not None and e["mean"] > 0)
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "end": str(END), "results": R, "pass": res}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# Ложный выход из 24-ч коробки: играть против? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/failbreak437.py`, правила записаны в нём до прогона (28.12 01:30 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT → 4ч-бары, события {E0}..{END}. Выход: первое 4ч-закрытие выше максимума (ниже минимума) 6 предыдущих "
         "4ч-баров; ложный — в следующие 12 ч закрытие обратно за уровень → шорт (лонг) от этого закрытия, 24 / 72 ч, издержки 0.10 %, "
         "пауза 72 ч. 4 двусторонние проверки (поправка ×4), n ≥ 30, плюс в обеих половинах (до / после 01.12.2025) и на ETH.", "",
         f"База BTC (лонг с любого 4ч-бара, %): {R['BTC']['base_long']}", "",
         "| Сетап | BTC n | Нетто, % | Против базы | A / B (n, %) | В плюсе | p·4 | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "Описание (не проверка): режим, выходные, «глубокий» провал (закрытие за серединой коробки), удержанные выходы (вход через 12 ч по ходу выхода).", "",
          "| Срез | BTC n | Нетто, % | Против базы | В плюсе | ETH n / нетто |", "|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["desc"].items():
        e = R["ETH"]["desc"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['hit']}% | {e['n']} / {e['mean']} |")
    L += ["", "## Эпизоды BTC (последние, 24 ч)", "", "| 4ч-закрытие (UTC) | Сетап | Режим | Выходной | Ход 24 ч, % | Нетто, % |", "|---|---|---|---|---|---|"]
    for key in ("FAIL_UP", "FAIL_DN"):
        for e in R["BTC"]["setups"][f"{key}_24h"]["episodes"][-12:]:
            L.append(f"| {e['t']} | {key} | {e['reg']} | {'да' if e['wk'] else ''} | {e['r']} | {e['net']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
