"""Re-entry points while the owner's longs are flat (owner 03.12.2026 20:21): each hour, a concrete LONG setup on BTC / ETH / SOL —
the level, the trigger (a 1h close back above it with volume ≥ 1.5 × the 20-bar mean), the stop (the last 1h pivot low − 0.3 ATR),
the target (the next pivot high above, else 2R) and the R. A proposal for the owner, never an auto-entry. Only setups with R ≥ 1.5 and a
stop ≤ 4 % away are reported; a broken-down pattern on the coin is named as the counter-argument."""
from __future__ import annotations


def _piv(rows, high, k=3):
    out = []
    for i in range(k, len(rows) - k):
        v = rows[i][2] if high else rows[i][3]
        w = [r[2] if high else r[3] for r in rows[i - k:i + k + 1]]
        if v == (max(w) if high else min(w)):
            out.append((rows[i][0], v))
    return out


def _atr(rows, n=14):
    tr = [max(r[2] - r[3], abs(r[2] - p[4]), abs(r[3] - p[4])) for p, r in zip(rows, rows[1:])]
    tr = tr[-n:]
    return sum(tr) / len(tr) if tr else 0.0


def find(coin: str, rows1h: list, rows4h: list | None = None, patterns: list | None = None) -> dict | None:
    """rows: [(t, o, h, l, c, v?)] closed 1h bars"""
    if len(rows1h) < 30:
        return None
    px = rows1h[-1][4]
    a = _atr(rows1h)
    hi = [p for p in _piv(rows1h, True) if p[1] > px]
    lo = [p for p in _piv(rows1h, False) if p[1] < px]
    if not hi or not lo or a <= 0:
        return None
    level = min(p for _, p in hi[-3:])                       # the nearest recent pivot high above the price = the reclaim level
    stop = lo[-1][1] - 0.3 * a
    above = sorted({p for _, p in _piv(rows1h, True) + _piv(rows4h or [], True, 2) if p > level * 1.003})
    target = above[0] if above else level + 2 * (level - stop)
    risk = level - stop
    if risk <= 0 or risk / level > 0.04:
        return None
    R = (target - level) / risk
    if R < 1.5:
        target, R = level + 2 * risk, 2.0 if (not above or above[0] > level + 2 * risk) else R
        if R < 1.5:
            return None
    counter = [f"{p['tf']} {p['kind']} пробит вниз, цель {p['target']:.6g}" for p in patterns or []
               if p.get("coin") == coin and p.get("status") == "broken_down"]
    return {"coin": coin, "price": px, "level": round(level, 6), "trigger": f"закрытие 1ч выше {level:.6g} с объёмом ≥ 1,5× среднего",
            "stop": round(stop, 6), "target": round(target, 6), "R": round(R, 2), "stop_pct": round(risk / level * 100, 2), "counter": counter}


EVIDENCE_RU = ("Правило входа на истории не доказано: 2 года, топ-10, 533 сделки — в среднем −0,07…−0,10R на сделку при любом выходе "
               "(docs/research/be_test_2026-12-03.md).")


def allowed(setup_id: str = "rebound_reclaim_1h") -> bool:
    """the evidence gate (config/setup_evidence.json): n ≥ 30 and a positive net expectancy, else the setup is never proposed"""
    import json
    import os
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "setup_evidence.json"), encoding="utf-8") as f:
            e = (json.load(f).get("setups") or {}).get(setup_id) or {}
    except (OSError, ValueError):
        return False
    return bool(e.get("allowed")) and int(e.get("n") or 0) >= 30 and float(e.get("exp_R") or 0) > 0


def text(s: dict) -> str:
    t = (f"{s['coin']}: лонг при {s['trigger']}; стоп {s['stop']:.6g} (−{s['stop_pct']}%), цель {s['target']:.6g}, R {s['R']:.1f}. Цена сейчас {s['price']:.6g}.")
    if s.get("counter"):
        t += " Против: " + "; ".join(s["counter"]) + "."
    return t
