"""«Пробой BTC → альты» (owner 03.12.2026 12:35). PAPER ONLY, owner-only, TEST — never routed to the real account.
The variants come from scripts/research/breakout_alts.py (config/btcalts_desks.json: the best one, or the top 3 if none passes).
A confirmed BTC 1h break of its 24h low / high («close2»: a second close beyond; «retest»: a bar reaches back to the level and closes
beyond again within 3 bars) → the same side on BTC («btc») or the top-3 / top-5 alts by 12-day beta; entry «now» (the next price) or
«pullback» (a limit 0.5 ATR back, valid 4 h); stop = the BTC level ± 0.5 ATR_BTC mapped by ATR; exit 2R / 3R / trail (1 ATR behind
the best close after +1R); at most 24 h; regime «on» = only with the BTC 4h EMA20/EMA50 side; 1 % risk each, ≤ 5 positions."""
from __future__ import annotations

from .situation_desk import atr, betas, ema

START, RISK, COST, H = 10_000.0, 0.01, 0.001, 3_600_000


def trigger(b1: list, conf: str) -> tuple | None:
    """(side «L»/«S», level) when the latest closed bar confirms a break of the 24h range"""
    n = len(b1)
    if n < 30:
        return None
    for back in ((1,) if conf == "close2" else (1, 2, 3)):
        i = n - 1 - back                                   # the break bar
        lo, hi = min(r[3] for r in b1[i - 24:i]), max(r[2] for r in b1[i - 24:i])
        last = b1[-1]
        if b1[i][4] < lo:
            if conf == "close2" and last[4] < lo:
                return "S", lo
            if conf == "retest" and last[2] >= lo and last[4] < lo:
                return "S", lo
        if b1[i][4] > hi:
            if conf == "close2" and last[4] > hi:
                return "L", hi
            if conf == "retest" and last[3] <= hi and last[4] > hi:
                return "L", hi
    return None


def step(st: dict | None, now: int, v: dict, F: dict) -> dict:
    st = st or {"start": START, "cash": START, "open": [], "pend": [], "closed": [], "last_trig": None}
    coins = F.get("coins1h") or {}
    b1 = coins.get("BTC") or []
    px = {c: r[-1][4] for c, r in coins.items() if r}
    # pending pullback limits
    for q in list(st["pend"]):
        rows = [r for r in coins.get(q["coin"]) or [] if r[0] > q["t0"]]
        s = 1 if q["side"] == "L" else -1
        if any((s < 0 and r[2] >= q["entry"]) or (s > 0 and r[3] <= q["entry"]) for r in rows):
            st["pend"].remove(q)
            st["open"].append({**q, "t": now, "best": q["entry"], "seen": rows[-1][0]})
        elif now - q["t"] >= 4 * H:
            st["pend"].remove(q)
    # exits
    for p in list(st["open"]):
        rows = [r for r in coins.get(p["coin"]) or [] if r[0] > p.get("seen", 0)]
        s = 1 if p["side"] == "L" else -1
        why, ex = None, None
        for r in rows:
            if (s > 0 and r[3] <= p["stop"]) or (s < 0 and r[2] >= p["stop"]):
                why, ex = "стоп", p["stop"]
                break
            if p.get("tgt") and ((s > 0 and r[2] >= p["tgt"]) or (s < 0 and r[3] <= p["tgt"])):
                why, ex = "цель", p["tgt"]
                break
            if v.get("exit") == "trail":
                p["best"] = max(p["best"], r[4]) if s > 0 else min(p["best"], r[4])
                if s * (p["best"] - p["entry"]) >= p["dist"]:
                    p["stop"] = max(p["stop"], p["best"] - p["atr"]) if s > 0 else min(p["stop"], p["best"] + p["atr"])
        if rows:
            p["seen"] = rows[-1][0]
        if not why and now - p["t"] >= 24 * H:
            why, ex = "24 часа", px.get(p["coin"], p["entry"])
        if why:
            pnl = s * (ex - p["entry"]) * p["qty"] - COST * p["entry"] * p["qty"]
            st["cash"] += pnl
            st["open"].remove(p)
            st["closed"].append({"coin": p["coin"], "side": p["side"], "t": p["t"], "closed_t": now, "entry": p["entry"], "exit": ex,
                                 "why": why, "usd": round(pnl, 2), "r": round(pnl / p["risk_usd"], 2)})
    # entries
    tg = trigger(b1, v.get("conf", "close2"))
    if tg and st.get("last_trig") != b1[-1][0] and not st["open"] and not st["pend"]:
        st["last_trig"] = b1[-1][0]
        side, lvl = tg
        s = 1 if side == "L" else -1
        b4 = F.get("btc4h") or []
        ok = True
        if v.get("regime") == "on" and len(b4) >= 55:
            ok = (ema([r[4] for r in b4], 20) > ema([r[4] for r in b4], 50)) == (s > 0)
        ab = atr(b1[-40:])
        if ok and ab:
            k_atr = (abs(b1[-1][4] - lvl) + 0.5 * ab) / ab
            if v.get("assets") == "btc":
                picks = ["BTC"]
            else:
                bt = betas({c: r[-289:] for c, r in coins.items()}, b1[-289:])
                picks = [c for c, _ in sorted(bt.items(), key=lambda kv: -kv[1])][: (3 if v.get("assets") == "top3" else 5)]
            for c in picks:
                rows = coins.get(c) or []
                a = atr(rows[-40:]) if rows else None
                if not a or c not in px:
                    continue
                e = px[c]
                if v.get("entry") == "pullback":
                    e = px[c] + (0.5 * a if s < 0 else -0.5 * a)
                dist = k_atr * a
                stop = e - s * dist
                tgt = None if v.get("exit") == "trail" else e + s * dist * (2 if v.get("exit") == "2R" else 3)
                eq = st["cash"]
                pos = {"coin": c, "side": side, "t": now, "entry": e, "stop": stop, "tgt": tgt, "dist": dist, "atr": a, "best": e,
                       "qty": eq * RISK / dist, "risk_usd": eq * RISK, "seen": rows[-1][0], "t0": rows[-1][0]}
                (st["pend"] if v.get("entry") == "pullback" else st["open"]).append(pos)
    st["closed"] = st["closed"][-500:]
    st["t"] = now
    return st


def public(st: dict, v: dict, px: dict | None = None) -> dict:
    cl = st.get("closed") or []
    u = sum((1 if p["side"] == "L" else -1) * ((px or {}).get(p["coin"], p["entry"]) - p["entry"]) * p["qty"] for p in st.get("open") or [])
    return {"variant": v, "equity": round(st.get("cash", START) + u, 2), "trades": len(cl),
            "win_pct": round(sum(1 for x in cl if x["usd"] > 0) / len(cl) * 100, 1) if cl else None, "sum_r": round(sum(x["r"] for x in cl), 2),
            "open": st.get("open"), "pend": st.get("pend"), "last_closed": cl[-10:][::-1]}
