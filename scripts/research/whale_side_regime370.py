"""П. 370 — лонг- и шорт-копии в спаде BTC (btc_bull=false) против роста (btc_bull=true).

Предрегистрация (записано до расчёта, 06.12.2026 15:40 Киев):
- Наборы: СТОЛ — закрытые копии стола «Киты» (web/whales_live.json desk.closed, итог = pnl_pct, % маржи);
  СЧЁТ — закрытые фьючерсы реального счёта (web/public_real.json closed; итог = сторона × move_pct × lev, % маржи,
  сюда попадают и копии, и DCA — справочно).
- Режим: флаг движка btc_bull (BTC выше 200-дневной средней), как он стоял в web/outlook.json в истории репозитория,
  снимок на 21:00 UTC каждого дня (docs/research/btc_bull_daily_370.json). Копии присваивается флаг последнего снимка
  СТРОГО ДО её открытия (без заглядывания вперёд).
- Ячейки: сторона (LONG/SHORT) × режим (bull/bear). Метрики: n, средний итог % маржи, PF, доля плюсовых, t среднего.
- Ворота «предложить половинный размер лонг-копий в спаде»: на СТОЛЕ в bear n ≥ 30 в обеих ячейках, средний итог лонгов
  ниже шортов на ≥ 5 п.п. маржи, t разницы ≥ 2, и знак разницы тот же в обеих половинах bear-сделок по времени.
  Дополнительно: в bull разница не того же знака и размера (иначе это не «спад», а просто «лонги хуже»).
- Книга T (Binance, Actions) этим прогоном не считается.
Деньги и правила не меняются: результат — только предложение владельцу.
"""
import json, math, sys, statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def flag_at(snaps, t_ms):
    best = None
    for ts, bull in snaps:
        if ts < t_ms:
            best = bull
        else:
            break
    return best


def stats(xs):
    n = len(xs)
    if not n:
        return {"n": 0}
    m = sum(xs) / n
    sd = st.pstdev(xs) if n > 1 else 0.0
    gp = sum(x for x in xs if x > 0); gl = -sum(x for x in xs if x < 0)
    return {"n": n, "mean": round(m, 2), "pf": round(gp / gl, 2) if gl else None,
            "win": round(100 * sum(x > 0 for x in xs) / n), "t": round(m / (sd / math.sqrt(n)), 2) if sd else None,
            "sd": sd}


def diff(a, b):
    """mean(a) − mean(b), Welch t."""
    if len(a) < 2 or len(b) < 2:
        return None, None
    d = st.mean(a) - st.mean(b)
    se = math.sqrt(st.pvariance(a) / len(a) + st.pvariance(b) / len(b))
    return round(d, 2), round(d / se, 2) if se else None


def main():
    import datetime as dt
    raw = json.load(open(ROOT / "docs/research/btc_bull_daily_370.json"))
    snaps = []
    for day, v in sorted(raw.items()):
        if day < "2026-10-17" or v.get("bull") is None:   # до 17.10 файл ещё не существовал (gh отдал текущий)
            continue
        ts = int(dt.datetime.fromisoformat(day + "T21:00:00+00:00").timestamp() * 1000)
        snaps.append((ts, bool(v["bull"])))

    desk = json.load(open(ROOT / "web/whales_live.json"))["desk"]["closed"]
    rows = []
    for c in desk:
        f = flag_at(snaps, c["opened_t"])
        if f is None:
            continue
        rows.append(("desk", c["side"], f, c["opened_t"], float(c["pnl_pct"])))
    real = json.load(open(ROOT / "web/public_real.json"))["closed"]
    for c in real:
        f = flag_at(snaps, c["opened"])
        if f is None or c.get("move_pct") is None:
            continue
        side = "LONG" if c["side"] == "long" else "SHORT"
        sgn = 1 if side == "LONG" else -1
        rows.append(("real", side, f, c["opened"], sgn * float(c["move_pct"]) * float(c.get("lev") or 1)))

    out = {"cells": {}, "gate": {}}
    lines = []
    for src in ("desk", "real"):
        for reg in (False, True):
            for side in ("LONG", "SHORT"):
                xs = [r[4] for r in rows if r[0] == src and r[2] == reg and r[1] == side]
                s = stats(xs); s.pop("sd", None)
                out["cells"][f"{src}|{'bull' if reg else 'bear'}|{side}"] = s
                lines.append(f"{src:5} {'bull' if reg else 'bear'} {side:5} {s}")
    # gate on desk, bear
    bear = sorted([r for r in rows if r[0] == "desk" and not r[2]], key=lambda r: r[3])
    L = [r[4] for r in bear if r[1] == "LONG"]; S = [r[4] for r in bear if r[1] == "SHORT"]
    d, t = diff(L, S)
    half = len(bear) // 2
    halves = []
    for part in (bear[:half], bear[half:]):
        hl = [r[4] for r in part if r[1] == "LONG"]; hs = [r[4] for r in part if r[1] == "SHORT"]
        halves.append({"nL": len(hl), "nS": len(hs), "diff_t": diff(hl, hs)})
    bull = [r for r in rows if r[0] == "desk" and r[2]]
    bd, bt = diff([r[4] for r in bull if r[1] == "LONG"], [r[4] for r in bull if r[1] == "SHORT"])
    passed = (len(L) >= 30 and len(S) >= 30 and d is not None and d <= -5 and t is not None and t <= -2
              and all(h["diff_t"][0] is not None and h["diff_t"][0] < 0 for h in halves)
              and not (bd is not None and bd <= -5))
    out["gate"] = {"bear_long_minus_short": d, "t": t, "halves": halves, "bull_long_minus_short": bd, "bull_t": bt,
                   "passed": passed}
    lines.append(json.dumps(out["gate"], ensure_ascii=False))
    print("\n".join(lines))
    if len(sys.argv) > 1:
        json.dump(out, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
