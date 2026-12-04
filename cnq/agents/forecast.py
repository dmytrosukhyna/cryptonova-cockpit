"""The daily «прогноз» for the lead manager (owner 03.12.2026 16:48 / 17:21): lean and confidence (the criteria board), the key levels
(24 h range, the pattern levels and targets, the realized price), the 3 strongest causal drivers now with their direction, and the
invalidation level — the 4h close that would flip the view. Built from what the server already has; no new data. Owner-only."""
from __future__ import annotations

VERSION = "2026-12-03f"          # a new version posts one «пересчёт» block to the lead manager's inbox


def _n(x) -> str:
    return f"{float(x):,.0f}".replace(",", " ") if x else "—"


def build(board: dict, now: int, btc: float | None, levels: dict | None, patterns: list | None, factors: dict | None,
          others: dict | None = None, bars4h: list | None = None, bars1h: list | None = None) -> dict:
    lv = levels or {}
    sup, res = [], []
    # 03.12 (coordinator): the nearest STRUCTURAL levels first — the 4h pivot highs / lows (2 bars each side, the last 10 days);
    # the 24 h range only when no pivot is on that side
    rows = bars4h or []
    for i in range(2, len(rows) - 2):
        if rows[i][2] == max(r[2] for r in rows[i - 2:i + 3]):
            res.append(("пик 4ч", float(rows[i][2])))
        if rows[i][3] == min(r[3] for r in rows[i - 2:i + 3]):
            sup.append(("минимум 4ч", float(rows[i][3])))
    r1 = bars1h or []
    for i in range(3, len(r1) - 3):                    # the nearer structure: 1h pivots (3 bars each side)
        if r1[i][2] == max(r[2] for r in r1[i - 3:i + 4]):
            res.append(("пик 1ч", float(r1[i][2])))
        if r1[i][3] == min(r[3] for r in r1[i - 3:i + 4]):
            sup.append(("минимум 1ч", float(r1[i][3])))
    px_ = float(btc or 0)
    if len(r1) >= 12:                                 # the swing extremes of the last 12 h (a fresh top / bottom is not a pivot yet)
        hi12, lo12 = max(r[2] for r in r1[-12:]), min(r[3] for r in r1[-12:])
        if not px_ or hi12 > px_ * 1.002:
            res.append(("максимум 12 ч", float(hi12)))
        if not px_ or lo12 < px_ * 0.998:
            sup.append(("минимум 12 ч", float(lo12)))
    near_ = lambda v: not px_ or abs(v / px_ - 1) <= 0.10        # noqa: E731
    # the 24 h range as the fallback when no level on that side survives the ±10 % filter (03.12 19:00: the 4h pivots above were all
    # > +10 % and the 1h fetch failed → «нет сопротивлений» although the 24 h high was right there)
    if lv.get("low") and not [v for _, v in sup if (not px_ or v < px_) and near_(v)]:
        sup.append(("минимум 24 ч", float(lv["low"])))
    if lv.get("high") and not [v for _, v in res if (not px_ or v > px_) and near_(v)]:
        res.append(("максимум 24 ч", float(lv["high"])))
    for p in patterns or []:
        if p.get("coin") != "BTC":
            continue
        if p["kind"] in ("descending_triangle", "weakening_support"):
            (sup if not str(p["status"]).startswith("broken_down") else res).append((f"{p['tf']} поддержка фигуры", float(p["level"])))
            if p.get("line_now"):
                res.append((f"{p['tf']} линия максимумов", float(p["line_now"])))
            if str(p["status"]) == "broken_down":
                sup.append((f"{p['tf']} цель фигуры", float(p["target"])))
        elif p["kind"] == "ascending_triangle":
            res.append((f"{p['tf']} сопротивление фигуры", float(p["level"])))
    rp = (((factors or {}).get("factors") or {}).get("onchain") or {}).get("btc_realized_price")
    if rp:
        sup.append(("реализованная цена", float(rp)))
    px = float(btc or 0)
    near = lambda v: not px or abs(v / px - 1) <= 0.10          # noqa: E731 — 03.12: only levels within ±10 % of the price
    sup = sorted({round(v): (n, v) for n, v in sup if (not px or v < px) and near(v)}.values(), key=lambda x: -x[1])[:3]
    res = sorted({round(v): (n, v) for n, v in res if (not px or v > px) and near(v)}.values(), key=lambda x: x[1])[:3]
    lean = board.get("lean") or "neutral"
    if lean == "bear":
        inv = f"закрытие 4 ч выше {_n(res[0][1])} ({res[0][0]})" if res else "закрытие 4 ч выше максимума 24 ч"
    elif lean == "bull":
        inv = f"закрытие 4 ч ниже {_n(sup[0][1])} ({sup[0][0]})" if sup else "закрытие 4 ч ниже минимума 24 ч"
    else:
        inv = (f"выход из диапазона {_n(sup[0][1]) if sup else '—'} – {_n(res[0][1]) if res else '—'} закрытием 4 ч")
    word = {"bull": "рост", "bear": "падение", "neutral": "нейтрально"}[lean]
    drivers = board.get("drivers") or []
    text = (f"Прогноз BTC: {word}, уверенность {float(board.get('confidence') or 0):.0%} (счёт критериев {float(board.get('score') or 0):+.2f}). "
            f"Цена {_n(px)}. Поддержки: " + (", ".join(f"{_n(v)} ({n})" for n, v in sup) or "—") +
            ". Сопротивления: " + (", ".join(f"{_n(v)} ({n})" for n, v in res) or "—") +
            ". Причины: " + ("; ".join(f"{d['name']} — {d['side']}" for d in drivers) or "активных критериев нет") +
            f". Отмена взгляда: {inv}.")
    if others:
        text += " " + " ".join(f"{c}: {({'bull': 'рост', 'bear': 'падение', 'neutral': 'нейтрально'})[b.get('lean') or 'neutral']} ({float(b.get('score') or 0):+.2f})."
                                for c, b in others.items())
    return {"t": now, "coin": "BTC", "lean": lean, "confidence": board.get("confidence"), "score": board.get("score"), "price": px,
            "support": [{"name": n, "px": round(v, 2)} for n, v in sup], "resistance": [{"name": n, "px": round(v, 2)} for n, v in res],
            "drivers": drivers, "invalidation": inv, "text_ru": text,
            "others": {c: {"lean": b.get("lean"), "score": b.get("score"), "drivers": b.get("drivers")} for c, b in (others or {}).items()}}


BULL_WORDS = ("рост", "отскок", "успокоен", "минимум выше", "выше пика", "приток", "минт")
BEAR_WORDS = ("падени", "сброс", "медвеж", "пик ниже", "ниже минимума", "отток", "взлом", "уязвим", "предупрежд")


def stable_side(prev: str | None, pending: dict | None, score: float, thr: float = 0.3, need: int = 2) -> tuple:
    """04.12 (coordinator: bear ↔ neutral 6+ times a night): the side the inbox reports changes only when the score is past ±thr
    (bear ≤ −thr, bull ≥ +thr, neutral in between) for `need` runs in a row → (side, pending, changed)"""
    raw = "bear" if score <= -thr else "bull" if score >= thr else "neutral"
    if prev is None:
        return raw, None, False
    if raw == prev:
        return prev, None, False
    n = int(pending["n"]) + 1 if pending and pending.get("side") == raw else 1
    if n >= need:
        return raw, None, True
    return prev, {"side": raw, "n": n}, False


def sanity(fc: dict) -> list:
    """03.12 (coordinator): a forecast goes to the inbox only if its drivers read the way they vote and its levels are near the price"""
    bad = []
    px = float(fc.get("price") or 0)
    for d in fc.get("drivers") or []:
        n = str(d.get("name") or "").lower()
        bull = d.get("side") == "за рост"
        if bull and any(w in n for w in BEAR_WORDS) and not any(w in n for w in BULL_WORDS):
            bad.append(f"«{d['name']}» голосует за рост")
        if not bull and any(w in n for w in BULL_WORDS) and not any(w in n for w in BEAR_WORDS):
            bad.append(f"«{d['name']}» голосует за падение")
    if not fc.get("support"):
        bad.append("нет поддержек")
    if not fc.get("resistance"):
        bad.append("нет сопротивлений")
    for x in (fc.get("support") or []) + (fc.get("resistance") or []):
        if px and abs(x["px"] / px - 1) > 0.10:
            bad.append(f"уровень {x['px']} дальше 10% от цены")
    return bad
