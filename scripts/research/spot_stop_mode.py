"""Researcher deep study 05.12.2026 22:30 Kyiv — backlog item 365: how should a spot-core protective stop trigger?

04.12: ETH was sold by an exchange stop on a TOUCH of 1 385 one hour before the bottom, while the 4h closes (1 414 / 1 389)
stayed above it; BTC/SOL would have exited lower on a 4h-close rule. Today the real account holds spot BTC (~86 % of equity)
under an exchange stop 40 400 (~6.5 % below price). Question: touch vs 4h close vs «touch outside a cascade».

RULES — fixed in this file BEFORE the first run (05.12.2026 20:30 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 15m klines BTCUSDT / ETHUSDT / SOLUSDT, 2024-12-01 .. today-2 d
  episodes: a holder buys at the close of every day 00:00 UTC bar (first 15m bar of the day, its open price) and places a stop
            at entry * (1 - D), D in {5 %, 7 %, 10 %}; the episode lives 30 days (or until the data ends) — not triggered = no event
  modes   : TOUCH  — first 15m bar with low <= stop; exit at min(stop, bar open)
            C4H    — first 4h boundary (00/04/08/12/16/20 UTC) whose 4h close (close of the 15m bar ending there) < stop; exit there
            CALM   — like TOUCH, but bars inside a BTC cascade are ignored. Cascade at bar t: BTC low_t / BTC close 4 bars back - 1
                     <= -2.5 % (1 h) or BTC low_t / BTC close 16 bars back - 1 <= -3.5 % (4 h) — the T2-down of the velocity
                     watch. First non-cascade bar with low <= stop -> exit at min(stop, open).
  costs   : 0.10 % on every exit (fee + slippage), identical for all modes
  metrics : slip    = exit / stop - 1 (how much deeper than the stop the sale happens), mean and 5th percentile
            false   = close 24 h after the exit > stop (the sale was a «вынос»)
            vs_hold = price at episode end (entry + 30 d) / exit - 1 (positive = selling cost money vs holding)
            n episodes and n distinct trigger days (episodes overlap heavily, so they are not independent)
  halves  : A = trigger before 2025-12-01, B = after
  DECISION (BTC, each D separately, 3 comparisons): C4H (or CALM) «better» than TOUCH if, in BOTH halves,
            false share lower by >= 10 p.p. AND mean slip not worse by more than 3 p.p. AND 5th-percentile slip not worse by
            more than 3 p.p. ETH and SOL are reported for confirmation only. Description, not a money rule: a pass means
            «propose to the owner», nothing changes on the account by itself.

usage: python scripts/research/spot_stop_mode.py docs/research/spot_stop_mode365.md docs/research/spot_stop_mode365.json
"""
import json, os, sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # fetch / rows / pool / months / days (public files only)

BASE = M.BASE
START = date(2024, 11, 28)
EVAL0 = datetime(2024, 12, 1, tzinfo=timezone.utc)
SPLIT = int(datetime(2025, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
Q = 15 * 60000
DAY = 96
DS = (5, 7, 10)
COST = 0.10


def load(sym):
    K = {}
    urls = [f"{BASE}/monthly/klines/{sym}/15m/{sym}-15m-{y}-{m:02d}.zip" for y, m in M.months(START, END)]
    urls += [f"{BASE}/daily/klines/{sym}/15m/{sym}-15m-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            t = int(r[0])
            t = t // 1000 if t > 10**14 else t
            K[t] = (float(r[1]), float(r[2]), float(r[3]), float(r[4]))  # open, high, low, close
    return K


def fmt(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")


def pct(v, q):
    if not v:
        return None
    s = sorted(v)
    return round(s[max(0, min(len(s) - 1, int(q * (len(s) - 1))))], 2)


def summarize(ev):
    if not ev:
        return {"n": 0, "days": 0, "slip_mean": None, "slip_p5": None, "false_pct": None, "vs_hold": None}
    sl = [e["slip"] for e in ev]
    fl = [e["false"] for e in ev if e["false"] is not None]
    vh = [e["vs_hold"] for e in ev if e["vs_hold"] is not None]
    return {"n": len(ev), "days": len({e["t"] // 86400000 for e in ev}),
            "slip_mean": round(sum(sl) / len(sl), 2), "slip_p5": pct(sl, 0.05),
            "false_pct": round(100 * sum(fl) / len(fl), 1) if fl else None,
            "vs_hold": round(sum(vh) / len(vh), 2) if vh else None}


def study(K, B):
    ts = sorted(K)
    idx = {t: i for i, t in enumerate(ts)}
    bts = sorted(B)
    bidx = {t: i for i, t in enumerate(bts)}

    def cascade(t):
        i = bidx.get(t)
        if i is None or i < 16:
            return False
        lo = B[t][2]
        c4, c16 = B[bts[i - 4]][3], B[bts[i - 16]][3]
        return lo / c4 - 1 <= -0.025 or lo / c16 - 1 <= -0.035

    casc = {t: cascade(t) for t in ts}
    e0 = int(EVAL0.timestamp() * 1000)

    def close_after(i, bars):
        j = i + bars
        return K[ts[j]][3] if j < len(ts) and ts[j] - ts[i] == bars * Q else None

    out = {}
    for D in DS:
        res = {"TOUCH": [], "C4H": [], "CALM": []}
        for i, t in enumerate(ts):
            if t < e0 or t % 86400000:
                continue
            entry = K[t][0]
            stop = entry * (1 - D / 100)
            last = min(len(ts) - 1, i + 30 * DAY)
            if ts[last] - t < 30 * DAY * Q - Q * DAY:  # episode must have ~30 days of data
                continue
            end_px = K[ts[last]][3]
            hit = {}
            for k in range(i, last + 1):
                o, h, lo, c = K[ts[k]]
                tk = ts[k]
                if "TOUCH" not in hit and lo <= stop:
                    hit["TOUCH"] = (k, min(stop, o))
                if "CALM" not in hit and lo <= stop and not casc[tk]:
                    hit["CALM"] = (k, min(stop, o))
                if "C4H" not in hit and (tk + Q) % (4 * 3600000) == 0 and c < stop:
                    hit["C4H"] = (k, c)
                if len(hit) == 3:
                    break
            for m, (k, px) in hit.items():
                px *= 1 - COST / 100
                c24 = close_after(k, DAY)
                res[m].append({"t": ts[k], "slip": round((px / stop - 1) * 100, 3),
                               "false": None if c24 is None else c24 > stop,
                               "vs_hold": round((end_px / px - 1) * 100, 3)})
        out[f"D{D}"] = {m: {"all": summarize(v), "A": summarize([e for e in v if e["t"] < SPLIT]),
                            "B": summarize([e for e in v if e["t"] >= SPLIT])} for m, v in res.items()}
    return out


def better(r, m):
    ok = True
    for h in ("A", "B"):
        a, b = r["TOUCH"][h], r[m][h]
        if not a["n"] or not b["n"] or a["false_pct"] is None or b["false_pct"] is None:
            return False
        ok &= (a["false_pct"] - b["false_pct"] >= 10 and b["slip_mean"] >= a["slip_mean"] - 3
               and b["slip_p5"] >= a["slip_p5"] - 3)
    return bool(ok)


def main(md, js):
    BTC = load("BTCUSDT")
    R = {"BTC": study(BTC, BTC)}
    for s in ("ETH", "SOL"):
        R[s] = study(load(f"{s}USDT"), BTC)
    dec = {f"D{D}": {m: better(R["BTC"][f"D{D}"], m) for m in ("C4H", "CALM")} for D in DS}
    conf = {s: {f"D{D}": {m: better(R[s][f"D{D}"], m) for m in ("C4H", "CALM")} for D in DS} for s in ("ETH", "SOL")}
    gen = datetime.now(timezone.utc).isoformat(timespec="minutes")
    json.dump({"generated": gen, "end": str(END), "results": R, "decision_btc": dec, "confirm": conf},
              open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# Стоп ядра спота: касание, 4ч-закрытие или «касание вне каскада» (п. 365, {gen[:16]} UTC)", "",
         "Скрипт `scripts/research/spot_stop_mode.py`, правила записаны в нём до прогона (05.12 20:30 UTC). Данные: data.binance.vision, "
         f"15м BTCUSDT/ETHUSDT/SOLUSDT, {EVAL0:%Y-%m-%d}..{END}. Каждый день в 00:00 UTC — покупка и стоп на D ниже, жизнь 30 дней. "
         "Издержки 0.10 % на выходе. Каскад — T2-вниз BTC (−2.5 % за час или −3.5 % за 4 ч до минимума бара).", "",
         "Колонки: «проскальзывание» — цена продажи против уровня стопа (минус = продали глубже); «вынос» — через 24 ч цена снова выше стопа; "
         "«против держания» — цена через 30 дней от покупки против цены продажи (плюс = продажа стоила денег).", ""]
    for s in ("BTC", "ETH", "SOL"):
        L += [f"## {s}", "", "| D | Режим | n (дней) | Проскальзывание ср. / 5 % худших | Выносы | Против держания | A: выносы / проск. | B: выносы / проск. |",
              "|---|---|---|---|---|---|---|---|"]
        for D in DS:
            r = R[s][f"D{D}"]
            for m in ("TOUCH", "C4H", "CALM"):
                a, x, y = r[m]["all"], r[m]["A"], r[m]["B"]
                L.append(f"| {D}% | {m} | {a['n']} ({a['days']}) | {a['slip_mean']} / {a['slip_p5']} | {a['false_pct']}% | {a['vs_hold']} | "
                         f"{x['false_pct']}% / {x['slip_mean']} | {y['false_pct']}% / {y['slip_mean']} |")
        L.append("")
    L += ["## Решение (BTC, заранее заданное правило: выносов меньше на ≥ 10 п.п. в обеих половинах, проскальзывание не хуже на 3 п.п.)", ""]
    for D in DS:
        L.append(f"- D {D}%: 4ч-закрытие лучше касания — {'ДА' if dec[f'D{D}']['C4H'] else 'нет'}; "
                 f"касание вне каскада лучше — {'ДА' if dec[f'D{D}']['CALM'] else 'нет'}. "
                 f"Подтверждение ETH/SOL (4ч / вне каскада): {conf['ETH'][f'D{D}']} / {conf['SOL'][f'D{D}']}")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
