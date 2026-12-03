"""«Ситуация сейчас» (owner 03.12.2026 12:36). PAPER ONLY, owner-only, TEST — never routed to the real account.
An adaptive stance (long / short / flat) for BTC and the high-beta alts from live inputs, every 15 minutes:
  trend      BTC 1h close vs its EMA20 (±0.5) + BTC 4h EMA20 vs EMA50 (±0.5);
  breadth    the share of the coins up > 2 % over 4 h minus the share down > 2 %;
  derivs     BTC open interest over 4 h with the price: OI up → the price move's sign (a move with new money), OI down → half of it;
             funding > 0.05 %/8h → −0.3, < −0.03 % → +0.3 (crowding); long/short account ratio > 2 → −0.3, < 0.7 → +0.3;
  analyst    the market-direction analyst's 24h lean (web/market_view.json): лонг +1, шорт −1, else 0;
  sentiment  FNG change over a day ≥ +10 → +0.5, ≤ −10 → −0.5; FNG < 15 → +0.3, > 85 → −0.3.
  news       a critical news shock (cnq/agents/news_shock.py): confirmed by price ±1, not yet confirmed ±0.6, else 0 (from 03.12).
  (Liquidation bursts have no reliable public history here — not used.)
stance = Σ w·score / Σ w → > +0.3 long, < −0.3 short, else flat. Weights start equal; every 7 days each weight becomes the
correlation of that input's score with the BTC return over the next 4 h in the last 30 days (≤ 0 → 0; all 0 → equal) — logged.
Trades: on a confirmed BTC break of its 24h low / high (a second 1h close beyond) in the stance's direction → BTC + the 4 alts with
the highest 12-day beta; stop = the BTC level ± 0.5 ATR mapped to each coin by its ATR; exit when the stance stops agreeing or at
the stop; 1 % risk per position (paper $10,000), ≤ 5 positions."""
from __future__ import annotations

import math

INPUTS = ("trend", "breadth", "derivs", "analyst", "sentiment", "news", "criteria")
START, RISK, COST, MAXPOS = 10_000.0, 0.01, 0.001, 5
H = 3_600_000


def ema(xs, n):
    e = None
    for x in xs:
        e = x if e is None else e + (x - e) * 2 / (n + 1)
    return e


def atr(rows, n=14):
    a = None
    for i in range(1, len(rows)):
        tr = max(rows[i][2] - rows[i][3], abs(rows[i][2] - rows[i - 1][4]), abs(rows[i][3] - rows[i - 1][4]))
        a = tr if a is None else a + (tr - a) / n
    return a


def scores(F: dict) -> dict:
    """F: {"btc1h": rows, "btc4h": rows, "coins1h": {coin: rows}, "oi_chg4h", "fund", "lsr", "lean", "fng", "fng_d"}"""
    s = {}
    b1, b4 = F.get("btc1h") or [], F.get("btc4h") or []
    if len(b1) >= 25 and len(b4) >= 55:
        s["trend"] = (0.5 if b1[-1][4] > ema([r[4] for r in b1], 20) else -0.5) + (0.5 if ema([r[4] for r in b4], 20) > ema([r[4] for r in b4], 50) else -0.5)
    mv = [rows[-1][4] / rows[-5][4] - 1 for rows in (F.get("coins1h") or {}).values() if len(rows) >= 5]
    if len(mv) >= 8:
        s["breadth"] = (sum(1 for x in mv if x > 0.02) - sum(1 for x in mv if x < -0.02)) / len(mv)
    if len(b1) >= 5 and F.get("oi_chg4h") is not None:
        r4 = b1[-1][4] / b1[-5][4] - 1
        d = (1 if r4 > 0 else -1) * (1.0 if F["oi_chg4h"] > 0 else 0.5) if abs(r4) > 0.005 else 0.0
        fu, ls = F.get("fund"), F.get("lsr")
        d += (-0.3 if fu is not None and fu > 0.0005 else 0.3 if fu is not None and fu < -0.0003 else 0.0)
        d += (-0.3 if ls is not None and ls > 2 else 0.3 if ls is not None and ls < 0.7 else 0.0)
        s["derivs"] = max(-1.0, min(1.0, d))
    if F.get("lean") is not None:
        s["analyst"] = {"лонг": 1.0, "шорт": -1.0}.get(str(F["lean"]), 0.0)
    if F.get("fng") is not None:
        d = 0.5 if (F.get("fng_d") or 0) >= 10 else -0.5 if (F.get("fng_d") or 0) <= -10 else 0.0
        d += 0.3 if F["fng"] < 15 else -0.3 if F["fng"] > 85 else 0.0
        s["sentiment"] = d
    if F.get("news") is not None:          # 03.12: the news-shock input (cnq/agents/news_shock.news_score)
        s["news"] = float(F["news"])
    if F.get("criteria") is not None:      # 03.12 17:21: the criteria board's score (cnq/agents/criteria_scorer), clipped to ±1
        s["criteria"] = max(-1.0, min(1.0, float(F["criteria"])))
    return s


def stance(sc: dict, w: dict) -> tuple:
    num = sum(w.get(k, 1.0) * v for k, v in sc.items())
    den = sum(w.get(k, 1.0) for k in sc) or 1.0
    x = num / den
    return ("long" if x > 0.3 else "short" if x < -0.3 else "flat"), round(x, 3)


def confirmed_break(b1) -> tuple | None:
    """(side, level) when the last two closed 1h bars both closed beyond the 24h low / high known before the first of them"""
    if len(b1) < 27:
        return None
    lo, hi = min(r[3] for r in b1[-26:-2]), max(r[2] for r in b1[-26:-2])
    if b1[-2][4] < lo and b1[-1][4] < lo:
        return "short", lo
    if b1[-2][4] > hi and b1[-1][4] > hi:
        return "long", hi
    return None


def betas(coins1h: dict, btc1h) -> dict:
    rb = [btc1h[i][4] / btc1h[i - 1][4] - 1 for i in range(1, len(btc1h))]
    out = {}
    for c, rows in coins1h.items():
        if c == "BTC" or len(rows) != len(btc1h):
            continue
        rc = [rows[i][4] / rows[i - 1][4] - 1 for i in range(1, len(rows))]
        mb, mc = sum(rb) / len(rb), sum(rc) / len(rc)
        vb = sum((x - mb) ** 2 for x in rb)
        if vb > 0:
            out[c] = sum((x - mb) * (y - mc) for x, y in zip(rb, rc)) / vb
    return out


def reweight(hist: list, now: int) -> dict | None:
    """hist = [[t, scores, btc_px]] every 15 min → the weights from the last 30 days' 4h-forward correlations"""
    rows = [h for h in hist if h[0] >= now - 30 * 24 * H]
    px = {h[0]: h[2] for h in rows}
    ts = sorted(px)
    w = {}
    for k in INPUTS:
        xs, ys = [], []
        for t, sc, p in rows:
            f = next((px[u] for u in ts if u >= t + 4 * H), None)
            if f and k in sc and p:
                xs.append(sc[k])
                ys.append(f / p - 1)
        if len(xs) >= 50:
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            vx, vy = sum((x - mx) ** 2 for x in xs), sum((y - my) ** 2 for y in ys)
            w[k] = max(0.0, sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(vx * vy)) if vx and vy else 0.0
    if not w or not any(w.values()):
        return None
    tot = sum(w.values())
    return {k: round(v / tot * len(INPUTS), 3) for k, v in w.items()}


def step(st: dict | None, now: int, F: dict) -> dict:
    st = st or {"start": START, "cash": START, "open": [], "closed": [], "w": {k: 1.0 for k in INPUTS}, "w_log": [], "hist": []}
    sc = scores(F)
    side, x = stance(sc, st["w"])
    b1 = F.get("btc1h") or []
    st["hist"] = (st["hist"] + [[now, sc, b1[-1][4] if b1 else None]])[-3000:]
    if now - int(st.get("w_t") or 0) >= 7 * 24 * H and len(st["hist"]) > 200:
        nw = reweight(st["hist"], now)
        st["w_t"] = now
        if nw:
            st["w"] = nw
        st["w_log"] = (st["w_log"] + [{"t": now, "w": st["w"]}])[-52:]
    px = {c: rows[-1][4] for c, rows in (F.get("coins1h") or {}).items() if rows}
    # exits: the stop, or the stance no longer agrees
    for p in list(st["open"]):
        rows = (F.get("coins1h") or {}).get(p["coin"]) or []
        last = px.get(p["coin"])
        if last is None:
            continue
        s = 1 if p["side"] == "long" else -1
        hit = any((s > 0 and r[3] <= p["stop"]) or (s < 0 and r[2] >= p["stop"]) for r in rows if r[0] > p.get("seen", p["t"]))
        if rows:
            p["seen"] = rows[-1][0]
        why = "стоп" if hit else ("ситуация сменилась" if side != p["side"] else None)
        if why:
            ex = p["stop"] if hit else last
            pnl = s * (ex - p["entry"]) * p["qty"] - COST * p["entry"] * p["qty"]
            st["cash"] += pnl
            st["open"].remove(p)
            st["closed"].append({"coin": p["coin"], "side": p["side"], "t": p["t"], "closed_t": now, "entry": p["entry"], "exit": ex,
                                 "why": why, "usd": round(pnl, 2), "r": round(pnl / p["risk_usd"], 2)})
    # entries: a confirmed BTC break in the stance's direction
    br = confirmed_break(b1)
    if br and br[0] == side and side != "flat" and st.get("last_break") != b1[-1][0] and not st["open"]:
        st["last_break"] = b1[-1][0]
        lvl = br[1]
        ab = atr(b1[-40:])
        bt = betas({c: r[-289:] for c, r in (F.get("coins1h") or {}).items()}, b1[-289:])
        picks = ["BTC"] + [c for c, _ in sorted(bt.items(), key=lambda kv: -kv[1])[:MAXPOS - 1]]
        s = 1 if side == "long" else -1
        k_atr = (abs(b1[-1][4] - lvl) + 0.5 * ab) / ab if ab else None
        for c in picks:
            rows = (F.get("coins1h") or {}).get(c) or (b1 if c == "BTC" else [])
            a = atr(rows[-40:]) if rows else None
            if not (k_atr and a and c in px):
                continue
            e = px[c]
            stop = e - s * k_atr * a
            risk = abs(e - stop)
            eq = st["cash"]
            st["open"].append({"coin": c, "side": side, "t": now, "entry": e, "stop": stop, "qty": eq * RISK / risk, "risk_usd": eq * RISK,
                               "seen": rows[-1][0] if rows else now})
    st["last"] = {"t": now, "scores": sc, "stance": side, "x": x}
    st["closed"] = st["closed"][-500:]
    return st


def public(st: dict, px: dict | None = None) -> dict:
    cl = st.get("closed") or []
    u = sum((1 if p["side"] == "long" else -1) * ((px or {}).get(p["coin"], p["entry"]) - p["entry"]) * p["qty"] for p in st.get("open") or [])
    return {"name": "Ситуация сейчас (тест)", "label_ru": "наблюдение — не доказано", "last": st.get("last"), "weights": st.get("w"),
            "weights_log": (st.get("w_log") or [])[-8:], "equity": round(st.get("cash", START) + u, 2), "trades": len(cl),
            "win_pct": round(sum(1 for x in cl if x["usd"] > 0) / len(cl) * 100, 1) if cl else None, "open": st.get("open"),
            "last_closed": cl[-10:][::-1], "replay": st.get("replay"),
            "not_used_ru": "всплески ликвидаций — нет надёжной публичной истории, не используются"}
