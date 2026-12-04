"""«Система CRYPTO NOVA AI» on the real account (owner 04.12.2026 08:35 / 08:42: «система должна торговать сама — немножко от китов,
немножко от уровней, немножко DCA, немножко самостоятельно», with our analytics, news and filters). config/owner_overrides.json
«cn_system_1204». BUILT, NOT ARMED: nothing here places an order until the key AND the sleeve are "armed": true (the owner's yes).
Runs inside the futures pass (okx_futures.step), on the same account, lease and kill switch.

Sleeves (each its own size, max open and kill switch):
  dca     the real DCA pilot (dca_real_1202) — unchanged; listed here for the evening line and the weekly cap only;
  levels  the levels paper desk's NEW entries (<levels dir>/state.json «open») → a real entry at market if the price is still within
          max_slip_pct of the paper entry, the paper stop, half at the paper target, the rest on an OKX trailing stop;
  whales  copies of the whales on the sleeve's «allow» list only (web/whales_live.json desk «open»), our 1.5 × ATR1h stop, ≤ ×3; the
          copy closes when the whale closes;
  own     the evidence-gated setups (config/setup_evidence.json allowed, n ≥ 30, exp > 0): today «post_crash_retest_low_fundneg» —
          the live detector below, the same rules as scripts/research/post_crash_setups.py.
Global gates before ANY entry (every refusal is logged in st["cn"]["vetoes"]):
  the key / sleeve armed; the sleeve not paused by its kill switch (realized ≤ kill_usd); the weekly cap (realized since Monday
  00:00 UTC ≤ weekly_loss_cap_usd → every sleeve pauses, the owner is asked); total open risk ≤ max_total_risk_pct of the equity;
  max open per sleeve; no position of anything else on that instrument (the DCA pilot and the owner entries share the account);
  the news blackout (± blackout_min around NFP / FOMC / CPI from scripts/macro_events.json); the analytics veto — a severe news shock
  against the side within shock_window_min, or the criteria board's score strongly against the side (|score| ≥ board_veto)."""
from __future__ import annotations

import datetime as _dt
import json
import os
import time

KEY = "cn_system_1204"
SLIP = 0.004
H, DAY = 3_600_000, 86_400_000
LABEL = "Система CRYPTO NOVA AI"
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
DEFAULTS = {"max_total_risk_pct": 3, "weekly_loss_cap_usd": -300, "blackout_min": 30, "blackout_types": ["NFP", "FOMC", "FOMC_PRESSER", "CPI"],
            "veto": {"on": True, "shock_min_severity": 4, "shock_window_min": 60, "board_veto": 1.5}, "lev_max": 3}


# ── config ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def cfg(ov: dict | None) -> dict | None:
    k = (ov or {}).get(KEY)
    if not isinstance(k, dict):
        return None
    g = {**DEFAULTS, **(k.get("global") or {})}
    g["veto"] = {**DEFAULTS["veto"], **((k.get("global") or {}).get("veto") or {})}
    return {**k, "global": g}


def armed(ov: dict | None) -> dict | None:
    k = cfg(ov)
    return k if k and k.get("armed") is True else None


def sleeve_on(k: dict, s: str) -> bool:
    return bool(k and k.get("armed") is True and ((k.get("sleeves") or {}).get(s) or {}).get("armed") is True)


# ── the ledger ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def led(st: dict) -> dict:
    c = st.setdefault("cn", {})
    for x, v in (("trades", []), ("vetoes", []), ("paused", {}), ("seen", {}), ("alerts", [])):
        c.setdefault(x, v)
    return c


def alert(st: dict, now: int, text: str) -> None:
    c = led(st)
    c["alerts"] = (c["alerts"] + [{"t": now, "text": f"{LABEL}: {text}"}])[-40:]


def veto(st: dict, now: int, sleeve: str, coin: str, side: str, why: str) -> None:
    c = led(st)
    c["vetoes"] = (c["vetoes"] + [{"t": now, "sleeve": sleeve, "coin": coin, "side": side, "why": why}])[-300:]


def week_start(now: int) -> int:
    d = _dt.datetime.fromtimestamp(now / 1000, _dt.timezone.utc)
    m = (d - _dt.timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(m.timestamp() * 1000)


def realized(st: dict, sleeve: str | None = None, since: int = 0) -> float:
    return round(sum(float(t.get("pnl") or 0) for t in led(st)["trades"] if t.get("closed_t") and int(t["closed_t"]) >= since
                     and (sleeve is None or t["sleeve"] == sleeve)), 2)


def open_trades(st: dict, sleeve: str | None = None) -> list:
    return [t for t in led(st)["trades"] if not t.get("closed_t") and (sleeve is None or t["sleeve"] == sleeve)]


# ── the gates ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def macro_events(path: str | None = None) -> list:
    out = []
    try:
        for e in json.load(open(path or os.path.join(ROOT, "scripts", "macro_events.json"), encoding="utf-8"))["events"]:
            if e.get("utc"):
                out.append((int(_dt.datetime.strptime(e["utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=_dt.timezone.utc).timestamp() * 1000), e.get("type")))
    except Exception:  # noqa: BLE001
        pass
    return out


def blackout(now: int, events: list, minutes: float, types: list) -> str | None:
    for t, typ in events:
        if typ in types and abs(now - t) <= minutes * 60_000:
            return f"{typ} {_dt.datetime.fromtimestamp(t / 1000, _dt.timezone.utc):%d.%m %H:%M} UTC ± {minutes:g} мин"
    return None


def analytics_veto(side: str, now: int, shocks: list, board_score: float | None, v: dict) -> str | None:
    """a severe news shock against the side within the window, or the criteria board strongly against it → the reason, else None"""
    if not v.get("on", True):
        return None
    against = "bear" if side == "LONG" else "bull"
    for s in reversed(shocks or []):
        if now - int(s.get("seen_t") or 0) > float(v["shock_window_min"]) * 60_000:
            continue
        if s.get("direction") == against and int(s.get("severity") or 0) >= int(v["shock_min_severity"]):
            return f"новость против ({s.get('category')}, сила {s.get('severity')}): {str(s.get('title') or '')[:80]}"
    if board_score is not None:
        thr = float(v["board_veto"])
        if side == "LONG" and board_score <= -thr:
            return f"доска критериев сильно против лонга ({board_score:+.2f})"
        if side == "SHORT" and board_score >= thr:
            return f"доска критериев сильно против шорта ({board_score:+.2f})"
    return None


def gate(k: dict, st: dict, sleeve: str, coin: str, side: str, risk_usd: float, equity: float, now: int, data: dict, pos: dict) -> str | None:
    """None = may enter; else the reason (logged)"""
    g = k["global"]
    sl = (k.get("sleeves") or {}).get(sleeve) or {}
    c = led(st)
    why = None
    if not sleeve_on(k, sleeve):
        why = "рукав не включён"
    elif c["paused"].get("_all"):
        why = f"вся система на паузе: {c['paused']['_all']}"
    elif c["paused"].get(sleeve):
        why = f"рукав на паузе: {c['paused'][sleeve]}"
    elif len(open_trades(st, sleeve)) >= int(sl.get("max_open") or 1):
        why = f"рукав: уже открыто {len(open_trades(st, sleeve))} из {sl.get('max_open')}"
    elif sum(float(t.get("risk_usd") or 0) for t in open_trades(st)) + risk_usd > equity * float(g["max_total_risk_pct"]) / 100:
        why = f"общий риск превысил бы {g['max_total_risk_pct']} % капитала"
    elif pos.get(f"{coin}-USDT-SWAP"):
        why = "на инструменте уже есть позиция (DCA / сделки владельца) — не смешиваем"
    else:
        why = blackout(now, data.get("events") or [], float(g["blackout_min"]), g["blackout_types"])
        why = f"новостное окно: {why}" if why else analytics_veto(side, now, data.get("shocks") or [], data.get("board_score"), g["veto"])
    if why:
        veto(st, now, sleeve, coin, side, why)
    return why


def kills(k: dict, st: dict, now: int) -> None:
    """the sleeve kill switches and the weekly cap → pauses + one alert each"""
    c = led(st)
    g = k["global"]
    wk = realized(st, None, week_start(now))
    if wk <= float(g["weekly_loss_cap_usd"]) and not c["paused"].get("_all"):
        c["paused"]["_all"] = f"недельный предел {g['weekly_loss_cap_usd']} $ (неделя {wk:+.2f} $) — нужен ответ владельца"
        alert(st, now, f"недельный убыток {wk:+.2f} $ достиг предела {g['weekly_loss_cap_usd']} $ — все рукава на паузе, решение за владельцем.")
    for s, sl in (k.get("sleeves") or {}).items():
        kill = sl.get("kill_usd")
        if kill is None or c["paused"].get(s):
            continue
        r = realized(st, s, int(sl.get("since_t") or 0))
        if r <= float(kill):
            c["paused"][s] = f"стоп рукава {kill} $ (итог {r:+.2f} $)"
            alert(st, now, f"рукав «{s}» на паузе — итог {r:+.2f} $ достиг стопа {kill} $.")


# ── the own setup: the live detector (scripts/research/post_crash_setups.py «retest_low», −5 %, funding < 0) ────────────────────
def atr(rows: list, n: int = 14) -> float:
    tr = [max(r[2] - r[3], abs(r[2] - p[4]), abs(r[3] - p[4])) for p, r in zip(rows, rows[1:])][-n:]
    return sum(tr) / len(tr) if tr else 0.0


def capitulation_end(btc_daily: list, now: int, drop: float = 0.05, window_h: int = 72, merge_days: int = 3) -> int | None:
    """the end (next day's 00:00 UTC) of the latest capitulation EVENT if it ended ≤ window_h ago. As in the study
    (scripts/research/post_crash_setups.events): an event = a UTC day with a BTC close-to-close ≤ −drop; a crash day < merge_days after
    the previous event's end belongs to that event (the window keeps counting from the FIRST day)."""
    d = sorted(btc_daily)
    ev, last = [], None
    for p, r in zip(d, d[1:]):
        end = int(r[0]) + DAY
        if end > now:
            break
        if r[4] / p[4] - 1 <= -drop and (last is None or end - last >= merge_days * DAY):
            ev.append(end)
            last = end
    if ev and now - ev[-1] <= window_h * H:
        return ev[-1]
    return None


def last_funding(ctx, inst_id: str) -> float | None:
    """the last SETTLED funding rate (as the study reads it: the rate in force at the signal bar), not the predicted next one"""
    try:
        d = ctx.get("/api/v5/public/funding-rate-history", {"instId": inst_id, "limit": "1"}, signed=False) or []
        return float(d[0].get("realizedRate") or d[0].get("fundingRate"))
    except Exception:  # noqa: BLE001
        return None


def detect_retest_low(h1: list, t_event_end: int, funding: float | None) -> dict | None:
    """closed 1h bars [t, o, h, l, c] → the signal on the LAST bar, or None. The window low L since the event's end; a bounce ≥ 1.5 ATR
    off L (a new low below L × 0.994 resets it); the last bar's low within 0.6 % of L, its close above L and green; funding < 0."""
    if funding is None or funding >= 0:
        return None
    rows = sorted(h1)
    i0 = next((i for i, r in enumerate(rows) if r[0] >= t_event_end), None)
    if i0 is None or i0 < 15 or len(rows) - i0 < 3:
        return None
    L, bounced = None, False
    for j in range(i0, len(rows)):
        a = atr(rows[:j + 1])
        o, h, l, c = rows[j][1:5]
        if L is None or l < L:
            if L is not None and l < L * 0.994:
                bounced = False
            L = l
        if c >= L + 1.5 * a:
            bounced = True
        if j == len(rows) - 1 and bounced and l <= L * 1.006 and c > L and c > o and j > i0:
            return {"stop": min(L, l) - 0.3 * a, "low": L, "atr": a, "t": rows[j][0]}
    return None


# ── execution helpers ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _open_side(ctx, FU, ap, st, coin: str, long: bool, stop: float, tp: float | None, risk_usd: float, lev_max: int, now: int, seq: int,
               sleep, log, sleeve: str) -> dict:
    """two halves (tp1 / the rest), isolated, ≤ lev_max, an exchange stop on both; the rest gets an OKX trailing stop later"""
    from . import okx_owner_entry as OE
    inst_id = f"{coin}-USDT-SWAP"
    inst = ctx.inst(inst_id)
    if not inst:
        return {"coin": coin, "skip": "нет свопа"}
    tk = ctx.ticker(inst_id) or {}
    bid, ask = float(tk.get("bidPx") or tk.get("last") or 0), float(tk.get("askPx") or tk.get("last") or 0)
    if not bid or not ask:
        return {"coin": coin, "skip": "нет цены"}
    tick = float(inst["tickSz"])
    worst = ap.ceil_to(ask * (1 + SLIP), tick) if long else ap.floor_to(bid * (1 - SLIP), tick)
    stop = FU._round_px(stop, tick, long)
    if (long and worst <= stop * 1.002) or (not long and worst >= stop * 0.998):
        return {"coin": coin, "skip": f"цена у стопа {stop}"}
    lev = max(1, min(int(lev_max), int(float(inst.get("lever") or 3))))
    lev = OE.ensure_lev(ctx, FU, inst_id, lev, st, now, log, long=long)
    if not lev:
        return {"coin": coin, "skip": "плечо не выставилось"}
    coins = risk_usd / abs(worst - stop)
    coins = min(coins, ctx.avail_usdt() * 0.9 * lev / worst)
    ct, lot, mn = float(inst["ctVal"]), float(inst["lotSz"]), float(inst["minSz"])
    fills = []
    for part, t_ in (("цель", tp), ("остаток", None)):
        sz = ap.floor_to(coins * 0.5 / ct, lot)
        if sz < mn:
            fills.append({"part": part, "skip": f"меньше минимума OKX ({inst['minSz']})"})
            continue
        seq += 1
        s = {"sz": ap.fmt(sz, inst["lotSz"]), "stop": stop, "tp": FU._round_px(t_, tick, long) if t_ else None}
        f = FU.fill(ctx, FU.entry_body(ctx, inst_id, inst, long, s, SLIP, FU._cid("cnqcn", now, seq), FU._cid("cnqcs", now, seq), bid, ask), sleep)
        fills.append({"part": part, "filled": f["filled"], "avg_px": f["avg_px"], "sz": sz, "ordId": f["ordId"],
                      "risk_usd": round(f["filled"] * ct * abs((f["avg_px"] or worst) - stop), 2)})
    filled = [f for f in fills if f.get("filled")]
    rec = {"sleeve": sleeve, "coin": coin, "inst": inst_id, "side": "LONG" if long else "SHORT", "t": now, "stop": stop, "tp": tp, "lev": lev,
           "fills": fills, "risk_usd": round(sum(f["risk_usd"] for f in filled), 2),
           "avg_px": round(sum(f["filled"] * f["avg_px"] for f in filled) / sum(f["filled"] for f in filled), 8) if filled else None}
    log({"ev": "cn_entry", **rec})
    return rec


def trail_runner(ctx, FU, ap, rec: dict, atr_v: float, log) -> None:
    """the rest: an OKX trailing stop (callback = 1.5 × ATR1h of the price), active from target 1"""
    run = [f for f in rec.get("fills") or [] if f.get("part") == "остаток" and f.get("filled")]
    if not run or not rec.get("tp") or not atr_v:
        return
    inst = ctx.inst(rec["inst"]) or {}
    long = rec["side"] == "LONG"
    cb = min(0.2, max(0.005, 1.5 * atr_v / float(rec["avg_px"])))
    body = {"instId": rec["inst"], "tdMode": "isolated", "side": "sell" if long else "buy", "ordType": "move_order_stop",
            "sz": ap.fmt(run[0]["filled"], inst.get("lotSz") or "1"), "callbackRatio": f"{cb:.4f}",
            "activePx": ap.fmt(rec["tp"], inst.get("tickSz") or "0.0001"), "algoClOrdId": FU._cid("cnqct", rec["t"], 1)}
    if ctx.net:
        body["reduceOnly"] = True
    else:
        body["posSide"] = "long" if long else "short"
    try:
        ctx.post("/api/v5/trade/order-algo", body)
        rec["trail"] = cb
    except Exception as e:  # noqa: BLE001
        rec["trail_error"] = str(e)[:160]
        log({"ev": "cn_trail_error", "inst": rec["inst"], "error": str(e)[:160]})


def close_side(ctx, FU, inst_id: str, side: str, now: int, sleep, why: str) -> bool:
    """close OUR side only: on a lead account only the sub-positions of that side (FU.close would close every sub of the instrument,
    the DCA pilot's included)"""
    want = "long" if side == "LONG" else "short"
    if ctx.lead:
        subs = [x for x in ctx.subs(inst_id) or [] if str(x.get("posSide") or want) == want]
        for x in subs:
            ctx.post("/api/v5/copytrading/close-subposition", {"instType": "SWAP", "subPosId": x["subPosId"], "ordType": "market"})
        return bool(subs)
    return FU.close(ctx, {"inst": inst_id, "side": side, "lot": (ctx.inst(inst_id) or {}).get("lotSz") or "1"}, None, now, 880, sleep, why)


def _close_result(ctx, inst_id: str, side: str, since: int) -> dict | None:
    try:
        rows = ctx.get("/api/v5/account/positions-history", {"instType": "SWAP", "instId": inst_id, "limit": "10"}) or []
    except Exception:  # noqa: BLE001
        return None
    want = "long" if side == "LONG" else "short"
    rows = [r for r in rows if int(r.get("uTime") or 0) >= since and str(r.get("direction") or r.get("posSide") or want) in (want, "net")]
    if not rows:
        return None
    r = max(rows, key=lambda x: int(x.get("uTime") or 0))
    try:
        return {"px": float(r.get("closeAvgPx")), "pnl": float(r.get("realizedPnl") or r.get("pnl") or 0), "t": int(r.get("uTime"))}
    except (TypeError, ValueError):
        return None


# ── the inputs the server already has ───────────────────────────────────────────────────────────────────────────────────────
def _j(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def inputs(env=None) -> dict:
    e = os.environ if env is None else env
    run = e.get("CNQ_RUN_DIR") or "/opt/cnq/run"
    ns = _j(e.get("CNQ_NEWS_SHOCK") or os.path.join(run, "data", "news_shock", "state.json")) or {}
    cr = _j(e.get("CNQ_CRITERIA") or os.path.join(run, "data", "velocity", "criteria.json")) or {}
    lv = _j(e.get("CNQ_LEVELS_STATE") or os.path.join(run, "data", "levels", "state.json")) or {}
    wl = _j(e.get("CNQ_WHALES_LIVE") or os.path.join(run, "web", "whales_live.json")) or {}
    return {"shocks": ns.get("shocks") or [], "board_score": cr.get("score"), "levels": lv, "whales": (wl.get("desk") or {}),
            "events": macro_events()}


def evidence_ok(setup_id: str) -> bool:
    try:
        e = (json.load(open(os.path.join(ROOT, "config", "setup_evidence.json"), encoding="utf-8")).get("setups") or {}).get(setup_id) or {}
    except (OSError, ValueError):
        return False
    return bool(e.get("allowed")) and int(e.get("n") or 0) >= 30 and float(e.get("exp_R") or 0) > 0


# ── one pass ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def step(ctx, FU, ap, st: dict, ov: dict, equity: float, now: int, sleep, log, env=None, data: dict | None = None) -> dict | None:
    k = armed(ov)
    if not k:
        return None
    from . import okx_owner_entry as OE
    c = led(st)
    data = data if data is not None else inputs(env)
    out = {"opened": [], "closed": [], "vetoed": 0}
    ann = c.setdefault("live", {})
    names = {"dca": "DCA-пилот (без изменений)", "levels": "уровни", "whales": "киты (отобранные)", "own": "свои сетапы (с доказательством)"}
    for s_, sl_ in (k.get("sleeves") or {}).items():
        if sleeve_on(k, s_) and s_ not in ann:           # one alert per sleeve when it goes live
            ann[s_] = now
            rk = sl_.get("risk_pct_of_equity")
            alert(st, now, f"рукав «{names.get(s_, s_)}» включён на реальные деньги" + (f": риск {rk} % капитала на сделку, до {sl_.get('max_open')} открытых, "
                  f"стоп рукава {sl_.get('kill_usd')} $" if rk else "") + ".")
    try:
        pos = ctx.positions(fresh=True) or {}
    except Exception:  # noqa: BLE001
        return {"error": "positions"}
    # 1. closes: a ledger trade whose position is gone → its result; a whale copy whose whale closed → close it
    whales_open = {(str(o.get("whale")), str(o.get("coin")).upper(), str(o.get("side")).upper()) for o in (data.get("whales") or {}).get("open") or []}
    for t in open_trades(st):
        p = pos.get(t["inst"])
        gone = not p or (p.get("long") != (t["side"] == "LONG"))
        if not gone and t["sleeve"] == "whales" and (t.get("whale"), t["coin"], t["side"]) not in whales_open:
            try:
                gone = close_side(ctx, FU, t["inst"], t["side"], now, sleep, "кит закрыл")
            except Exception as e:  # noqa: BLE001
                log({"ev": "cn_close_error", "inst": t["inst"], "error": str(e)[:160]})
        if gone:
            r = _close_result(ctx, t["inst"], t["side"], int(t["t"]))
            t["closed_t"] = now
            t["pnl"] = r["pnl"] if r else -float(t.get("risk_usd") or 0)
            t["close_px"] = r["px"] if r else None
            out["closed"].append(t)
            alert(st, now, f"{t['sleeve']}: {t['coin']} {t['side']} закрыта" + (f" по {r['px']:g}" if r else "") + f", итог {t['pnl']:+.2f} $"
                  + ("" if r else " (оценка по стопу)"))
    kills(k, st, now)
    sl = k.get("sleeves") or {}
    lev_max = int(k["global"].get("lev_max") or 3)

    def enter(sleeve, coin, long, stop, tp, extra, seq):
        risk = equity * float(sl[sleeve].get("risk_pct_of_equity") or 0.25) / 100
        why = gate(k, st, sleeve, coin, "LONG" if long else "SHORT", risk, equity, now, data, pos)
        if why:
            out["vetoed"] += 1
            return None
        rec = _open_side(ctx, FU, ap, st, coin, long, stop, tp, risk, lev_max, now, seq, sleep, log, sleeve)
        if any(f.get("filled") for f in rec.get("fills") or []):
            rec.update(extra)
            try:
                trail_runner(ctx, FU, ap, rec, atr(OE._closed(ctx, rec["inst"], "1H", 30)), log)
            except Exception:  # noqa: BLE001
                pass
            c["trades"].append(rec)
            pos[rec["inst"]] = {"long": long}
            out["opened"].append(rec)
            alert(st, now, f"{sleeve}: {'лонг' if long else 'шорт'} {coin} по {rec['avg_px']:g}, стоп {rec['stop']:g}"
                  + (f", цель 1 {rec['tp']:g}" if rec.get("tp") else "") + f", риск {rec['risk_usd']:.2f} $")
        return rec
    # 2. levels: the paper desk's new entries (the first pass only learns what is already open — never an old entry)
    seen = c["seen"]
    if not c.get("init"):
        for o in (data.get("levels") or {}).get("open") or []:
            seen[f"lv:{o.get('coin')}:{o.get('opened_t')}"] = now
        for o in (data.get("whales") or {}).get("open") or []:
            seen[f"wh:{o.get('whale')}:{str(o.get('coin')).upper()}:{o.get('opened_t')}"] = now
        c["init"] = now
    for o in (data.get("levels") or {}).get("open") or []:
        key = f"lv:{o.get('coin')}:{o.get('opened_t')}"
        if key in seen:
            continue
        seen[key] = now
        long = str(o.get("side")).upper() in ("LONG", "L")             # the levels desk writes «L» / «S»
        px = float((ctx.ticker(f"{o['coin']}-USDT-SWAP") or {}).get("last") or 0)
        if not px or abs(px / float(o["entry"]) - 1) > float(sl.get("levels", {}).get("max_slip_pct", 0.3)) / 100:
            veto(st, now, "levels", o["coin"], "LONG" if long else "SHORT", f"цена ушла от входа бумаги ({px} против {o['entry']})")
            continue
        enter("levels", o["coin"], long, float(o["stop"]), float(o.get("tgt") or 0) or None, {"src": key}, 900)
    # 3. whales: the allow list only, our ATR stop
    allow = set(sl.get("whales", {}).get("allow") or [])
    for o in (data.get("whales") or {}).get("open") or []:
        w, coin, side = str(o.get("whale")), str(o.get("coin")).upper(), str(o.get("side")).upper()
        key = f"wh:{w}:{coin}:{o.get('opened_t')}"
        if w not in allow or key in seen:
            continue
        seen[key] = now
        try:
            h1 = OE._closed(ctx, f"{coin}-USDT-SWAP", "1H", 30)
        except Exception:  # noqa: BLE001
            h1 = []
        a = atr(h1)
        px = float((ctx.ticker(f"{coin}-USDT-SWAP") or {}).get("last") or 0)
        if not a or not px:
            continue
        long = side == "LONG"
        stop = px - 1.5 * a if long else px + 1.5 * a
        enter("whales", coin, long, stop, px + (3 * a if long else -3 * a), {"whale": w, "src": key}, 940)
    # 4. own: the evidence-gated setups
    if "post_crash_retest_low_fundneg" in (sl.get("own", {}).get("setups") or []) and evidence_ok("post_crash_retest_low_fundneg") and sleeve_on(k, "own"):
        try:
            d1 = OE._closed(ctx, "BTC-USDT-SWAP", "1Dutc", 10)
        except Exception:  # noqa: BLE001
            d1 = []
        t_end = capitulation_end(d1, now)
        if t_end:
            for coin in sl.get("own", {}).get("coins") or ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB"]:
                try:
                    h1 = OE._closed(ctx, f"{coin}-USDT-SWAP", "1H", 100)
                    fr = last_funding(ctx, f"{coin}-USDT-SWAP")
                except Exception:  # noqa: BLE001
                    continue
                sg = detect_retest_low(h1, t_end, fr)
                if not sg:
                    continue
                key = f"own:{coin}:{sg['t']}"
                if key in seen:
                    continue
                seen[key] = now
                px = float((ctx.ticker(f"{coin}-USDT-SWAP") or {}).get("last") or 0)
                if px and px > sg["stop"]:
                    enter("own", coin, True, sg["stop"], px + 2 * (px - sg["stop"]), {"setup": "post_crash_retest_low_fundneg", "src": key}, 960)
    if len(seen) > 3000:
        for kk in sorted(seen, key=seen.get)[:-1500]:
            seen.pop(kk, None)
    return out


# ── the evening line ────────────────────────────────────────────────────────────────────────────────────────────────────────
def daily_lines(k: dict, st: dict, now: int, dca_line: str | None = None) -> list:
    c = led(st)
    d0 = now - now % DAY
    out = []
    for s in (k.get("sleeves") or {}):
        if s == "dca":
            out.append(f"DCA: {dca_line or 'без изменений, строка — в отчёте DCA'}")
            continue
        td = [t for t in c["trades"] if t["sleeve"] == s and t.get("closed_t") and t["closed_t"] >= d0]
        vt = [v for v in c["vetoes"] if v["sleeve"] == s and v["t"] >= d0]
        state = "не включён" if not sleeve_on(k, s) else (f"пауза ({c['paused'][s]})" if c["paused"].get(s) else "работает")
        out.append(f"{s}: {state}; сегодня закрыто {len(td)} ({sum(float(t.get('pnl') or 0) for t in td):+.2f} $), открыто {len(open_trades(st, s))}, "
                   f"всего {realized(st, s):+.2f} $, отказов фильтров {len(vt)}")
    out.append(f"неделя: {realized(st, None, week_start(now)):+.2f} $ (предел {k['global']['weekly_loss_cap_usd']} $)")
    return out


def evening(k: dict, st: dict, now: int) -> None:
    """once a day after 18:00 UTC: one line per sleeve as an alert (the API relays it to the owner and the inbox)"""
    c = led(st)
    day = now // DAY
    if time.gmtime(now / 1000).tm_hour >= 18 and c.get("evening_day") != day:
        c["evening_day"] = day
        alert(st, now, "итог дня по рукавам — " + "; ".join(daily_lines(k, st, now)))


def status(st: dict, env=None, now: int = 0) -> None:
    try:
        e = os.environ if env is None else env
        d = e.get("CNQ_DATA_DIR") or "data"
        os.makedirs(d, exist_ok=True)
        c = led(st)
        p = os.path.join(d, "cn_system.json")
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"t": now, "open": open_trades(st), "paused": c["paused"], "vetoes": c["vetoes"][-30:], "alerts": c["alerts"][-20:]},
                      f, ensure_ascii=False, default=str)
        os.replace(p + ".tmp", p)
    except Exception:  # noqa: BLE001
        pass
