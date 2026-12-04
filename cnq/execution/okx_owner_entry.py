"""Owner-ordered staged re-entry (03.12.2026 16:42 Athens, real money, explicit: «если подтвердится [разворот], то тогда надо будет снова
открывать наши лонги… стартовать DCA-бота, ориентироваться на рост, но быть осторожными… оперативно»). config/owner_overrides.json
«owner_entries_1203». Runs inside the futures pass (okx_futures.step) on the same account, under the same lease / kill switch / account
checks; its positions are kept apart from the whale sleeve (state «own»), so the copy pause (fut_pause_1203) still blocks every copy.

  stage 1 — at the pass when BTC last ≥ btc_min AND the last CLOSED 15m BTC close ≥ btc_min: LONG BTC / ETH / SOL perps;
  stage 2 — after stage 1, a CLOSED 4h BTC bar (opening at or after «stage2_bar_from») closes ≥ btc_min: the same size again (and the
            DCA pause lifts long-only — okx_dca reads «stage2» from this module's state);
  stage 3 — a CLOSED 4h BTC close ≥ stage3_btc: LONG DOT / DOGE / LTC.
Every entry: an IOC at ≤ 0.4% slippage, isolated, leverage ≤ lev_max, risk = risk_pct of the futures budget per coin (≤ total_pct per
stage), an exchange stop (the owner's level, or for stage 3 the 4h pivot low − 0.3 ATR, ≤ 6% away) and the first target attached on
OKX (BTC: tp_btc; others: the same % move as BTC to tp_btc; stage 3: 2R). Each stage runs ONCE. Every fill is logged and alerted."""
from __future__ import annotations

import time

KEY = "owner_entries_1203"
SLIP = 0.004
H4, M15 = 4 * 3_600_000, 15 * 60_000


def risk_base(ov: dict | None, bud: dict) -> float:
    """03.12 20:21 (owner: «как сейчас слишком мелкие»): with owner_sizing_1203 the per-coin risk is measured from the WHOLE account
    equity (bud «total»), else from the futures budget (bud «usd»). The per-coin share stays risk_pct of the key (0.005)."""
    s = (ov or {}).get("owner_sizing_1203") or {}
    if s.get("risk_pct_of_equity") and float(bud.get("total") or 0) > 0:
        return float(bud["total"]) * float(s["risk_pct_of_equity"]) / 100 / 0.005     # → risk_pct 0.005 × base = 0.5% of equity
    return float(bud.get("usd") or 0)


def cfg(ov: dict | None) -> dict | None:
    k = (ov or {}).get(KEY)
    return k if isinstance(k, dict) and k.get("on") else None


def _closed(ctx, inst_id: str, bar: str, n: int) -> list:
    d = ctx.get("/api/v5/market/candles", {"instId": inst_id, "bar": bar, "limit": str(n)}, signed=False) or []
    return sorted((int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in d if len(r) < 9 or str(r[8]) == "1")


def _stage3_stop(ctx, inst_id: str, px: float) -> float | None:
    from ..agents import reentry as RE
    rows = _closed(ctx, inst_id, "4H", 60)
    if len(rows) < 20:
        return None
    a = RE.atr(rows)
    pl = RE.pivots_low(rows)
    stop = (pl[-1][1] if pl else min(r[3] for r in rows[-12:])) - 0.3 * a
    if stop >= px * 0.995:
        return None
    return max(stop, px * 0.94)


def _open(ctx, FU, ap, st, k, coin: str, stop: float, tp: float | None, bud: float, now: int, seq: int, sleep, log, stage: str,
          frac: float = 1.0) -> dict:
    inst_id = f"{coin}-USDT-SWAP"
    inst = ctx.inst(inst_id)
    if not inst:
        return {"coin": coin, "skip": "нет свопа"}
    tk = ctx.ticker(inst_id) or {}
    bid, ask = float(tk.get("bidPx") or tk.get("last") or 0), float(tk.get("askPx") or tk.get("last") or 0)
    if not ask:
        return {"coin": coin, "skip": "нет цены"}
    tick = float(inst["tickSz"])
    worst = ap.ceil_to(ask * (1 + SLIP), tick)
    stop = FU._round_px(stop, tick, True)
    if worst <= stop * 1.002:
        return {"coin": coin, "skip": f"цена {ask} у стопа {stop}"}
    lev = max(1, min(int(k.get("lev_max") or 3), int(float(inst.get("lever") or 3))))
    risk_usd = float(k.get("risk_pct") or 0.005) * bud * frac
    if k.get("_cap_usd") is not None:                     # 03.12 20:21 (owner_sizing_1203): all open owner risk ≤ 3 % of the equity
        room = float(k["_cap_usd"]) - open_risk(ctx, st)
        if room < risk_usd * 0.2:
            return {"coin": coin, "skip": f"общий риск у предела {float(k['_cap_usd']):.0f} $"}
        risk_usd = min(risk_usd, room)
    coins = risk_usd / (worst - stop)
    avail = ctx.avail_usdt()
    if coins * worst > avail * 0.9 * lev:
        coins = max(0.0, avail * 0.9 * lev) / worst
    ct, lot, mn = float(inst["ctVal"]), float(inst["lotSz"]), float(inst["minSz"])
    sz = ap.floor_to(coins / ct, lot)
    if sz < mn:
        return {"coin": coin, "skip": f"меньше минимума OKX ({inst['minSz']})"}
    if tp is None and stage == "3":
        tp = worst + 2 * (worst - stop)                     # stage 3: the first target at 2R
    s = {"sz": ap.fmt(sz, inst["lotSz"]), "stop": stop, "tp": FU._round_px(tp, tick, True) if tp and tp > worst else None}
    lev = ensure_lev(ctx, FU, inst_id, lev, st, now, log)
    if not lev:
        return {"coin": coin, "skip": "плечо не выставилось (OKX 59668: висят чужие условные ордера на этом инструменте)"}
    f = FU.fill(ctx, FU.entry_body(ctx, inst_id, inst, True, s, SLIP, FU._cid("cnqow", now, seq), FU._cid("cnqos", now, seq), bid, ask), sleep)
    rec = {"coin": coin, "inst": inst_id, "stage": stage, "t": now, "sz": sz, "coins": round(sz * ct, 8), "filled": f["filled"],
           "avg_px": f["avg_px"], "stop": stop, "tp": s["tp"], "lev": lev, "risk_usd": round(f["filled"] * ct * max(0.0, f["avg_px"] - stop), 2),
           "ordId": f["ordId"], "state": f["state"]}
    st.setdefault("own", {}).setdefault("fills", []).append(rec)
    log({"ev": "owner_entry", **rec})
    return rec


ALGO_TYPES = ("conditional", "oco", "move_order_stop", "trigger")
OURS = ("cnqos", "cnqow", "cnqfs", "cnqhs", "cnqht", "cnqcs", "cnqct")            # the owner entries' attached stops / targets and the desk stops (ours only)


def _cur_lev(ctx, inst_id: str, long: bool = True) -> int | None:
    try:
        rows = ctx.get("/api/v5/account/leverage-info", {"instId": inst_id, "mgnMode": "isolated"}) or []
    except Exception:  # noqa: BLE001
        return None
    for r in rows:
        if str(r.get("posSide") or "net") in ("long" if long else "short", "net"):
            try:
                return int(float(r.get("lever")))
            except (TypeError, ValueError):
                return None
    return None


def orphan_algos(ctx, inst_id: str, long: bool = True) -> tuple[list, list]:
    """04.12 00:00 (OKX 59668 on set-leverage): the pending algo orders on this instrument → (ours with no position behind them,
    everything else — reported, never touched)"""
    try:
        pos = ctx.positions(fresh=True) or {}
    except Exception:  # noqa: BLE001
        return [], []
    p = pos.get(inst_id)
    has_pos = bool(p and (p.get("long") == long))
    mine, other = [], []
    for typ in ALGO_TYPES:
        try:
            rows = ctx.get("/api/v5/trade/orders-algo-pending", {"ordType": typ, "instType": "SWAP", "instId": inst_id}) or []
        except Exception:  # noqa: BLE001
            continue
        for a in rows:
            if a.get("instId") != inst_id or not a.get("algoId"):
                continue
            cid = str(a.get("algoClOrdId") or "")
            ps = str(a.get("posSide") or "net")
            same_side = ps == ("long" if long else "short") or (ps == "net" and str(a.get("side")) == ("sell" if long else "buy"))
            rec = {"algoId": a["algoId"], "type": typ, "cid": cid, "posSide": ps, "side": a.get("side"), "sl": a.get("slTriggerPx"),
                   "tp": a.get("tpTriggerPx"), "sz": a.get("sz")}
            (mine if cid.startswith(OURS) and same_side and not has_pos else other).append(rec)
    return mine, other


def ensure_lev(ctx, FU, inst_id: str, lev: int, st: dict, now: int, log, long: bool = True) -> int:
    """the leverage for a new owner long → the leverage used (0 = do not open). Already at ≤ lev → no call at all. OKX 59668 (pending
    algo orders block a leverage change) → cancel ONLY our orphaned ones (no position behind them) and try once more; a non-ours or
    a live one is reported and the entry skipped rather than opened above the approved leverage."""
    own = st.setdefault("own", {})
    cur = _cur_lev(ctx, inst_id, long)
    if cur is not None and cur == lev:
        return lev
    try:
        FU.set_leverage(ctx, inst_id, lev, long)
        return lev
    except Exception as e:  # noqa: BLE001
        if "59668" not in str(e):
            raise
    mine, other = orphan_algos(ctx, inst_id, long)
    if mine:
        try:
            ctx.post("/api/v5/trade/cancel-algos", [{"instId": inst_id, "algoId": a["algoId"]} for a in mine])
        except Exception as e:  # noqa: BLE001
            log({"ev": "owner_orphan_cancel_error", "inst": inst_id, "error": str(e)[:200]})
        try:
            ctx.forget(inst_id)
        except Exception:  # noqa: BLE001
            pass
    log({"ev": "owner_orphan_algos", "inst": inst_id, "cancelled": mine, "left": other})
    own.setdefault("alerts", []).append({"t": now, "text": f"{inst_id.split('-')[0]}: плечо блокировали условные ордера — отменено наших "
                                         f"«сирот» (без позиции) {len(mine)}" + (f"; не тронуто чужих / живых {len(other)}: "
                                         + ", ".join(f"{a['type']} {a['cid'] or a['algoId']} sl {a['sl']} tp {a['tp']}" for a in other[:4]) if other else "")})
    try:
        FU.set_leverage(ctx, inst_id, lev, long)
        return lev
    except Exception as e:  # noqa: BLE001
        if cur is not None and cur <= lev:
            return cur                     # the leverage already in place is not above the approved one → keep it
        log({"ev": "owner_lev_failed", "inst": inst_id, "error": str(e)[:200]})
        return 0


def open_risk(ctx, st: dict) -> float:
    """the $ at risk of the owner's fills whose coin still holds a long on OKX (conservative: a coin with a closed target half counts whole)"""
    try:
        pos = ctx.positions(fresh=True) or {}
    except Exception:  # noqa: BLE001 — unknown → assume every fill is still open
        pos = None
    tot = 0.0
    for f in (st.get("own") or {}).get("fills") or []:
        if not f.get("filled"):
            continue
        p = pos.get(f.get("inst") or f"{f['coin']}-USDT-SWAP") if pos is not None else {"long": True}
        if p and p.get("long"):
            tot += float(f.get("risk_usd") or 0)
    return tot


def _atr_stop(ctx, coin: str, mult: float = 1.5) -> float | None:
    """today's (UTC) low − mult × the 1h ATR"""
    from ..agents import reentry as RE
    rows = _closed(ctx, f"{coin}-USDT-SWAP", "1H", 48)
    if len(rows) < 20:
        return None
    day0 = rows[-1][0] // 86_400_000 * 86_400_000
    lo = min(r[3] for r in rows if r[0] >= day0) if any(r[0] >= day0 for r in rows) else rows[-1][3]
    return lo - mult * RE.atr(rows)


def step_now(ctx, FU, ap, st: dict, k: dict, bud: float, now: int, sleep, log) -> dict | None:
    """03.12 16:55 (owner, real money: «Возвращаем наши позиции лонговые»): every coin at once, ONCE — half with the first target
    (BTC tp_btc-equivalent) attached, half as the runner on the stop only"""
    own = st.setdefault("own", {})
    stages = own.setdefault("stages", {})
    nw = k.get("now") or {}
    if not nw or "now" in stages:
        return None
    btc_last = float((ctx.ticker("BTC-USDT-SWAP") or {}).get("last") or 0)
    tp_btc = float(k.get("tp_btc") or 54000)
    recs, seq = [], 800
    coins = [(c, float(x)) for c, x in (nw.get("stops") or {}).items()]
    for c in nw.get("atr_coins") or []:
        try:
            sp = _atr_stop(ctx, c, float(nw.get("atr_mult") or 1.5))
        except Exception:  # noqa: BLE001
            sp = None
        if sp:
            coins.append((c, sp))
        else:
            recs.append({"coin": c, "skip": "нет свечей 1ч для стопа"})
    for coin, stop in coins:
        px = float((ctx.ticker(f"{coin}-USDT-SWAP") or {}).get("last") or 0)
        tp = (tp_btc if coin == "BTC" else px * tp_btc / btc_last) if px and btc_last else None
        for part, t_ in (("цель", tp), ("остаток", None)):
            seq += 1
            try:
                r = _open(ctx, FU, ap, st, k, coin, stop, t_, bud, now, seq, sleep, log, "now", 0.5)
                r["part"] = part
                recs.append(r)
            except Exception as e:  # noqa: BLE001
                recs.append({"coin": coin, "part": part, "error": str(e)[:200]})
                log({"ev": "owner_entry_error", "coin": coin, "stage": "now", "error": str(e)[:200]})
    stages["now"] = {"t": now, "btc": btc_last, "fills": recs}
    own.setdefault("alerts", []).append({"t": now, "text": "Сделки системы — возврат в лонги: " + "; ".join(
        f"{r['coin']} ({r.get('part')}) {r.get('filled', 0)} контр. по {r.get('avg_px')} стоп {r.get('stop')} цель {r.get('tp')}" if r.get("filled")
        else f"{r['coin']}: {r.get('skip') or r.get('error') or r.get('state')}" for r in recs)})
    return {"opened": recs}


BE_FEE = 0.0012          # break-even + the round-trip fees and slippage


def _close_result(ctx, inst_id: str, since: int) -> dict | None:
    """OKX positions-history: the latest long of this instrument closed after `since` → {px, pnl, t}"""
    try:
        rows = ctx.get("/api/v5/account/positions-history", {"instType": "SWAP", "instId": inst_id, "limit": "10"}) or []
    except Exception:  # noqa: BLE001
        return None
    rows = [r for r in rows if int(r.get("uTime") or 0) >= since and str(r.get("direction") or r.get("posSide") or "long") in ("long", "net")]
    if not rows:
        return None
    r = max(rows, key=lambda x: int(x.get("uTime") or 0))
    try:
        return {"px": float(r.get("closeAvgPx")), "pnl": float(r.get("realizedPnl") or r.get("pnl") or 0), "t": int(r.get("uTime"))}
    except (TypeError, ValueError):
        return None


def runners(ctx, FU, ap, st: dict, k: dict, now: int, log, stage: str = "now", rkey: str = "runners") -> list:
    """03.12 (owner's 16:55 plan «then trail»): once a coin's target half has closed, its runner's stop → max(break-even + fees,
    the highest 1h close since entry − atr_mult × the 1h ATR), never lower than before; amended on OKX (ensure_stop)"""
    from ..agents import reentry as RE
    own = st.setdefault("own", {})
    fills = ((own.get("stages") or {}).get(stage) or {}).get("fills") or []
    rs = own.setdefault(rkey, {})
    out = []
    try:
        pos = ctx.positions(fresh=True)
    except Exception:  # noqa: BLE001
        return out
    by = {}
    for f in fills:
        if f.get("filled"):
            by.setdefault(f["coin"], []).append(f)
    for coin, fs in by.items():
        inst_id = f"{coin}-USDT-SWAP"
        p = pos.get(inst_id)
        if not p or not p.get("long"):
            # 04.12 (ETH 1204 stopped out at 07:55 with no alert): the alert went out only for a coin already trailing; now every coin of
            # the stage whose position is gone gets one — with OKX's own close price and result when the history has it
            done = own.setdefault(f"closed_{stage}", {})
            if coin not in done and not (coin in rs and rs[coin].get("closed")):
                done[coin] = now
                res = _close_result(ctx, inst_id, min(int(f.get("t") or 0) for f in fs))
                stop_ = (rs.get(coin) or {}).get("stop") or fs[0].get("stop")
                what = "остаток закрыт" if (rs.get(coin) or {}).get("t") else "позиция закрыта целиком"
                if res:
                    txt = f"Сделка системы {coin} (лонг): {what} на OKX по {res['px']:g} (стоп был {stop_:g}), итог {res['pnl']:+.2f} $"
                else:
                    est = sum(f["filled"] * float((ctx.inst(inst_id) or {}).get("ctVal") or 1) * (float(stop_) - f["avg_px"]) for f in fs)
                    txt = f"Сделка системы {coin} (лонг): {what} на OKX (стоп {stop_:g}), итог ≈ {est:+.2f} $ по стопу"
                own.setdefault("alerts", []).append({"t": now, "text": txt})
                log({"ev": "owner_position_gone", "coin": coin, "stage": stage, **(res or {})})
            if coin in rs and not rs[coin].get("closed"):
                rs[coin]["closed"] = now
                if own.get(f"closed_{stage}", {}).get(coin) != now:
                    what = "остаток закрыт" if rs[coin].get("t") else "позиция закрыта целиком"
                    own.setdefault("alerts", []).append({"t": now, "text": f"Сделка системы {coin} (лонг): {what} на OKX (стоп {rs[coin].get('stop')})"})
            continue
        # 04.12: a full stop before the target half closed left no runner state → no alert (ETH 07:54, BTC 09:50 Kyiv);
        # remember every open coin, so its close is always reported once
        rs.setdefault(coin, {"stop": fs[0].get("stop")}).setdefault("seen", now)
        run = [f for f in fs if f.get("part") == "остаток"]
        tgt = [f for f in fs if f.get("part") == "цель"]
        if not run:
            continue
        held = p["sz"]
        if tgt and held > sum(f["filled"] for f in run) * 1.05:
            continue                                            # the target half is still open → nothing to move yet
        inst = ctx.inst(inst_id) or {}
        tick = float(inst.get("tickSz") or 0.0001)
        entry = sum(f["filled"] * f["avg_px"] for f in run) / sum(f["filled"] for f in run)
        try:
            rows = _closed(ctx, inst_id, "1H", 48)
        except Exception:  # noqa: BLE001
            rows = []
        a = RE.atr(rows) if len(rows) >= 15 else 0.0
        t0 = min(int(f.get("t") or now) for f in run)
        hi = max([r[4] for r in rows if r[0] >= t0 - 3_600_000] or [entry])
        r0 = rs.setdefault(coin, {"stop": run[0]["stop"]})
        be = entry * (1 + BE_FEE)
        trail = hi - float(k.get("trail_atr", 1.5)) * a if a else 0.0
        # 03.12 (lead decision after the break-even test): «half at the target + a 1.5 ATR trail» — no jump to break-even; the trail
        # only ever moves the stop up (be_floor: true in the key brings the old break-even floor back)
        floor = be if k.get("be_floor") else 0.0
        new = FU._round_px(max(floor, trail, float(r0.get("stop") or 0)), tick, True)
        last = float((ctx.ticker(inst_id) or {}).get("last") or 0) or float(p.get("markPx") or 0)
        if last and new >= last * 0.995:
            new = FU._round_px(last * 0.995, tick, True)                        # never a stop at / above the price
        if new <= float(r0.get("stop") or 0) + tick / 2:
            continue
        m = {"inst": inst_id, "side": "LONG", "stop": new, "tp": None, "tick": inst.get("tickSz"), "lot": inst.get("lotSz")}
        try:
            how = FU.ensure_stop(ctx, m, held)
            r0.update(stop=new, hi=hi, atr=round(a, 6), t=now, be=round(be, 6))
            log({"ev": "owner_runner_stop", "coin": coin, "stop": new, "be": round(be, 6), "hi": hi, "how": how})
            own.setdefault("alerts", []).append({"t": now, "text": f"Сделка системы {coin} (лонг, остаток): стоп поднят до {new} (безубыток {be:.6g}, трейлинг 1,5 × ATR 1ч от {hi})"})
            out.append({"coin": coin, "stop": new, "how": how})
        except Exception as e:  # noqa: BLE001
            log({"ev": "owner_runner_stop_error", "coin": coin, "error": str(e)[:200]})
            own.setdefault("alerts", []).append({"t": now, "text": f"Сделка системы {coin} (лонг): стоп не переставился ({str(e)[:120]}) — остаётся {r0.get('stop')}"})
    return out


def _cap(ov, k: dict, bud: float) -> dict:
    bf = (ov or {}).get("be_floor_1204") or {}
    if bf.get("armed") is True:                  # 04.12 08:46 (owner «Да»): after target 1 the runner's stop never below entry + fees
        k = {**k, "be_floor": True}
    sz_ = (ov or {}).get("owner_sizing_1203") or {}
    if sz_.get("risk_pct_of_equity") and sz_.get("max_total_risk_pct"):     # bud is the whole equity here (risk_base)
        return {**k, "_cap_usd": bud * float(sz_["max_total_risk_pct"]) / 100}
    return k


# ── 04.12 (owner 14:50 «Заливай» + «И включай»): rebound_1204 — the post-NFP rebound, SETUP 1 ONLY: «второй тест минимума при фандинге
# < 0» (config/setup_evidence.json post_crash_retest_low_fundneg, n 36, +0.22R). The same detector as the study and the system's own
# sleeve (cn_system.detect_retest_low): after the capitulation day (event_end_utc) the coin's window low L; a bounce ≥ 1.5 ATR1h off
# L; the last CLOSED 1h bar's low within 0.6 % of L, closing green above L; the coin's funding < 0 → entry at market; stop = min(L,
# that low) − 0.3 ATR1h (≤ max_stop_pct); half at 2R, the rest trails 1.5 ATR, never below entry + fees (be_floor). ≤ max_coins in
# the key's order, once each; no entry before not_before_utc; a CLOSED 1h BTC bar below cancel_below → the key is spent.
KEYR = "rebound_1204"


def cfg_rebound(ov: dict | None) -> dict | None:
    k = (ov or {}).get(KEYR)
    return k if isinstance(k, dict) and k.get("armed") is True else None


def _funding(ctx, inst_id: str) -> float | None:
    try:
        d = ctx.get("/api/v5/public/funding-rate", {"instId": inst_id}, signed=False) or [{}]
        return float((d[0] or {}).get("fundingRate"))
    except Exception:  # noqa: BLE001
        return None


def step_rebound(ctx, FU, ap, st: dict, k: dict, bud: float, now: int, sleep, log) -> dict:
    from . import cn_system as CN
    own = st.setdefault("own", {})
    stages = own.setdefault("stages", {})
    S = stages.setdefault("rebound", {"fills": []})
    out = {"stage": "rebound"}
    out["runners"] = runners(ctx, FU, ap, st, k, now, log, stage="rebound", rkey="runners_rebound") if S["fills"] else []
    if S.get("done"):
        return out
    if now >= _ms(k["expires_utc"]):
        S["done"] = now
        own.setdefault("alerts", []).append({"t": now, "text": "Сделки системы — отскок: срок ключа вышел, входов " + ("нет." if not S["fills"] else "больше не будет.")})
        return out
    t_ev = _ms(k["event_end_utc"])
    b1 = [r for r in _closed(ctx, "BTC-USDT-SWAP", "1H", 24) if r[0] >= _ms(k["not_before_utc"]) - H4]
    if b1 and min(r[4] for r in b1) < float(k["cancel_below"]):
        S["done"] = now
        own.setdefault("alerts", []).append({"t": now, "text": f"Сделки системы — отскок отменён: часовое закрытие BTC ниже {float(k['cancel_below']):g} — уклон в шорт, новых входов нет."})
        return out
    if now < _ms(k["not_before_utc"]):
        out["why"] = "до 16:00 Киев (NFP) входов нет"
        return out
    taken = {f["coin"] for f in S["fills"] if f.get("filled")}
    seen = S.setdefault("seen", {})
    try:
        pos = ctx.positions(fresh=True) or {}
    except Exception:  # noqa: BLE001
        pos = {}
    for coin in k.get("coins") or ["ETH", "SOL", "BTC"]:
        if len(taken) >= int(k.get("max_coins", 2)):
            break
        if coin in taken:
            continue
        inst_id = f"{coin}-USDT-SWAP"
        try:
            h1 = _closed(ctx, inst_id, "1H", 100)
        except Exception:  # noqa: BLE001
            continue
        fr = _funding(ctx, inst_id)
        sg = CN.detect_retest_low(h1, t_ev, fr)
        if not sg or seen.get(coin) == sg["t"]:
            continue
        seen[coin] = sg["t"]
        if pos.get(inst_id):
            S.setdefault("skips", {})[coin] = "на инструменте уже есть позиция"
            continue
        px = float((ctx.ticker(inst_id) or {}).get("last") or 0)
        stop = sg["stop"]
        if not px or stop >= px or (px - stop) / px > float(k.get("max_stop_pct", 6)) / 100:
            S.setdefault("skips", {})[coin] = f"стоп {stop:.6g} дальше {k.get('max_stop_pct', 6)} % или выше цены {px}"
            continue
        recs = []
        for n, (part, t_) in enumerate((("цель", px + 2 * (px - stop)), ("остаток", None))):
            r = _open(ctx, FU, ap, st, k, coin, stop, t_, bud, now, 1500 + 10 * len(S["fills"]) + n, sleep, log, "rebound", 0.5)
            r["part"] = part
            recs.append(r)
            if r.get("skip") and not r.get("filled"):
                break
        S["fills"] += recs
        if any(f.get("filled") for f in recs):
            taken.add(coin)
            own.setdefault("alerts", []).append({"t": now, "text": f"Сделки системы — отскок (второй тест минимума {sg['low']:.6g}, фандинг {fr:+.4%}): лонг {coin} " + "; ".join(
                f"({f.get('part')}) {f.get('filled')} контр. по {f.get('avg_px')}, стоп {f.get('stop'):.6g}, цель {('%.6g' % f['tp']) if f.get('tp') else 'трейлинг 1,5 ATR, не ниже входа'}, риск {f.get('risk_usd')} $"
                for f in recs if f.get("filled"))})
    if len(taken) >= int(k.get("max_coins", 2)):
        S["done"] = now
    return out


def step(ctx, FU, ap, st: dict, ov: dict, bud: float, now: int, sleep, log) -> dict | None:
    r1204 = None
    k4 = cfg1204(ov)
    if k4:
        r1204 = step_1204(ctx, FU, ap, st, _cap(ov, k4, bud), bud, now, sleep, log)
    kr = cfg_rebound(ov)
    if kr:
        rr = step_rebound(ctx, FU, ap, st, _cap(ov, kr, bud), bud, now, sleep, log)
        r1204 = {**(r1204 or {}), "rebound": rr}
    k = cfg(ov)
    if not k:
        return {"1204": r1204} if r1204 is not None else None
    k = _cap(ov, k, bud)
    if k.get("now"):
        r = step_now(ctx, FU, ap, st, k, bud, now, sleep, log) or {}
        r["runners"] = runners(ctx, FU, ap, st, k, now, log)
        if r1204 is not None:
            r["1204"] = r1204
        return r
    own = st.setdefault("own", {})
    stages = own.setdefault("stages", {})
    btc = ctx.ticker("BTC-USDT-SWAP") or {}
    last = float(btc.get("last") or 0)
    m15 = _closed(ctx, "BTC-USDT-SWAP", "15m", 3)
    h4 = _closed(ctx, "BTC-USDT-SWAP", "4H", 3)
    c15 = m15[-1][4] if m15 else 0.0
    lvl = float(k.get("btc_min") or 52200)
    out = {"btc": last, "c15": c15, "h4": h4[-1] if h4 else None, "opened": [], "why": None}
    own["last_check"] = {"t": now, "btc": last, "c15": c15, "c4h": h4[-1][4] if h4 else None, "c4h_t": h4[-1][0] if h4 else None}
    seq = 900

    def run(stage, coins_stops, tp_fn):
        nonlocal seq
        recs = []
        for coin, stop in coins_stops:
            seq += 1
            try:
                recs.append(_open(ctx, FU, ap, st, k, coin, stop, tp_fn(coin), bud, now, seq, sleep, log, stage))
            except Exception as e:  # noqa: BLE001 — one coin's refusal never stops the others; it is reported
                recs.append({"coin": coin, "error": str(e)[:200]})
                log({"ev": "owner_entry_error", "coin": coin, "stage": stage, "error": str(e)[:200]})
        stages[stage] = {"t": now, "btc": last, "c15": c15, "fills": recs}
        out["opened"] += recs
        st.setdefault("own", {}).setdefault("alerts", []).append({"t": now, "text": f"Сделки системы, этап {stage}: " + "; ".join(
            f"{r['coin']} {r.get('filled', 0)} контр. по {r.get('avg_px')} стоп {r.get('stop')} цель {r.get('tp')}" if r.get("filled")
            else f"{r['coin']}: {r.get('skip') or r.get('error') or r.get('state')}" for r in recs)})

    tp_btc = float(k.get("tp_btc") or 53750)

    def tp_eq(coin):
        if coin == "BTC" or not last:
            return tp_btc
        px = float((ctx.ticker(f"{coin}-USDT-SWAP") or {}).get("last") or 0)
        return px * tp_btc / last if px else None
    s1 = k.get("stage1") or {}
    if "1" not in stages:
        if last >= lvl and c15 >= lvl:
            run("1", [(c, float(x)) for c, x in (s1.get("stops") or {}).items()], tp_eq)
        else:
            out["why"] = f"этап 1 ждёт: BTC {last} / закрытие 15м {c15} — нужно ≥ {lvl:g} оба"
        return out
    s2 = k.get("stage2") or {}
    t2 = int(s2.get("bar_from_ms") or 0)
    if "2" not in stages and h4 and h4[-1][0] >= t2 and h4[-1][4] >= lvl:
        run("2", [(c, float(x)) for c, x in (s1.get("stops") or {}).items()], tp_eq)
        return out
    s3 = k.get("stage3") or {}
    if "3" not in stages and h4 and h4[-1][4] >= float(s3.get("btc_4h_close") or 54000):
        cs = []
        for c in s3.get("coins") or []:
            px = float((ctx.ticker(f"{c}-USDT-SWAP") or {}).get("last") or 0)
            sp = _stage3_stop(ctx, f"{c}-USDT-SWAP", px) if px else None
            if sp:
                cs.append((c, sp))
        run("3", cs, lambda c: None)
    return out


def resumed_dca(env=None) -> bool:
    """stage 2 done → the DCA pause lifts (long-only)"""
    try:
        from . import okx_futures as FU
        return "2" in ((FU.load_state(env).get("own") or {}).get("stages") or {})
    except Exception:  # noqa: BLE001
        return False


# ── 03.12 22:37 Kyiv (owner: «Да», real money): owner_entries_1204 — BTC / ETH / SOL longs IF the Kyiv 4h bar 20:00–24:00
# (18:00–22:00 UTC) closes above 52 900. OKX 4H bars start at 0/4/8/… UTC, so that bar is built from the four 1H bars 18–21 UTC: its
# close = the close of the 21:00 UTC 1H bar. Stops: the 1h swing low since 18:00 UTC − buffer × ATR1h; half with target 1 (BTC 55 000;
# ETH / SOL their bounce peak since 12:00 UTC), the rest trails 1.5 × ATR1h (runners, own state); at 13:00 UTC 04.12 (30 min before
# NFP) every open stop → max(stop, entry, price − 1 ATR1h). Expires unused at 22:15 UTC 03.12 if the condition fails / never shows.
KEY4 = "owner_entries_1204"


def cfg1204(ov: dict | None) -> dict | None:
    k = (ov or {}).get(KEY4)
    return k if isinstance(k, dict) and k.get("armed") is True else None


def _ms(iso: str) -> int:
    import datetime as _dt
    return int(_dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp() * 1000)


def open_1204(ctx, FU, ap, st: dict, k: dict, coin: str, pos: dict, bud: float, now: int, seq: int, sleep, log) -> list:
    """one coin of owner_entries_1204: two halves (target 1 / the trailed rest) → the fill records"""
    from ..agents import reentry as RE
    cond = k.get("condition") or {}
    bar_from, last_bar = _ms(cond["bar_from_utc"]), _ms(cond["last_1h_bar_utc"])
    inst_id = f"{coin}-USDT-SWAP"
    p = pos.get(inst_id)
    if p and p.get("long"):          # a long of the 16:55 plan is still open: its stops would mix with the new one on OKX
        return [{"coin": coin, "skip": "прежний лонг ещё открыт — новый не открываю (стопы смешались бы)"}]
    recs = []
    try:
        h1 = _closed(ctx, inst_id, "1H", 48)
        a = RE.atr(h1)
        lows = [r[3] for r in h1 if bar_from <= r[0] <= last_bar]
        stop = min(lows) - float(k.get("stop_buffer_atr", 0.2)) * a if lows and a else None
        px = float((ctx.ticker(inst_id) or {}).get("last") or 0)
        if not stop or not px or stop >= px:
            return [{"coin": coin, "skip": f"нет стопа (минимум {min(lows) if lows else '—'}, цена {px})"}]
        if (px - stop) / px > float(k.get("max_stop_pct", 8)) / 100:
            return [{"coin": coin, "skip": f"стоп дальше {k.get('max_stop_pct', 8)} %"}]
        tp = (k.get("tp") or {}).get(coin)
        if tp is None:
            pk_from = _ms(k.get("peak_from_utc") or cond["bar_from_utc"])
            tp = max([r[2] for r in h1 if r[0] >= pk_from] or [0])
        tp = float(tp or 0)
        if tp <= px * 1.003:
            tp = px + 2 * (px - stop)                       # the peak is already behind the price → 2R
        for part, t_ in (("цель", tp), ("остаток", None)):
            seq += 1
            r = _open(ctx, FU, ap, st, k, coin, stop, t_, bud, now, seq, sleep, log, "1204", 0.5)
            r["part"] = part
            if part == "цель":
                r["tp1"] = round(tp, 6)
            recs.append(r)
            if r.get("skip") and not r.get("filled"):
                break                                       # the leverage / cap refused this coin: not the second half either
    except Exception as e:  # noqa: BLE001
        recs.append({"coin": coin, "error": str(e)[:200]})
        log({"ev": "owner_entry_error", "coin": coin, "stage": "1204", "error": str(e)[:200]})
    return recs


def retry_1204(ctx, FU, ap, st: dict, k: dict, S: dict, bud: float, now: int, sleep, log) -> dict | None:
    """04.12 00:00 (coordinator, the owner's approval covers BTC): a coin whose entry failed is retried once the blocking orders are
    cleared — only while the price is above the level, at most «max_above_close_pct» over the 22:00 UTC close, and before its own expiry"""
    rt = k.get("retry") or {}
    own = st.setdefault("own", {})
    out = {}
    for coin, r in rt.items():
        fs = [f for f in S.get("fills") or [] if f.get("coin") == coin]
        if any(f.get("filled") for f in fs) or S.get(f"retry_{coin}_done"):
            continue
        inst_id = f"{coin}-USDT-SWAP"
        px = float((ctx.ticker(inst_id) or {}).get("last") or 0)
        lo, hi = float(r["min_px"]), float(r["close_ref"]) * (1 + float(r.get("max_above_close_pct", 2)) / 100)
        why = None
        if now >= _ms(r["until_utc"]):
            why = f"срок повтора вышел ({r.get('until_ru') or r['until_utc']}), цена {px:g}"
        elif not px:
            continue
        elif px <= lo:
            why = None if now < _ms(r["until_utc"]) else f"цена {px:g} не выше {lo:g}"
            if why is None:
                out[coin] = f"ждём: цена {px:g} ≤ {lo:g}"
                continue
        elif px > hi:
            out[coin] = f"ждём: цена {px:g} выше {hi:.0f} (не догоняем)"
            continue
        if why:
            S[f"retry_{coin}_done"] = now
            own.setdefault("alerts", []).append({"t": now, "text": f"{coin} пропущен: {why}."})
            out[coin] = why
            continue
        try:
            pos = ctx.positions(fresh=True) or {}
        except Exception:  # noqa: BLE001
            pos = {}
        recs = open_1204(ctx, FU, ap, st, k, coin, pos, bud, now, 1300 + int(S.get(f"retry_{coin}_n", 0)) * 10, sleep, log)
        S[f"retry_{coin}_n"] = int(S.get(f"retry_{coin}_n", 0)) + 1
        if any(f.get("filled") for f in recs):
            S["fills"] = [f for f in S.get("fills") or [] if f.get("coin") != coin] + recs
            S[f"retry_{coin}_done"] = now
            own.setdefault("alerts", []).append({"t": now, "text": f"{coin} открыт повторно (после снятия блокирующих ордеров): " + "; ".join(
                f"({f.get('part')}) {f.get('filled', 0)} контр. по {f.get('avg_px')}, стоп {f.get('stop')}, цель {f.get('tp') or 'трейлинг 1,5 ATR'}, риск {f.get('risk_usd')} $"
                for f in recs if f.get("filled"))})
        elif S[f"retry_{coin}_n"] >= int(r.get("tries", 3)):
            S[f"retry_{coin}_done"] = now
            own.setdefault("alerts", []).append({"t": now, "text": f"{coin} пропущен: " + "; ".join(str(f.get("skip") or f.get("error") or f.get("state")) for f in recs)})
        out[coin] = recs
    return out or None


def step_1204(ctx, FU, ap, st: dict, k: dict, bud: float, now: int, sleep, log) -> dict:
    from ..agents import reentry as RE
    own = st.setdefault("own", {})
    stages = own.setdefault("stages", {})
    S = stages.get("1204")
    cond = k.get("condition") or {}
    bar_from, last_bar, lvl = _ms(cond["bar_from_utc"]), _ms(cond["last_1h_bar_utc"]), float(cond["btc_close_above"])
    exp_t = _ms(k["expires_utc"])
    out = {"stage": "1204"}
    if S is None:
        rows = [r for r in _closed(ctx, "BTC-USDT-SWAP", "1H", 8) if r[0] == last_bar]
        if not rows:
            if now >= exp_t:
                stages["1204"] = {"t": now, "skip": "нет закрытой свечи к сроку"}
                own.setdefault("alerts", []).append({"t": now, "text": "Сделки системы 04.12: условие не выполнено (закрытая свеча 20:00–24:00 Киев не получена к 00:15) — входа нет."})
            out["why"] = "ждём закрытия 4ч 20:00–24:00 Киев"
            own["last_check"] = {"t": now, "key": KEY4, "armed": True, "why": out["why"], "level": lvl}    # the owner-only pulse shows it
            return out
        c4 = rows[0][4]
        if c4 <= lvl or now >= exp_t:
            stages["1204"] = {"t": now, "skip": f"закрытие {c4} ≤ {lvl:g}" if c4 <= lvl else "срок вышел", "c4": c4}
            own.setdefault("alerts", []).append({"t": now, "text": f"Сделки системы 04.12: условие не выполнено — 4ч 20:00–24:00 Киев закрылась на {c4:g} "
                                                 f"(нужно выше {lvl:g}). Входа нет, ключ истёк."})
            return {**out, "skip": stages["1204"]["skip"]}
        try:
            pos = ctx.positions(fresh=True) or {}
        except Exception:  # noqa: BLE001
            pos = {}
        recs, seq = [], 1200
        for coin in k.get("coins") or ["BTC", "ETH", "SOL"]:
            seq += 10
            recs += open_1204(ctx, FU, ap, st, k, coin, pos, bud, now, seq, sleep, log)
        stages["1204"] = {"t": now, "c4": c4, "fills": recs}
        own.setdefault("alerts", []).append({"t": now, "text": f"Сделки системы 04.12 открыты (4ч 20:00–24:00 Киев закрылась на {c4:g} > {lvl:g}): " + "; ".join(
            f"{r['coin']} ({r.get('part')}) {r.get('filled', 0)} контр. по {r.get('avg_px')}, стоп {r.get('stop')}, цель {r.get('tp') or 'трейлинг 1,5 ATR'}"
            f", риск {r.get('risk_usd')} $" if r.get("filled") else f"{r['coin']}: {r.get('skip') or r.get('error') or r.get('state')}" for r in recs)})
        out["opened"] = recs
        return out
    if not S.get("fills"):
        return {**out, "skip": S.get("skip")}
    rr = retry_1204(ctx, FU, ap, st, k, S, bud, now, sleep, log)
    if rr:
        out["retry"] = rr
    out["runners"] = runners(ctx, FU, ap, st, k, now, log, stage="1204", rkey="runners1204")
    pn = k.get("pre_nfp") or {}
    if pn.get("t_utc") and now >= _ms(pn["t_utc"]) and not S.get("pre_nfp_done"):
        S["pre_nfp_done"] = now
        out["pre_nfp"] = pre_nfp(ctx, FU, st, S, float(pn.get("atr_mult", 1.0)), now, log)
    return out


def pre_nfp(ctx, FU, st: dict, S: dict, mult: float, now: int, log) -> list:
    """30 min before NFP: every open 1204 long's stop → max(its stop, entry, price − mult × ATR1h), never at / above the price"""
    from ..agents import reentry as RE
    own = st.setdefault("own", {})
    rs = own.setdefault("runners1204", {})
    try:
        pos = ctx.positions(fresh=True)
    except Exception:  # noqa: BLE001
        return []
    out = []
    by = {}
    for f in S.get("fills") or []:
        if f.get("filled"):
            by.setdefault(f["coin"], []).append(f)
    for coin, fs in by.items():
        inst_id = f"{coin}-USDT-SWAP"
        p = pos.get(inst_id)
        if not p or not p.get("long"):
            continue
        inst = ctx.inst(inst_id) or {}
        tick = float(inst.get("tickSz") or 0.0001)
        entry = sum(f["filled"] * f["avg_px"] for f in fs) / sum(f["filled"] for f in fs)
        a = RE.atr(_closed(ctx, inst_id, "1H", 30))
        last = float((ctx.ticker(inst_id) or {}).get("last") or 0) or float(p.get("markPx") or 0)
        cur = max(float((rs.get(coin) or {}).get("stop") or 0), max(float(f.get("stop") or 0) for f in fs))
        # 04.12 08:46 (owner «Да»): price below entry → one hourly ATR under the price (not at the entry); at / above entry → not below entry
        soft = last - mult * a if a else 0.0
        new = max(cur, soft) if last < entry else max(cur, entry, soft)
        capped = False
        if last and new >= last * 0.995:
            new, capped = last * 0.995, True
        new = FU._round_px(new, tick, True)
        if new <= cur + tick / 2:
            continue
        held = p["sz"]
        tgt_open = held > sum(f["filled"] for f in fs if f.get("part") == "остаток") * 1.05
        tp = next((f.get("tp") for f in fs if f.get("part") == "цель" and f.get("tp")), None) if tgt_open else None
        m = {"inst": inst_id, "side": "LONG", "stop": new, "tp": tp, "tick": inst.get("tickSz"), "lot": inst.get("lotSz")}
        try:
            how = FU.ensure_stop(ctx, m, held)
            rs.setdefault(coin, {})["stop"] = new
            log({"ev": "owner_pre_nfp_stop", "coin": coin, "stop": new, "how": how})
            own.setdefault("alerts", []).append({"t": now, "text": f"Сделка системы {coin} (лонг): перед NFP стоп подтянут до {new:g}"
                                                 + (" (цена ниже входа — стоп у самой цены)" if capped else "")})
            out.append({"coin": coin, "stop": new})
        except Exception as e:  # noqa: BLE001
            own.setdefault("alerts", []).append({"t": now, "text": f"Сделка системы {coin} (лонг): стоп перед NFP не переставился ({str(e)[:120]})"})
    return out


def status(st: dict, env=None, now: int = 0) -> None:
    """owner-only status (data/owner_entry.json next to dca_real.json): the fills, stops and alerts — the API relays the alerts once"""
    import json
    import os
    try:
        e = os.environ if env is None else env
        d = e.get("CNQ_DATA_DIR") or "data"
        os.makedirs(d, exist_ok=True)
        own = st.get("own") or {}
        p = os.path.join(d, "owner_entry.json")
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"t": now, "stages": own.get("stages"), "last_check": own.get("last_check"), "runners": own.get("runners"),
                       "runners1204": own.get("runners1204"),
                       "alerts": (own.get("alerts") or [])[-20:]},
                      f, ensure_ascii=False, default=str)
        os.replace(p + ".tmp", p)
    except Exception:  # noqa: BLE001
        pass
