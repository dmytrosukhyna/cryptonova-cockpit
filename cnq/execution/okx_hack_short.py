"""«Взлом → шорт по монете» on the REAL account — PREPARED, OFF (owner 03.12.2026 17:15: «prepare a REAL version behind a key»).
Acts ONLY while config/owner_overrides.json «hack_short_1203».armed is true (the owner's yes). Runs inside the futures pass
(okx_futures.step), apart from the whale copies. Source: the news-shock unit's state (CNQ_NEWS_SHOCK or
/opt/cnq/run/data/news_shock/state.json): a hack / security shock of severity ≥ min_severity seen ≤ max_age_min ago, not traded yet →
cnq/agents/hack_entities → ≤ max_coins coins with an OKX USDT swap → a SHORT on each: IOC, isolated, leverage ≤ lev_max, the event's
risk (risk_pct_event × the futures budget) split equally, an exchange stop at +stop attached, and an OKX trailing stop
(move_order_stop, callbackRatio = trail, active after a trail_activate gain). ≤ max_events_day events a UTC day. Parameters:
config/hack_short.json «real»."""
from __future__ import annotations

import json
import os
import time

KEY = "hack_short_1203"
SLIP = 0.004


def armed(ov: dict | None) -> dict | None:
    k = (ov or {}).get(KEY)
    return k if isinstance(k, dict) and k.get("armed") else None


def params() -> dict:
    p = {"risk_pct_event": 0.005, "max_events_day": 2, "max_coins": 4, "lev_max": 3, "stop": 0.12, "trail": 0.05, "trail_activate": 0.03,
         "max_age_min": 30, "min_severity": 4}
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "hack_short.json"), encoding="utf-8") as f:
            p.update((json.load(f) or {}).get("real") or {})
    except (OSError, ValueError):
        pass
    return p


def shocks(env=None) -> list:
    e = os.environ if env is None else env
    try:
        with open(e.get("CNQ_NEWS_SHOCK") or "/opt/cnq/run/data/news_shock/state.json", encoding="utf-8") as f:
            return (json.load(f) or {}).get("shocks") or []
    except (OSError, ValueError):
        return []


def step(ctx, FU, ap, st: dict, ov: dict, bud: float, now: int, sleep, log, env=None, protos: dict | None = None) -> dict | None:
    k = armed(ov)
    if not k:
        return None
    from ..agents import hack_entities as E
    P = params()
    hs = st.setdefault("hack_short", {"done": [], "days": {}})
    day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
    out = {"opened": []}
    for s in shocks(env):
        if s.get("category") not in ("hack", "security") or int(s.get("severity") or 0) < int(P["min_severity"]):
            continue
        if now - int(s.get("seen_t") or 0) > float(P["max_age_min"]) * 60_000 or s.get("id") in hs["done"]:
            continue
        if hs["days"].get(day, 0) >= int(P["max_events_day"]):
            log({"ev": "hack_short_skip", "id": s.get("id"), "why": "дневной предел событий"})
            hs["done"].append(s.get("id"))
            continue
        roles = set(P.get("roles") or ["protocol", "exchange", "ticker"])      # the calibration: only the NAMED token pays
        ents = [c for c, r in E.extract(f"{s.get('title') or ''} {s.get('summary') or ''}", protos or {}) if r in roles
                and ctx.inst(f"{c}-USDT-SWAP")][:int(P["max_coins"])]
        hs["done"].append(s.get("id"))
        if not ents:
            continue
        hs["days"][day] = hs["days"].get(day, 0) + 1
        risk_each = float(P["risk_pct_event"]) * bud / len(ents)
        for n, coin in enumerate(ents):
            inst_id = f"{coin}-USDT-SWAP"
            try:
                inst = ctx.inst(inst_id)
                tk = ctx.ticker(inst_id) or {}
                bid = float(tk.get("bidPx") or tk.get("last") or 0)
                if not bid:
                    continue
                tick = float(inst["tickSz"])
                worst = ap.floor_to(bid * (1 - SLIP), tick)
                stop = FU._round_px(worst * (1 + float(P["stop"])), tick, False)
                lev = max(1, min(int(P["lev_max"]), int(float(inst.get("lever") or 3))))
                coins = risk_each / (stop - worst)
                avail = ctx.avail_usdt()
                coins = min(coins, avail * 0.9 * lev / worst)
                sz = ap.floor_to(coins / float(inst["ctVal"]), float(inst["lotSz"]))
                if sz < float(inst["minSz"]):
                    continue
                FU.set_leverage(ctx, inst_id, lev, False)
                f = FU.fill(ctx, FU.entry_body(ctx, inst_id, inst, False, {"sz": ap.fmt(sz, inst["lotSz"]), "stop": stop}, SLIP,
                                               FU._cid("cnqhk", now, 700 + n), FU._cid("cnqhs", now, 700 + n), bid, bid), sleep)
                rec = {"coin": coin, "event": s.get("id"), "filled": f["filled"], "avg_px": f["avg_px"], "stop": stop, "lev": lev, "ordId": f["ordId"]}
                if f["filled"] and f["avg_px"]:
                    try:                                   # the trailing take-profit on OKX
                        body = {"instId": inst_id, "tdMode": "isolated", "side": "buy", "ordType": "move_order_stop", "sz": ap.fmt(f["filled"], inst["lotSz"]),
                                "callbackRatio": str(P["trail"]), "activePx": ap.fmt(f["avg_px"] * (1 - float(P["trail_activate"])), inst["tickSz"])}
                        if ctx.net:
                            body["reduceOnly"] = True
                        else:
                            body["posSide"] = "short"
                        ctx.post("/api/v5/trade/order-algo", body)
                        rec["trail"] = True
                    except Exception as e:  # noqa: BLE001
                        rec["trail_error"] = str(e)[:160]
                out["opened"].append(rec)
                log({"ev": "hack_short", **rec})
            except Exception as e:  # noqa: BLE001
                log({"ev": "hack_short_error", "coin": coin, "error": str(e)[:200]})
    hs["done"] = hs["done"][-500:]
    return out
