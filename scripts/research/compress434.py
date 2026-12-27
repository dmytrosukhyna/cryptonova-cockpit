"""«Направление рынка» daily study 27.12.2026 (backlog 434) — a quiet, compressed day: after the 24 h range of BTC shrinks to the
bottom fifth of the last 180 days, does the first 4h close OUTSIDE that 24 h box tell the direction of the next 24 / 72 h?

Question (the analyst's own case, 27.12 07:30 UTC): BTC spent 26–27.12 in a 48 611–49 727 box (2.3 % of price, Sunday, thin market),
at 07:00 UTC a 15m bar pushed to 49 573 — the top of the night's 49 115–49 573. Reading A: «a squeeze resolves in the direction of the
break — follow it». Reading B: «a break out of a thin weekend box is noise; it fades».

RULES — fixed in this file BEFORE the first run (27.12.2026 07:40 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT (monthly + daily archives), built into 4h bars aligned to 00:00 UTC
  period  : events from 2024-12-01 to the last day with data; halves A = before 2025-12-01, B = from 2025-12-01
  box     : the 6 4h bars (24 h) ending with the bar BEFORE bar t; HI = max high, LO = min low, width = (HI − LO) / close(t−1)
  squeeze : width ≤ 20th percentile of the box widths of the previous 1 080 4h bars (180 days), computed only from the past
  trigger : UP   — close(t) > HI  (first 4h close above the box)  → long  24 / 72 h
            DOWN — close(t) < LO  (first 4h close below the box)  → short 24 / 72 h
  samples : 72 h lockout per direction
  costs   : 0.10 % round trip (funding ignored)
  base    : mean return of the same side from every 4h close of the period — edge = mean − base
  tests   : 2 directions × 2 horizons = 4, TWO-sided, Bonferroni ×4.
            PASS (BTC): n ≥ 30, net mean > 0 in both halves, p2·4 < 0.05, ETH net mean > 0.
  also (description, not a test): the same breaks split by regime (DOWN = close < mean of the last 180 4h closes, else UP);
            the break on a Saturday/Sunday (UTC); and whether a squeeze is followed by a larger |move| than usual (72 h |ret| vs base).

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/compress434.py docs/research/compress434_2026-12-27.md docs/research/compress434_2026-12-27.json
"""
import json, math, os, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/cmp434cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402
from failed_retest429 import hourly as _hourly, four, tstat, mean, day  # noqa: E402
import failed_retest429 as FR  # noqa: E402

END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
START = date(2024, 5, 1)  # warm-up: 180 days of box widths before the first event
FR.START, FR.END = START, END
E0, SPLIT = date(2024, 12, 1), date(2025, 12, 1)
COST, NTESTS, LOCK, BOX, LOOK, PCT, REG = 0.10, 4, 18, 6, 1080, 0.20, 180
H = 3600 * 1000


def study(sym):
    F = four(_hourly(sym))
    n = len(F)

    def contiguous(i, k):
        return i - k >= 0 and F[i][0] - F[i - k][0] == k * 4 * H

    width, box = {}, {}
    for i in range(BOX, n):
        if contiguous(i, BOX):
            W = F[i - BOX:i]
            hi, lo = max(b[2] for b in W), min(b[3] for b in W)
            box[i] = (hi, lo)
            width[i] = (hi - lo) / F[i - 1][4]
    reg = {}
    for i in range(REG - 1, n):
        if contiguous(i, REG - 1):
            reg[i] = "DOWN" if F[i][4] < sum(F[k][4] for k in range(i - REG + 1, i + 1)) / REG else "UP"

    def squeeze(i):
        if i not in width:
            return False
        past = [width[k] for k in range(i - LOOK, i) if k in width]
        if len(past) < LOOK * 0.9:
            return False
        past.sort()
        return width[i] <= past[int(PCT * len(past))]

    def fwd(i, h):
        j = i + h // 4
        if j >= n or F[j][0] - F[i][0] != h * H:
            return None
        return (F[j][4] / F[i][4] - 1) * 100

    allidx = [i for i in range(n) if day(F[i][0]) >= E0]
    base = {h: mean([r for i in allidx if (r := fwd(i, h)) is not None]) for h in (24, 72)}
    base_abs72 = mean([abs(r) for i in allidx if (r := fwd(i, 72)) is not None])

    ev = {"UP": [], "DOWN": []}
    last = {"UP": None, "DOWN": None}
    sq_idx = []
    for i in allidx:
        if not squeeze(i):
            continue
        sq_idx.append(i)
        hi, lo = box[i]
        for side, hit in (("UP", F[i][4] > hi), ("DOWN", F[i][4] < lo)):
            if hit and (last[side] is None or i - last[side] >= LOCK):
                ev[side].append(i)
                last[side] = i

    def row(idx, side, h, b):
        sgn = 1 if side == "UP" else -1
        eps = [{"t": datetime.fromtimestamp(F[i][0] / 1000 + 4 * 3600, timezone.utc).strftime("%Y-%m-%d %H:%M"), "B": day(F[i][0]) >= SPLIT,
                "reg": reg.get(i), "wk": datetime.fromtimestamp(F[i][0] / 1000, timezone.utc).weekday() >= 5, "close": F[i][4],
                "width": round(width[i] * 100, 2), "r": round(r, 2), "net": round(sgn * r - COST, 2)} for i in idx if (r := fwd(i, h)) is not None]
        x = [e["net"] for e in eps]
        t_, p = tstat(x)
        A = [e["net"] for e in eps if not e["B"]]
        Bb = [e["net"] for e in eps if e["B"]]
        bb = sgn * b if b is not None else None
        return {"n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - bb, 3) if x and bb is not None else None,
                "A": [len(A), mean(A)], "B": [len(Bb), mean(Bb)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                "t": round(t_, 2) if t_ is not None else None, "p2x4": round(min(1, p * NTESTS), 3) if p is not None else None, "episodes": eps}

    out = {"bars4h": n, "base_long": base, "squeeze_bars": len(sq_idx), "setups": {}, "desc": {}}
    for side in ("UP", "DOWN"):
        for h in (24, 72):
            out["setups"][f"{side}_{h}h"] = row(ev[side], side, h, base[h])
            for rg in ("DOWN", "UP"):
                out["desc"][f"{side}_REG{rg}_{h}h"] = row([i for i in ev[side] if reg.get(i) == rg], side, h, base[h])
            out["desc"][f"{side}_WEEKEND_{h}h"] = row([i for i in ev[side]
                                                       if datetime.fromtimestamp(F[i][0] / 1000, timezone.utc).weekday() >= 5], side, h, base[h])
    sq_abs = [abs(r) for i in sq_idx if (r := fwd(i, 72)) is not None]
    out["vol"] = {"squeeze_abs72_mean": mean(sq_abs), "all_abs72_mean": base_abs72, "n": len(sq_abs)}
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
    L = [f"# Сжатие диапазона и первый выход из 24-ч коробки: идти за пробоем? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/compress434.py`, правила записаны в нём до прогона (27.12 07:40 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT → 4ч-бары, события {E0}..{END}. Сжатие: ширина 24-ч коробки (6 4ч-баров) ≤ 20-го процентиля за 180 дней; "
         "первое 4ч-закрытие выше коробки → лонг, ниже → шорт, 24 / 72 ч, издержки 0.10 %, пауза 72 ч. 4 двусторонние проверки "
         "(2 стороны × 2 срока, поправка ×4), n ≥ 30, плюс в обеих половинах (до / после 01.12.2025) и на ETH.", "",
         f"База BTC (лонг с любого 4ч-бара, %): {R['BTC']['base_long']}; 4ч-баров в сжатии: {R['BTC']['squeeze_bars']}", "",
         "| Сетап | BTC n | Нетто, % | Против базы | A / B (n, %) | В плюсе | p·4 | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "Описание (не проверка): по режиму и пробой в выходные.", "",
          "| Срез | BTC n | Нетто, % | Против базы | В плюсе | ETH n / нетто |", "|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["desc"].items():
        e = R["ETH"]["desc"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['hit']}% | {e['n']} / {e['mean']} |")
    L += ["", f"Размах после сжатия (|ход| за 72 ч, %): BTC {R['BTC']['vol']}, ETH {R['ETH']['vol']}", "",
          "## Эпизоды BTC (последние, 24 ч)", "", "| 4ч-закрытие (UTC) | Сторона | Режим | Выходной | Ширина, % | Ход 24 ч, % | Нетто, % |", "|---|---|---|---|---|---|---|"]
    for side in ("UP", "DOWN"):
        for e in R["BTC"]["setups"][f"{side}_24h"]["episodes"][-15:]:
            L.append(f"| {e['t']} | {side} | {e['reg']} | {'да' if e['wk'] else ''} | {e['width']} | {e['r']} | {e['net']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
