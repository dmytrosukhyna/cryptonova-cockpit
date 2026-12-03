"""«Пробой вниз · шорт» (owner 03.12.2026 12:03, backlog 352). PAPER ONLY, owner-only, TEST — never routed to the real account.
Rules = scripts/research/breakdown_short.py (the history check): at a closed 1h bar of BTC / ETH / SOL
  A: close < the lowest low of the previous 24 h;   B: the 4h return ≤ −3 % with BTC open interest up over 4 h and the BTC taker-sell
  share of the last 4 h > 55 %. Signal = A or B → a short at the next price; stop = the signal bar's high + 0.5 ATR(14, 1h); target 2R;
  at most 24 h; risk 1 % of the paper equity ($10,000); one position per coin. Costs 0.10 % round trip."""
from __future__ import annotations

COINS = ("BTC", "ETH", "SOL")
START, RISK, COST = 10_000.0, 0.01, 0.001
H = 3_600_000


def atr(rows, n=14):
    a = None
    for i in range(1, len(rows)):
        tr = max(rows[i][2] - rows[i][3], abs(rows[i][2] - rows[i - 1][4]), abs(rows[i][3] - rows[i - 1][4]))
        a = tr if a is None else a + (tr - a) / n
    return a


def signal(rows, flow: dict) -> str | None:
    """rows = closed 1h [t, o, h, l, c] oldest first (≥ 30); flow = {"oi_up": bool, "sell_share": float|None} (BTC)"""
    if len(rows) < 30:
        return None
    c = rows[-1][4]
    if c < min(r[3] for r in rows[-25:-1]):
        return "A"
    if c / rows[-5][4] - 1 <= -0.03 and flow.get("oi_up") and (flow.get("sell_share") or 0) > 0.55:
        return "B"
    return None


def step(st: dict | None, now: int, candles, flow: dict, last=None) -> dict:
    st = st or {"start": START, "cash": START, "open": [], "closed": [], "last_t": {}}
    for coin in COINS:
        rows = candles(coin) or []
        if len(rows) < 30:
            continue
        px = (last(coin) if last else None) or rows[-1][4]
        for p in [x for x in st["open"] if x["coin"] == coin]:
            new = [r for r in rows if r[0] > p.get("seen", p["t"])]
            why, ex = None, None
            for r in new:
                if r[2] >= p["stop"]:
                    why, ex = "стоп", p["stop"]
                    break
                if r[3] <= p["tgt"]:
                    why, ex = "цель 2R", p["tgt"]
                    break
            if new:
                p["seen"] = new[-1][0]
            if not why and now - p["t"] >= 24 * H:
                why, ex = "24 часа", px
            if why:
                pnl = (p["entry"] - ex) * p["qty"] - COST * p["entry"] * p["qty"]
                st["cash"] += pnl
                st["open"].remove(p)
                st["closed"].append({"coin": coin, "side": "S", "t": p["t"], "closed_t": now, "entry": p["entry"], "exit": ex, "why": why,
                                     "usd": round(pnl, 2), "r": round(pnl / p["risk_usd"], 2), "rule": p["rule"]})
        if rows[-1][0] == st["last_t"].get(coin):
            continue
        st["last_t"][coin] = rows[-1][0]
        if any(x["coin"] == coin for x in st["open"]):
            continue
        sg = signal(rows, flow)
        a = atr(rows[-40:])
        if not sg or not a:
            continue
        stop = rows[-1][2] + 0.5 * a
        risk = stop - px
        if risk <= 0:
            continue
        eq = st["cash"]
        qty = eq * RISK / risk
        st["open"].append({"coin": coin, "t": now, "entry": px, "stop": stop, "tgt": px - 2 * risk, "qty": qty, "risk_usd": eq * RISK,
                           "rule": sg, "seen": rows[-1][0]})
    st["closed"] = st["closed"][-500:]
    st["t"] = now
    return st


def public(st: dict, marks: dict | None = None) -> dict:
    cl = st.get("closed") or []
    wins = sum(1 for x in cl if x["usd"] > 0)
    u = sum((p["entry"] - (marks or {}).get(p["coin"], p["entry"])) * p["qty"] for p in st.get("open") or [])
    return {"name": "Пробой вниз · шорт (тест)", "t": st.get("t"), "start": st.get("start"), "cash": round(st.get("cash", START), 2),
            "equity": round(st.get("cash", START) + u, 2), "trades": len(cl), "win_pct": round(wins / len(cl) * 100, 1) if cl else None,
            "sum_r": round(sum(x["r"] for x in cl), 2), "open": st.get("open"), "last_closed": cl[-15:][::-1],
            "label_ru": "наблюдение — не доказано"}
