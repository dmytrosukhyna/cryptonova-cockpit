"""«Выходные → понедельник (тест)» (owner 29.11.2026: «всё пробуем на бумаге»). PAPER ONLY, owner-only, «наблюдение — не доказано»
(scripts/research/weekend_gap_study.py, run 46302523441: 0 of 64 tests passed; BTC weekend ≥ +1 % → Monday +1.5 % on 54 weeks, t 3.13,
mostly 2022–24). Never routed to the real account (no copy-signal id).
Rules: at the first pass at or after the CME open (Sunday 17:00 Chicago = 23:00 UTC in winter, 22:00 in summer) and within 2 hours of
it, for BTC / ETH / SOL: weekend move w = price now / the price at the CME close (Friday 16:00 Chicago) − 1; w ≥ +1 % → long,
w ≤ −1 % → short. Stop 1.5 × ATR(D1, 14) from the entry; exit at the first pass at or after Monday 21:00 UTC (or the stop, checked on
the hourly highs / lows). Size: 1 % of the equity at risk at the stop, notional ≤ 1× the equity. Start $10 000.
Shadow «gap-fill»: the opposite trade with the target at the Friday CME close (same stop, same exit time) — logged, not in the equity."""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

H, DAY = 3_600_000, 86_400_000
CT = ZoneInfo("America/Chicago")
COINS = ("BTC", "ETH", "SOL")
START, RISK, TH = 10_000.0, 0.01, 0.01
COST = 0.10                                   # % a round trip


def _ms(d):
    return int(d.timestamp() * 1000)


def times(now: int) -> dict:
    """the CME close (Friday 16:00 CT) before the latest Sunday open, that open (Sunday 17:00 CT) and Monday 21:00 UTC — for the week
    whose Sunday open is the latest one at or before now (or the coming one when now is before it)"""
    d = dt.datetime.fromtimestamp(now / 1000, CT)
    sun = (d - dt.timedelta(days=(d.weekday() + 1) % 7)).date()            # the last Sunday (today on Sunday)
    so = dt.datetime(sun.year, sun.month, sun.day, 17, tzinfo=CT)
    if _ms(so) > now and d.weekday() == 6:
        pass                                                               # Sunday before the open: this Sunday's open is coming
    fri = sun - dt.timedelta(days=2)
    mon = sun + dt.timedelta(days=1)
    return {"week": sun.isoformat(), "fri_close": _ms(dt.datetime(fri.year, fri.month, fri.day, 16, tzinfo=CT)), "sun_open": _ms(so),
            "mon_exit": _ms(dt.datetime(mon.year, mon.month, mon.day, 21, tzinfo=dt.timezone.utc))}


def atr_d(daily: list, n: int = 14):
    """daily [[t, o, h, l, c]] ascending → ATR of the last n completed days"""
    if len(daily) < n + 2:
        return None
    tr = [max(daily[i][2] - daily[i][3], abs(daily[i][2] - daily[i - 1][4]), abs(daily[i][3] - daily[i - 1][4])) for i in range(1, len(daily) - 1)]
    return sum(tr[-n:]) / n


def price_at(hourly: list, t: int):
    """the open of the hourly bar starting at t (the price at that moment)"""
    for k in hourly:
        if int(k[0]) == t:
            return float(k[1])
    return None


def step(st: dict | None, now: int, hourly, daily, last) -> dict:
    """hourly(coin) / daily(coin) → OKX candles [[t, o, h, l, c, …]] ascending; last(coin) → the last price"""
    st = st or {"start": START, "cash": START, "open": [], "closed": [], "shadow": [], "weeks": {}, "started": now, "errors": []}
    tm = times(now)
    errs = []
    # 1. open positions: the stop on the hourly bars since the entry, then the Monday exit
    for p in list(st["open"]) + [x for x in st["shadow"] if x.get("open")]:
        try:
            K = [k for k in hourly(p["coin"]) if int(k[0]) >= p["t"] - p["t"] % H and int(k[0]) + H <= now]
            s = 1 if p["side"] == "L" else -1
            why, px = None, None
            for k in K:
                lo, hi = float(k[3]), float(k[2])
                if (s > 0 and lo <= p["stop"]) or (s < 0 and hi >= p["stop"]):
                    why, px = "стоп", p["stop"]
                    break
                if p.get("tgt") and ((s > 0 and hi >= p["tgt"]) or (s < 0 and lo <= p["tgt"])):
                    why, px = "гэп закрыт", p["tgt"]
                    break
            if not why and now >= p["exit_t"]:
                why, px = "понедельник 21:00 UTC", float(last(p["coin"]))
            if why:
                pct = s * (px / p["entry"] - 1) * 100 - COST
                if p.get("shadow"):
                    p.update(open=False, exit=px, why=why, pct=round(pct, 3), closed_t=now)
                else:
                    usd = round(p["notional"] * pct / 100, 2)
                    st["cash"] += usd
                    st["open"].remove(p)
                    st["closed"].append({**p, "exit": px, "why": why, "pct": round(pct, 3), "usd": usd, "closed_t": now})
        except Exception as e:  # noqa: BLE001
            errs.append(f"{p['coin']}: {type(e).__name__}")
    # 2. the Sunday entry (once a week, within 2 hours of the CME open)
    wk = st["weeks"].setdefault(tm["week"], {})
    if tm["sun_open"] <= now < tm["sun_open"] + 2 * H and not wk.get("done"):
        for c in COINS:
            try:
                f = price_at(hourly(c), tm["fri_close"])
                px = float(last(c))
                a = atr_d(daily(c))
                if not f or not px or not a:
                    wk[c] = {"skip": "нет цены пятницы / ATR"}
                    continue
                w = px / f - 1
                wk[c] = {"fri_close": f, "open_px": px, "w_pct": round(w * 100, 2)}
                if abs(w) < TH:
                    continue
                side = "L" if w > 0 else "S"
                s = 1 if side == "L" else -1
                stop = px - s * 1.5 * a
                risk = abs(px - stop) / px
                eq = st["cash"]
                notional = min(RISK * eq / risk, eq)
                st["open"].append({"coin": c, "side": side, "entry": px, "t": now, "stop": stop, "exit_t": tm["mon_exit"], "notional": round(notional, 2),
                                   "w_pct": round(w * 100, 2), "fri_close": f, "week": tm["week"]})
                st["shadow"].append({"coin": c, "side": "S" if side == "L" else "L", "entry": px, "t": now, "stop": px + s * 1.5 * a, "tgt": f,
                                     "exit_t": tm["mon_exit"], "open": True, "shadow": True, "week": tm["week"], "w_pct": round(w * 100, 2)})
            except Exception as e:  # noqa: BLE001
                errs.append(f"{c}: {type(e).__name__}")
        wk["done"] = now
    st["equity"] = round(st["cash"], 2)
    st["errors"] = errs[:5]
    st["t"] = now
    st["next"] = tm
    st["weeks"] = dict(sorted(st["weeks"].items())[-20:])
    return st


def public(st: dict) -> dict:
    cl = st.get("closed") or []
    sh = [x for x in st.get("shadow") or [] if not x.get("open")]
    return {"name": "Выходные → понедельник · CRYPTO NOVA AI (тест)", "label_ru": "наблюдение — не доказано", "test": True, "owner_only": True,
            "equity": st.get("equity"), "trades": len(cl), "wins": sum(1 for x in cl if x["usd"] > 0), "open": st.get("open") or [],
            "closed": list(reversed(cl[-30:])), "weeks": st.get("weeks"),
            "shadow_gapfill": {"trades": len(sh), "filled": sum(1 for x in sh if x.get("why") == "гэп закрыт"),
                               "mean_pct": round(sum(x["pct"] for x in sh) / len(sh), 3) if sh else None},
            "rule_ru": ("ТЕСТ, бумажные $10 000. В воскресенье на открытии CME: если BTC / ETH / SOL за выходные (от закрытия CME в пятницу) "
                        "выросли ≥ 1 % — лонг, упали ≤ −1 % — шорт; выход в понедельник 21:00 UTC или по стопу 1,5 дневного ATR. Риск 1 %. "
                        "Параллельно в тени — обратная сделка «гэп закроется» с целью на цене пятницы. На реальный счёт не попадает.")}
