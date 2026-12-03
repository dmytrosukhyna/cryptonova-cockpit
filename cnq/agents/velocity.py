"""Price-velocity watchdog (owner 03.12.2026 14:03: «биткоин не должен падать на 4% без нашего ведома»). Independent of news.
Every minute: BTC 1m candles (15 min / 1 h / 4 h returns), the breadth of the top-30 USDT perps over 1 h, and a break of the
nearest strong level (the 24 h low / high before the last hour) confirmed by a closed 15 m bar beyond it.

Tiers (config/velocity_watch.json; calibrated on 2 years by scripts/research/velocity_calib.py):
  T1 «внимание»: BTC −1.2% in 15 min, or −2% in 1 h, or ≥ 60% of the 30 coins −2% in 1 h
  T2 «тревога»:  BTC −2.5% in 1 h, or −3.5% in 4 h, or the level break with confirmation
  the mirror for strong rises (direction «up»).
One episode = one alert per tier and direction: a tier re-fires only after its cooldown, T2 supersedes T1."""
from __future__ import annotations

import json
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
DEFAULT = {
    "T1": {"btc15": 1.2, "btc60": 2.0, "breadth_share": 0.6, "breadth_move": 2.0, "cooldown_min": 60},
    "T2": {"btc60": 2.5, "btc240": 3.5, "level": True, "level_buf": 0.2, "cooldown_min": 120},
    "post_move": 4.0,
}
NAME_RU = {"T1": "внимание", "T2": "тревога"}


def load_cfg() -> dict:
    try:
        with open(os.path.join(ROOT, "config", "velocity_watch.json"), encoding="utf-8") as f:
            c = json.load(f)
        return {**DEFAULT, **{k: {**DEFAULT.get(k, {}), **v} if isinstance(v, dict) else v for k, v in c.items() if not k.startswith("_")}}
    except (OSError, ValueError):
        return DEFAULT


def ret(closes: list, minutes: int) -> float | None:
    """% change of the last close vs the close `minutes` ago (closes: [(t_ms, close)], one per minute, oldest first)"""
    if len(closes) <= minutes:
        return None
    a, b = closes[-1 - minutes][1], closes[-1][1]
    return (b / a - 1) * 100 if a else None


def evaluate(closes: list, breadth: dict | None, levels: dict | None, cfg: dict | None = None) -> list[dict]:
    """→ the triggered rules: [{tier, dir, rule, value}] (both directions; the caller applies the cooldowns)"""
    cfg = cfg or DEFAULT
    T1, T2 = cfg["T1"], cfg["T2"]
    r15, r60, r240 = ret(closes, 15), ret(closes, 60), ret(closes, 240)
    out = []
    for d, sg in (("down", -1), ("up", 1)):
        def hit(tier, rule, v, th):
            if v is not None and sg * v >= th:
                out.append({"tier": tier, "dir": d, "rule": rule, "value": round(v, 2), "th": th})
        hit("T1", "btc15", r15, T1["btc15"])
        hit("T1", "btc60", r60, T1["btc60"])
        if breadth:
            xs = [v for v in breadth.values() if v is not None]
            if len(xs) >= 10:
                share = sum(1 for v in xs if sg * v >= T1["breadth_move"]) / len(xs)
                if share >= T1["breadth_share"]:
                    out.append({"tier": "T1", "dir": d, "rule": "breadth", "value": round(share, 2), "th": T1["breadth_share"]})
        hit("T2", "btc60", r60, T2["btc60"])
        hit("T2", "btc240", r240, T2["btc240"])
        if T2.get("level") and levels:
            lv, c15 = levels.get("low" if d == "down" else "high"), levels.get("close15")
            if lv and c15 and sg * (c15 / lv - 1) * 100 >= T2.get("level_buf", 0.2):
                out.append({"tier": "T2", "dir": d, "rule": "level", "value": round(c15, 1), "th": round(lv, 1)})
    return out


def episodes(hits: list[dict], st: dict, now: int, cfg: dict | None = None) -> list[dict]:
    """apply the cooldowns → the alerts to send now (one per tier and direction; a T1 is dropped when its T2 fires too or
    a T2 of the same direction fired within the T1 cooldown). Updates st['last'] {"T1:down": t_ms, …}."""
    cfg = cfg or DEFAULT
    last = st.setdefault("last", {})
    fire = []
    for tier in ("T2", "T1"):
        for d in ("down", "up"):
            hs = [h for h in hits if h["tier"] == tier and h["dir"] == d]
            if not hs:
                continue
            k = f"{tier}:{d}"
            if now - int(last.get(k) or 0) < cfg[tier]["cooldown_min"] * 60_000:
                continue
            if tier == "T1" and (any(f["tier"] == "T2" and f["dir"] == d for f in fire)
                                 or now - int(last.get(f"T2:{d}") or 0) < cfg["T1"]["cooldown_min"] * 60_000):
                last[k] = now                         # T2 already covers this move
                continue
            last[k] = now
            fire.append({"tier": tier, "dir": d, "rules": hs, "t": now})
    return fire


def _pct(x: float) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + f"{abs(x):.1f}".replace(".", ",") + "%"


def owner_text(ev: dict, px: float | None, rets: dict, positions: list | None = None, news: list | None = None, proposal: list | None = None) -> str:
    arrow = "падение" if ev["dir"] == "down" else "рост"
    why = ", ".join(f"{h['rule']} {h['value']}" for h in ev["rules"])
    s = (f"{'⚠️' if ev['tier'] == 'T1' else '🚨'} {ev['tier']} «{NAME_RU[ev['tier']]}»: {arrow} BTC {px or ''} "
         f"(15м {_pct(rets.get('r15') or 0)}, 1ч {_pct(rets.get('r60') or 0)}, 4ч {_pct(rets.get('r240') or 0)}); сработало: {why}")
    s += "\nНовости за 60 мин: " + ("; ".join(news[:3]) if news else "нет — движение без заголовка")
    if positions is not None:
        s += "\nРеальные позиции: " + ("; ".join(f"{p['inst']} {p['side']} {p.get('kind')} {p.get('upnl_usd')}$" for p in positions) or "нет")
    if proposal:
        s += "\nПредложение: " + "; ".join(p["action"] for p in proposal) + " — «да» включает защитный режим (ключ news_guard_1203)."
    return s


def urgent_move_post(ev: dict, rets: dict, levels: dict | None) -> str:
    """the channel post for a T2 move ≥ post_move% without a headline (Russian, 3 lines, no names)"""
    dn = ev["dir"] == "down"
    big = max((abs(rets.get(k) or 0), k) for k in ("r60", "r240"))
    span = "за час" if big[1] == "r60" else "за 4 часа"
    lv = (levels or {}).get("low" if dn else "high")
    lines = [f"<b>⚡ СРОЧНО: биткоин {'резко падает' if dn else 'резко растёт'} — {_pct(rets.get(big[1]) or 0)} {span}</b>",
             "Движение широкое: за биткоином идёт большинство монет." if dn else "Рост широкий: за биткоином идёт большинство монет.",
             ("Система CRYPTO NOVA AI снижает риск: новые лонги на паузе" if dn else "Система CRYPTO NOVA AI не открывает шорты против движения")
             + (f", ключевой уровень ${lv:,.0f}".replace(",", " ") if lv else "") + "."]
    return "\n".join(lines)
