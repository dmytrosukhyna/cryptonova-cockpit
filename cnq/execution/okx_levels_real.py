"""«Уровни» on the real OKX account — a 1:1 mirror of the paper levels desk (cnq/agents/levels_desk.py). config/owner_overrides.json
«levels_real_1208». PREPARED, NOT ARMED here: nothing is sent to OKX until the key has "armed": true (the owner's yes, set by the
coordinator). Runs inside the futures pass (okx_futures.step), next to cn_system, on the same account.

The rules are the paper desk's, not re-tuned:
  • entry: a NEW trade of the paper desk (<levels dir>/state.json «open») → a real entry at market (IOC, ≤ 0.4 % slippage) if the
    price is still within max_slip_pct (0.3 %) of the paper entry; the first pass only learns what is already open;
  • stop: the paper stop, sent WITH the entry as an OKX attached stop (exchange-side from the first second);
  • take profit: the paper target, attached the same way (reduce-only on OKX);
  • every other paper exit (max bars, the trailing / break-even stop of the asym rule) → when the paper trade is no longer open the
    real one is closed at market on the next pass (≤ 1 min). The exchange stop is NOT moved with the paper trail — it stays at the
    entry stop as the hard floor; the paper close does the rest.
Size and guards (owner 08.12 via the coordinator's question «$50 на сделку»):
  • margin_usd (50) of isolated margin at lev (5, capped at 5) → notional = margin × lev; the real $ risk = notional × stop distance;
  • max_open (1) position at a time; no entry on an instrument with any other position (DCA, whale copies, owner entries);
  • exclude: BNB + every whale-copy coin (st["trades"]) — the same exclusions as the DCA pilot;
  • the sleeve kill: realized + open P/L ≤ −kill_usd (25) or free USDT < min_free_usd (60) → no new entries, one alert to the owner;
    open trades keep their exchange stop / target. Never re-armed by code (state «killed»; the key must be re-armed by the owner);
  • real_stop_1204 «on» → no new entries.
Reporting: every entry / exit → an alert in st["lvr"]["alerts"] and an event in the futures log (ev lvr_entry / lvr_close / lvr_kill)."""
from __future__ import annotations

KEY = "levels_real_1208"
SLIP = 0.004
DEFAULTS = {"margin_usd": 50.0, "lev": 5, "max_open": 1, "kill_usd": 25.0, "min_free_usd": 60.0, "max_slip_pct": 0.3, "exclude": ["BNB"]}
LEV_CAP = 5


def cfg(ov: dict | None) -> dict | None:
    k = (ov or {}).get(KEY)
    return {**DEFAULTS, **k} if isinstance(k, dict) else None


def armed(ov: dict | None) -> dict | None:
    k = cfg(ov)
    return k if k and k.get("armed") is True else None


def led(st: dict) -> dict:
    L = st.setdefault("lvr", {})
    for k_, v in (("trades", []), ("seen", {}), ("alerts", []), ("init", None), ("killed", None)):
        L.setdefault(k_, v)
    return L


def alert(st: dict, now: int, text: str) -> None:
    L = led(st)
    L["alerts"] = (L["alerts"] + [{"t": now, "text": "Уровни (реальный счёт): " + text}])[-50:]


def open_trades(st: dict) -> list:
    return [t for t in led(st)["trades"] if not t.get("closed_t")]


def realized(st: dict) -> float:
    return round(sum(float(t.get("pnl") or 0) for t in led(st)["trades"] if t.get("closed_t")), 2)


def src_key(o: dict) -> str:
    return f"lv:{o.get('coin')}:{o.get('opened_t')}"


def whale_coins(st: dict) -> set:
    out = set()
    for t in (st.get("trades") or {}).values():
        if isinstance(t, dict):
            c = str(t.get("coin") or str(t.get("inst") or "").split("-")[0]).upper()
            if c:
                out.add(c)
    return out


def step(ctx, FU, ap, st: dict, ov: dict, now: int, sleep, log, env=None, data: dict | None = None) -> dict | None:
    k = armed(ov)
    if not k:
        return None
    from . import cn_system as CN
    from . import okx_owner_entry as OE
    L = led(st)
    out = {"opened": [], "closed": [], "skipped": {}}
    if data is None:
        data = CN.inputs(env)
    paper = {src_key(o): o for o in ((data.get("levels") or {}).get("open") or []) if o.get("coin")}
    try:
        pos = ctx.positions(fresh=True) or {}
    except Exception:  # noqa: BLE001
        return {"error": "positions"}
    # 1. exits: gone on OKX (stop / target hit) → its result; still open but the paper trade closed → close at market
    for t in open_trades(st):
        p = pos.get(t["inst"])
        gone = not p or (p.get("long") != (t["side"] == "LONG"))
        if not gone and t["src"] not in paper:
            try:
                gone = CN.close_side(ctx, FU, t["inst"], t["side"], now, sleep, "бумага закрыла сделку")
                t["exit_why"] = "бумага закрыла сделку"
            except Exception as e:  # noqa: BLE001
                log({"ev": "lvr_close_error", "inst": t["inst"], "error": str(e)[:160]})
        if gone:
            r = CN._close_result(ctx, t["inst"], t["side"], int(t["t"]))
            t["closed_t"] = now
            t["pnl"] = round(r["pnl"], 2) if r else -float(t.get("risk_usd") or 0)
            t["close_px"] = r["px"] if r else None
            t.setdefault("exit_why", "стоп или цель на бирже")
            out["closed"].append(t)
            log({"ev": "lvr_close", **t})
            alert(st, now, f"{t['coin']} {'лонг' if t['side'] == 'LONG' else 'шорт'} закрыта" + (f" по {r['px']:g}" if r else "")
                  + f" ({t['exit_why']}), итог {t['pnl']:+.2f} $" + ("" if r else " (оценка по стопу)"))
    # 2. the sleeve kill (never re-armed by code)
    open_pl = sum(float((pos.get(t["inst"]) or {}).get("upl") or 0) for t in open_trades(st))
    try:
        free = float(ctx.avail_usdt())
    except Exception:  # noqa: BLE001
        free = None
    pl = realized(st) + open_pl
    if not L["killed"] and (pl <= -float(k["kill_usd"]) or (free is not None and free < float(k["min_free_usd"]))):
        why = (f"убыток рукава {pl:+.2f} $ (предел −{float(k['kill_usd']):g} $)" if pl <= -float(k["kill_usd"])
               else f"свободно {free:.2f} USDT (минимум {float(k['min_free_usd']):g})")
        L["killed"] = {"t": now, "why": why}
        log({"ev": "lvr_kill", "why": why, "pl": round(pl, 2), "free": free})
        alert(st, now, f"СТОП РУКАВА — {why}. Новые входы остановлены, открытые держат биржевой стоп и цель. Нужно решение владельца.")
    # 3. entries: NEW paper trades only
    if not L["init"]:
        for key in paper:
            L["seen"][key] = now
        L["init"] = now
        return out
    stop_all = ((ov or {}).get("real_stop_1204") or {}).get("on")
    excl = {str(c).upper() for c in k.get("exclude") or []} | whale_coins(st)
    for key, o in paper.items():
        if key in L["seen"]:
            continue
        L["seen"][key] = now
        coin, long = str(o["coin"]).upper(), str(o.get("side")).upper() in ("LONG", "L")
        inst_id = f"{coin}-USDT-SWAP"

        def skip(why):
            out["skipped"][coin] = why
            log({"ev": "lvr_skip", "coin": coin, "src": key, "why": why})
        if L["killed"]:
            skip(f"рукав остановлен: {L['killed']['why']}"); continue
        if stop_all:
            skip("реальная торговля остановлена (real_stop_1204)"); continue
        if coin in excl:
            skip("исключено (BNB / монета копий китов)"); continue
        if len(open_trades(st)) >= int(k["max_open"]):
            skip(f"уже открыто {len(open_trades(st))} из {int(k['max_open'])}"); continue
        if inst_id in pos:
            skip("на инструменте уже есть другая позиция"); continue
        inst = ctx.inst(inst_id)
        tk = ctx.ticker(inst_id) or {}
        bid, ask = float(tk.get("bidPx") or tk.get("last") or 0), float(tk.get("askPx") or tk.get("last") or 0)
        last = float(tk.get("last") or (bid + ask) / 2 or 0)
        if not inst or not bid or not ask:
            skip("нет свопа или цены"); continue
        if abs(last / float(o["entry"]) - 1) > float(k["max_slip_pct"]) / 100:
            skip(f"цена ушла от входа бумаги ({last:g} против {float(o['entry']):g})"); continue
        tick = float(inst["tickSz"])
        stop = FU._round_px(float(o["stop"]), tick, long)
        tp = FU._round_px(float(o["tgt"]), tick, not long) if o.get("tgt") else None
        worst = ap.ceil_to(ask * (1 + SLIP), tick) if long else ap.floor_to(bid * (1 - SLIP), tick)
        if (long and worst <= stop) or (not long and worst >= stop) or (tp and ((long and tp <= worst) or (not long and tp >= worst))):
            skip("цена уже за стопом или за целью"); continue
        lev = OE.ensure_lev(ctx, FU, inst_id, max(1, min(int(k["lev"]), LEV_CAP)), st, now, log, long=long)
        if not lev:
            skip("плечо не выставилось"); continue
        ct, lot, mn = float(inst["ctVal"]), float(inst["lotSz"]), float(inst["minSz"])
        margin = min(float(k["margin_usd"]), (free or 0) * 0.9)
        sz = ap.floor_to(margin * lev / (worst * ct), lot)
        if sz < mn:
            skip(f"меньше минимума OKX ({inst['minSz']})"); continue
        seq = 960 + len(L["trades"]) % 30
        s = {"sz": ap.fmt(sz, inst["lotSz"]), "stop": stop, "tp": tp}
        try:
            f = FU.fill(ctx, FU.entry_body(ctx, inst_id, inst, long, s, SLIP, FU._cid("cnqlv", now, seq), FU._cid("cnqls", now, seq), bid, ask), sleep)
        except Exception as e:  # noqa: BLE001
            skip(f"ошибка входа: {str(e)[:120]}"); continue
        if not f.get("filled"):
            skip("ордер не исполнился (IOC)"); continue
        avg = float(f["avg_px"] or worst)
        rec = {"coin": coin, "inst": inst_id, "side": "LONG" if long else "SHORT", "t": now, "src": key, "entry": avg, "paper_entry": float(o["entry"]),
               "stop": stop, "tp": tp, "lev": lev, "sz": f["filled"], "margin_usd": round(f["filled"] * ct * avg / lev, 2),
               "risk_usd": round(f["filled"] * ct * abs(avg - stop), 2), "ordId": f.get("ordId")}
        L["trades"].append(rec)
        pos[inst_id] = {"long": long}
        out["opened"].append(rec)
        log({"ev": "lvr_entry", **rec})
        alert(st, now, f"{'лонг' if long else 'шорт'} {coin} по {avg:g}, стоп на бирже {stop:g}" + (f", цель {tp:g}" if tp else "")
              + f"; маржа {rec['margin_usd']:.2f} $ ×{lev}, риск {rec['risk_usd']:.2f} $")
    return out


def status_line(st: dict) -> str:
    L = led(st)
    o = open_trades(st)
    return (f"Уровни (реальный счёт): сделок {len([t for t in L['trades'] if t.get('closed_t')])}, итог {realized(st):+.2f} $, открыто {len(o)}"
            + (f"; остановлен: {L['killed']['why']}" if L.get("killed") else ""))
