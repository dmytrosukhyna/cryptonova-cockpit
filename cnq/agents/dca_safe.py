"""DCA desks WITH a safety system (owner 02.12.2026: «24/7 monitoring that closes at market as soon as a fall starts»).
PAPER ONLY, owner-only, TEST — never routed to the real account. The combos come from the safety lab
(scripts/research/dca_safety_lab.py); config/dca_safe_desks.json says which run and whether each is «прошёл» or «не доказано».

Two clocks:
  * every minute — the kill switch (S2) and the desk equity stop (S4) on OKX last prices (one tickers call): BTC 1h / 4h move from a
    ring of minute snapshots, breadth (median 1h move of the 30 coins), the BTC 1h ATR spike (from hourly candles, refreshed hourly);
    a fired switch flattens the side at the last price ∓ slippage (0.3 %, 1 % when the coin moved > 2 % in the last 15 min).
  * every closed 15m bar — the bots themselves (the same engine as the DCA desks: open_bot / step_bot / close_bot), the time stop (S5),
    the exposure caps (S3) and the entry gates (S1, S6, G1, G2, G5 … — whichever the combo carries).
Gates the live desk cannot compute are refused at load (`unsupported`) rather than silently ignored."""
from __future__ import annotations

import statistics
import time

from . import dca_desk as DD

HOUR, DAY, MIN = 3_600_000, 86_400_000, 60_000
LIVE_LAYERS = {"E", "C1", "C3", "G8p", "CR", "FJ", "GX", "S1", "S2", "S2h", "S3", "S4", "S5", "S6", "G1", "G1j", "G2s", "G2q", "G5m", "G5d", "G5s", "G6", "G8", "G4", "G3f", "G3o", "G7"}
S3CFG = {"N5": (5, 15, 0.30), "N10": (10, 30, 0.50)}
RING_MIN = 260


def cfg_of(spec: dict) -> dict:
    """the bot sizing: a lab-v2 desk carries its own («cfg»: n, lev, tp, k, step, mult; budget = 5000 / n), else the base variant"""
    if spec.get("cfg"):
        g = spec["cfg"]
        return {"name": "lab2", "n": g["n"], "budget": 5000.0 / g["n"], "lev": g["lev"], "tp": g["tp"], "k": g["k"], "step": g["step"],
                "mult": g["mult"], "estop": None, "rsi": (25, 75), "vol": False}
    return DD.VARIANTS[spec["c"]["base"]]


def unsupported(c: dict) -> list:
    return [k for k, v in c.items() if k not in ("base",) and v not in ("off", "all", 0) and k not in LIVE_LAYERS]


def new(now: int, desks: dict) -> dict:
    return {"started": now, "ring": [], "desks": {k: {**DD.new_desk(cfg_of(d), now), "pause_until": 0, "hwm": None,
                                                    "kills": 0, "desk_stops": 0, "time_stops": 0, "log": []} for k, d in desks.items()},
            "last_t": {}}


def _flat(d, b, px, t, why):
    fund = b["cost"] * DD.FUND_8H * (t - b["t"]) / HOUR / 8
    DD.close_bot(d, b, t, DD.upnl(b, px) - b["fees"] - b["cost"] * DD.FEE - fund, why)


def _equity(d, px):
    u = sum(DD.upnl(b, px[b["coin"]]) - b["fees"] for b in d["open"] if b["coin"] in px)
    return d["cash"] + u, u


# ── the minute clock ───────────────────────────────────────────────────────────────────────────────────────────────────────
def kill_flags(ring: list, thr: float, atr_spike: bool) -> tuple:
    """ring = [[t, {coin: px}], …] one per minute → (kill longs, kill shorts, why)"""
    if len(ring) < 61:
        return False, False, ""
    t_now, now = ring[-1]

    def ago(m):
        tgt = t_now - m * MIN
        best = None
        for t, p in ring:
            if t <= tgt + 30_000:
                best = p
        return best
    p1, p4 = ago(60), ago(240)
    why = []
    kl = ks = False
    b = now.get("BTC")
    for p, lab in ((p1, "1ч"), (p4, "4ч")):
        if p and b and p.get("BTC"):
            r = b / p["BTC"] - 1
            if r <= -thr:
                kl = True
                why.append(f"BTC {r * 100:+.1f}% за {lab}")
            if r >= thr:
                ks = True
                why.append(f"BTC {r * 100:+.1f}% за {lab}")
    if p1:
        mv = [now[c] / p1[c] - 1 for c in now if c in p1 and p1[c]]
        if len(mv) >= 10:
            md = statistics.median(mv)
            if md <= -0.02:
                kl = True
                why.append(f"рынок {md * 100:+.1f}% за 1ч")
            if md >= 0.02:
                ks = True
                why.append(f"рынок {md * 100:+.1f}% за 1ч")
    if atr_spike:
        kl = ks = True
        why.append("волатильность BTC ×2,5")
    return kl, ks, "; ".join(why)


def minute(st: dict, desks: dict, now: int, px: dict, atr_spike: bool = False) -> dict:
    st["ring"].append([now, px])
    st["ring"] = st["ring"][-RING_MIN:]
    for k, spec in desks.items():
        c, d = spec["c"], st["desks"][k]
        if c.get("S2", "off") == "off" and spec.get("watch_s2"):
            # the tested combo has no kill switch: watch only — log when a 3 % switch would fire and what the hit bots held then
            kl, ks, why = kill_flags(st["ring"], float(spec["watch_s2"]) / 100, atr_spike)
            if (kl or ks) and now - (d.get("watch_last") or 0) >= HOUR:
                sides = ("L" if kl else "") + ("S" if ks else "")
                hit = [b for b in d["open"] if b["side"] in sides and b["coin"] in px]
                u = sum(DD.upnl(b, px[b["coin"]]) for b in hit)
                d["watch_last"] = now
                d.setdefault("watch", []).append([now, sides, len(hit), round(u, 2), why])
                d["watch"] = d["watch"][-200:]
                d["log"] = (d["log"] + [[now, f"килл-свитч (наблюдение, не закрывает): {why}; под ударом {len(hit)} бот(ов), {u:+.0f}$"]])[-30:]
        if c.get("S2", "off") != "off":
            kl, ks, why = kill_flags(st["ring"], int(c["S2"]) / 100, atr_spike)
            if kl or ks:
                sides = ("L" if kl else "") + ("S" if ks else "")
                hit = [b for b in d["open"] if b["side"] in sides and b["coin"] in px]
                for b in hit:
                    p15 = next((p for t, p in st["ring"] if t >= now - 15 * MIN), None)
                    fast = p15 and p15.get(b["coin"]) and abs(px[b["coin"]] / p15[b["coin"]] - 1) > 0.02
                    s = 1 if b["side"] == "L" else -1
                    _flat(d, b, px[b["coin"]] * (1 - s * (0.01 if fast else 0.003)), now, "килл-свитч")
                if hit:
                    d["kills"] += 1
                    d["log"] = (d["log"] + [[now, f"килл-свитч: закрыто {len(hit)} — {why}"]])[-30:]
                d["pause_until"] = max(d["pause_until"], now + int(c.get("S2h") or 0) * HOUR)
        feat = st.get("feat") or {}
        for key, flag in (("G8p", "storm"), ("CR", "corr")):
            v = c.get(key, "off")
            if v != "off" and feat.get(f"{flag}{v}") and d["open"] and now >= d.get(f"{key}_until", 0):
                n_ = len(d["open"])
                for b in list(d["open"]):
                    if b["coin"] in px:
                        s = 1 if b["side"] == "L" else -1
                        _flat(d, b, px[b["coin"]] * (1 - s * 0.003), now, "килл-свитч")
                d["kills"] += 1
                d["pause_until"] = max(d["pause_until"], now + 4 * HOUR)
                d[f"{key}_until"] = now + 4 * HOUR
                d["log"] = (d["log"] + [[now, f"килл-свитч ({'шторм' if key == 'G8p' else 'корреляция'} > {v}-го перцентиля): закрыто {n_}"]])[-30:]
        if c.get("S4", "off") != "off" and d["open"]:
            e, u = _equity(d, px)
            d["hwm"] = max(d["hwm"] or e, e)
            if u <= -int(c["S4"]) / 100 * e or (not spec.get("cfg") and e < 0.9 * d["hwm"]):
                n_ = len(d["open"])
                for b in list(d["open"]):
                    if b["coin"] in px:
                        s = 1 if b["side"] == "L" else -1
                        _flat(d, b, px[b["coin"]] * (1 - s * 0.003), now, "стоп стола")
                d["desk_stops"] += 1
                d["pause_until"] = max(d["pause_until"], now + DAY)
                d["hwm"] = _equity(d, px)[0]
                d["log"] = (d["log"] + [[now, f"стоп стола: закрыто {n_}"]])[-30:]
        e, _ = _equity(d, px)
        DD.mark(d, px, now)
    st["t_min"] = now
    return st


# ── the bar clock ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def gate_state(c: dict, F: dict, coin: str | None) -> tuple:
    """(no new exposure at all, new bot on this coin allowed, longs allowed, shorts allowed) from the live features F"""
    X = False
    if c.get("G1j") == "on" and F.get("fng_jump"):
        X = True
    if c.get("G5m", "off") != "off" and F.get("macro_h", 99) <= int(c["G5m"]):
        X = True
    if c.get("G5d") == "weekdays" and F.get("weekend"):
        X = True
    if c.get("G5d") == "weekends" and not F.get("weekend"):
        X = True
    if c.get("G5s") == "asia" and F.get("hour", 0) >= 8:
        X = True
    if c.get("G5s") == "no_us" and 13 <= F.get("hour", 0) < 21:
        X = True
    for key, flag in (("G6", "liq_proxy"), ("G7", "taker_x"), ("G3o", "oi_fast")):
        if c.get(key) == "on" and F.get(flag):
            X = True
    if c.get("G4", "off") != "off" and F.get({"corr": "corr_hi", "disp": "disp_hi", "rv": "rv_hi"}[c["G4"]]):
        X = True
    if c.get("G8", "off") != "off" and (F.get("storm") or 0) > float(c["G8"]):
        X = True
    if c.get("G2s") == "on" and (F.get("btc_vol_spike") or (coin and (F.get("vol_spike") or {}).get(coin))):
        X = True
    ok = True
    if coin:
        if c.get("S1") == "on" and not (F.get("s1") or {}).get(coin):
            ok = False
        if c.get("G2q") == "on" and not (F.get("quiet") or {}).get(coin):
            ok = False
        if c.get("G3f") == "on" and (F.get("fund_hi") or {}).get(coin):
            ok = False
        g = c.get("G1", "off")
        if g in ("b20", "b25", "b30"):
            lo = int(g[1:])
            fng = F.get("fng")
            ok = ok and fng is not None and lo <= fng <= 100 - lo
    if c.get("FJ") == "on" and (F.get("fng_d") or 0) >= 15:
        X = True
    aL = aS = True
    if c.get("S6") == "on" or c.get("C1") == "regime":
        aL, aS = F.get("trend", 0) > 0, F.get("trend", 0) < 0
    if c.get("G1") == "bias":
        fng = F.get("fng")
        aL, aS = aL and fng is not None and fng < 25, aS and fng is not None and fng > 75
    if c.get("GX") == "on" and F.get("fng") is not None:
        if F["fng"] < 15:
            aS = False
        if F["fng"] > 85:
            aL = False
    return X, ok, aL, aS


def bars(st: dict, desks: dict, now: int, candles, F: dict) -> dict:
    """candles(coin) → closed 15m bars [[t, o, h, l, c, vol], …]; F = the live features (see cnq/api/dca_safe.py)"""
    K = {}
    for coin in DD.COINS:
        try:
            K[coin] = candles(coin) or []
        except Exception:  # noqa: BLE001
            K[coin] = []
    for coin, rows in K.items():
        if len(rows) < 40:
            continue
        last = st["last_t"].get(coin)
        if last is None:
            st["last_t"][coin] = rows[-1][0]
            continue
        for i in range(39, len(rows)):
            if rows[i][0] <= last:
                continue
            t = rows[i][0] + DD.BAR_MS
            bar = (rows[i][1], rows[i][2], rows[i][3], rows[i][4])
            sig_rsi = DD.signal([r[4] for r in rows[:i + 1]], [r[5] for r in rows[:i + 1]], DD.VARIANTS["d1"])
            lv = (F.get("lev") or {}).get(coin)                     # (S, R, A) of the last closed hour
            sig_lev = None
            if lv and lv[2]:
                S_, R_, A_ = lv
                lo_ = S_ is not None and bar[2] <= S_ + 0.25 * A_ and bar[3] > S_
                hi_ = R_ is not None and bar[1] >= R_ - 0.25 * A_ and bar[3] < R_
                sig_lev = "L" if lo_ and not hi_ else ("S" if hi_ and not lo_ else None)
            for k, spec in desks.items():
                c, d = spec["c"], st["desks"][k]
                cfg = cfg_of(spec)
                X, ok, aL, aS = gate_state(c, F, coin)
                s3 = S3CFG.get(c.get("S3", "off"))
                blk = X
                if s3 and d["open"]:
                    e = d.get("equity") or d["cash"]
                    if sum(b["filled"] - 1 for b in d["open"]) >= s3[1] or sum(b["margin"] for b in d["open"]) >= s3[2] * e:
                        blk = True
                E_ = c.get("E", "rsi")
                sig = sig_rsi if E_ == "rsi" else (sig_lev if E_ == "level" else (sig_rsi or sig_lev))
                brk = (F.get("brk") or {}).get(coin, 0)
                if c.get("C3") == "on" and brk and i == len(rows) - 1:
                    for b in [x for x in d["open"] if x["coin"] == coin and ((x["side"] == "L" and brk < 0) or (x["side"] == "S" and brk > 0))]:
                        s_ = 1 if b["side"] == "L" else -1
                        _flat(d, b, bar[3] * (1 - s_ * 0.003), t, "пробой уровня")
                        d["kills"] += 1
                for b in [x for x in d["open"] if x["coin"] == coin]:
                    r = DD.step_bot(b, cfg, bar, t, {"so_block": True} if blk else None)
                    if r:
                        DD.close_bot(d, b, t, *r)
                    elif c.get("S5", "off") != "off" and t - b["t"] >= int(c["S5"]) * HOUR and DD.upnl(b, bar[3]) < 0:
                        s = 1 if b["side"] == "L" else -1
                        _flat(d, b, bar[3] * (1 - s * 0.003), t, "стоп по времени")
                        d["time_stops"] += 1
                if not sig or X or not ok or t < d["pause_until"] or (sig == "L" and not aL) or (sig == "S" and not aS):
                    continue
                if s3 and (sum(1 for b in d["open"] if b["side"] == sig) >= s3[0]
                           or sum(b["margin"] for b in d["open"]) >= s3[2] * (d.get("equity") or d["cash"])):
                    continue
                free = d["cash"] - sum(x["budget"] for x in d["open"])
                if len(d["open"]) < cfg["n"] and free >= cfg["budget"] and not any(x["coin"] == coin and x["side"] == sig for x in d["open"]):
                    d["open"].append(DD.open_bot(cfg, coin, sig, bar[3], t))
        st["last_t"][coin] = rows[-1][0]
    day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
    for k, spec in desks.items():
        d = st["desks"][k]
        d["closed"] = d["closed"][-DD.MAX_CLOSED:]
        r = DD.report(d, cfg_of(spec))
        st.setdefault("daily", {}).setdefault(day, {})[k] = DD._day_row(r)
    st["daily"] = dict(list(st.get("daily", {}).items())[-120:])
    st["t"], st["feat"] = now, {k: v for k, v in F.items() if not isinstance(v, dict)}
    return st


def public(st: dict, desks: dict) -> dict:
    px = (st.get("ring") or [[0, {}]])[-1][1]
    out = {"t": st.get("t"), "t_min": st.get("t_min"), "feat": st.get("feat"), "daily": st.get("daily"), "desks": {},
           "note": "DCA-боты с системой безопасности (килл-свитч каждую минуту). Слева — как боты считают себя сами (закрытые сделки), "
                   "справа — честно: капитал с открытыми ботами, просадка, ликвидации. Бумага, на реальный счёт не идёт."}
    for k, spec in desks.items():
        d = st["desks"].get(k)
        if not d:
            continue
        r = DD.report(d, cfg_of(spec))
        r.update({"label": spec.get("label"), "status": spec.get("status"), "combo": spec["c"], "kills": d["kills"], "watch_s2": (d.get("watch") or [])[-20:],
                  "desk_stops": d["desk_stops"], "time_stops": d["time_stops"], "paused_until": d["pause_until"], "log": d["log"][-10:],
                  "open": [{"coin": b["coin"], "side": b["side"], "orders": f'{b["filled"]}/{len(b["levels"])}',
                            "upnl": round(DD.upnl(b, px[b["coin"]]), 2) if b["coin"] in px else None} for b in d["open"]],
                  "last_closed": d["closed"][-10:][::-1]})
        out["desks"][k] = r
    return out
