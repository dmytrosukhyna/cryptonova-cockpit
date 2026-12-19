"""Instant owner alerts for every REAL close (owner 19.12 via the coordinator: the 17.12 manual BTC / ETH shorts closed with no message).
Read-only towards OKX: it places and cancels nothing.

Each futures pass:
  • futures — OKX positions-history (all closes on the account, whoever closed them: our bots, the exchange's TP / SL, a
    liquidation, the owner by hand in the OKX app) → one alert per closed position, deduped by posId + its close time (uTime);
    the first pass only learns what is already there (no flood of old closes). The reason: OKX «type» 3 / 4 → ликвидация, 5 → ADL;
    else the closing order (orders-history at the close time): a DCA take-profit order (clOrdId «cnqdt…») → «DCA тейк»; an order
    triggered by a TP / SL (algoId / an algo «source») → «TP» or «SL» by the result sign; another order of the engine
    (clOrdId «cnq…») → «система»; any other order → «вручную»; no order found → «закрыто».
  • spot — every «spot_stop_fired» / «spot_protect_stop_fired» event in the autopilot log (okx_spot_stops) → one alert, deduped
    by coin + time.
Alerts go to <data>/close_alerts.json «alerts» — the server relay (cnq/api/velocity.Velocity.relay) sends each once to the owner's
Telegram and the coordinator's inbox."""
from __future__ import annotations

import json
import os

KEEP = 400
ALGO_SOURCES = {"6", "7", "8", "13", "25", "34"}     # OKX order «source»: placed by a trigger / TP-SL / trailing / algo order


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def path(env=None) -> str:
    e = os.environ if env is None else env
    return os.path.join(e.get("CNQ_DATA_DIR") or "data", "close_alerts.json")


def load(env=None) -> dict:
    try:
        with open(path(env), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save(doc: dict, env=None) -> None:
    p = path(env)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def side_ru(row: dict) -> str:
    d = str(row.get("direction") or row.get("posSide") or "").lower()
    if d in ("long", "short"):
        return "лонг" if d == "long" else "шорт"
    return "лонг" if _f(row.get("openAvgPx")) and _f(row.get("closeAvgPx")) and (_f(row.get("pnl")) >= 0) == (_f(row.get("closeAvgPx")) >= _f(row.get("openAvgPx"))) else "шорт"


def reason(ctx, row: dict) -> str:
    typ = str(row.get("type") or "")
    if typ in ("3", "4"):
        return "ликвидация"
    if typ == "5":
        return "автоматическое сокращение (ADL)"
    pnl = _f(row.get("realizedPnl") or row.get("pnl"))
    try:
        t = int(row.get("uTime") or 0)
        rows = ctx.get("/api/v5/trade/orders-history", {"instType": "SWAP", "instId": row.get("instId"), "begin": str(t - 180_000),
                                                         "end": str(t + 60_000), "limit": "20"}) or []
    except Exception:  # noqa: BLE001
        rows = []
    done = [o for o in rows if str(o.get("state")) in ("filled", "partially_filled") and _f(o.get("accFillSz")) > 0]
    done.sort(key=lambda o: abs(int(o.get("fillTime") or o.get("uTime") or 0) - int(row.get("uTime") or 0)))
    if not done:
        return "закрыто"
    o = done[0]
    cid = str(o.get("clOrdId") or "")
    if cid.startswith("cnqdt"):
        return "DCA тейк"
    if o.get("algoId") or o.get("algoClOrdId") or str(o.get("source") or "") in ALGO_SOURCES or o.get("category") in ("tp", "sl"):
        return "TP (тейк-профит)" if pnl >= 0 else "SL (стоп-лосс)"
    if cid.startswith("cnq"):
        return "система (закрытие по правилу)"
    return "вручную"


def text_fut(row: dict, why: str) -> str:
    coin = str(row.get("instId") or "").split("-")[0]
    pnl = _f(row.get("realizedPnl") or row.get("pnl"))
    px = _f(row.get("closeAvgPx"))
    sign = "+" if pnl >= 0 else "−"
    return (f"{'✅' if pnl >= 0 else '🔻'} Закрыта позиция {coin} {side_ru(row)}: {why}"
            + (f", цена закрытия {px:g}" if px else "") + f". Итог {sign}${abs(pnl):,.2f}".replace(",", " ") + ".")


def step(ctx, now: int, env=None, log_path: str | None = None) -> dict:
    doc = load(env)
    seen = set(doc.get("seen") or [])
    alerts = list(doc.get("alerts") or [])
    out = {"new": 0}
    first = not doc.get("init")
    try:
        hist = ctx.get("/api/v5/account/positions-history", {"instType": "SWAP", "limit": "100"}) or []
    except Exception as e:  # noqa: BLE001
        hist = None
        out["error"] = str(e)[:160]
    for row in sorted(hist or [], key=lambda r: int(r.get("uTime") or 0)):
        k = f"f:{row.get('posId') or row.get('instId')}:{row.get('uTime')}"
        if k in seen:
            continue
        seen.add(k)
        if first:
            continue
        why = reason(ctx, row)
        alerts.append({"t": now, "text": text_fut(row, why), "key": k})
        out["new"] += 1
    # spot exchange-stop fills from the autopilot log
    e_ = os.environ if env is None else env
    if not log_path:
        from . import okx_autopilot as AP
        log_path = os.path.join(e_["CNQ_DATA_DIR"], "okx_autopilot.jsonl") if e_.get("CNQ_DATA_DIR") else AP.LOG
    lp = log_path
    try:
        off = int(doc.get("log_off") or 0)
        size = os.path.getsize(lp)
        if size < off:
            off = 0
        with open(lp, encoding="utf-8") as f:
            f.seek(off)
            lines = f.read().splitlines()
            doc["log_off"] = f.tell() if not first else size
    except OSError:
        lines = []
    for ln in lines if not first else []:
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if ev.get("ev") not in ("spot_stop_fired", "spot_protect_stop_fired"):
            continue
        coin = str(ev.get("ccy") or "")
        k = f"s:{coin}:{ev.get('t')}"
        if k in seen:
            continue
        seen.add(k)
        px = ev.get("px")
        alerts.append({"t": now, "key": k, "text": f"🛑 Спот: сработал биржевой стоп {coin}" + (f" по {px}" if px else "") + ". Монета продана в USDT."})
        out["new"] += 1
    doc.update({"init": doc.get("init") or now, "t": now, "seen": sorted(seen)[-KEEP * 3:], "alerts": alerts[-KEEP:]})
    save(doc, env)
    return out
