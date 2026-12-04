"""The real account at the switch to demo (owner 04.12.2026 18:57: «продолжать… только на демо счете»). Owner-only, READ-ONLY: it
places and cancels nothing. Once, on the first futures pass after config/owner_overrides.json «real_stop_1204».on: the balances
(per coin: quantity, available, locked by orders, the OKX average cost, the USD value), the pending spot orders and algo orders (the stops,
the ZEC limit — what locks balance), the open swap positions (the DCA bots) with their resting orders, and the DCA pilot's state →
<data>/real_snapshot.json + one owner alert (relayed to Telegram and the inbox). It seeds the virtual account «CRYPTO NOVA AI»
(cnq/api/virtual.py). No order ids leave the owner's files."""
from __future__ import annotations

import json
import os


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def take(ctx, now: int, dca_state: dict | None = None) -> dict:
    bal = ctx.get("/api/v5/account/balance") or []
    det = (bal[0].get("details") if bal else None) or []
    total = _f(bal[0].get("totalEq")) if bal else None
    coins = {}
    for d in det:
        c = d.get("ccy")
        eq = _f(d.get("eq")) or 0.0
        if not c or eq <= 0:
            continue
        coins[c] = {"qty": eq, "avail": _f(d.get("availBal")), "locked": _f(d.get("frozenBal")), "usd": _f(d.get("eqUsd")),
                    "avg_px": _f(d.get("accAvgPx")) or _f(d.get("openAvgPx")), "upl_usd": _f(d.get("spotUpl"))}
    orders = []
    for typ in ("conditional", "oco", "trigger", "move_order_stop"):
        try:
            for a in ctx.get("/api/v5/trade/orders-algo-pending", {"ordType": typ, "instType": "SPOT"}) or []:
                orders.append({"inst": a.get("instId"), "kind": typ, "side": a.get("side"), "sz": _f(a.get("sz")),
                               "trigger": _f(a.get("slTriggerPx") or a.get("triggerPx") or a.get("tpTriggerPx"))})
        except Exception:  # noqa: BLE001
            pass
    try:
        for o in ctx.get("/api/v5/trade/orders-pending", {"instType": "SPOT"}) or []:
            orders.append({"inst": o.get("instId"), "kind": o.get("ordType"), "side": o.get("side"), "sz": _f(o.get("sz")), "px": _f(o.get("px"))})
    except Exception:  # noqa: BLE001
        pass
    swaps = []
    try:
        for p in ctx.get("/api/v5/account/positions", {"instType": "SWAP"}) or []:
            if _f(p.get("pos")):
                swaps.append({"inst": p.get("instId"), "side": p.get("posSide"), "sz": _f(p.get("pos")), "avg_px": _f(p.get("avgPx")),
                              "mark": _f(p.get("markPx")), "upl_usd": _f(p.get("upl")), "margin": _f(p.get("margin") or p.get("imr")),
                              "lev": _f(p.get("lever"))})
    except Exception:  # noqa: BLE001
        pass
    sw_orders = []
    try:
        for o in ctx.get("/api/v5/trade/orders-pending", {"instType": "SWAP"}) or []:
            sw_orders.append({"inst": o.get("instId"), "kind": o.get("ordType"), "side": o.get("side"), "sz": _f(o.get("sz")), "px": _f(o.get("px")),
                              "reduce_only": str(o.get("reduceOnly")) == "true"})
    except Exception:  # noqa: BLE001
        pass
    bots = {k: {"side": b.get("side"), "entry": b.get("avg") or b.get("entry"), "tp": b.get("tp"), "sz": b.get("sz")}
            for k, b in ((dca_state or {}).get("bots") or {}).items()}
    return {"t": now, "total_usd": total, "coins": coins, "spot_orders": orders, "swaps": swaps, "swap_orders": sw_orders, "dca_bots": bots,
            "dca_equity": (dca_state or {}).get("equity")}


def text_ru(s: dict, avg: bool = True) -> str:
    lines = [f"Снимок реального счёта на момент перехода в демо: всего ≈ ${s.get('total_usd') or 0:,.2f}".replace(",", " ")]
    for c, x in sorted(s["coins"].items(), key=lambda kv: -(kv[1].get("usd") or 0)):
        lines.append(f"• {c}: {x['qty']:.8g} (свободно {x.get('avail') if x.get('avail') is not None else '—'}, в ордерах {x.get('locked') or 0:g}), "
                     f"≈ ${x.get('usd') or 0:,.2f}".replace(",", " ") + (f", средняя {x['avg_px']:.6g}" if avg and x.get("avg_px") else ""))
    if s["spot_orders"]:
        lines.append("Ордера, которые держат баланс: " + "; ".join(
            f"{o['inst']} {o['kind']} {o['side']} {o.get('sz')}" + (f" @ {o['px']:g}" if o.get("px") else "") + (f" триггер {o['trigger']:g}" if o.get("trigger") else "")
            for o in s["spot_orders"]))
    if s["swaps"]:
        lines.append("Открытые фьючерсы (DCA): " + "; ".join(f"{p['inst']} {p['side']} {p['sz']} по {p['avg_px']}, P/L {p['upl_usd']}$" for p in s["swaps"])
                     + ". Остановить: закрыть позицию на OKX и отменить её лимитные ордера (тейк и страховочные).")
    else:
        lines.append("Открытых фьючерсов (DCA-ботов) нет.")
    return "\n".join(lines)


def step(ctx, ov: dict, st: dict, now: int, env=None, dca_state: dict | None = None) -> dict | None:
    k = (ov or {}).get("real_stop_1204") or {}
    if not k.get("on") or st.get("snapshot_1204"):
        return None
    s = take(ctx, now, dca_state)
    st["snapshot_1204"] = now
    e = os.environ if env is None else env
    d = e.get("CNQ_DATA_DIR") or "data"
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "real_snapshot.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump({**s, "alerts": [{"t": now, "text": text_ru(s), "inbox_text": text_ru(s, avg=False)}]}, f, ensure_ascii=False)  # the repo inbox: no cost basis
    os.replace(p + ".tmp", p)
    return s
