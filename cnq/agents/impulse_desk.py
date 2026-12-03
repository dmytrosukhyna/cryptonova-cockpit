"""«Импульс BTC → рынок» (owner 03.12.2026 14:07). PAPER ONLY, owner-only, TEST — never routed to the real account.
A sharp BTC move (x % within w minutes, or z = move / (σ1m·√w) ≥ z) → the same side at once on BTC, ETH, SOL or the top-5-beta alts
(entering after the BTC trigger to use the lag). Variants come from scripts/research/impulse_study.py (config/impulse_desks.json:
the best 3 that pass, or the top 3 labelled «не доказано»). Stop: the move's origin (the coin's close w minutes ago) or k × ATR
(ATR = σ1m·√15·price, σ over the bars at hand); exit: fixed 15m / 1h / 4h, 2R (max 4h) or a 1R trail (max 4h). 1 % risk a trade,
costs as in the study (taker 0.05% + slippage 0.05% a side, alts 0.10%). One trigger per variant and direction per 60 min.
Bars: {coin: [(t_ms, o, h, l, c)]} 1m, oldest first, closed bars only."""
from __future__ import annotations

import math

START, RISK = 10_000.0, 0.01
FEE, SLIP, SLIP_ALT = 0.0005, 0.0005, 0.0010
MIN = 60_000
HMAX = {"15m": 15, "1h": 60, "4h": 240, "2R": 240, "trail": 240}


def sigma(closes: list) -> float | None:
    r = [math.log(b / a) for a, b in zip(closes, closes[1:]) if a and b]
    if len(r) < 30:
        return None
    m = sum(r) / len(r)
    return math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1))


def fired(btc: list, v: dict) -> list[str]:
    """the directions («dn» / «up») whose trigger the LAST closed BTC bar crosses for the first time"""
    w = int(v["w"])
    if len(btc) < w + 2:
        return []
    c = [r[4] for r in btc]
    sg = sigma(c[:-1][-240:]) if v["kind"] == "z" else None
    out = []
    for d, s in (("dn", -1), ("up", 1)):
        if v.get("dir", "both") not in ("both", d):
            continue

        def hit(i):
            mv = c[i] / c[i - w] - 1
            return (s * mv / (sg * math.sqrt(w)) >= float(v["x"])) if v["kind"] == "z" else (s * mv * 100 >= float(v["x"]))
        if v["kind"] == "z" and not sg:
            continue
        if hit(len(c) - 1) and not hit(len(c) - 2):
            out.append(d)
    return out


def step(st: dict | None, now: int, v: dict, bars: dict, top5: list) -> dict:
    st = st or {"start": START, "cash": START, "open": [], "closed": [], "last": {}}
    cost_of = lambda coin: 2 * FEE + 2 * (SLIP if coin == "BTC" else SLIP_ALT)
    # exits on the bars since each position was last seen
    for p in list(st["open"]):
        rows = [r for r in bars.get(p["coin"]) or [] if r[0] > p["seen"]]
        s = 1 if p["side"] == "L" else -1
        why, ex = None, None
        for r in rows:
            p["n"] = p.get("n", 0) + 1
            if (s > 0 and r[3] <= p["stop"]) or (s < 0 and r[2] >= p["stop"]):
                why, ex = "стоп", p["stop"]
                break
            if p.get("tgt") and ((s > 0 and r[2] >= p["tgt"]) or (s < 0 and r[3] <= p["tgt"])):
                why, ex = "цель 2R", p["tgt"]
                break
            if v["exit"] == "trail":
                best = max(p["best"], r[2]) if s > 0 else min(p["best"], r[3])
                p["best"] = best
                if abs(best - p["entry"]) > 0:
                    p["stop"] = max(p["stop"], best - p["risk"]) if s > 0 else min(p["stop"], best + p["risk"])
            if p["n"] >= HMAX[v["exit"]]:
                why, ex = "время", r[4]
                break
            p["seen"] = r[0]
        if why:
            pnl = p["qty"] * (ex - p["entry"]) * s - p["qty"] * p["entry"] * cost_of(p["coin"])
            st["cash"] += pnl
            st["open"].remove(p)
            st["closed"].append({**p, "exit": ex, "why": why, "t_exit": now, "pnl": round(pnl, 2), "r": round(pnl / p["risk_usd"], 2)})
    # entries
    btc = bars.get("BTC") or []
    for d in fired(btc, v):
        k = d
        if now - int(st["last"].get(k) or 0) < 60 * MIN:
            continue
        st["last"][k] = now
        coins = {"BTC": ["BTC"], "ETH": ["ETH"], "SOL": ["SOL"], "top5": top5}[v["inst"]]
        side = "S" if d == "dn" else "L"
        s = -1 if side == "S" else 1
        for coin in coins:
            rows = bars.get(coin) or []
            if len(rows) < int(v["w"]) + 2 or any(p["coin"] == coin for p in st["open"]):
                continue
            e = rows[-1][4]
            if v["stop"] == "origin":
                risk = abs(e - rows[-1 - int(v["w"])][4])
            else:
                sg = sigma([r[4] for r in rows][-241:])
                risk = (sg or 0) * math.sqrt(15) * e * (1 if v["stop"] == "atr1" else 2)
            if not risk or risk <= 0:
                continue
            eq = st["cash"]
            risk_usd = eq * RISK
            qty = risk_usd / risk
            st["open"].append({"coin": coin, "side": side, "t": now, "entry": e, "stop": e - s * risk, "risk": risk, "best": e,
                               "tgt": e + s * 2 * risk if v["exit"] == "2R" else None, "qty": qty, "risk_usd": risk_usd,
                               "seen": rows[-1][0], "n": 0, "trigger": d})
    st["closed"] = st["closed"][-300:]
    return st


def summary(st: dict, v: dict, marks: dict | None = None) -> dict:
    cl = st.get("closed") or []
    upnl = 0.0
    for p in st.get("open") or []:
        m = (marks or {}).get(p["coin"])
        if m:
            upnl += p["qty"] * (m - p["entry"]) * (1 if p["side"] == "L" else -1)
    return {"variant": v, "label": v.get("label"), "equity": round(st["cash"] + upnl, 2), "trades": len(cl),
            "win_pct": round(100 * sum(1 for x in cl if x["pnl"] > 0) / len(cl)) if cl else None, "sum_r": round(sum(x["r"] for x in cl), 2),
            "open": [{k: p[k] for k in ("coin", "side", "entry", "stop", "t")} for p in st.get("open") or []], "last": cl[-10:]}


def replay(bars: dict, variants: list, top5: list, t_from: int) -> dict:
    """minute-by-minute replay over the given 1m bars (for today's check): → {variant id: summary + entries}"""
    out = {}
    times = [r[0] for r in bars.get("BTC") or [] if r[0] >= t_from]
    for v in variants:
        st = None
        for t in times:
            cut = {c: [r for r in rows if r[0] <= t][-300:] for c, rows in bars.items()}
            st = step(st, t + MIN, v, cut, top5)
        out[v["id"]] = {**summary(st or {"cash": START, "closed": [], "open": []}, v, {c: rows[-1][4] for c, rows in bars.items() if rows}),
                        "entries": [(p["coin"], p["side"], p["t"], round(p["entry"], 4), p.get("why"), p.get("r")) for p in (st or {}).get("closed", []) + (st or {}).get("open", [])]}
    return out
