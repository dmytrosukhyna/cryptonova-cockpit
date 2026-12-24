"""Owner wallet watch (24.12.2026, owner 15:35 «Да, следи»): a few Hyperliquid wallets the owner wants to WATCH as an indicator —
never copied, nothing traded. config/owner_watch_wallets.json: [{addr, label_ru, since, why_ru}].

Every WATCH_MS (10 min), from the server's velocity thread (cnq/api/velocity.py tick_wallets): the public Hyperliquid info API,
clearinghouseState per address (+ userFillsByTime since the last pass, for the realized P/L of a close). The last state per address
and coin is kept in <run>/data/velocity/wallet_watch.json. ONE Telegram message to the owner (the owner relay, notify.send to
CNQ_TG_OWNER_CHAT) per pass with every event:
  • a position opens; • closes (with the realized P/L when the fills show it); • flips side; • its size changes by ≥ 25 %;
  • the account value drops ≥ 20 % in a day (from the highest value of the last 24 h; once per day).
The first pass for an address only records the baseline. A failed read changes nothing. Events carry a key, kept 7 days: never sent
twice. Plain Russian, digits. Stdlib only."""
from __future__ import annotations

import json
import os
import time
import urllib.request

HL = "https://api.hyperliquid.xyz/info"
CFG = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "config", "owner_watch_wallets.json")
WATCH_MS = 10 * 60_000
SIZE_CHG = 0.25
DROP_DAY = 0.20
DAY_MS = 86_400_000
SENT_KEEP_MS = 7 * DAY_MS


def _post(body: dict, timeout: int = 15):
    req = urllib.request.Request(HL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def load_cfg(path: str = CFG) -> list[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    rows = d.get("wallets") if isinstance(d, dict) else d
    return [w for w in rows or [] if isinstance(w, dict) and str(w.get("addr") or "").startswith("0x")]


def positions(state: dict) -> dict:
    """clearinghouseState → {coin: {side, size, entry, upnl, lev}}"""
    out = {}
    for ap in (state or {}).get("assetPositions") or []:
        p = ap.get("position") or {}
        szi = _f(p.get("szi"))
        if not szi or not p.get("coin"):
            continue
        out[str(p["coin"])] = {"side": "LONG" if szi > 0 else "SHORT", "size": abs(szi), "entry": _f(p.get("entryPx")),
                               "upnl": _f(p.get("unrealizedPnl")), "lev": _f((p.get("leverage") or {}).get("value"))}
    return out


def account_value(state: dict) -> float | None:
    v = ((state or {}).get("marginSummary") or {}).get("accountValue")
    return _f(v) if v is not None else None


def _num(v: float) -> str:
    a = abs(v)
    s = f"{a:,.0f}" if a >= 100 else f"{a:,.2f}".rstrip("0").rstrip(".") if a >= 1 else f"{a:.4g}"
    return s.replace(",", " ")


def _usd(v: float) -> str:
    a = abs(v)
    s = f"${a / 1e6:.1f} млн".replace(".", ",") if a >= 1e6 else f"${a / 1e3:.0f} тыс." if a >= 1e3 else f"${a:.0f}"
    return s


def _side(s: str) -> str:
    return {"LONG": "лонг", "SHORT": "шорт"}[s]


def close_fill(fills: list, coin: str) -> tuple[float | None, float | None]:
    """the realized P/L (sum of closedPnl) and the average close price of `coin` in these fills; (None, None) without them"""
    rows = [x for x in fills or [] if str(x.get("coin")) == coin and str(x.get("dir") or "").startswith("Close")]
    if not rows:
        return None, None
    sz = sum(_f(x.get("sz")) for x in rows)
    px = sum(_f(x.get("px")) * _f(x.get("sz")) for x in rows) / sz if sz else None
    return round(sum(_f(x.get("closedPnl")) for x in rows), 2), px


def diff(label: str, old: dict, new: dict, fills: list, px_now: dict | None = None) -> list[tuple[str, str]]:
    """[(event key, text)] between two position maps of one wallet"""
    ev = []
    for coin in sorted(set(old) | set(new)):
        o, n = old.get(coin), new.get(coin)
        if o and not n:
            pnl, px = close_fill(fills, coin)
            t = f"{label}: закрыл {_side(o['side'])} {coin} {_num(o['size'])} → 0"
            if px:
                t += f" по ~{_num(px)}"
            if pnl is not None:
                t += f", {'прибыль' if pnl >= 0 else 'убыток'} ~{_usd(pnl)}"
            ev.append((f"close:{coin}:{o['side']}:{o['size']}", t if t.endswith(".") else t + "."))
        elif n and not o:
            ev.append((f"open:{coin}:{n['side']}:{n['size']}",
                       f"{label}: открыл {_side(n['side'])} {coin} {_num(n['size'])} по {_num(n['entry'])}" + (f" ×{n['lev']:.0f}" if n.get("lev") else "") + "."))
        elif o and n and o["side"] != n["side"]:
            pnl, _px = close_fill(fills, coin)
            ev.append((f"flip:{coin}:{n['side']}:{n['size']}",
                       (f"{label}: развернул {coin} — был {_side(o['side'])} {_num(o['size'])}, теперь {_side(n['side'])} {_num(n['size'])} по {_num(n['entry'])}"
                       + (f"; по закрытой части {'прибыль' if pnl >= 0 else 'убыток'} ~{_usd(pnl)}" if pnl is not None else "")).rstrip(".") + "."))
        elif o and n and o["size"] and abs(n["size"] / o["size"] - 1) >= SIZE_CHG:
            ch = (n["size"] / o["size"] - 1) * 100
            ev.append((f"size:{coin}:{n['side']}:{n['size']}",
                       f"{label}: {'увеличил' if ch > 0 else 'уменьшил'} {_side(n['side'])} {coin} {_num(o['size'])} → {_num(n['size'])} "
                       f"({'+' if ch > 0 else '−'}{abs(ch):.0f}%), средняя {_num(n['entry'])}."))
    return ev


def tick(st: dict, now: int, wallets: list[dict] | None = None, post=_post, send=None) -> list[str]:
    """one pass over the watched wallets; mutates st; returns the texts sent (one message holds them all)"""
    wallets = load_cfg() if wallets is None else wallets
    st.setdefault("w", {})
    sent = st.setdefault("sent", {})
    for k in [k for k, t in sent.items() if now - int(t) > SENT_KEEP_MS]:
        sent.pop(k, None)
    out = []
    for w in wallets:
        addr = str(w["addr"]).lower()
        label = str(w.get("label_ru") or addr[:6])
        short = label.split("·")[0].strip()
        try:
            cs = post({"type": "clearinghouseState", "user": addr})
        except Exception:  # noqa: BLE001 — a failed read changes nothing
            continue
        if not isinstance(cs, dict) or "assetPositions" not in cs:
            continue
        pos, av = positions(cs), account_value(cs)
        prev = st["w"].get(addr)
        hist = [h for h in (prev or {}).get("av") or [] if now - int(h[0]) <= DAY_MS]
        if av is not None:
            hist.append([now, av])
        if prev is None:                                  # the first pass: the baseline only
            st["w"][addr] = {"t": now, "pos": pos, "av": hist}
            continue
        fills = []
        if set(prev.get("pos") or {}) != set(pos) or any((prev.get("pos") or {}).get(c, {}).get("side") != p["side"] for c, p in pos.items()):
            try:
                fills = post({"type": "userFillsByTime", "user": addr, "startTime": int(prev.get("t") or now - WATCH_MS) - 60_000}) or []
            except Exception:  # noqa: BLE001
                fills = []
        ev = diff(short, prev.get("pos") or {}, pos, fills if isinstance(fills, list) else [])
        hi = max((h[1] for h in hist), default=None)
        if av is not None and hi and av <= hi * (1 - DROP_DAY):
            day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
            ev.append((f"drop:{day}", f"{short}: счёт упал на {(1 - av / hi) * 100:.0f}% за сутки — {_usd(hi)} → {_usd(av)}".rstrip(".") + "."))
        for k, txt in ev:
            key = f"{addr}:{k}"
            if key not in sent and key not in [x[0] for x in out]:
                out.append((key, txt))
        st["w"][addr] = {"t": now, "pos": pos, "av": hist, "_prev": {k_: v_ for k_, v_ in prev.items() if k_ != "_prev"}}
    if not out:
        return []
    ok = True
    if send is not None:
        try:
            ok = bool(send("Слежу за кошельком (только наблюдение, не копируем):\n" + "\n".join(t for _k, t in out)))
        except Exception:  # noqa: BLE001
            ok = False
    if ok:                                                # dedupe: a key is marked only once its message went out
        for k, _t in out:
            sent[k] = now
    else:                                                 # not delivered: the positions stay as before → the same events next pass
        for k, _t in out:
            a = k.split(":", 1)[0]
            if a in st["w"] and "_prev" in st["w"][a]:
                st["w"][a] = st["w"][a]["_prev"]
    return [t for _k, t in out] if ok else []
