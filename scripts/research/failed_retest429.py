"""«Направление рынка» daily study 26.12.2026 (backlog 429) — repeated failed tests of a 72 h high: after the price visits the top
of its 3-day range three or more times and then drops 2.5 % below it, does it keep falling (short 24 / 72 h) — or is it noise?

Question (the analyst's own case, 26.12 07:30 UTC): BTC tried 50 000–50 700 five times in three days (25.12 08:00 high 50 686,
25.12 12:00 50 409, 25.12 20:00 50 283, 26.12 02:15 50 137), each time failed, and on 26.12 03:00–04:00 UTC fell to 48 702.
Reading A: «a level that rejected price many times is a ceiling: the break down continues». Reading B: «in a thin range this is noise».

RULES — fixed in this file BEFORE the first run (26.12.2026 07:30 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT (monthly + daily archives), built into 4h bars aligned to 00:00 UTC
  period  : events from 2024-12-01 to the last day with data; halves A = before 2025-12-01, B = from 2025-12-01
  window  : W = the 18 4h bars (72 h) ending with the bar BEFORE bar t; R = max high over W
  visits  : bars in W with high ≥ R·(1 − 1.0 %) are «touches»; consecutive touching bars form one visit; need ≥ 3 visits
  accept  : no 4h close in W ≥ R·(1 − 0.3 %)  (price never closed at the top — it was rejected each time)
  trigger : close(t) ≤ R·(1 − 2.5 %) AND close(t−1) > R·(1 − 2.5 %)  (first close 2.5 % below the ceiling)
  samples : 72 h lockout
  trade   : short from close(t); horizons 24 h and 72 h; costs 0.10 % round trip (funding ignored)
  regime  : DOWN = close(t) < mean of the last 180 4h closes (≈ 30 days), else UP
  base    : mean short return from every 4h close of the period in the same regime — edge = mean − base
  tests   : 2 regimes × 2 horizons = 4, TWO-sided, Bonferroni ×4.
            PASS (BTC): n ≥ 30, net mean > 0 in both halves, p2·4 < 0.05, ETH net mean > 0.
  also (description, not a test): the mirror — ≥ 3 visits to the 72 h low, no close ≤ low·(1 + 0.3 %), first close ≥ low·(1 + 2.5 %)
            → long 24 / 72 h; and the main setup with any regime pooled.

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/failed_retest429.py docs/research/failed_retest429_2026-12-26.md docs/research/failed_retest429_2026-12-26.json
"""
import json, math, os, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/fr429cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402

FUT = "https://data.binance.vision/data/futures/um"
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
START = date(2024, 9, 1)  # warm-up for the 30-day regime mean
E0, SPLIT = date(2024, 12, 1), date(2025, 12, 1)
COST, NTESTS, LOCK, WIN, TOL, ACC, BRK, REG = 0.10, 4, 18, 18, 0.010, 0.003, 0.025, 180
H = 3600 * 1000


def hourly(sym):
    urls = [f"{FUT}/monthly/klines/{sym}/1h/{sym}-1h-{y}-{m:02d}.zip" for y, m in M.months(START, END) if (y, m) < (END.year, END.month)]
    urls += [f"{FUT}/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    B = {}
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            try:
                t = int(float(r[0]))
                t = t // 1000 if t >= 10**14 else t
                B[t] = (float(r[1]), float(r[2]), float(r[3]), float(r[4]))
            except (ValueError, IndexError, TypeError):
                pass
    return B


def four(B):
    out = []
    for t in sorted(B):
        if t % (4 * H):
            continue
        hs = [B.get(t + k * H) for k in range(4)]
        if None in hs:
            continue
        out.append((t, hs[0][0], max(h[1] for h in hs), min(h[2] for h in hs), hs[3][3]))
    return out


def tstat(x):
    n = len(x)
    if n < 3:
        return None, None
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-9
    t = m / (sd / math.sqrt(n))
    return t, math.erfc(abs(t) / math.sqrt(2))  # two-sided


def mean(v):
    return round(sum(v) / len(v), 3) if v else None


def day(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).date()


def study(sym):
    F = four(hourly(sym))
    n = len(F)
    reg = {}
    for i in range(REG - 1, n):
        if F[i][0] - F[i - REG + 1][0] == (REG - 1) * 4 * H:
            reg[i] = "DOWN" if F[i][4] < sum(F[k][4] for k in range(i - REG + 1, i + 1)) / REG else "UP"

    def fwd(i, h):
        j = i + h // 4
        if j >= n or F[j][0] - F[i][0] != h * H:
            return None
        return (F[j][4] / F[i][4] - 1) * 100

    def setup(i, side):
        if i < WIN + 1 or F[i][0] - F[i - WIN - 1][0] != (WIN + 1) * 4 * H:
            return False
        W = F[i - WIN:i]
        if side == "top":
            R = max(b[2] for b in W)
            touch = [b[2] >= R * (1 - TOL) for b in W]
            if any(b[4] >= R * (1 - ACC) for b in W):
                return False
            trig = F[i][4] <= R * (1 - BRK) < F[i - 1][4]
        else:
            R = min(b[3] for b in W)
            touch = [b[3] <= R * (1 + TOL) for b in W]
            if any(b[4] <= R * (1 + ACC) for b in W):
                return False
            trig = F[i][4] >= R * (1 + BRK) > F[i - 1][4]
        visits = sum(1 for k, x in enumerate(touch) if x and (k == 0 or not touch[k - 1]))
        return bool(trig and visits >= 3)

    base = {}
    for rg in ("DOWN", "UP", None):
        for h in (24, 72):
            v = [-r for i in range(n) if day(F[i][0]) >= E0 and (rg is None or reg.get(i) == rg) and (r := fwd(i, h)) is not None]
            base[(rg, h)] = mean(v)

    def run(side, rg):
        ev, last = [], None
        for i in range(n):
            if day(F[i][0]) < E0 or i not in reg or (rg is not None and reg[i] != rg) or not setup(i, side):
                continue
            if last is None or i - last >= LOCK:
                ev.append(i)
                last = i
        sgn = -1 if side == "top" else 1
        res = {}
        for h in (24, 72):
            eps = [{"t": datetime.fromtimestamp(F[i][0] / 1000 + 4 * 3600, timezone.utc).strftime("%Y-%m-%d %H:%M"), "B": day(F[i][0]) >= SPLIT,
                    "reg": reg[i], "close": F[i][4], "r": round(r, 2), "net": round(sgn * r - COST, 2)} for i in ev if (r := fwd(i, h)) is not None]
            x = [e["net"] for e in eps]
            t_, p = tstat(x)
            A = [e["net"] for e in eps if not e["B"]]
            Bb = [e["net"] for e in eps if e["B"]]
            b = base[(rg, h)] if side == "top" else (-base[(rg, h)] if base[(rg, h)] is not None else None)
            res[f"{h}h"] = {"n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - b, 3) if x and b is not None else None,
                            "A": [len(A), mean(A)], "B": [len(Bb), mean(Bb)],
                            "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                            "t": round(t_, 2) if t_ is not None else None, "p2x4": round(min(1, p * NTESTS), 3) if p is not None else None,
                            "episodes": eps}
        return res

    out = {"bars4h": n, "base_short": {f"{k[0]}_{k[1]}h": v for k, v in base.items()}, "setups": {}, "desc": {}}
    for rg in ("DOWN", "UP"):
        for h, row in run("top", rg).items():
            out["setups"][f"TOP_{rg}_{h}"] = row
    for h, row in run("top", None).items():
        out["desc"][f"TOP_ANY_{h}"] = row
    for rg in ("DOWN", "UP", None):
        for h, row in run("bottom", rg).items():
            out["desc"][f"BOTTOM_LONG_{rg or 'ANY'}_{h}"] = row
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
    L = [f"# Несколько неудачных заходов к максимуму 3 дней, затем −2.5 %: пролив продолжается? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/failed_retest429.py`, правила записаны в нём до прогона (26.12 07:30 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT → 4ч-бары, события {E0}..{END}. Сетап: ≥ 3 захода (4ч-хай в пределах 1 % от максимума 72 ч), ни одного "
         "закрытия у самого максимума (в пределах 0.3 %), первое 4ч-закрытие на 2.5 % ниже максимума → шорт 24 / 72 ч, издержки 0.10 %, "
         "пауза 72 ч. 4 двусторонние проверки (2 режима × 2 срока, поправка ×4), n ≥ 30, плюс в обеих половинах (до / после 01.12.2025) и на ETH.", "",
         f"База шорта BTC (любой 4ч-бар): {R['BTC']['base_short']}", "",
         "| Сетап (шорт) | BTC n | Нетто шорта, % | Против базы | A / B (n, %) | В плюсе | p·4 | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p2x4']} | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "Описание (не проверка): тот же сетап без деления на режимы и зеркало — ≥ 3 захода к минимуму 72 ч, затем +2.5 % → лонг.", "",
          "| Сетап | BTC n | Нетто, % | Против базы | В плюсе | ETH n / нетто |", "|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["desc"].items():
        e = R["ETH"]["desc"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['hit']}% | {e['n']} / {e['mean']} |")
    L += ["", "## Эпизоды BTC (шорт, любой режим, 24 ч)", "", "| 4ч-закрытие (UTC) | Режим | Цена | Ход 24 ч, % | Нетто шорта, % |", "|---|---|---|---|---|"]
    for e in R["BTC"]["desc"]["TOP_ANY_24h"]["episodes"]:
        L.append(f"| {e['t']} | {e['reg']} | {e['close']} | {e['r']} | {e['net']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
