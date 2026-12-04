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
    p = {"risk_pct_event": 0.005, "max_events_day": 2, "max_coins": 1, "lev_max": 3, "stop": 0.15, "trail": 0.08, "trail_activate": 0.03,
         "max_age_min": 240, "min_severity": 4, "max_predrop": 0.25, "roles": ["protocol", "exchange", "ticker"]}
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


_PROTOS = {"t": 0, "idx": {}}


def protocols(now: int) -> dict:
    """DefiLlama /protocols → hack_entities' index, cached 6 h (failures keep the last one)"""
    if now - _PROTOS["t"] > 6 * 3_600_000:
        try:
            import urllib.request
            from ..agents import hack_entities as E
            with urllib.request.urlopen(urllib.request.Request("https://api.llama.fi/protocols", headers={"User-Agent": "cnq"}), timeout=30) as r:
                _PROTOS["idx"] = E.protocols_index(json.loads(r.read().decode()))
            _PROTOS["t"] = now
        except Exception:  # noqa: BLE001
            _PROTOS["t"] = now - 5 * 3_600_000                  # retry in an hour
    return _PROTOS["idx"]


def desk_incidents(env=None) -> list:
    """the hack desk's own incidents (DefiLlama / rekt / PeckShield / Cyvers / CertiK) with a resolved protocol token"""
    e = os.environ if env is None else env
    try:
        with open(e.get("CNQ_HACKS_STATE") or "/opt/cnq/run/data/hacks/state.json", encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return [{"id": f"hd:{i.get('source')}:{i.get('t_seen')}:{i.get('token')}", "category": "hack", "severity": 4, "seen_t": i.get("t_seen"),
             "title": f"{i.get('name') or ''} ${i.get('token')}", "token": i.get("token")} for i in d.get("incidents") or [] if i.get("token")]


# 04.12 03:34 Kyiv: an APE short opened on The Block's post-mortem of the ApeChain exploit first reported 15.6 h earlier — the calibration
# (+4…5 % over 24 h) is measured from the FIRST report, and the approved rule is «≤ 4 h after the incident». So: (1) a follow-up story
# (post-mortem, recap, refund, relaunch…) never opens a short; (2) the first report of a hack naming the same token in the news-shock
# history or the hack desk's incidents (72 h) must be ≤ max_age_min old.
LATE_WORDS = ("post-mortem", "postmortem", "post mortem", "recap", "retrospective", "root cause", "refund", "reimburse", "compensat",
              "relaunch", "resum", "restor", "recover", "returned", "bounty", "update:", "follow-up", "explains", "details how")


def follow_up(title: str) -> bool:
    t = " " + str(title or "").lower() + " "
    return any(w in t for w in LATE_WORDS)


def first_report(token: str, items: list, now: int, names_of) -> int | None:
    """the earliest time (seen or published) of a hack / security item naming this token within 72 h"""
    ts = []
    for x in items:
        if x.get("category") not in ("hack", "security"):
            continue
        t = min([int(v) for v in (x.get("seen_t"), x.get("published")) if v] or [0])
        if not t or now - t > 72 * 3_600_000:
            continue
        try:
            names = [x["token"]] if x.get("token") else names_of(x)
        except Exception:  # noqa: BLE001
            names = []
        if token in names:
            ts.append(t)
    return min(ts) if ts else None


def cancel_trailing(ctx, inst_id: str) -> int:
    """our trailing take-profit (move_order_stop) left behind once the short is gone — it would block a later leverage change (59668)"""
    try:
        rows = ctx.get("/api/v5/trade/orders-algo-pending", {"ordType": "move_order_stop", "instType": "SWAP", "instId": inst_id}) or []
        al = [{"instId": inst_id, "algoId": a["algoId"]} for a in rows if a.get("instId") == inst_id and a.get("algoId") and a.get("side") == "buy"]
        if al:
            ctx.post("/api/v5/trade/cancel-algos", al)
        return len(al)
    except Exception:  # noqa: BLE001
        return 0


def alert(st: dict, now: int, text: str) -> None:
    st.setdefault("hack_short", {}).setdefault("alerts", []).append({"t": now, "text": text})
    st["hack_short"]["alerts"] = st["hack_short"]["alerts"][-30:]


def status(st: dict, env=None, now: int = 0) -> None:
    """data/hack_short.json (next to dca_real.json): the API relays its alerts to the owner once (the lead manager inbox gets them too)"""
    try:
        e = os.environ if env is None else env
        d = e.get("CNQ_DATA_DIR") or "data"
        os.makedirs(d, exist_ok=True)
        hs = st.get("hack_short") or {}
        p = os.path.join(d, "hack_short.json")
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"t": now, "open": hs.get("open") or {}, "days": hs.get("days") or {}, "alerts": (hs.get("alerts") or [])[-20:]}, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)
    except Exception:  # noqa: BLE001
        pass


def step(ctx, FU, ap, st: dict, ov: dict, bud: float, now: int, sleep, log, env=None, protos: dict | None = None) -> dict | None:
    k = armed(ov)
    if not k:
        return None
    from ..agents import hack_entities as E
    P = params()
    hs = st.setdefault("hack_short", {"done": [], "days": {}})
    hs.setdefault("done", [])
    hs.setdefault("days", {})
    op = hs.setdefault("open", {})
    day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
    out = {"opened": [], "closed": []}
    # exits: a short of ours that is gone on OKX (the stop or the trailing take-profit filled) → an owner alert
    try:
        pos = ctx.positions(fresh=True)
    except Exception:  # noqa: BLE001
        pos = None
    if pos is not None:
        for inst_id, rec in list(op.items()):
            p = pos.get(inst_id)
            if not p or p.get("long"):
                cancel_trailing(ctx, inst_id)
                op.pop(inst_id)
                alert(st, now, f"Взлом → шорт: {rec['coin']} закрыт на OKX (стоп +15% или трейлинг 8%), вход был {rec.get('avg_px')}")
                log({"ev": "hack_short_exit", **rec})
                out["closed"].append(rec)
        for inst_id, why in (P.get("close_now") or {}).items():
            rec = op.get(inst_id)
            p = pos.get(inst_id)
            if not rec or not p or p.get("long") or rec.get("close_sent"):
                continue
            try:
                inst = ctx.inst(inst_id) or {}
                ok = FU.close(ctx, {"inst": inst_id, "side": "SHORT", "lot": inst.get("lotSz") or "1"}, None, now, 790, sleep, why)
                rec["close_sent"] = now
                if ok:
                    cancel_trailing(ctx, inst_id)
                    op.pop(inst_id, None)
                    alert(st, now, f"Взлом → шорт: {rec['coin']} закрыт по рынку — {why}")
                    log({"ev": "hack_short_close_rule", "inst": inst_id, "why": why})
                    out["closed"].append(rec)
                else:
                    alert(st, now, f"Взлом → шорт: {rec['coin']} — закрыть не удалось (позиция не найдена), остаются стоп и трейлинг")
            except Exception as e:  # noqa: BLE001
                alert(st, now, f"Взлом → шорт: {rec['coin']} — закрыть не удалось ({str(e)[:120]}), остаются стоп и трейлинг")
    if protos is None:
        protos = protocols(now)
    hist = shocks(env) + desk_incidents(env)
    for s in hist:
        if s.get("category") not in ("hack", "security") or int(s.get("severity") or 0) < int(P["min_severity"]):
            continue
        if now - int(s.get("seen_t") or 0) > float(P["max_age_min"]) * 60_000 or s.get("id") in hs["done"]:
            continue
        if hs["days"].get(day, 0) >= int(P["max_events_day"]):
            log({"ev": "hack_short_skip", "id": s.get("id"), "why": "дневной предел событий"})
            hs["done"].append(s.get("id"))
            continue
        roles = set(P.get("roles") or ["protocol", "exchange", "ticker"])      # the calibration: only the NAMED token pays
        named = [s["token"]] if s.get("token") else [c for c, r in E.extract(f"{s.get('title') or ''} {s.get('summary') or ''}", protos or {}) if r in roles]
        never = set(E.emap().get("never") or [])
        ents = [c for c in named if c not in never and ctx.inst(f"{c}-USDT-SWAP")][:int(P["max_coins"])]
        hs["done"].append(s.get("id"))
        if not ents:
            continue
        if follow_up(s.get("title")):
            log({"ev": "hack_short_skip", "id": s.get("id"), "why": "продолжение старой истории"})
            alert(st, now, f"Взлом → шорт: {', '.join(ents)} пропущен — это продолжение истории (разбор / возврат), а не первая новость: "
                           f"{str(s.get('title') or '')[:100]}")
            continue
        names_of = lambda x: [c for c, r in E.extract(f"{x.get('title') or ''} {x.get('summary') or ''}", protos or {}) if r in roles]  # noqa: E731
        late = [(c, fr) for c in ents if (fr := first_report(c, hist, now, names_of)) and now - fr > float(P["max_age_min"]) * 60_000]
        if late:
            log({"ev": "hack_short_skip", "id": s.get("id"), "why": "первое сообщение старше окна", "first": late})
            alert(st, now, "Взлом → шорт: " + ", ".join(f"{c} пропущен — первое сообщение о взломе {(now - fr) / 3_600_000:.1f} ч назад "
                                                       f"(окно {float(P['max_age_min']) / 60:g} ч)" for c, fr in late))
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
                try:                                       # already down > max_predrop from the last 24 h high → too late, skip
                    d1 = ctx.get("/api/v5/market/candles", {"instId": inst_id, "bar": "1H", "limit": "24"}, signed=False) or []
                    hi24 = max(float(r[2]) for r in d1) if d1 else 0.0
                except Exception:  # noqa: BLE001
                    hi24 = 0.0
                if hi24 and bid <= hi24 * (1 - float(P["max_predrop"])):
                    log({"ev": "hack_short_skip", "coin": coin, "why": f"уже −{(1 - bid / hi24) * 100:.0f}% от максимума 24 ч"})
                    alert(st, now, f"Взлом → шорт: {coin} пропущен — уже −{(1 - bid / hi24) * 100:.0f}% от максимума 24 ч")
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
                                "algoClOrdId": FU._cid("cnqht", now, 700 + n),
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
                if f["filled"]:
                    op[inst_id] = {**rec, "t": now, "title": str(s.get("title") or "")[:120]}
                    alert(st, now, f"Взлом → шорт: открыт шорт {coin} {f['filled']} контр. по {f['avg_px']}, стоп {stop}, трейлинг 8% после −3% "
                                   f"(плечо ×{lev}). Повод: {str(s.get('title') or '')[:120]}")
            except Exception as e:  # noqa: BLE001
                log({"ev": "hack_short_error", "coin": coin, "error": str(e)[:200]})
    hs["done"] = hs["done"][-500:]
    return out
