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
  • «trend_filter»: "btc_coin_ema200_4h" in the key (OFF when absent): no new long bot while BTC or the coin closed its last 4h
    candle below a FALLING EMA200, no new short while either is above a RISING one; data missing → no new bot (trend_gate);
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
# 02.12 20:35 (owner): a FIXED working size — realised profit above it is swept (a ledger on the same account: it no longer feeds
# the bots and returns to the general futures budget); a loss is never refilled from the swept total. Steps 250 → 500 → … ≤ 1000,
# each only with the owner's explicit yes («working_usd» in the key). Alerts at swept ≥ $250 («DCA вернул свой бюджет») and ≥ $500.
WORK_STEPS, WORK_CAP = (250.0, 500.0, 750.0, 1000.0), 1000.0


SMALL_STEPS = (100.0,)           # 06.12 10:40 (owner «Да»): a $100 sleeve, 2 bots × $50 — only with the key saying so


def working(ov: dict | None) -> float:
    w = float(key(ov).get("working_usd") or BUDGET)
    if w in SMALL_STEPS:
        return w
    return min(WORK_CAP, max(BUDGET, w)) if w in WORK_STEPS else BUDGET


def n_bots(ov: dict | None) -> int:
    """bots in the sleeve: the key's «bots» (1–5), else N_BOTS"""
    try:
        n = int(key(ov).get("bots") or N_BOTS)
    except (TypeError, ValueError):
        n = N_BOTS
    return max(1, min(N_BOTS, n))


def kill_levels(ov: dict | None) -> tuple[float, float]:
    """(kill when the sleeve's equity ≤ this, kill when its loss ≥ this): the key's kill_equity / kill_loss, else the defaults"""
    k = key(ov)
    return float(k.get("kill_equity") or KILL_EQ), float(k.get("kill_loss") or KILL_LOSS)


def ledger(st: dict, w: float) -> dict:
    """sweep the realised profit above the working size → {"cash" (the sleeve's own money), "swept"}; since a sleeve restart (the
    key's «sleeve_start», 06.12) only the realised P/L and the sweeps AFTER it count against the new working size"""
    base = st.get("sleeve_base") or {}
    b_r, b_s = float(base.get("realized") or 0.0), float(base.get("swept") or 0.0)
    swept = float(st.get("swept") or 0.0) - b_s
    cash = w + float(st.get("realized") or 0.0) - b_r - swept
    if cash > w:
        swept += cash - w
        cash = w
    st["swept"], st["cash"] = round(b_s + swept, 2), round(cash, 2)
    return {"cash": cash, "swept": swept}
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
    w = working(ov)
    cash = ledger(dict(st), w)["cash"]
    return round(max(0.0, cash + float(st.get("upl") or 0.0)), 2)


# ── sizing ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def rules(k_: dict | None) -> dict:
    """the ladder rules NEW bots use: the key's «rules» names a paper variant of cnq/agents/dca_desk.py (only d1 / d3 —
    same entry signal, they differ in TP / safety count / step / volume multiplier); no key or anything else → d1 (the constants).
    A bot keeps the rules it was opened with (stored on the bot), so switching never re-prices an open ladder or its TP."""
    name = (k_ or {}).get("rules")
    if name in ("d1", "d3"):
        from ..agents import dca_desk as DD
        v = DD.VARIANTS[name]
        return {"name": name, "tp": float(v["tp"]), "k": int(v["k"]), "step": float(v["step"]), "mult": float(v["mult"])}
    return {"name": "d1", "tp": TP, "k": K, "step": STEP, "mult": MULT}


def weights(k: int, m: float = MULT) -> list:
    w = [m ** j for j in range(k + 1)]
    s = sum(w)
    return [x / s for x in w]


def ladder(inst: dict, px: float, long: bool, k: int = K, margin: float = BOT_MARGIN, step: float = STEP, mult: float = MULT) -> list | None:
    """[(price, contracts)] for the base order + k safety orders, the whole ladder ≤ BOT_MARGIN of margin at LEV; None = OKX's
    minimum size does not fit even one order at this k"""
    ct, lot, mn = float(inst["ctVal"]), float(inst["lotSz"]), float(inst["minSz"])
    s = 1 if long else -1
    out = []
    for j, w in enumerate(weights(k, mult)):
        p = px * (1 - s * step * j)
        sz = math.floor(margin * LEV * w / (ct * p) / lot + 1e-9) * lot
        if sz < mn - 1e-12:
            return None
        out.append((p, round(sz, 10)))
    return out


def fit(inst: dict, px: float, long: bool = True, margin: float = BOT_MARGIN, R: dict | None = None) -> tuple[int, list] | None:
    """the largest k ≤ the rules' K whose ladder meets the minimum size (K if it fits)"""
    R = R or rules(None)
    for k in range(R["k"], -1, -1):
        L = ladder(inst, px, long, k, margin, R["step"], R["mult"])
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


MAX_NEW_PER_PASS = 2            # the DCA's API budget: ≤ 2 new ladders (≤ 16 orders) a pass, after the whale pass in the same loop


def _rate_limited(e) -> bool:
    return any(c in str(e) for c in ("50011", "50061", "Too Many Requests"))


def whale_reserve(ctx, env, pos: dict, ov: dict | None = None) -> float:
    """the whale budget not yet in use as margin (okx_futures' cached budget minus this sleeve's carve, minus the whale positions'
    margin) — DCA never takes it.
    08.12 10:44 (owner, real money: «DCA пилот должен работать»): while the copies are paused (fut_pause_1203 on) no copy can open,
    so a reserve kept for them only blocked the pilot (07.12: 5 signals, 0 bots — free $163 < reserve ≈ $200). With the key's
    «reserve_free_when_copies_paused» the reserve is 0 during the pause; the sleeve's own $100 line and kill switches stay."""
    from . import okx_futures as FU
    k_ = key(ov) if ov is not None else None
    if k_ and k_.get("reserve_free_when_copies_paused") and ((ov or {}).get("fut_pause_1203") or {}).get("on"):
        return 0.0
    fst = FU.load_state(env)
    bud = float((fst.get("budget") or {}).get("usd") or 0.0) - carve(env)
    used = 0.0
    for m in (fst.get("trades") or {}).values():
        p = pos.get(m.get("inst"))
        if p:
            used += float(p.get("notional") or 0.0) / max(1.0, float(m.get("lev") or 1))
    return round(max(0.0, bud - used), 2)


def btc_regime(ctx) -> int:
    """BTC closed-4h EMA20 vs EMA50 (the lab's S6): +1 up, −1 down, 0 unknown"""
    from ..agents import dca_desk as DD
    try:
        d = ctx.get("/api/v5/market/candles", {"instId": "BTC-USDT-SWAP", "bar": "4H", "limit": "300"}, signed=False) or []
    except Exception:  # noqa: BLE001
        return 0
    c = [float(r[4]) for r in sorted(d, key=lambda r: int(r[0])) if str(r[8] if len(r) > 8 else "1") == "1"]
    if len(c) < 60:
        return 0
    return 1 if DD.ema_last(c, 20) > DD.ema_last(c, 50) else -1


TREND_FILTER = "btc_coin_ema200_4h"
H4 = 4 * 3_600_000
TREND_MIN_BARS = 260               # closed 4h bars needed for EMA200 + its 6-bar slope; fewer → no data → no new bot (fail closed)


def ema_series(xs: list, n: int) -> list:
    """the research's EMA (scripts/research/dca_improve.py _ema): seeded with the first value, alpha 2 / (n + 1)"""
    out, e, a = [], None, 2 / (n + 1)
    for x in xs:
        e = x if e is None else e + a * (x - e)
        out.append(e)
    return out


def trend_from_closes(c: list) -> int | None:
    """closed 4h closes, oldest first → +1 «up» (close > EMA200 and EMA200 above its value 6 bars before), −1 «down» (close < EMA200
    and EMA200 below its value 6 bars before), 0 neither; None when there are too few bars (the caller fails closed)"""
    if not c or len(c) < TREND_MIN_BARS:
        return None
    e = ema_series(c, 200)
    if c[-1] > e[-1] and e[-1] > e[-7]:
        return 1
    if c[-1] < e[-1] and e[-1] < e[-7]:
        return -1
    return 0


def closes_4h(ctx, inst_id: str, pages: int = 3) -> list:
    """closed 4h closes of a swap, oldest first: «candles» (300) + up to 3 pages of «history-candles» (100 each) so the EMA200 seed
    weighs < 1 % — the same public endpoints the executor already uses (btc_regime, range_guard)"""
    d = ctx.get("/api/v5/market/candles", {"instId": inst_id, "bar": "4H", "limit": "300"}, signed=False) or []
    rows = {int(r[0]): float(r[4]) for r in d if str(r[8] if len(r) > 8 else "1") == "1"}
    for _ in range(pages):
        if not rows:
            break
        try:
            h = ctx.get("/api/v5/market/history-candles", {"instId": inst_id, "bar": "4H", "limit": "100", "after": str(min(rows))},
                        signed=False) or []
        except Exception:  # noqa: BLE001
            break
        got = {int(r[0]): float(r[4]) for r in h if str(r[8] if len(r) > 8 else "1") == "1" and int(r[0]) not in rows}
        if not got:
            break
        rows.update(got)
    return [rows[t] for t in sorted(rows)]


def trend_4h(ctx, inst_id: str) -> int | None:
    try:
        return trend_from_closes(closes_4h(ctx, inst_id))
    except Exception:  # noqa: BLE001
        return None


def trend_gate(ctx, st: dict, coin: str, sig: str, now: int) -> str | None:
    """«trend_filter»: "btc_coin_ema200_4h" in the key (OFF when absent) — the research variant «trend_coin» of
    scripts/research/dca_improve.py (passed: −96 $ per $100 against the base −331 over 2 years). New bots only; open bots, their
    safety orders and take-profits are untouched (the research did not gate safety orders). On the LAST CLOSED 4h candle:
      no new LONG while BTC or the coin is «down» (close < EMA200 and EMA200 falling vs 6 bars before);
      no new SHORT while BTC or the coin is «up» (close > EMA200 and EMA200 rising vs 6 bars before).
    Fail closed: BTC's or the coin's 4h data missing → no new bot. Returns the skip reason, or None when the bot may open.
    Cached per closed 4h bar in the state («trend»)."""
    bar = now // H4 * H4 - H4
    cache = st.get("trend") if isinstance(st.get("trend"), dict) else {}
    if cache.get("bar") != bar:
        cache = {"bar": bar, "v": {}}
    v = cache["v"]
    for c in ("BTC", coin):
        if c not in v or v[c] is None:
            v[c] = trend_4h(ctx, f"{c}-USDT-SWAP")
    st["trend"] = cache
    tb, tc = v.get("BTC"), v.get(coin)
    if tb is None or tc is None:
        return f"фильтр тренда 4ч: нет данных по {'BTC' if tb is None else coin} — новый бот не открыт"
    word = {1: "выше растущей EMA200", -1: "ниже падающей EMA200"}
    if sig == "L":
        bad = [c for c, t in (("BTC", tb), (coin, tc)) if t == -1]
        if bad:
            return f"фильтр тренда 4ч: {' и '.join(dict.fromkeys(bad))} {word[-1]} — новые лонги нельзя"
    if sig == "S":
        bad = [c for c, t in (("BTC", tb), (coin, tc)) if t == 1]
        if bad:
            return f"фильтр тренда 4ч: {' и '.join(dict.fromkeys(bad))} {word[1]} — новые шорты нельзя"
    return None


def _n(x) -> str:
    return f"{float(x):,.0f}".replace(",", " ")


def range_guard(ctx, st: dict, k_: dict, now: int, log_path=None) -> dict | None:
    """06.12 10:40 (owner «Да»): the key's «range_floor» (e.g. 40 700) — while BTC's LAST CLOSED 4h candle closed below it: no new
    bots and no new safety orders (resting ones cancelled by the guard; open positions keep their take-profit). Checked every 5 min;
    an alert once per break and once on the return. No floor in the key → None."""
    try:
        floor = float(k_.get("range_floor") or 0)
    except (TypeError, ValueError):
        floor = 0.0
    if floor <= 0:
        return None
    rc = st.get("range") or {}
    if now - int(rc.get("t") or 0) >= 5 * 60_000:
        try:
            d = ctx.get("/api/v5/market/candles", {"instId": "BTC-USDT-SWAP", "bar": "4H", "limit": "5"}, signed=False) or []
            done = sorted((r for r in d if str(r[8] if len(r) > 8 else "1") == "1"), key=lambda r: int(r[0]))
            if done:
                rc = {"t": now, "bar": int(done[-1][0]), "close": float(done[-1][4])}
                st["range"] = rc
        except Exception:  # noqa: BLE001
            pass
    c = rc.get("close")
    below = c is not None and float(c) < floor
    if below and not st.get("range_alert"):
        st["range_alert"] = {"t": now, "close": c}
        st.setdefault("alerts", []).append({"t": now, "text": f"DCA: BTC закрыл 4ч свечу на {_n(c)} — ниже коридора {_n(floor)}: новые боты и "
                                                             "страховки остановлены, открытые позиции держат свои тейки"})
        log({"ev": "dca_range_break", "close": c, "floor": floor}, log_path)
    elif not below and c is not None and st.get("range_alert"):
        st.pop("range_alert", None)
        st.setdefault("alerts", []).append({"t": now, "text": f"DCA: BTC снова закрыл 4ч свечу выше {_n(floor)} — новые боты и страховки снова разрешены"})
        log({"ev": "dca_range_back", "close": c, "floor": floor}, log_path)
    if below:
        return {"why": f"BTC 4ч закрылся ниже коридора {_n(floor)} — новые боты и страховки на паузе", "until": 10 ** 15,
                "all": True, "range": True}
    return None


def followers(ctx) -> int | None:
    """the lead account's current copiers on swaps: /api/v5/copytrading/config → details SWAP copyTraderNum; when OKX gives no SWAP
    number there, /api/v5/copytrading/copy-traders?instType=SWAP (the lead's current copy traders). None = unknown (no arming)"""
    FOL_RAW.clear()
    n, code = None, None
    try:
        d = ctx.get("/api/v5/copytrading/config", {}) or []
        c0 = d[0] if isinstance(d, list) and d else d if isinstance(d, dict) else {}
        FOL_RAW["config"] = [{k: x.get(k) for k in ("instType", "roleType", "copyTraderNum", "maxCopyTraderNum")} for x in c0.get("details") or []]
        code = c0.get("uniqueCode")
        for x in c0.get("details") or []:
            if str(x.get("instType") or "").upper() == "SWAP" and str(x.get("copyTraderNum") or "").strip() != "":
                n = int(float(x["copyTraderNum"]))
    except Exception as e:  # noqa: BLE001
        FOL_RAW["config_error"] = type(e).__name__ + ": " + str(e)[:80]
    if n is not None:
        return n
    try:
        if not code:
            raise ValueError("нет uniqueCode")
        d = ctx.get("/api/v5/copytrading/copy-traders", {"instType": "SWAP", "uniqueCode": code}) or []
        c0 = d[0] if isinstance(d, list) and d else d if isinstance(d, dict) else {}
        FOL_RAW["copy_traders_keys"] = sorted(c0.keys())[:12]
        lst = c0.get("copyTraders")
        if isinstance(lst, list):
            FOL_RAW["copy_traders_n"] = len(lst)
            return len(lst)
    except Exception as e:  # noqa: BLE001
        FOL_RAW["copy_traders_error"] = type(e).__name__ + ": " + str(e)[:80]
    try:                                              # the public list of this lead trader's copiers (no allowlist needed)
        if not code:
            raise ValueError("нет uniqueCode")
        d = ctx.get("/api/v5/copytrading/public-copy-traders", {"instType": "SWAP", "uniqueCode": code, "limit": "100"}, signed=False) or []
        c0 = d[0] if isinstance(d, list) and d else d if isinstance(d, dict) else {}
        FOL_RAW["public_keys"] = sorted(c0.keys())[:12]
        lst = c0.get("copyTraders")
        if isinstance(lst, list):
            FOL_RAW["public_n"] = len(lst)
            return len(lst)
    except Exception as e:  # noqa: BLE001
        FOL_RAW["public_error"] = type(e).__name__ + ": " + str(e)[:80]
    return None


def _soft(ctx, inst_id: str) -> bool:
    """a lead instrument: the take profit is watched every minute and closed at market through the lead sub-positions"""
    return bool(ctx.lead and inst_id in ctx.lead_insts)


def _place_tp(ctx, b: dict, inst: dict, avg: float, sz: float, now: int, seq: int) -> None:
    long = b["side"] == "L"
    _cancel(ctx, b["inst"], b.get("tp_id"))
    tpp = float(b.get("tp_pct") or TP)                # the rules the bot was opened with (old bots: d1's 0.6 %)
    tp = avg * (1 + tpp) if long else avg * (1 - tpp)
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


def _last_hist(ctx, inst_id: str, since: int, until: int | None = None) -> dict | None:
    try:
        hs = ctx.get("/api/v5/account/positions-history", {"instType": "SWAP", "instId": inst_id}) or []
    except Exception:  # noqa: BLE001
        return None
    hs = [h for h in hs if h.get("instId") == inst_id and int(h.get("uTime") or 0) >= since - 60_000
          and (until is None or int(h.get("uTime") or 0) <= until)]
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


def give_way(ctx, inst_id: str, now: int, sleep=time.sleep, env=None, log_path=None) -> tuple:
    """02.12 20:29 (owner): the whale desk wants an instrument a DCA bot holds. The bot in profit (open P/L ≥ the round-trip fees, so
    it closes ≥ $0 net) → closed now, the copy opens as usual («closed»). At a loss → the bot keeps running to its own take profit
    or liquidation and the whale signal waits («deferred»). Never netted either way. → (action, {px, avg, upl, fees})"""
    p = ctx.positions(fresh=True).get(inst_id)
    if not p:
        return "free", {}
    fees = round(float(p.get("notional") or 0.0) * 0.001, 4)          # taker in + out on the notional
    info = {"px": p.get("markPx"), "avg": p.get("avgPx"), "upl": round(float(p.get("upl") or 0.0), 4), "fees": fees}
    if info["upl"] - fees >= 0:
        yield_inst(ctx, inst_id, now, sleep, env, log_path)
        return "closed", info
    return "deferred", info


def note(env, ev: dict) -> None:
    """an event from the whale side (deferred / entered later / dropped / closed in profit) into the DCA owner status"""
    st = load_state(env)
    if not st:
        return
    st.setdefault("events", []).append({"t": int(time.time() * 1000), **ev})
    st["events"] = st["events"][-40:]
    save_state(st, env)


def _finish(ctx, st: dict, inst_id: str, b: dict, now: int, why: str, log_path) -> dict:
    h = _last_hist(ctx, inst_id, int(b.get("opened") or now))
    pnl = float(h.get("realizedPnl") or 0.0) if h else 0.0
    typ = str((h or {}).get("type") or "")
    if typ in ("3", "4"):
        why = "ликвидация"
    elif typ in ("5", "6"):                       # 26.12 (п. 424): OKX auto-deleveraging closed it — label only, money rules unchanged
        why = "автосокращение биржи (ADL)"
    # 03.12: OKX's position history can lag the close by minutes — a close without its history row is kept «pending» and read
    # again on the next passes (it used to count as $0 and showed as a loss in the win rate)
    st.setdefault("closed", []).append({"inst": inst_id, "side": b["side"], "opened": b.get("opened"), "closed": now, "pnl": round(pnl, 2),
                                        "why": why, "orders": b.get("filled", 1), "k": b.get("k"), **({} if h else {"pending": True})})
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
    RU = rules(k_)                                  # entry / TP / safety rules for NEW bots (owner key «rules»: d1 or d3)
    res = {"t": now, "mode": None, "opened": [], "fills": [], "closed": [], "why": None}
    if not k_:
        res["why"] = f"нет ключа {KEY} — DCA выключен"
        return res
    st = load_state(env)
    st.setdefault("bots", {})
    st.setdefault("started", now)
    ss = O._ms(k_.get("sleeve_start"))                # 06.12 (owner «Да» 10:40): a new sleeve — the ledger restarts from here, a kill clears
    if ss and ss > int(st.get("sleeve_t") or 0):
        st["sleeve_t"] = ss
        st["sleeve_base"] = {"realized": float(st.get("realized") or 0.0), "swept": float(st.get("swept") or 0.0)}
        if st.get("killed"):
            st["killed_before"] = st.pop("killed")
        st.pop("range_alert", None)
        log({"ev": "dca_sleeve_start", "t": ss, "working": working(ov), "bots": n_bots(ov), "base": st["sleeve_base"]}, log_path)
    live = armed(ov, st)
    res["mode"] = "real" if live else ("killed" if st.get("killed") else "log")
    cl = cl or FU.connect(env)
    cfg = cl.config()
    bad = FU.refuse(cfg, cl, env)                     # the same account checks as the whale sleeve (key world, mode, no withdraw)
    if bad:
        res["why"] = bad
        return res
    ctx = FU.Ctx(cl, cfg, env)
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
            # the take profit partly filled — the rest stays on its order. 26.12 (п. 424): a partial OKX auto-deleveraging looks the
            # same from here, so the shrink is journalled (label only; nothing is placed or cancelled)
            log({"ev": "dca_size_down", "inst": inst_id, "side": b["side"], "from": b.get("sz"), "to": p["sz"]}, log_path)
            b["sz"] = p["sz"]
        b["upl"] = p["upl"]
        if not b.get("ladder_ok", True) and inst and not (st.get("guard") and (b["side"] == "L" or st["guard"].get("all"))):   # rebuild once
            try:
                _cancel_all(ctx, b)
                long = b["side"] == "L"
                b["so_ids"] = []
                for j, (p_, s_) in enumerate(b["ladder"][1:], start=1):
                    if j < int(b.get("filled") or 1):
                        continue
                    seq += 1
                    b["so_ids"].append(_place(ctx, _body(ctx, inst_id, "buy" if long else "sell", "limit", _sz(inst, s_),
                                                         _cid(now, seq, "s"), _px(inst, p_, not long), long=long)))
                seq += 1
                _place_tp(ctx, b, inst, float(p["avgPx"] or b["entry"]), p["sz"], now, seq)
                b["ladder_ok"] = True
                log({"ev": "dca_ladder_rebuilt", "inst": inst_id, "so": len(b["so_ids"])}, log_path)
            except Exception as e:  # noqa: BLE001
                log({"ev": "dca_order_error", "inst": inst_id, "error": str(e)[:160]}, log_path)
        if b.get("soft") and b.get("tp") and inst:   # the watched take profit (lead instruments)
            last = float((ctx.ticker(inst_id) or {}).get("last") or 0)
            if last and ((b["side"] == "L" and last >= b["tp"]) or (b["side"] == "S" and last <= b["tp"])):
                seq += 1
                _cancel_all(ctx, b)
                _close_market(ctx, b, p["sz"], inst, now, seq, sleep)
                res["closed"].append(_finish(ctx, st, inst_id, b, now, "тейк", log_path))
                continue

    # 1a. closes whose OKX history row was not there yet
    for c_ in st.get("closed") or []:
        legacy = "pending" not in c_ and c_.get("pnl") == 0.0          # closed before 03.12's fix as «$0»: read once more
        if (c_.get("pending") or legacy) and now - int(c_.get("closed") or now) < 48 * 3_600_000:
            h = _last_hist(ctx, c_["inst"], int(c_.get("opened") or now), int(c_.get("closed") or now) + 30 * 60_000)
            if not h and legacy:
                c_["pending"] = False                     # nothing to read for it — leave it as it was
                continue
            if h:
                pnl = float(h.get("realizedPnl") or 0.0)
                st["realized"] = round(float(st.get("realized") or 0.0) + pnl, 2)
                c_["pnl"], c_["pending"] = round(pnl, 2), False
                if str(h.get("type") or "") in ("5", "6"):
                    c_["why"] = "автосокращение биржи (ADL)"
                if str(h.get("type") or "") in ("3", "4"):
                    c_["why"] = "ликвидация"
                    st.setdefault("alerts", []).append({"t": now, "text": f"DCA: ликвидация {c_['inst']}, {pnl:+.2f}$"})
                log({"ev": "dca_close_resolved", "inst": c_["inst"], "pnl": c_["pnl"], "why": c_["why"]}, log_path)

    # 1c. the news guard (owner key news_guard_1203, OFF until armed): no new long bots; long bots' resting safety orders cancelled
    try:
        from ..agents import news_shock as NSG
        gd = NSG.guard(env, ov, now)
    except Exception:  # noqa: BLE001
        gd = None
    rg = range_guard(ctx, st, k_, now, log_path)       # 06.12 (owner): BTC's last closed 4h candle below the corridor → no new bots or SOs
    if rg:                                             # the corridor guard covers every side; it wins over a longs-only news guard
        gd = rg
    if k_.get("no_new_buys"):                          # 04.12 18:57 (owner: «продолжать… только на демо счете»): no new bots, no safety
        gd = {"why": str(k_.get("no_new_buys_ru") or "торговля остановлена владельцем"), "until": 10 ** 15, "all": True}  # orders; TPs stay
    st["guard"] = gd
    if gd:
        for inst_id, b in st["bots"].items():
            if (b["side"] == "L" or gd.get("all")) and b.get("so_ids"):
                for oid in b["so_ids"]:
                    _cancel(ctx, inst_id, oid)
                b["so_ids"], b["ladder_ok"] = [], False        # rebuilt (unfilled levels only) once the guard ends
                log({"ev": "dca_guard_so_cancelled", "inst": inst_id, "why": gd["why"]}, log_path)

    # 1b. isolated, never topped up: a DCA position not isolated, or with more margin than its ladder → an alert (OKX auto-add?)
    if st["bots"]:
        try:
            raw = {x.get("instId"): x for x in ctx.get("/api/v5/account/positions", {"instType": "SWAP"}) or []}
        except Exception:  # noqa: BLE001
            raw = {}
        for inst_id, b in st["bots"].items():
            x = raw.get(inst_id) or {}
            mg = float(x.get("margin") or x.get("imr") or 0.0)
            bad = None
            if x and str(x.get("mgnMode") or "isolated") != "isolated":
                bad = f"режим маржи {x.get('mgnMode')} вместо изолированной"
            elif mg > float(b.get("ladder_usd_total") or BOT_MARGIN) * 1.1 + 1.0:
                bad = f"маржа {mg:.2f}$ больше лестницы {float(b.get('ladder_usd_total') or BOT_MARGIN):.2f}$ — проверь автопополнение в OKX"
            if bad and b.get("margin_alert") != bad:
                b["margin_alert"] = bad
                st.setdefault("alerts", []).append({"t": now, "text": f"DCA {inst_id}: {bad}"})
                log({"ev": "dca_margin_alert", "inst": inst_id, "why": bad}, log_path)

    # 1d. 03.12 14:18 (owner: «Закрываем лонги, пока что останавливаем торговлю»): «close_longs» (ISO / ms) in the key → every LONG
    # bot opened before it is closed at market once (its TP and safety orders cancelled first); «pause»: true → no new bots at all
    cl_t = O._ms(k_.get("close_longs"))
    if cl_t and live and now >= cl_t:
        for inst_id, b in list(st["bots"].items()):
            if b["side"] != "L" or int(b.get("opened") or 0) > cl_t:
                continue
            inst = ctx.inst(inst_id)
            p = ctx.positions(fresh=True).get(inst_id)
            _cancel_all(ctx, b)
            if p and inst:
                seq += 1
                _close_market(ctx, b, p["sz"], inst, now, seq, sleep)
            fin = _finish(ctx, st, inst_id, b, now, "решение владельца: закрыть лонги", log_path)
            res["closed"].append(fin)
            st.setdefault("alerts", []).append({"t": now, "text": f"DCA: лонг {inst_id} закрыт по решению владельца, P/L {float(fin.get('pnl') or 0):+.2f}$"
                                                if isinstance(fin, dict) else f"DCA: лонг {inst_id} закрыт по решению владельца"})
            log({"ev": "dca_owner_close", "inst": inst_id, "why": k_.get("pause_reason")}, log_path)

    # 2. the sleeve kill
    upl = sum(float(b.get("upl") or 0.0) for b in st["bots"].values())
    st["upl"] = round(upl, 2)
    W = working(ov)
    NB = n_bots(ov)
    KE, KL = kill_levels(ov)
    lg = ledger(st, W)
    eq = lg["cash"] + upl
    st["equity"], st["working"] = round(eq, 2), W
    for lvl, txt in ((250.0, "DCA вернул свой бюджет: выведено в общий баланс ≥ $250"),
                     (500.0, "DCA вывел ≥ $500 — можно поднять рабочий размер до $500 (только с вашего «да»: working_usd 500 в ключе)")):
        if lg["swept"] >= lvl and lvl not in (st.get("swept_alerts") or []):
            st.setdefault("swept_alerts", []).append(lvl)
            st.setdefault("alerts", []).append({"t": now, "text": txt})
            log({"ev": "dca_swept_alert", "swept": round(lg["swept"], 2), "level": lvl}, log_path)
    if not st.get("killed") and (eq <= KE or W - lg["cash"] >= KL):
        for inst_id, b in list(st["bots"].items()):
            inst = ctx.inst(inst_id)
            p = ctx.positions(fresh=True).get(inst_id)
            _cancel_all(ctx, b)
            if p and inst:
                seq += 1
                _close_market(ctx, b, p["sz"], inst, now, seq, sleep)
            res["closed"].append(_finish(ctx, st, inst_id, b, now, "стоп рукава", log_path))
        st["killed"] = {"t": now, "equity": round(eq, 2), "realized": st.get("realized")}
        st.setdefault("alerts", []).append({"t": now, "text": f"DCA: рукав остановлен — капитал {eq:.2f}$ (≤ {KE:.0f}$ или убыток ≥ "
                                                             f"{KL:.0f}$); всё закрыто, ключ {KEY} снят до решения владельца"})
        log({"ev": "dca_kill", "equity": round(eq, 2), "realized": st.get("realized")}, log_path)
        res["mode"] = "killed"
        live = False

    # 3. new bots at a new closed 15m bar
    bar_t = now // BAR * BAR - BAR
    paused = bool(k_.get("pause")) or bool(k_.get("no_new_buys"))
    long_only = bool(k_.get("long_only"))             # 03.12 16:55 (owner): the pilot restarts long-only
    if paused:                                        # 03.12 16:42 (owner): the staged re-entry's stage 2 lifts the pause, long-only
        try:
            from . import okx_owner_entry as OE
            oe = OE.cfg(ov) or {}
            if (oe.get("stage2") or {}).get("dca_resume_long_only") and OE.resumed_dca(env) and not k_.get("no_new_buys"):
                paused, long_only = False, True
        except Exception:  # noqa: BLE001
            pass
    if paused:
        st["skips"] = {"*": f"DCA на паузе: {k_.get('pause_reason') or 'решение владельца'}"}
    if st.get("last_bar") != bar_t and not st.get("killed") and not paused:
        whale = {str(m.get("inst")) for m in (FU.load_state(env).get("trades") or {}).values()}
        fit_rep, fresh_n, seen_n, skips = {}, 0, 0, {}
        regime = None
        new_n = 0
        for coin in COINS:
            inst_id = f"{coin}-USDT-SWAP"
            if len(st["bots"]) >= NB or new_n >= MAX_NEW_PER_PASS:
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
            if sig == "L" and st.get("guard"):
                skips[coin] = (st["guard"].get("why") if st["guard"].get("range") else "защитный режим новостей — новые лонги на паузе")
                continue
            if coin in set(k_.get("exclude") or []):          # 03.12 17:36 (owner): coins kept out of NEW bots
                skips[coin] = f"исключено владельцем: {k_.get('exclude_reason') or ''}"
                continue
            if sig == "S" and long_only:
                skips[coin] = "после возврата (этап 2) — только лонги"
                continue
            if sig == "L" and k_.get("pause_longs") and not long_only:   # 03.12 14:12 (owner): no NEW long bots; open bots continue
                skips[coin] = f"новые лонги на паузе: {k_.get('pause_reason') or 'решение владельца'}"
                continue
            if sig and k_.get("regime_side"):              # S6 (owner key, OFF unless set): new bots only on the BTC 4h regime side
                if regime is None:
                    regime = btc_regime(ctx)
                if (sig == "L" and regime < 0) or (sig == "S" and regime > 0) or regime == 0:
                    skips[coin] = f"режим BTC 4ч {'вниз' if regime < 0 else 'вверх' if regime > 0 else 'не определён'} — только {'шорты' if regime < 0 else 'лонги' if regime > 0 else 'ничего'}"
                    continue
            if sig in ("L", "S") and k_.get("trend_filter") == TREND_FILTER:   # research «trend_coin» (OFF unless the key says so)
                why_t = trend_gate(ctx, st, coin, sig, now)
                if why_t:
                    skips[coin] = why_t
                    continue
            px = rows[-1][4] * (1 + SLIP)             # sized at the worst fill the entry allows → the ladder stays ≤ $50 of margin
            f = fit(inst, px, sig != "S", W / NB, RU)
            fit_rep[coin] = {"k": f[0], "ladder_usd": ladder_usd(inst, f[1])} if f else None
            if not sig or not f:
                continue
            k, L = f[0], ladder(inst, px, sig == "L", f[0], W / NB, RU["step"], RU["mult"])
            plan = {"inst": inst_id, "side": sig, "k": k, "ladder": [[round(p, 8), s] for p, s in L], "ladder_usd": ladder_usd(inst, L),
                    "margin_usd": round(sum(ladder_usd(inst, L)), 2)}
            if not live:
                log({"ev": "dca_dry_open", **plan}, log_path)
                res["opened"].append({**plan, "dry": True})
                continue
            # the sleeve's own line: every open ladder (whole, filled or not) + this one ≤ the sleeve equity ($250 + its P/L)
            committed = sum(float(x.get("ladder_usd_total") or W / NB) for x in st["bots"].values())
            if committed + plan["margin_usd"] > eq + 1e-6:
                skips[coin] = f"лимит рукава: занято {committed:.0f}$ из {eq:.0f}$"
                continue
            # the whale copies keep their margin: free USDT after this whole ladder ≥ the whale budget not yet in use
            res_w = whale_reserve(ctx, env, pos, ov)
            avail = ctx.avail_usdt()
            if avail - plan["margin_usd"] < res_w:
                skips[coin] = f"резерв копий: свободно {avail:.0f}$, нужно оставить {res_w:.0f}$"
                continue
            long = sig == "L"
            tk = ctx.ticker(inst_id) or {}
            bid = float(tk.get("bidPx") or tk.get("last") or px)
            ask = float(tk.get("askPx") or tk.get("last") or px)
            f = fit(inst, max(ask, bid) * (1 + SLIP), long, W / NB, RU)      # the live price, the worst fill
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
            new_n += 1
            b = {"inst": inst_id, "side": sig, "opened": now, "entry": avg, "k": k, "sz": ent["filled"], "filled": 1, "so_ids": [],
                 "ladder_usd_total": plan["margin_usd"], "ladder_ok": False,
                 "soft": _soft(ctx, inst_id), "rules": RU["name"], "tp_pct": RU["tp"], "step": RU["step"],
                 "ladder": [[round(avg * (1 - (1 if long else -1) * RU["step"] * j), 8), s] for j, (_, s) in enumerate(L)]}
            st["bots"][inst_id] = b
            save_state(st, env)                       # the position exists now — never lose it to a crash below
            try:
                for j, (p_, s_) in enumerate(b["ladder"][1:], start=1):
                    seq += 1
                    b["so_ids"].append(_place(ctx, _body(ctx, inst_id, "buy" if long else "sell", "limit", _sz(inst, s_),
                                                         _cid(now, seq, "s"), _px(inst, p_, not long), long=long)))
                seq += 1
                _place_tp(ctx, b, inst, avg, ent["filled"], now, seq)
                b["ladder_ok"] = True
            except Exception as e:  # noqa: BLE001
                log({"ev": "dca_order_error", "inst": inst_id, "error": str(e)[:160]}, log_path)
                if _rate_limited(e):
                    break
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
    cl_ = [c for c in st.get("closed") or [] if not c.get("pending")]
    wins = sum(1 for c in cl_ if c["pnl"] > 0)
    line = {"day": day, "working": st.get("working"), "swept": st.get("swept"),
            "returned_pct": round(float(st.get("swept") or 0.0) / BUDGET * 100, 1),
            "trades": len(cl_), "win_pct": round(wins / len(cl_) * 100, 1) if cl_ else None,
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
           "budget": BUDGET, "working": st.get("working"), "swept": st.get("swept"), "cash": st.get("cash"),
           "returned_ru": f"бюджет возвращён: {float(st.get('swept') or 0.0) / BUDGET * 100:.0f}%",
           "rules": {"bots": n_bots(ov), "bot_margin": round(working(ov) / n_bots(ov), 2), "lev": LEV, "tp": rules(key(ov))["tp"], "k": rules(key(ov))["k"], "step": rules(key(ov))["step"], "mult": rules(key(ov))["mult"], "variant": rules(key(ov))["name"],
                                       "kill_equity": kill_levels(ov)[0], "kill_loss": kill_levels(ov)[1], "range_floor": key(ov).get("range_floor"),
                                       "trend_filter": key(ov).get("trend_filter")},
           "line": st.get("line"), "equity": st.get("equity"), "realized": st.get("realized"), "upl": st.get("upl"),
           "killed": st.get("killed"), "fit": st.get("fit"), "skips": st.get("skips"), "lead": st.get("lead"),
           "followers": st.get("followers"), "followers_t": st.get("fol_t"), "followers_raw": st.get("fol_raw"), "followers_pause": st.get("fol_pause"), "alerts": (st.get("alerts") or [])[-10:],
           "bots": [{"inst": i, "side": b["side"], "entry": b.get("entry"), "k": b.get("k"), "filled": b.get("filled"), "tp": b.get("tp"),
                     "upl": b.get("upl"), "ladder": b.get("ladder")} for i, b in (st.get("bots") or {}).items()],
           "closed": (st.get("closed") or [])[-20:][::-1], "events": (st.get("events") or [])[-15:][::-1]}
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
