"""The «за / против» board (owner 03.12.2026 17:21): every live criterion of config/criteria.json evaluated on what the server has —
the velocity watchdog, the pattern flags, the news-shock unit (shocks, key-account voices) and web/factors.json — for BTC.
Board: the active criteria with their side (+1 bull / −1 bear) and weight; score = Σ side × weight; confidence = |score| / Σ weight of
the active ones (0 when none); lean bull / bear / neutral (|score| < 0.3); the 3 strongest drivers. Weight-0 criteria are shown, never
counted. Pure function: evaluate(inputs) → board."""
from __future__ import annotations

import json
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
H = 3_600_000


def library() -> dict:
    with open(os.path.join(ROOT, "config", "criteria.json"), encoding="utf-8") as f:
        return json.load(f)


def _piv(rows: list, high: bool, k: int = 2) -> list:
    out = []
    for i in range(k, len(rows) - k):
        v = rows[i][2] if high else rows[i][3]
        w = [r[2] if high else r[3] for r in rows[i - k:i + k + 1]]
        if v == (max(w) if high else min(w)):
            out.append((rows[i][0], v))
    return out


def _one(c: dict, I: dict, now: int, coin: str = "BTC"):
    """→ (active, side, note) for one criterion"""
    r = c.get("rule") or {}
    k = r.get("kind")
    if k == "news":
        for s in reversed(I.get("shocks") or []):
            if s.get("category") in r["cats"] and int(s.get("severity") or 0) >= r["min_sev"] and now - int(s.get("seen_t") or 0) <= 24 * H:
                conf = bool(s.get("confirmed"))
                age = max(0.0, 1 - (now - int(s.get("seen_t") or 0)) / (24 * H))        # fades over its 24 h horizon
                return True, -1 if s.get("direction") != "bull" else 1, (("подтверждено ценой: " if conf else "без подтверждения: ") + str(s.get("title_ru") or s.get("title"))[:80]), (1.0 if conf else 0.5) * age
        return False, 0, None, 1.0
    if k == "voice":
        for s in reversed(I.get("voice_shocks") or []):
            if s.get("tone") == r["tone"] and now - int(s.get("seen_t") or 0) <= 6 * H:
                conf = bool(s.get("confirmed"))
                return True, 1 if r["tone"] == "reassurance" else -1, f"{s.get('voice_name')}: {'подтверждено' if conf else 'ждём подтверждения'}", (1.0 if conf else 0.4)
        return False, 0, None, 1.0
    if k == "velocity":
        # 03.12 (coordinator): a speed hit decays to 0 over its horizon (T1 2 h, T2 6 h) and a later hit the other way cancels it
        hits = I.get("vel_hits") or []
        span = (2 if r["tier"] == "T1" else 6) * H
        for h in reversed(hits):
            t, tier, d = int(h[0] or 0), h[1], h[2]
            if tier == r["tier"] and d == r["dir"] and now - t <= span:
                if any(int(x[0] or 0) > t and x[2] != d for x in hits):
                    return False, 0, None, 1.0
                return True, -1 if d == "down" else 1, f"{tier} {d}, {round((now - t) / 60_000)} мин назад", max(0.0, 1 - (now - t) / span)
        return False, 0, None, 1.0
    if k == "structure":
        # 03.12: the 4h structure — the last two pivot lows / highs and the last close (a higher low + a close above the last
        # pivot high = bull; a lower high + a close below the last pivot low = bear; a higher low alone = half bull, a lower high alone = half bear)
        tf = r.get("tf") or "4h"
        rows = (I.get("bars1h" if tf == "1h" else "bars4h") or {}).get(coin) or []
        if len(rows) < 12:
            return False, 0, None, 1.0
        kk = 3 if tf == "1h" else 2
        lo, hi = _piv(rows, False, kk), _piv(rows, True, kk)
        c = rows[-1][4]
        hl = len(lo) >= 2 and lo[-1][1] > lo[-2][1]
        lh = len(hi) >= 2 and hi[-1][1] < hi[-2][1]
        if hl and hi and c > hi[-1][1]:
            return True, 1, f"минимум выше прежнего {lo[-1][1]:.0f} > {lo[-2][1]:.0f}, закрытие {c:.0f} выше пика {hi[-1][1]:.0f}", 1.0
        if lh and lo and c < lo[-1][1]:
            return True, -1, f"пик ниже прежнего {hi[-1][1]:.0f} < {hi[-2][1]:.0f}, закрытие {c:.0f} ниже минимума {lo[-1][1]:.0f}", 1.0
        if hl and not lh:
            return True, 1, f"минимум выше прежнего {lo[-1][1]:.0f} > {lo[-2][1]:.0f}", 0.5
        if lh and not hl:
            return True, -1, f"пик ниже прежнего {hi[-1][1]:.0f} < {hi[-2][1]:.0f}", 0.5
        return False, 0, None, 1.0
    if k == "pattern":
        for p in I.get("patterns") or []:
            if p.get("coin") == coin and p.get("kind") in r["kinds"] and p.get("status") in ("forming", "near", "broken_down", "broken_up"):
                side = -1 if (p["kind"] != "ascending_triangle" or p["status"] == "broken_down") else 1
                if p["status"] == "broken_up" and p["kind"] == "descending_triangle":
                    side = 1
                mult = 1.0 if p["status"].startswith("broken") else 0.6
                return True, side, f"{p['tf']} {p['status']} уровень {p.get('level')}", mult
        return False, 0, None, 1.0
    if k in ("factor", "factor_lean"):
        F = (I.get("factors") or {}).get("factors") or {}
        if k == "factor" and r.get("rule") == "near_rp":
            rp = (F.get("onchain") or {}).get("btc_realized_price")
            px = I.get("btc")
            if rp and px and px <= rp * 1.05:
                return True, 1, f"BTC {px} у реализованной цены {rp}", 1.0
            return False, 0, None, 1.0
        x = F.get(r.get("key")) or {}
        ln = x.get(r.get("lean_key") or "lean")
        if ln in ("bull", "bear"):
            return True, 1 if ln == "bull" else -1, f"{r.get('key')}: {ln}", 1.0
        return False, 0, None, 1.0
    return False, 0, None, 1.0


def evaluate(I: dict, now: int, lib: dict | None = None, coin: str = "BTC") -> dict:
    """the board for `coin` (BTC / ETH / SOL): patterns are the coin's own; news, speed, flows, sentiment are market-wide;
    for ETH the ETH/BTC trend counts as its own criterion"""
    lib = lib or library()
    rows = []
    crit = list(lib.get("criteria") or [])
    if coin == "ETH":
        crit.append({"id": "eth_btc_trend", "name_ru": "ETH/BTC за неделю", "category": "flows", "status": "untested", "weight": 0.3,
                     "rule": {"kind": "factor_lean", "key": "eth_btc"}})
    for c in crit:
        if coin == "ETH" and c["id"] == "dominance_alts_hold":
            continue
        try:
            act, side, note, mult = _one(c, I, now, coin)
        except Exception as e:  # noqa: BLE001
            act, side, note, mult = False, 0, f"ошибка: {type(e).__name__}", 1.0
        w = float(c.get("weight") or 0) * mult
        rows.append({"id": c["id"], "name": c["name_ru"], "category": c["category"], "status": c["status"], "active": act, "side": side,
                     "weight": round(w, 2), "note": note})
    act = [r for r in rows if r["active"] and r["weight"] > 0]
    score = sum(r["side"] * r["weight"] for r in act)
    tw = sum(r["weight"] for r in act)
    conf = abs(score) / tw if tw else 0.0
    lean = "bull" if score >= 0.3 else "bear" if score <= -0.3 else "neutral"
    top = sorted(act, key=lambda r: -r["weight"])[:3]
    return {"t": now, "coin": coin, "score": round(score, 2), "confidence": round(conf, 2), "lean": lean,
            "pro": [r for r in act if r["side"] > 0], "contra": [r for r in act if r["side"] < 0],
            "drivers": [{"name": r["name"] + (f" ({r['note']})" if r["category"] == "TA" and r.get("note") else ""),
                         "side": "за рост" if r["side"] > 0 else "за падение", "weight": r["weight"], "note": r["note"]} for r in top],
            "inactive": [r["id"] for r in rows if not r["active"]], "n_criteria": len(rows)}


def short_ru(b: dict) -> str:
    s = {"bull": "за рост", "bear": "за падение", "neutral": "нейтрально"}[b["lean"]]
    return (f"Критерии {b.get('coin', 'BTC')}: {s} (счёт {b['score']:+.2f}, уверенность {b['confidence']:.0%}); главные: " +
            "; ".join(f"{d['name']} ({d['side']})" for d in b["drivers"])) if b["drivers"] else f"Критерии {b.get('coin', 'BTC')}: активных нет"
