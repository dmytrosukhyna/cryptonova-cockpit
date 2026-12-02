"""Real DCA pilot on OKX (owner 02.12.2026 16:59 Kyiv, explicit: «Подтверждаю, запускай реальный эксперимент DCA $250»).
REAL MONEY, a small separate line: $250 carved out of the futures budget (the whale copies keep the rest — okx_futures.budget
subtracts this sleeve's equity). He knows it can burn in a crash.

Gate: ON only while config/owner_overrides.json has «dca_real_1202» with "armed": true. Without "armed" it runs in LOG mode: the
same pass on live prices (the min-size check, the signals, the ladder it WOULD place) — nothing is sent to OKX. It never reads
OKX_FUT_ALLOW_DESKS and never goes through the copy gate: this is its own path.

What it trades (the paper desk d1, cnq/agents/dca_desk.py): 5 bots × $50 margin, isolated ×5, a base order + K safety orders at
entry·(1 ∓ 1.5 %·j) with volume ×1.5 (K = 5, lowered per coin when OKX's minimum size does not fit — reported), take profit at the
average price ± 0.6 % (a reduce-only limit, re-placed after every safety-order fill). The whole ladder of a bot is ≤ $50 of margin,
so isolated margin caps a bot's loss at $50 (its liquidation). No stop (the owner chose the raw version).
Entry signal: the closed 15m bar, RSI(14) ≤ 25 and close < lower Bollinger(20, 2) → long; ≥ 75 and > upper → short.
Guards:
  • a coin the whale desk holds (or wants now: okx_futures yields) is skipped on both sides; any other position on the instrument
    → skipped (one-way mode: never netting); on a lead-trader account only instruments that are NOT lead instruments (never copied);
  • whale copying first: when the whale desk wants an instrument a DCA bot holds, okx_futures calls yield_inst → the bot is closed
    at market (reduce-only) and its orders cancelled, then the copy opens;
  • the sleeve kill: sleeve equity ($250 + realised + open P/L) ≤ $25, or realised loss ≥ $250 → everything closed, the sleeve
    disarmed in its state («killed», survives restarts; the repository key must then be removed / re-armed by the owner) and an
    alert logged. Never topped up.
Reporting: every fill → data/okx_dca.jsonl (ev dca_open / dca_so_fill / dca_close / dca_liquidation / dca_kill / dca_day) and the
owner-only status data/dca_real.json (served at /v2/owner/dca_real, the pulse «dca_real»). Public wording: «система CRYPTO NOVA AI».
State: ~/.cryptonova_okx_dca.json (OKX_DCA_STATE). Stdlib only."""
from __future__ import annotations

import json
import math
import os
import time

KEY = "dca_real_1202"
BUDGET = 250.0
N_BOTS, BOT_MARGIN, LEV, TP, K, STEP, MULT = 5, 50.0, 5, 0.006, 5, 0.015, 1.5
KILL_EQ, KILL_LOSS = 25.0, 250.0
SLIP = 0.004
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]
LOG = "data/okx_dca.jsonl"
BAR = 900_000
DAY = 86_400_000


def _env(env=None):
    return os.environ if env is None else env


def state_path(env=None):
    return _env(env).get("OKX_DCA_STATE") or os.path.expanduser("~/.cryptonova_okx_dca.json")


def status_path(env=None):
    return os.path.join(_env(env).get("CNQ_DATA_DIR") or "data", "dca_real.json")


def load_state(env=None) -> dict:
    try:
        with open(state_path(env), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(st: dict, env=None) -> None:
    p = state_path(env)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.chmod(p + ".tmp", 0o600)
    os.replace(p + ".tmp", p)


def log(ev: dict, path=None) -> None:
    p = path or LOG
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time() * 1000), **ev}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def key(ov: dict | None) -> dict:
    return dict((ov or {}).get(KEY) or {})


def armed(ov: dict | None, st: dict | None = None) -> bool:
    return bool(key(ov).get("armed")) and not (st or {}).get("killed")


def bot_insts(env=None) -> set:
    """the instruments the DCA sleeve holds now (okx_futures keeps them out of the whale caps and day / week P/L)"""
    return set((load_state(env).get("bots") or {}).keys())


def bot_windows(env=None) -> list:
    """[(instId, opened ms, closed ms or None)] — the sleeve's own positions, for okx_futures' P/L filters"""
    st = load_state(env)
    out = [(i, int(b.get("opened") or 0), None) for i, b in (st.get("bots") or {}).items()]
    out += [(c["inst"], int(c.get("opened") or 0), int(c.get("closed") or 0)) for c in st.get("closed") or []]
    return out


def is_dca_hist(h: dict, wins: list) -> bool:
    inst, c = h.get("instId"), int(h.get("cTime") or 0)
    return any(inst == i and o - 120_000 <= c <= (x or 1 << 62) for i, o, x in wins)


def carve(env=None, ov: dict | None = None) -> float:
    """the dollars this sleeve takes out of the futures budget: $250 + its realised + its open P/L, while the owner's key exists"""
    if ov is None:
        from . import owner_overrides as O
        ov = O.load(env=env)
    if not key(ov):
        return 0.0
    st = load_state(env)
    if not key(ov).get("armed") and not st.get("bots") and not st.get("closed") and not st.get("killed"):
        return 0.0                                    # log mode, nothing ever traded: the whale copies keep their whole budget
    return round(max(0.0, BUDGET + float(st.get("realized") or 0.0) + float(st.get("upl") or 0.0)), 2)


# ── sizing ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def weights(k: int, m: float = MULT) -> list:
    w = [m ** j for j in range(k + 1)]
    s = sum(w)
    return [x / s for x in w]


def ladder(inst: dict, px: float, long: bool, k: int = K) -> list | None:
    """[(price, contracts)] for the base order + k safety orders, the whole ladder ≤ BOT_MARGIN of margin at LEV; None = OKX's
    minimum size does not fit even one order at this k"""
    ct, lot, mn = float(inst["ctVal"]), float(inst["lotSz"]), float(inst["minSz"])
    s = 1 if long else -1
    out = []
    for j, w in enumerate(weights(k)):
        p = px * (1 - s * STEP * j)
        sz = math.floor(BOT_MARGIN * LEV * w / (ct * p) / lot + 1e-9) * lot
        if sz < mn - 1e-12:
            return None
        out.append((p, round(sz, 10)))
    return out


def fit(inst: dict, px: float, long: bool = True) -> tuple[int, list] | None:
    """the largest k ≤ K whose ladder meets the minimum size (5 if it fits)"""
    for k in range(K, -1, -1):
        L = ladder(inst, px, long, k)
        if L:
            return k, L
    return None


def ladder_usd(inst: dict, L: list) -> list:
    return [round(sz * float(inst["ctVal"]) * p / LEV, 2) for p, sz in L]


# ── OKX helpers (through okx_futures.Ctx) ─────────────────────────────────────────────────────────────────────────────────
def _cid(now: int, seq: int, tag: str = "") -> str:
    return f"cnqd{tag}{now % 10 ** 10}{seq:03d}"[:32]


def _px(inst: dict, p: float, up: bool) -> str:
    from . import okx_autopilot as ap
    tick = float(inst["tickSz"])
    return ap.fmt(ap.ceil_to(p, tick) if up else ap.floor_to(p, tick), inst["tickSz"])


def _sz(inst: dict, sz: float) -> str:
    from . import okx_autopilot as ap
    return ap.fmt(sz, inst["lotSz"])


def _body(ctx, inst_id: str, side: str, ord_type: str, sz: str, cid: str, px: str | None = None, reduce: bool = False, long=True) -> dict:
    b = {"instId": inst_id, "tdMode": "isolated", "side": side, "ordType": ord_type, "sz": sz, "clOrdId": cid}
    if px:
        b["px"] = px
    if ctx.net:
        if reduce:
            b["reduceOnly"] = True
    else:
        b["posSide"] = "long" if long else "short"
    return b


def _place(ctx, body) -> str | None:
    d = ctx.post("/api/v5/trade/order", body)
    return (d or [{}])[0].get("ordId")


def _cancel(ctx, inst_id: str, oid: str | None) -> None:
    if not oid:
        return
    try:
        ctx.post("/api/v5/trade/cancel-order", {"instId": inst_id, "ordId": oid})
    except Exception:  # noqa: BLE001 — already filled / cancelled
        pass


def _cancel_all(ctx, b: dict) -> None:
    for oid in list(b.get("so_ids") or []) + [b.get("tp_id")]:
        _cancel(ctx, b["inst"], oid)
    try:                                              # and anything else of ours still pending on the instrument
        for o in ctx.get("/api/v5/trade/orders-pending", {"instType": "SWAP", "instId": b["inst"]}) or []:
            if str(o.get("clOrdId") or "").startswith("cnqd") and o.get("instId") == b["inst"]:
                _cancel(ctx, b["inst"], o.get("ordId"))
    except Exception:  # noqa: BLE001
        pass


FOL_RAW: dict = {}


def followers(ctx) -> int | None:
    """the lead account's current copiers on swaps: /api/v5/copytrading/config → details SWAP copyTraderNum; when OKX gives no SWAP
    number there, /api/v5/copytrading/copy-traders?instType=SWAP (the lead's current copy traders). None = unknown (no arming)"""
    FOL_RAW.clear()
    n = None
    try:
        d = ctx.get("/api/v5/copytrading/config", {}) or []
        c0 = d[0] if isinstance(d, list) and d else d if isinstance(d, dict) else {}
        FOL_RAW["config"] = [{k: x.get(k) for k in ("instType", "roleType", "copyTraderNum", "maxCopyTraderNum")} for x in c0.get("details") or []]
        for x in c0.get("details") or []:
            if str(x.get("instType") or "").upper() == "SWAP" and str(x.get("copyTraderNum") or "").strip() != "":
                n = int(float(x["copyTraderNum"]))
    except Exception as e:  # noqa: BLE001
        FOL_RAW["config_error"] = type(e).__name__ + ": " + str(e)[:80]
    if n is not None:
        return n
    try:
        d = ctx.get("/api/v5/copytrading/copy-traders", {"instType": "SWAP"}) or []
        c0 = d[0] if isinstance(d, list) and d else d if isinstance(d, dict) else {}
        FOL_RAW["copy_traders_keys"] = sorted(c0.keys())[:12]
        lst = c0.get("copyTraders")
        if isinstance(lst, list):
            FOL_RAW["copy_traders_n"] = len(lst)
            return len(lst)
    except Exception as e:  # noqa: BLE001
        FOL_RAW["copy_traders_error"] = type(e).__name__ + ": " + str(e)[:80]
    return None


def _soft(ctx, inst_id: str) -> bool:
    """a lead instrument: the take profit is watched every minute and closed at market through the lead sub-positions"""
    return bool(ctx.lead and inst_id in ctx.lead_insts)


def _place_tp(ctx, b: dict, inst: dict, avg: float, sz: float, now: int, seq: int) -> None:
    long = b["side"] == "L"
    _cancel(ctx, b["inst"], b.get("tp_id"))
    tp = avg * (1 + TP) if long else avg * (1 - TP)
    b["tp"] = float(_px(inst, tp, long))
    if b.get("soft"):
        b["tp_id"], b["tp_sz"] = None, sz
        return
    b["tp_id"] = _place(ctx, _body(ctx, b["inst"], "sell" if long else "buy", "limit", _sz(inst, sz), _cid(now, seq, "t"),
                                   _px(inst, tp, long), reduce=True, long=long))
    b["tp_sz"] = sz


def _close_market(ctx, b: dict, sz: float, inst: dict, now: int, seq: int, sleep) -> dict:
    from . import okx_futures as FU
    long = b["side"] == "L"
    if ctx.lead:                                      # lead sub-positions close through the copy-trading endpoint (whole)
        subs = ctx.subs(b["inst"])
        for x in subs:
            ctx.post("/api/v5/copytrading/close-subposition", {"instType": "SWAP", "subPosId": x["subPosId"], "ordType": "market"})
        if subs:
            ctx.forget(b["inst"])
            return {"filled": sz, "lead_subs": len(subs)}
    return FU.fill(ctx, _body(ctx, b["inst"], "sell" if long else "buy", "market", _sz(inst, sz), _cid(now, seq, "c"), reduce=True, long=long),
                   sleep)


def _last_hist(ctx, inst_id: str, since: int) -> dict | None:
    try:
        hs = ctx.get("/api/v5/account/positions-history", {"instType": "SWAP", "instId": inst_id}) or []
    except Exception:  # noqa: BLE001
        return None
    hs = [h for h in hs if h.get("instId") == inst_id and int(h.get("uTime") or 0) >= since - 60_000]
    return max(hs, key=lambda h: int(h.get("uTime") or 0)) if hs else None


# ── the pass ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def yield_inst(ctx, inst_id: str, now: int, sleep=time.sleep, env=None, log_path=None) -> bool:
    """whale copying first: close the DCA bot on this instrument at market (reduce-only) and cancel its orders"""
    st = load_state(env)
    b = (st.get("bots") or {}).get(inst_id)
    if not b:
        return False
    inst = ctx.inst(inst_id)
    p = ctx.positions(fresh=True).get(inst_id)
    _cancel_all(ctx, b)
    if p and inst:
        _close_market(ctx, b, p["sz"], inst, now, 1, sleep)
    _finish(ctx, st, inst_id, b, now, "уступил место копированию", log_path)
    save_state(st, env)
    ctx.forget(inst_id)
    return True


def _finish(ctx, st: dict, inst_id: str, b: dict, now: int, why: str, log_path) -> dict:
    h = _last_hist(ctx, inst_id, int(b.get("opened") or now))
    pnl = float(h.get("realizedPnl") or 0.0) if h else 0.0
    typ = str((h or {}).get("type") or "")
    if typ in ("3", "4"):
        why = "ликвидация"
    st.setdefault("closed", []).append({"inst": inst_id, "side": b["side"], "opened": b.get("opened"), "closed": now, "pnl": round(pnl, 2),
                                        "why": why, "orders": b.get("filled", 1), "k": b.get("k")})
    st["closed"] = st["closed"][-500:]
    st["realized"] = round(float(st.get("realized") or 0.0) + pnl, 2)
    st["bots"].pop(inst_id, None)
    ev = {"ev": "dca_liquidation" if why == "ликвидация" else "dca_close", "inst": inst_id, "side": b["side"], "pnl": round(pnl, 2),
          "why": why, "realized": st["realized"]}
    log(ev, log_path)
    if why == "ликвидация":
        st.setdefault("alerts", []).append({"t": now, "text": f"DCA: ликвидация {inst_id} ({'лонг' if b['side'] == 'L' else 'шорт'}), "
                                                             f"{pnl:+.2f}$"})
    return ev


def signal_from(rows: list) -> str | None:
    from ..agents import dca_desk as DD
    return DD.signal([r[4] for r in rows], [r[5] for r in rows], DD.VARIANTS["d1"])


def candles(ctx, inst_id: str) -> list:
    d = ctx.get("/api/v5/market/candles", {"instId": inst_id, "bar": "15m", "limit": "100"}, signed=False) or []
    rows = [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7] if len(r) > 7 else r[5])]
            for r in d if str(r[8] if len(r) > 8 else "1") == "1"]
    return sorted(rows)


def step(env=None, cl=None, now: int | None = None, sleep=time.sleep, log_path=None, candles_fn=None, ov: dict | None = None) -> dict:
    """one pass (every minute in the autopilot loop, after the whale futures pass)"""
    from . import okx_futures as FU, owner_overrides as O
    now = int(now or time.time() * 1000)
    ov = O.load(env=env) if ov is None else ov
    k_ = key(ov)
    res = {"t": now, "mode": None, "opened": [], "fills": [], "closed": [], "why": None}
    if not k_:
        res["why"] = f"нет ключа {KEY} — DCA выключен"
        return res
    st = load_state(env)
    st.setdefault("bots", {})
    st.setdefault("started", now)
    live = armed(ov, st)
    res["mode"] = "real" if live else ("killed" if st.get("killed") else "log")
    cl = cl or FU.connect(env)
    ctx = FU.Ctx(cl, cl.config(), env)
    pos = ctx.positions(fresh=True)
    seq = 0
    # 02.12 20:04 (owner: the same account, «подписчиков нет»): lead instruments only while OKX says 0 copiers; checked hourly.
    # Copiers > 0 → no new bots (open ones finish), an alert, paused until the owner's key carries "resume_followers" after it.
    lead_ok = False
    if ctx.lead:
        if now - int(st.get("fol_t") or 0) >= 3_600_000 or st.get("followers") is None:
            n_ = followers(ctx)
            st["followers"], st["fol_t"], st["fol_raw"] = n_, now, dict(FOL_RAW)
            log({"ev": "dca_followers", "n": n_, "raw": FOL_RAW}, log_path)
            if n_ and not st.get("fol_pause"):
                st["fol_pause"] = {"t": now, "n": n_}
                st.setdefault("alerts", []).append({"t": now, "text": f"DCA: у счёта появились подписчики ({n_}) — новые боты DCA на паузе, "
                                                                     "открытые доводятся до конца; нужен ответ владельца"})
        if st.get("fol_pause") and O._ms(k_.get("resume_followers")) > int(st["fol_pause"]["t"]):
            st.pop("fol_pause", None)
        lead_ok = st.get("followers") == 0 and not st.get("fol_pause")

    # 1. the bots: gone (take profit / liquidation) or a safety order filled → a new take profit
    for inst_id, b in list(st["bots"].items()):
        inst = ctx.inst(inst_id)
        p = pos.get(inst_id)
        if not p or p["long"] != (b["side"] == "L"):
            _cancel_all(ctx, b)
            ev = _finish(ctx, st, inst_id, b, now, "тейк", log_path)
            res["closed"].append(ev)
            continue
        if p["sz"] > float(b.get("sz") or 0) + 1e-12 and inst:
            seq += 1
            cum, n_ = 0.0, 0
            for _, s_ in b.get("ladder") or []:
                cum += float(s_)
                if cum <= p["sz"] + 1e-9:
                    n_ += 1
            b["filled"] = max(int(b.get("filled") or 1), n_)
            b["sz"] = p["sz"]
            _place_tp(ctx, b, inst, float(p["avgPx"] or b["entry"]), p["sz"], now, seq)
            ev = {"ev": "dca_so_fill", "inst": inst_id, "side": b["side"], "sz": p["sz"], "avg": p["avgPx"], "tp": b["tp"]}
            log(ev, log_path)
            res["fills"].append(ev)
        elif p["sz"] < float(b.get("sz") or 0) - 1e-12:
            b["sz"] = p["sz"]                         # the take profit partly filled — the rest stays on its order
        b["upl"] = p["upl"]
        if b.get("soft") and b.get("tp") and inst:   # the watched take profit (lead instruments)
            last = float((ctx.ticker(inst_id) or {}).get("last") or 0)
            if last and ((b["side"] == "L" and last >= b["tp"]) or (b["side"] == "S" and last <= b["tp"])):
                seq += 1
                _cancel_all(ctx, b)
                _close_market(ctx, b, p["sz"], inst, now, seq, sleep)
                res["closed"].append(_finish(ctx, st, inst_id, b, now, "тейк", log_path))
                continue

    # 2. the sleeve kill
    upl = sum(float(b.get("upl") or 0.0) for b in st["bots"].values())
    st["upl"] = round(upl, 2)
    eq = BUDGET + float(st.get("realized") or 0.0) + upl
    st["equity"] = round(eq, 2)
    if not st.get("killed") and (eq <= KILL_EQ or float(st.get("realized") or 0.0) <= -KILL_LOSS):
        for inst_id, b in list(st["bots"].items()):
            inst = ctx.inst(inst_id)
            p = ctx.positions(fresh=True).get(inst_id)
            _cancel_all(ctx, b)
            if p and inst:
                seq += 1
                _close_market(ctx, b, p["sz"], inst, now, seq, sleep)
            res["closed"].append(_finish(ctx, st, inst_id, b, now, "стоп рукава", log_path))
        st["killed"] = {"t": now, "equity": round(eq, 2), "realized": st.get("realized")}
        st.setdefault("alerts", []).append({"t": now, "text": f"DCA: рукав остановлен — капитал {eq:.2f}$ (≤ {KILL_EQ:.0f}$ или убыток ≥ "
                                                             f"{KILL_LOSS:.0f}$); всё закрыто, ключ {KEY} снят до решения владельца"})
        log({"ev": "dca_kill", "equity": round(eq, 2), "realized": st.get("realized")}, log_path)
        res["mode"] = "killed"
        live = False

    # 3. new bots at a new closed 15m bar
    bar_t = now // BAR * BAR - BAR
    if st.get("last_bar") != bar_t and not st.get("killed"):
        whale = {str(m.get("inst")) for m in (FU.load_state(env).get("trades") or {}).values()}
        fit_rep, fresh_n, seen_n, skips = {}, 0, 0, {}
        for coin in COINS:
            inst_id = f"{coin}-USDT-SWAP"
            if len(st["bots"]) >= N_BOTS:
                break
            why = ("бот уже есть" if inst_id in st["bots"] else "монета копий" if inst_id in whale else "есть позиция" if inst_id in pos
                   else "инструмент копирования (lead), подписчики: " + str(st.get("followers"))
                   if (ctx.lead and inst_id in ctx.lead_insts and not lead_ok) else None)
            if why:
                skips[coin] = why
                continue
            inst = ctx.inst(inst_id)
            if not inst:
                skips[coin] = "нет свопа"
                continue
            try:
                rows = (candles_fn or (lambda i: candles(ctx, i)))(inst_id)
            except Exception:  # noqa: BLE001
                continue
            if len(rows) < 40:
                continue
            seen_n += 1
            if rows[-1][0] != bar_t:                  # OKX has not confirmed the bar yet — this coin waits for the next pass
                skips[coin] = "свеча ещё не закрыта"
                continue
            fresh_n += 1
            sig = signal_from(rows)
            px = rows[-1][4] * (1 + SLIP)             # sized at the worst fill the entry allows → the ladder stays ≤ $50 of margin
            f = fit(inst, px, sig != "S")
            fit_rep[coin] = {"k": f[0], "ladder_usd": ladder_usd(inst, f[1])} if f else None
            if not sig or not f:
                continue
            k, L = f[0], ladder(inst, px, sig == "L", f[0])
            plan = {"inst": inst_id, "side": sig, "k": k, "ladder": [[round(p, 8), s] for p, s in L], "ladder_usd": ladder_usd(inst, L),
                    "margin_usd": round(sum(ladder_usd(inst, L)), 2)}
            if not live:
                log({"ev": "dca_dry_open", **plan}, log_path)
                res["opened"].append({**plan, "dry": True})
                continue
            long = sig == "L"
            tk = ctx.ticker(inst_id) or {}
            bid = float(tk.get("bidPx") or tk.get("last") or px)
            ask = float(tk.get("askPx") or tk.get("last") or px)
            f = fit(inst, max(ask, bid) * (1 + SLIP), long)          # the live price, the worst fill
            if not f:
                continue
            k, L = f
            plan.update({"k": k, "ladder_usd": ladder_usd(inst, L), "margin_usd": round(sum(ladder_usd(inst, L)), 2)})
            try:
                FU.set_leverage(ctx, inst_id, LEV, long)
                seq += 1
                ent = FU.fill(ctx, _body(ctx, inst_id, "buy" if long else "sell", "ioc", _sz(inst, L[0][1]), _cid(now, seq, "e"),
                                         _px(inst, ask * (1 + SLIP) if long else bid * (1 - SLIP), long), long=long), sleep)
            except Exception as e:  # noqa: BLE001
                log({"ev": "dca_open_error", "inst": inst_id, "error": str(e)[:160]}, log_path)
                continue
            if ent["filled"] <= 0:
                log({"ev": "dca_not_filled", "inst": inst_id}, log_path)
                continue
            avg = ent["avg_px"] or px
            b = {"inst": inst_id, "side": sig, "opened": now, "entry": avg, "k": k, "sz": ent["filled"], "filled": 1, "so_ids": [],
                 "soft": _soft(ctx, inst_id),
                 "ladder": [[round(avg * (1 - (1 if long else -1) * STEP * j), 8), s] for j, (_, s) in enumerate(L)]}
            st["bots"][inst_id] = b
            save_state(st, env)                       # the position exists now — never lose it to a crash below
            try:
                for j, (p_, s_) in enumerate(b["ladder"][1:], start=1):
                    seq += 1
                    b["so_ids"].append(_place(ctx, _body(ctx, inst_id, "buy" if long else "sell", "limit", _sz(inst, s_),
                                                         _cid(now, seq, "s"), _px(inst, p_, not long), long=long)))
                seq += 1
                _place_tp(ctx, b, inst, avg, ent["filled"], now, seq)
            except Exception as e:  # noqa: BLE001
                log({"ev": "dca_order_error", "inst": inst_id, "error": str(e)[:160]}, log_path)
            ev = {"ev": "dca_open", "inst": inst_id, "side": sig, "sz": ent["filled"], "avg": avg, "k": k, "tp": b.get("tp"),
                  "ladder_usd": plan["ladder_usd"], "margin_usd": plan["margin_usd"]}
            log(ev, log_path)
            res["opened"].append(ev)
            pos = ctx.positions(fresh=True)
        st["fit"] = fit_rep or st.get("fit")
        st["skips"] = skips
        st["lead"] = bool(ctx.lead)
        if seen_n and fresh_n * 2 >= seen_n:
            st["last_bar"] = bar_t

    # 4. the daily line and the owner status
    day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
    cl_ = st.get("closed") or []
    wins = sum(1 for c in cl_ if c["pnl"] > 0)
    line = {"day": day, "trades": len(cl_), "win_pct": round(wins / len(cl_) * 100, 1) if cl_ else None,
            "closed_usd": round(sum(c["pnl"] for c in cl_), 2), "equity": st.get("equity"), "open": len(st["bots"]), "upl": st.get("upl")}
    if st.get("day") != day:
        log({"ev": "dca_day", **line}, log_path)
        st["day"] = day
    st["line"] = line
    save_state(st, env)
    write_status(st, ov, env, res["mode"])
    return res


def write_status(st: dict, ov: dict, env=None, mode=None) -> None:
    doc = {"t": int(time.time() * 1000), "mode": mode, "key": {k: v for k, v in key(ov).items() if k in ("armed", "date", "reason", "budget")},
           "budget": BUDGET, "rules": {"bots": N_BOTS, "bot_margin": BOT_MARGIN, "lev": LEV, "tp": TP, "k": K, "step": STEP, "mult": MULT,
                                       "kill_equity": KILL_EQ, "kill_loss": KILL_LOSS},
           "line": st.get("line"), "equity": st.get("equity"), "realized": st.get("realized"), "upl": st.get("upl"),
           "killed": st.get("killed"), "fit": st.get("fit"), "skips": st.get("skips"), "lead": st.get("lead"),
           "followers": st.get("followers"), "followers_t": st.get("fol_t"), "followers_raw": st.get("fol_raw"), "followers_pause": st.get("fol_pause"), "alerts": (st.get("alerts") or [])[-10:],
           "bots": [{"inst": i, "side": b["side"], "entry": b.get("entry"), "k": b.get("k"), "filled": b.get("filled"), "tp": b.get("tp"),
                     "upl": b.get("upl"), "ladder": b.get("ladder")} for i, b in (st.get("bots") or {}).items()],
           "closed": (st.get("closed") or [])[-20:][::-1]}
    p = status_path(env)
    try:
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)
    except OSError:
        pass


def summary(r: dict) -> str | None:
    if not r or r.get("why"):
        return None
    bits = []
    if r["opened"]:
        bits.append(("план (лог): " if r["mode"] != "real" else "открыто: ") + ", ".join(f"{o['inst']} {o['side']}" for o in r["opened"]))
    if r["fills"]:
        bits.append(f"страховок исполнено: {len(r['fills'])}")
    if r["closed"]:
        bits.append("закрыто: " + ", ".join(f"{c['inst']} {c['pnl']:+.2f}$ ({c['why']})" for c in r["closed"]))
    return ("DCA OKX (" + {"real": "реальные деньги", "log": "режим лога", "killed": "остановлен"}.get(r["mode"], "?") + "): "
            + "; ".join(bits)) if bits else None
