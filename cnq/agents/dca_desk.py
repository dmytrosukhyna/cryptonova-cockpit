"""DCA bot desks (owner 01.12.2026 22:07: a paper copy of a Telegram «AI DCA bots» setup — 20 bots × 250 USDT at ×5, «99.8 % winners»).
PAPER ONLY, owner-only, TEST — never routed to the real account (no copy-signal id). The point is HONEST accounting: the closed-trade
P&L and win rate the way such bots are advertised, AND the equity with the open bots' unrealized P&L, their worst open loss, the max
drawdown of that equity and the liquidations — side by side.

One engine for the live desks (cnq/api/dca.py, OKX 15m candles) and the backtest (scripts/research/dca_backtest.py, Binance 15m archive).
Bot = one coin + one side with a fixed budget B (USDT of margin) at leverage L, isolated margin:
  base order + K safety orders; order k (k = 0 … K) has margin B · m^k / Σ m^j; safety order k fills at entry · (1 ∓ s · k);
  take profit at the average price · (1 ± tp); no stop (or an emergency stop when the open loss reaches −es × B);
  liquidation when the open loss reaches the POSTED margin (the filled orders' margin) less 0.5 % maintenance of the notional.
  Fees 0.05 % of the notional per fill (taker) and per exit; funding 0.01 % of the notional per 8 h held (a plain cost both ways).
Per 15m bar: the adverse extreme first (safety orders fill, then liquidation / the emergency stop), then the favourable extreme (TP) —
  a bar that does both counts the bad part first; after a safety order fills in a bar only that bar's close may take profit. One bot per coin + side; at most N bots open.
Entry signals on the closed 15m bar (both sides): RSI(14) ≤ lo and the close below the lower Bollinger band (20, 2) → long;
  RSI ≥ hi and the close above the upper band → short; «strict» adds a volume > 2 × its 20-bar mean.
"""
from __future__ import annotations

import math
import time

FEE = 0.0005
FUND_8H = 0.0001
MMR = 0.005
BAR_MS = 900_000

VARIANTS = {
    "d1": {"name": "DCA · как у них (20 × $250, ×5, TP 0,6 %, 5 страховок 1,5 % ×1,5, без стопа)", "n": 20, "budget": 250.0, "lev": 5,
           "tp": 0.006, "k": 5, "step": 0.015, "mult": 1.5, "estop": None, "rsi": (25, 75), "vol": False},
    "d2": {"name": "DCA · то же + аварийный стоп −15 % бюджета бота", "n": 20, "budget": 250.0, "lev": 5,
           "tp": 0.006, "k": 5, "step": 0.015, "mult": 1.5, "estop": 0.15, "rsi": (25, 75), "vol": False},
    "d3": {"name": "DCA · TP 1 %, 7 страховок 2 % ×1,3", "n": 20, "budget": 250.0, "lev": 5,
           "tp": 0.01, "k": 7, "step": 0.02, "mult": 1.3, "estop": None, "rsi": (25, 75), "vol": False},
    "d4": {"name": "DCA · скринер (15 × $350, строже вход: RSI 20/80 + всплеск объёма)", "n": 15, "budget": 350.0, "lev": 5,
           "tp": 0.006, "k": 5, "step": 0.015, "mult": 1.5, "estop": None, "rsi": (20, 80), "vol": True},
    # 01.12 follow-up (owner via coordinator): backtest first; they go live only if they survive 4 years with max DD < 30 % ("live": False)
    "d5": {"name": "DCA · d1 + режим BTC 4ч (EMA20/50) и пауза страховок в шторм", "n": 20, "budget": 250.0, "lev": 5,
           "tp": 0.006, "k": 5, "step": 0.015, "mult": 1.5, "estop": None, "rsi": (25, 75), "vol": False, "regime": True, "live": False},
    "d6": {"name": "DCA · d5 + максимум 3 страховки и стоп всего стола −8 % (пауза 24 ч)", "n": 20, "budget": 250.0, "lev": 5,
           "tp": 0.006, "k": 5, "step": 0.015, "mult": 1.5, "estop": None, "rsi": (25, 75), "vol": False, "regime": True, "max_so": 3,
           "eq_stop": 0.08, "live": False},
    # 31.12 backlog 448 (research 447 passed in H1, H2 and OLD): forward paper check of the pilot stand — d3 at 20 × $50 on the
    # pilot's coins with the trend filter btc_coin_ema200_4h; d8 also skips a new bot on a «fast» coin (NOA30). d7 is the control.
    "d7": {"name": "DCA · пилот-стенд: d3 20 × $50, монеты пилота, фильтр тренда EMA200 4ч (контроль к d8)", "n": 20, "budget": 50.0,
           "lev": 5, "tp": 0.01, "k": 7, "step": 0.02, "mult": 1.3, "estop": None, "rsi": (25, 75), "vol": False, "pilot": True,
           "trend": True},
    "d8": {"name": "DCA · d7 + NOA30: нет нового бота на монете из верхней четверти по медиане ATR% 1ч за 30 дн.", "n": 20,
           "budget": 50.0, "lev": 5, "tp": 0.01, "k": 7, "step": 0.02, "mult": 1.3, "estop": None, "rsi": (25, 75), "vol": False,
           "pilot": True, "trend": True, "noa30": True},
}
LIVE = [v for v, c in VARIANTS.items() if c.get("live", True)]
COINS = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "TRX", "AVAX", "LINK", "LTC", "DOT", "NEAR", "BCH", "SUI", "APT", "ARB", "OP",
         "ATOM", "INJ", "ETC", "FIL", "UNI", "AAVE", "XLM", "HBAR", "FET", "ICP", "TIA", "SEI"]
PILOT = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]


# ── indicators on a closed-bar list ────────────────────────────────────────────────────────────────────────────────────────
def signal(c: list, v: list, cfg: dict) -> str | None:
    """the last closed bar's signal from closes c and volumes v (oldest first) → «L» / «S» / None"""
    n = len(c)
    if n < 40:
        return None
    gains = losses = 0.0
    for i in range(n - 14, n):
        d = c[i] - c[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    rsi = 100.0 if losses == 0 else 100 - 100 / (1 + gains / losses)
    w = c[n - 20:]
    mu = sum(w) / 20
    sd = math.sqrt(sum((x - mu) ** 2 for x in w) / 20)
    lo, hi = cfg["rsi"]
    if cfg.get("vol"):
        vm = sum(v[n - 21:n - 1]) / 20
        if not vm or v[-1] < 2 * vm:
            return None
    if rsi <= lo and c[-1] < mu - 2 * sd:
        return "L"
    if rsi >= hi and c[-1] > mu + 2 * sd:
        return "S"
    return None


# ── one bot ────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def weights(k: int, m: float) -> list:
    w = [m ** j for j in range(k + 1)]
    s = sum(w)
    return [x / s for x in w]


def open_bot(cfg: dict, coin: str, side: str, px: float, t: int) -> dict:
    w = weights(cfg["k"], cfg["mult"])
    s = 1 if side == "L" else -1
    levels = [px * (1 - s * cfg["step"] * j) for j in range(cfg["k"] + 1)]
    b = {"coin": coin, "side": side, "t": t, "entry": px, "levels": levels, "w": w, "filled": 0, "qty": 0.0, "cost": 0.0, "margin": 0.0,
         "fees": 0.0, "budget": cfg["budget"], "lev": cfg["lev"], "worst": 0.0}
    _fill(b, 0, px)
    return b


def _fill(b, j, px):
    m = b["budget"] * b["w"][j]
    notional = m * b["lev"]
    q = notional / px
    b["qty"] += q
    b["cost"] += notional
    b["margin"] += m
    b["fees"] += notional * FEE
    b["filled"] += 1
    b["nxt"] = j + 1


def avg(b):
    return b["cost"] / b["qty"]


def upnl(b, px):
    s = 1 if b["side"] == "L" else -1
    return s * (px - avg(b)) * b["qty"]


def so_blocked(cfg: dict, side: str, ctx: dict | None) -> bool:
    """d5/d6: no new safety order while BTC moved > 3 % against the bot's side over the last 4 h or the daily ATR is above its
    90th percentile (ctx as of the previous bar's close); d6 also caps the safety orders at max_so"""
    if ctx and ctx.get("so_block"):                                   # the safety lab / a desk-level cap or a stress pause
        return True
    if not cfg.get("regime") or not ctx:
        return False
    mv = ctx.get("btc4h") or 0.0
    return bool(ctx.get("atr_hi")) or (mv < -0.03 if side == "L" else mv > 0.03)


def step_bot(b: dict, cfg: dict, bar: tuple, t: int, ctx: dict | None = None) -> tuple | None:
    """advance one bot by one closed bar (o, h, l, c) → None while open, else (usd, why). A safety order that is blocked (d5/d6) or
    over the cap (d6) when its level is crossed is skipped for good — it is never filled later at a stale price."""
    o, h, l, c = bar
    s = 1 if b["side"] == "L" else -1
    adverse = l if s > 0 else h
    favour = h if s > 0 else l
    # 1) the adverse extreme: safety orders, then liquidation / emergency stop
    n0 = b["filled"]
    while b.get("nxt", b["filled"]) < len(b["levels"]) and s * (adverse - b["levels"][b.get("nxt", b["filled"])]) <= 0:
        j = b.get("nxt", b["filled"])
        if so_blocked(cfg, b["side"], ctx) or (cfg.get("max_so") is not None and b["filled"] - 1 >= cfg["max_so"]):
            b["nxt"] = j + 1
            b["skipped"] = b.get("skipped", 0) + 1
            continue
        _fill(b, j, b["levels"][j])
    if b["filled"] > n0:
        favour = c                    # a safety order filled in this bar: its high/low may have come first, so only the close may take profit
    held_h = (t - b["t"]) / 3_600_000
    fund = b["cost"] * FUND_8H * held_h / 8
    u = upnl(b, adverse)
    b["worst"] = min(b["worst"], u)
    liq_loss = b["margin"] - MMR * b["cost"]
    if -u >= liq_loss:
        return -b["margin"] - b["fees"] - fund, "ликвидация"
    if cfg.get("estop") and -u >= cfg["estop"] * b["budget"]:
        px = avg(b) - s * cfg["estop"] * b["budget"] / b["qty"]
        return upnl(b, px) - b["fees"] - b["cost"] * FEE - fund, "аварийный стоп"
    # 2) the favourable extreme: take profit at the average price ± tp
    tp = avg(b) * (1 + s * cfg["tp"])
    if s * (favour - tp) >= 0:
        return upnl(b, tp) - b["fees"] - b["cost"] * FEE - fund, "тейк"
    return None


# ── a desk (N bots) ────────────────────────────────────────────────────────────────────────────────────────────────────────
def new_desk(cfg: dict, now: int) -> dict:
    n_, b_ = cfg["n"], cfg["budget"]
    return {"start": n_ * b_, "cash": n_ * b_, "open": [], "closed": [], "started": now, "liq": 0, "peak": n_ * b_, "max_dd_pct": 0.0,
            "max_dd_closed_pct": 0.0, "peak_closed": n_ * b_, "last_bar": {}, "worst_open": 0.0, "days": {}}


def close_bot(st: dict, b: dict, t: int, usd: float, why: str) -> None:
    st["cash"] += usd
    st["open"].remove(b)
    st["closed"].append({"coin": b["coin"], "side": b["side"], "t": b["t"], "closed_t": t, "usd": round(usd, 2), "why": why,
                         "pct": round(usd / b["budget"] * 100, 2), "filled": b["filled"], "worst": round(b["worst"], 2)})
    if why == "ликвидация":
        st["liq"] += 1


def entry_ok(st: dict, cfg: dict, sig: str | None, t: int, ctx: dict | None, coin: str | None = None) -> bool:
    if not sig or t < (st.get("pause_until") or 0):
        return False
    if cfg.get("trend") or cfg.get("noa30"):
        cc = ((ctx or {}).get("coins") or {}).get(coin) or {}
        if cfg.get("trend"):                                          # the pilot's btc_coin_ema200_4h; data missing → fail closed
            tb, tc = (ctx or {}).get("btc_tr"), cc.get("tr")
            if tb is None or tc is None:
                return False
            if (sig == "L" and -1 in (tb, tc)) or (sig == "S" and 1 in (tb, tc)):
                return False
        if cfg.get("noa30") and cc.get("fast") is not False:          # «fast» or unknown → no new bot
            return False
    if cfg.get("regime"):
        tr = (ctx or {}).get("trend") or 0
        return (sig == "L" and tr > 0) or (sig == "S" and tr < 0)
    return True


def eq_stop(st: dict, cfg: dict, marks: dict, t: int) -> bool:
    """d6: when the open bots together are down ≥ eq_stop × the equity (cash + their P&L), close them all at the marks; pause 24 h"""
    if not cfg.get("eq_stop") or not st["open"]:
        return False
    u = sum(upnl(b, marks[b["coin"]]) - b["fees"] for b in st["open"] if b["coin"] in marks)
    if u > -cfg["eq_stop"] * (st["cash"] + u):
        return False
    for b in list(st["open"]):
        if b["coin"] in marks:
            fund = b["cost"] * FUND_8H * (t - b["t"]) / 3_600_000 / 8
            close_bot(st, b, t, upnl(b, marks[b["coin"]]) - b["fees"] - b["cost"] * FEE - fund, "стоп стола")
    st["eq_stops"] = st.get("eq_stops", 0) + 1
    st["pause_until"] = t + 86_400_000
    return True


def on_bar(st: dict, cfg: dict, coin: str, t: int, bar: tuple, sig: str | None, ctx: dict | None = None, ctx_prev: dict | None = None) -> None:
    """one closed 15m bar of one coin: manage this coin's bots (ctx_prev = the regime as of the previous close), then maybe open one
    on the bar's close (ctx = the regime as of this close)"""
    for b in [x for x in st["open"] if x["coin"] == coin]:
        r = step_bot(b, cfg, bar, t, ctx_prev if ctx_prev is not None else ctx)
        if r:
            close_bot(st, b, t, *r)
    if not entry_ok(st, cfg, sig, t, ctx, coin):
        return
    free = st["cash"] - sum(x["budget"] for x in st["open"])          # each open bot reserves its whole budget (isolated, for its safety orders)
    if sig and len(st["open"]) < cfg["n"] and free >= cfg["budget"] and not any(x["coin"] == coin and x["side"] == sig for x in st["open"]):
        st["open"].append(open_bot(cfg, coin, sig, bar[3], t))


def mark(st: dict, marks: dict, t: int) -> dict:
    """equity with the open bots at the given prices; updates the peaks / drawdowns; the closed-only view next to it"""
    u = sum(upnl(b, marks[b["coin"]]) - b["fees"] for b in st["open"] if b["coin"] in marks)
    eq = st["cash"] + u
    st["peak"] = max(st["peak"], eq)
    st["max_dd_pct"] = max(st["max_dd_pct"], (st["peak"] - eq) / st["peak"] * 100)
    st["peak_closed"] = max(st["peak_closed"], st["cash"])
    st["max_dd_closed_pct"] = max(st["max_dd_closed_pct"], (st["peak_closed"] - st["cash"]) / st["peak_closed"] * 100)
    worst = min((upnl(b, marks[b["coin"]]) for b in st["open"] if b["coin"] in marks), default=0.0)
    st["worst_open"] = min(st.get("worst_open", 0.0), worst)
    st["equity"], st["upnl"] = round(eq, 2), round(u, 2)
    return st


def report(st: dict, cfg: dict) -> dict:
    cl = st["closed"]
    wins = sum(1 for x in cl if x["usd"] > 0)
    closed_usd = sum(x["usd"] for x in cl)
    return {"name": cfg["name"], "start": st["start"],
            "advertised": {"trades": len(cl), "wins": wins, "win_pct": round(wins / len(cl) * 100, 1) if cl else None,
                           "closed_usd": round(closed_usd, 2), "closed_pct": round(closed_usd / st["start"] * 100, 2)},
            "honest": {"equity": st.get("equity"), "equity_pct": round((st.get("equity", st["start"]) / st["start"] - 1) * 100, 2),
                       "open_bots": len(st["open"]), "upnl": st.get("upnl"),
                       "worst_open_now": round(min((b["worst"] for b in st["open"]), default=0.0), 2),
                       "max_dd_pct": round(st["max_dd_pct"], 2), "liquidations": st["liq"],
                       "stops": sum(1 for x in cl if x["why"] == "аварийный стоп")}}


# ── the BTC regime (d5/d6) ─────────────────────────────────────────────────────────────────────────────────────────────────
def ema_last(xs: list, n: int) -> float | None:
    e = None
    for x in xs:
        e = x if e is None else e + (x - e) * 2 / (n + 1)
    return e


def atr_pct(days: list) -> list:
    """closed daily [h, l, c] → ATR(14) / close per day (from day 15)"""
    tr = [max(h - l, abs(h - days[i - 1][2]), abs(l - days[i - 1][2])) / c for i, (h, l, c) in enumerate(days) if i]
    return [sum(tr[i - 13:i + 1]) / 14 for i in range(13, len(tr))]


def regime(c4h: list, days: list, btc15: list) -> dict:
    """c4h = closed BTC 4h closes, days = closed BTC daily [h, l, c], btc15 = BTC 15m closes up to now (oldest first) →
    {trend: +1 EMA20 > EMA50 / −1, btc4h: the move over the last 16 bars, atr_hi: today's ATR% above the 90th pct of the last 365}"""
    e20, e50 = ema_last(c4h, 20), ema_last(c4h, 50)
    a = atr_pct(days)[-365:]
    hi = False
    if len(a) >= 60:
        srt = sorted(a)
        hi = a[-1] > srt[int(0.9 * (len(srt) - 1))]
    mv = btc15[-1] / btc15[-17] - 1 if len(btc15) >= 17 else 0.0
    return {"trend": 0 if e20 is None or len(c4h) < 50 else (1 if e20 > e50 else -1), "btc4h": mv, "atr_hi": hi}


def wilder_atr_pct(rows: list, n: int = 14) -> list:
    """closed 1h [h, l, c] oldest first → ATR(n)% per bar, Wilder (ewm alpha 1/n seeded with the first TR) — the 447 measure"""
    out, a, pc = [], None, None
    for h, l, c in rows:
        tr = h - l if pc is None else max(h - l, abs(h - pc), abs(l - pc))
        a = tr if a is None else a + (tr - a) / n
        out.append(a / c if c else float("nan"))
        pc = c
    return out


def median(xs: list) -> float | None:
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def pct(xs: list, q: float) -> float:
    """numpy's default (linear) percentile"""
    xs = sorted(xs)
    k = (len(xs) - 1) * q / 100
    f = int(k)
    return xs[f] if f + 1 >= len(xs) else xs[f] + (xs[f + 1] - xs[f]) * (k - f)


def noa30(meds: dict) -> dict:
    """coin → trailing 30-day median ATR% 1h (None when unknown) → coin → «fast» (at or above the 75th percentile across the
    pilot's coins with a value, as in 447) / None when unknown"""
    have = [v for v in meds.values() if v is not None]
    if len(have) < 4:
        return {c: None for c in meds}
    q = pct(have, 75)
    return {c: (None if v is None else v >= q) for c, v in meds.items()}


# ── the live paper desks (all variants share the candles) ──────────────────────────────────────────────────────────────────
MAX_CLOSED = 6000


def step(st: dict | None, now: int, candles, btc_ctx=None) -> dict:
    """candles(coin) → closed 15m bars [[t_open, o, h, l, c, vol], …] oldest first (≥ 40). New bars since the last tick drive every
    variant; the first tick only marks where to start (no back-filled trades). Then the equity is marked at the last closes."""
    st = st or {"started": now, "desks": {}, "last_t": {}, "daily": {}}
    for v in LIVE:
        st["desks"].setdefault(v, new_desk(VARIANTS[v], now))
    marks, errs = {}, []
    ctx = None
    if any(VARIANTS[v].get("regime") or VARIANTS[v].get("trend") for v in LIVE) and btc_ctx:
        try:
            ctx = btc_ctx()
        except Exception as e:  # noqa: BLE001
            errs.append(f"regime:{type(e).__name__}")
    for coin in COINS:
        try:
            K = candles(coin) or []
        except Exception as e:  # noqa: BLE001
            errs.append(f"{coin}:{type(e).__name__}")
            continue
        if len(K) < 40:
            continue
        last = st["last_t"].get(coin)
        if last is None:
            st["last_t"][coin] = K[-1][0]
        else:
            for i in range(len(K)):
                if K[i][0] <= last or i < 39:
                    continue
                c = [r[4] for r in K[:i + 1]]
                vv = [r[5] for r in K[:i + 1]]
                bar = (K[i][1], K[i][2], K[i][3], K[i][4])
                for v in LIVE:
                    cfg = VARIANTS[v]
                    if cfg.get("pilot") and coin not in PILOT:
                        continue
                    if cfg.get("regime") and ctx is None:
                        continue                                             # no regime read this tick → the regime desks wait
                    on_bar(st["desks"][v], cfg, coin, K[i][0] + BAR_MS, bar, signal(c, vv, cfg), ctx)
            st["last_t"][coin] = K[-1][0]
        marks[coin] = K[-1][4]
    day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
    for v in LIVE:
        cfg = VARIANTS[v]
        d = st["desks"][v]
        eq_stop(d, cfg, marks, now)
        mark(d, marks, now)
        d["closed"] = d["closed"][-MAX_CLOSED:]
        st["daily"].setdefault(day, {})[v] = _day_row(report(d, cfg))
    st["daily"] = dict(list(st["daily"].items())[-120:])
    st["t"], st["errs"], st["marks"] = now, errs[:10], marks
    return st


def _day_row(r: dict) -> dict:
    a, h = r["advertised"], r["honest"]
    return {"trades": a["trades"], "win_pct": a["win_pct"], "closed_usd": a["closed_usd"], "equity": h["equity"], "upnl": h["upnl"],
            "open": h["open_bots"], "worst_open": h["worst_open_now"], "max_dd_pct": h["max_dd_pct"], "liq": h["liquidations"]}


def public(st: dict) -> dict:
    marks = st.get("marks") or {}
    out = {"t": st.get("t"), "started": st.get("started"), "errs": st.get("errs"), "desks": {}, "daily": st.get("daily"),
           "note": "Слева — как такие боты считают себя сами (только закрытые сделки). Справа — честно: капитал с открытыми ботами, "
                   "их худший минус, просадка капитала и ликвидации. Бумага, на реальный счёт не идёт."}
    for v in LIVE:
        cfg = VARIANTS[v]
        d = (st.get("desks") or {}).get(v)
        if not d:
            continue
        r = report(d, cfg)
        r["open"] = [{"coin": b["coin"], "side": b["side"], "orders": f'{b["filled"]}/{len(b["levels"])}', "avg": round(avg(b), 6),
                      "upnl": round(upnl(b, marks[b["coin"]]), 2) if b["coin"] in marks else None, "worst": round(b["worst"], 2),
                      "margin": round(b["margin"], 2), "age_h": round(((st.get("t") or b["t"]) - b["t"]) / 3_600_000, 1)}
                     for b in sorted(d["open"], key=lambda b: upnl(b, marks.get(b["coin"], avg(b))))]
        r["last_closed"] = d["closed"][-15:][::-1]
        out["desks"][v] = r
    return out
