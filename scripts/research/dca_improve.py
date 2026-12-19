"""DCA improvements for the REAL pilot (dca_real_1202), on history — research and paper only, nothing here trades (owner via the
coordinator, 19.12). Family «dca_improve» in the loop ledger, Benjamini–Hochberg over every variant.

The base is the real pilot as it runs today: d1 rules (entry: closed 15m bar RSI14 ≤ 25 and close < lower BB(20,2) → long, ≥ 75 and
> upper → short; base order + 5 safety orders 1.5 % apart, volume ×1.5; take profit 0.6 % from the average; no stop), $50 isolated
margin ×5 per bot, ≤ 10 bots at a time, both sides, one bot per coin and side, the real pilot's coin list (okx_dca.COINS), the
sleeve kill at −$200 (sleeve P/L since the last kill / start ≤ −200 → everything closed at the next bar's open with 0.3 %
slippage, no new bots for 24 h, then it starts again from a fresh $500 as if the owner re-armed it — the refill is NOT profit: the
equity curve subtracts it, so every loss stays counted; the number of kills and the refilled $ are reported). Costs as the paper desks: 0.05 % a side, funding
0.01 % / 8 h. Liquidation: OKX isolated, tier-1 maintenance margin rate by coin (BTC / ETH 0.4 %, the other majors 0.5 %, the
small ones 1 % — at ≤ $2 500 notional every coin is in tier 1), recomputed after every safety fill from the new average and margin
(dca_desk.step_bot: liquidated when the open loss ≥ margin − MMR × notional; the adverse extreme of the bar is checked first).

PRE-REGISTERED variants (one change each, against the base unless said otherwise):
  tail30 / tail50 / tail70  all 5 safeties filled and the bot's open loss ≤ −X % of its margin → closed at the bar's close (0.3 %).
  trend_btc   no new long while BTC's last closed 4h close < EMA200(4h) and the EMA is falling (below its value 6 bars before); no new
              short while above and rising.
  trend_coin  the same rule on the coin's own 4h candles (in addition to BTC's).
  tp_ad10 / tp_ad15   take profit 0.6 %, 1.0 % / 1.5 % once ≥ 3 safety orders have filled.
  step_atr10 / step_atr20   the safety step = 1.0 / 2.0 × ATR14(1h) / price at the bot's entry, clamped to 0.75 %–4 % (instead of 1.5 %).
  quality     the 10 coins with the most 30-day dollar volume (of the list, recomputed daily from closed days) and a coin is skipped
              for 48 h after a 1h volume > 4 × its 30-day median or a 1h move ≥ 5 % (the news-shock proxy: no history of our news feed).
  side6       at most 6 of the 10 bots on one side.
  lev{10,20,30,50}_{d1,d3}  (owner 19.12: higher leverage) the same $50 margin per bot at ×10 / ×20 / ×30 / ×50 isolated — against
              the same rules at ×5 (d1 → the base; d3 → «lev5_d3»: TP 1 %, 7 safety orders 2 % apart ×1.3).
Windows: holdout = the last 90 days of the data, «12m» / «2y» = before it. Per window: net $ per $100 of budget, worst single-bot
loss, max sleeve drawdown ($, from the sleeve's high), time stuck (median / p90 / max hours of closed bots, and the share of bot-time
with ≥ 3 safety orders filled), liquidations (and how many came before the last safety order filled), kills. The test per variant:
the daily P/L difference variant − its reference over the 2-year window (t), BH over the family; «прошла» also needs a positive
difference in the 12 months and in the holdout.
Crash windows: the base WITHOUT the kill and without a cash limit (so the depth is measured, not cut by ruin) over named crash days (the prior day's close → the lowest sleeve equity within 3 days):
how deep the sleeve went, the worst bot, liquidations, and whether −$200 would have fired; plus the worst 3-day drops anywhere.
Usage: dca_improve.py LAB.npz [VARIANT…]"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import statistics
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
from cnq.agents import dca_desk as DD  # noqa: E402
from cnq.agents import research_loop as RL  # noqa: E402

M15, HOUR, DAY = 900_000, 3_600_000, 86_400_000
N_BOTS, MARGIN, BUDGET, KILL = 10, 50.0, 500.0, 200.0
SLIP = 0.003
FAMILY = "dca_improve"
REAL_COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]
MMR = {"BTC": 0.004, "ETH": 0.004, "SOL": 0.005, "XRP": 0.005, "DOGE": 0.005, "ADA": 0.005, "LINK": 0.005, "AVAX": 0.005, "LTC": 0.005,
       "BNB": 0.005, "DOT": 0.005, "BCH": 0.005, "TRX": 0.005}           # the rest (NEAR, SUI, APT, ARB, OP): 1 %
LEVS = (10, 20, 30, 50)
VARIANTS = (["base", "tail30", "tail50", "tail70", "trend_btc", "trend_coin", "tp_ad10", "tp_ad15", "step_atr10", "step_atr20", "quality", "side6",
             "lev5_d3"] + [f"lev{L}_{r}" for r in ("d1", "d3") for L in LEVS])
TITLES = {"base": "d1 как на реальном счёте (10 × $50 ×5, обе стороны, стоп рукава −$200)",
          "tail30": "хвостовой стоп: все страховки исполнены и убыток ≥ 30 % маржи бота → закрыть",
          "tail50": "хвостовой стоп: все страховки исполнены и убыток ≥ 50 % маржи бота → закрыть",
          "tail70": "хвостовой стоп: все страховки исполнены и убыток ≥ 70 % маржи бота → закрыть",
          "trend_btc": "фильтр тренда BTC 4ч: нет новых лонгов ниже падающей EMA200, нет шортов выше растущей",
          "trend_coin": "фильтр тренда BTC 4ч и самой монеты 4ч (EMA200 и её наклон)",
          "tp_ad10": "адаптивный тейк: 0,6 %, после 3+ страховок 1,0 %",
          "tp_ad15": "адаптивный тейк: 0,6 %, после 3+ страховок 1,5 %",
          "step_atr10": "шаг страховок = 1,0 × ATR14(1ч) входа (0,75–4 %) вместо 1,5 %",
          "step_atr20": "шаг страховок = 2,0 × ATR14(1ч) входа (0,75–4 %) вместо 1,5 %",
          "quality": "только топ-10 по обороту за 30 дней; пропуск монеты на 48 ч после всплеска объёма ×4 или хода 1ч ≥ 5 %",
          "side6": "не больше 6 из 10 ботов в одну сторону",
          "lev5_d3": "правила d3 ×5 (тейк 1 %, 7 страховок 2 % ×1,3) — точка отсчёта для плеч d3"}
for _r in ("d1", "d3"):
    for _L in LEVS:
        TITLES[f"lev{_L}_{_r}"] = f"правила {_r}, изолированная маржа $50 ×{_L} (против {_r} ×5)"
CRASHES = ["2024-08-05", "2025-03-03", "2025-04-07", "2025-10-10", "2026-01-31", "2026-02-05", "2026-11-20", "2026-12-05"]


def ref_of(v):
    return "lev5_d3" if v.endswith("_d3") and v != "lev5_d3" else "base"


def rules_of(v):
    if v.startswith("lev"):
        L, r = v[3:].split("_")
        return r, int(L)
    return "d1", 5


def day(t):
    return dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).strftime("%Y-%m-%d")


def ms(d):
    return int(dt.datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


# ── features (closed periods only) ────────────────────────────────────────────────────────────────────────────────────────────
def _ema(x, n):
    out = np.full(len(x), np.nan)
    a, e = 2 / (n + 1), np.nan
    for i, v in enumerate(x):
        if v == v:
            e = v if e != e else e + a * (v - e)
        out[i] = e
    return out


def per_bar_from(period_vals, per, n):
    """value of the last CLOSED period (length per bars) at each 15m bar"""
    out = np.full(n, np.nan)
    for j, v in enumerate(period_vals):
        a = (j + 1) * per
        if a < n:
            out[a:a + per] = v
    return out


def features(D, coins):
    P = D["P"]
    n = P.shape[2]
    F = {"trend_up": {}, "trend_dn": {}, "atr_pct": {}, "shock": {}, "dvol30": {}}
    for k, c in enumerate(coins):
        o, h, l, cl, v = (P[k, j] for j in range(5))
        m4 = n // 16
        c4 = cl[:m4 * 16].reshape(m4, 16)[:, -1]
        e = _ema(c4, 200)
        prev = np.concatenate([np.full(6, np.nan), e[:-6]])
        F["trend_up"][c] = per_bar_from(((c4 > e) & (e > prev)).astype(float), 16, n) == 1
        F["trend_dn"][c] = per_bar_from(((c4 < e) & (e < prev)).astype(float), 16, n) == 1
        m1 = n // 4
        h1 = np.nanmax(h[:m1 * 4].reshape(m1, 4), 1)
        l1 = np.nanmin(l[:m1 * 4].reshape(m1, 4), 1)
        c1 = cl[:m1 * 4].reshape(m1, 4)[:, -1]
        o1 = o[:m1 * 4].reshape(m1, 4)[:, 0]
        v1 = np.nansum(v[:m1 * 4].reshape(m1, 4), 1)
        pc = np.concatenate([[np.nan], c1[:-1]])
        tr = np.nanmax(np.vstack([h1 - l1, np.abs(h1 - pc), np.abs(l1 - pc)]), 0)
        atr = np.convolve(np.nan_to_num(tr), np.ones(14) / 14, "full")[:m1]
        F["atr_pct"][c] = per_bar_from(atr / c1, 4, n)
        med = np.array([np.nanmedian(v1[max(0, j - 720):j]) if j >= 48 else np.nan for j in range(0, m1, 24)])
        medh = np.repeat(med, 24)[:m1]
        sh = (v1 > 4 * medh) | (np.abs(c1 / o1 - 1) >= 0.05)
        sh_bar = per_bar_from(sh.astype(float), 4, n) == 1
        block = np.zeros(n, dtype=bool)
        for i in np.nonzero(sh_bar & ~np.concatenate([[False], sh_bar[:-1]]))[0]:   # 48 h = 192 bars after the shock hour closes
            block[i:i + 192 + 4] = True
        F["shock"][c] = block
        dv = np.nan_to_num(v * cl)
        md = n // 96
        dd_ = dv[:md * 96].reshape(md, 96).sum(1)
        roll = np.convolve(dd_, np.ones(30), "full")[:md]
        F["dvol30"][c] = per_bar_from(roll, 96, n)
    dv = np.vstack([F["dvol30"][c] for c in coins])
    rank = np.argsort(np.argsort(-np.nan_to_num(dv, nan=-1), 0), 0)
    F["top10"] = {c: rank[k] < 10 for k, c in enumerate(coins)}
    return F


# ── the desk ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def sim(D, coins, F, sig, i0, i1, var, kill=True):
    rname, lev = rules_of(var)
    cfg = dict(DD.VARIANTS[rname])
    cfg["budget"], cfg["lev"] = MARGIN, lev            # dca_desk sizes a bot's whole ladder by its margin («budget») × lev
    kmax = cfg["k"] + 1
    T, P = D["T"], D["P"]
    ci = {c: k for k, c in enumerate(coins)}
    st = {"cash": BUDGET, "open": [], "closed": [], "liq": 0}
    eq = np.full(i1 - i0, np.nan)
    pend_kill, pause_until, base_eq = False, 0, BUDGET
    kills, liq_early, injected = 0, 0, 0.0
    stuck3 = botbars = 0
    btc = "BTC" in ci
    for i in range(i0, i1):
        t = int(T[i]) + M15
        if pend_kill:
            for b in list(st["open"]):
                o = P[ci[b["coin"]], 0, i]
                if o == o:
                    s = 1 if b["side"] == "L" else -1
                    fund = b["cost"] * DD.FUND_8H * (t - b["t"]) / HOUR / 8
                    DD.close_bot(st, b, t, DD.upnl(b, o * (1 - s * SLIP)) - b["fees"] - b["cost"] * DD.FEE - fund, "стоп рукава")
            pend_kill = False
            pause_until = t + DAY
            # 19.12: after a kill the owner re-arms a fresh $500 (the loss stays counted): «injected» is subtracted from the equity
            injected += BUDGET - st["cash"]
            st["cash"] = BUDGET
            base_eq = BUDGET
        for b in list(st["open"]):
            k = ci[b["coin"]]
            bar = (P[k, 0, i], P[k, 1, i], P[k, 2, i], P[k, 3, i])
            if bar[3] != bar[3]:
                continue
            cb = cfg
            if var in ("tp_ad10", "tp_ad15") and b["filled"] - 1 >= 3:
                cb = {**cfg, "tp": 0.010 if var == "tp_ad10" else 0.015}
            if b.get("step"):
                cb = {**cb, "step": b["step"]}
            DD.MMR = MMR.get(b["coin"], 0.01)
            r = DD.step_bot(b, cb, bar, t)
            botbars += 1
            stuck3 += b["filled"] - 1 >= 3
            if r:
                if r[1] == "ликвидация" and b["filled"] < kmax:
                    liq_early += 1
                DD.close_bot(st, b, t, *r)
                continue
            if var.startswith("tail") and b["filled"] == kmax:
                s = 1 if b["side"] == "L" else -1
                fund = b["cost"] * DD.FUND_8H * (t - b["t"]) / HOUR / 8
                u = DD.upnl(b, bar[3] * (1 - s * SLIP)) - b["fees"] - b["cost"] * DD.FEE - fund
                if u <= -int(var[4:]) / 100 * b["margin"]:
                    DD.close_bot(st, b, t, u, "хвостовой стоп")
        e = st["cash"] + sum(DD.upnl(b, P[ci[b["coin"]], 3, i]) - b["fees"] for b in st["open"] if P[ci[b["coin"]], 3, i] == P[ci[b["coin"]], 3, i])
        if kill and e - base_eq <= -KILL:
            if st["open"]:
                pend_kill = True
            else:                                   # the loss came from closed bots (liquidations): re-armed at once
                injected += BUDGET - st["cash"]
                st["cash"], base_eq, pause_until = BUDGET, BUDGET, t + DAY
            kills += 1
        if t >= pause_until and not pend_kill and sig.get(i):
            n_side = {"L": sum(1 for b in st["open"] if b["side"] == "L"), "S": sum(1 for b in st["open"] if b["side"] == "S")}
            for k, sd in sig[i]:
                coin, side = coins[k], ("L" if sd > 0 else "S")
                if len(st["open"]) >= N_BOTS:
                    break
                if any(x["coin"] == coin and x["side"] == side for x in st["open"]):
                    continue
                if kill and st["cash"] - MARGIN * len(st["open"]) < MARGIN:
                    continue                        # without the kill (the crash table) the sleeve is never short of cash: depth is measured
                if var == "side6" and n_side[side] >= 6:
                    continue
                if var in ("trend_btc", "trend_coin") and btc:
                    if (side == "L" and F["trend_dn"]["BTC"][i]) or (side == "S" and F["trend_up"]["BTC"][i]):
                        continue
                    if var == "trend_coin" and ((side == "L" and F["trend_dn"][coin][i]) or (side == "S" and F["trend_up"][coin][i])):
                        continue
                if var == "quality" and (not F["top10"][coin][i] or F["shock"][coin][i]):
                    continue
                cc = cfg
                if var.startswith("step_atr"):
                    a = F["atr_pct"][coin][i]
                    if a != a:
                        continue
                    cc = {**cfg, "step": min(0.04, max(0.0075, (1.0 if var == "step_atr10" else 2.0) * a))}
                b = DD.open_bot(cc, coin, side, float(P[k, 3, i]), t)
                if cc is not cfg:
                    b["step"] = cc["step"]
                st["open"].append(b)
                n_side[side] += 1
        eq[i - i0] = st["cash"] - injected + sum(DD.upnl(b, P[ci[b["coin"]], 3, i]) - b["fees"] for b in st["open"] if P[ci[b["coin"]], 3, i] == P[ci[b["coin"]], 3, i])
    return st, eq, {"kills": kills, "liq": st["liq"], "liq_early": liq_early, "stuck3": stuck3 / botbars if botbars else 0.0,
                    "refilled_usd": round(injected, 2)}


def window_metrics(D, st, eq, i0, a, b):
    T = D["T"]
    t0, t1 = int(T[a]) + M15, int(T[b - 1]) + M15
    cl = [x for x in st["closed"] if t0 <= x["closed_t"] <= t1]
    seg = eq[a - i0:b - i0]
    ok = np.isfinite(seg)
    if not ok.any():
        return {"n": 0}
    seg = seg[ok]
    start = eq[a - i0 - 1] if a - i0 - 1 >= 0 and np.isfinite(eq[a - i0 - 1]) else BUDGET
    pnl = float(seg[-1] - start)
    full = np.concatenate([[start], seg])
    dd = float(np.max(np.maximum.accumulate(full) - full))
    hold = sorted((x["closed_t"] - x["t"]) / HOUR for x in cl)
    days_ = (t1 - t0) / DAY
    return {"n": len(cl), "net_per_100": round(pnl / BUDGET * 100, 2), "net_usd": round(pnl, 2), "days": round(days_),
            "per_100_month": round(pnl / BUDGET * 100 / max(days_, 1) * 30.4, 2),
            "win_pct": round(100 * sum(x["usd"] > 0 for x in cl) / len(cl), 1) if cl else None,
            "worst_bot": round(min((x["usd"] for x in cl), default=0.0), 2), "max_dd_usd": round(dd, 2),
            "hold_med_h": round(hold[len(hold) // 2], 1) if hold else None, "hold_p90_h": round(hold[int(0.9 * (len(hold) - 1))], 1) if hold else None,
            "hold_max_h": round(hold[-1], 1) if hold else None,
            "liq": sum(1 for x in cl if x["why"] == "ликвидация"),
            "liq_early": sum(1 for x in cl if x["why"] == "ликвидация" and x["filled"] < x.get("kmax", 99)),
            "tail": sum(1 for x in cl if x["why"] == "хвостовой стоп"), "kill_closes": sum(1 for x in cl if x["why"] == "стоп рукава")}


def daily(D, eq, i0):
    T = D["T"]
    out = {}
    for j in range(len(eq)):
        if np.isfinite(eq[j]):
            out[day(int(T[i0 + j]))] = float(eq[j])
    ds = sorted(out)
    return {d: out[d] - out[p] for p, d in zip(ds, ds[1:])}


def paired_t(dv, db, d0, d1):
    xs = [dv.get(d, 0.0) - db.get(d, 0.0) for d in db if d0 <= d < d1]
    if len(xs) < 10:
        return None, None
    m, sd = statistics.mean(xs), statistics.stdev(xs)
    return round(m, 4), (round(m / (sd / math.sqrt(len(xs))), 2) if sd else 0.0)


def crash_table(D, coins, sig, F):
    T = D["T"]
    i0 = 40
    st, eq, ex = sim(D, coins, F, sig, i0, len(T), "base", kill=False)
    bt = coins.index("BTC")
    rows = []
    for d in CRASHES:
        t0 = ms(d)
        a = int(np.searchsorted(T, t0)) - 1 - i0
        bnd = min(len(eq), int(np.searchsorted(T, t0 + 3 * DAY)) - i0)
        if a < 1 or a >= len(eq) or not np.isfinite(eq[a]):
            rows.append({"day": d, "in_data": False})
            continue
        lo = float(np.nanmin(eq[a:bnd]))
        closed = [x for x in st["closed"] if t0 - DAY <= x["closed_t"] <= t0 + 4 * DAY]
        c0, cm = float(D["P"][bt, 3, a + i0]), float(np.nanmin(D["P"][bt, 2, a + i0:bnd + i0]))
        rows.append({"day": d, "in_data": True, "sleeve_drop_usd": round(lo - float(eq[a]), 2), "btc_drop_pct": round((cm / c0 - 1) * 100, 1),
                     "worst_bot": round(min((x["usd"] for x in closed), default=0.0), 2), "liq": sum(x["why"] == "ликвидация" for x in closed),
                     "kill_fires": lo - float(eq[a]) <= -KILL})
    worst, j = [], 0
    while j + 288 < len(eq):
        if np.isfinite(eq[j]):
            worst.append((float(np.nanmin(eq[j:j + 288]) - eq[j]), j))
        j += 96
    worst.sort()
    used, top = [], []
    for v, j in worst:
        if all(abs(j - u) > 7 * 96 for u in used):
            used.append(j)
            top.append({"day": day(int(T[i0 + j])), "sleeve_drop_usd": round(v, 2)})
        if len(top) >= 6:
            break
    e = eq[np.isfinite(eq)]
    return rows, top, {"no_kill_total_usd": round(float(e[-1] - BUDGET), 2) if len(e) else None, "liq_total": ex["liq"],
                       "worst_bot_ever": round(min((x["usd"] for x in st["closed"]), default=0.0), 2), "from": day(int(T[i0]))}


def main(path, only=None):
    D = dict(np.load(path, allow_pickle=True))
    allc = [str(x) for x in D["coins"]]
    keep = [k for k, c in enumerate(allc) if c in REAL_COINS]
    coins = [allc[k] for k in keep]
    D["P"] = D["P"][keep].astype(np.float64)
    T = D["T"]
    n = len(T)
    t_end = int(T[-1])
    i_hold = int(np.searchsorted(T, t_end - RL.HOLDOUT_DAYS * DAY))
    i_12 = int(np.searchsorted(T, int(T[i_hold]) - 365 * DAY))
    i_2y = max(40, int(np.searchsorted(T, int(T[i_hold]) - 730 * DAY)))
    print(f"coins {len(coins)}: {coins}; data {day(int(T[0]))} → {day(t_end)}; 2y from {day(int(T[i_2y]))}, holdout from {day(int(T[i_hold]))}", flush=True)
    import dca_backtest as BT
    S = np.stack([BT.signals(D["P"][j], DD.VARIANTS["d1"]) for j in range(len(coins))])   # d1 and d3 share the entry (RSI 25/75 + BB)
    sig = {}
    for j, i in zip(*np.nonzero(S)):
        sig.setdefault(int(i), []).append((int(j), int(S[j, i])))
    for i in sig:
        sig[i].sort()
    t0 = time.time()
    F = features(D, coins)
    print(f"features {time.time() - t0:.0f}s", flush=True)
    day_tag = dt.datetime.now(dt.timezone(dt.timedelta(hours=2))).strftime("%Y-%m-%d")
    tag = day_tag.replace("-", "")
    vs = [v for v in VARIANTS if not only or v in only or v in ("base", "lev5_d3")]
    tested = [v for v in vs if v not in ("base", "lev5_d3")]
    have = {r["id"] for r in RL.load()}
    RL.append([{"id": f"dcai{tag}_{v}", "source": "owner", "family": FAMILY, "template": "dca_improve_" + v, "date": day_tag,
                "params": {"variant": v, "reference": ref_of(v), "bots": N_BOTS, "margin": MARGIN, "kill": KILL, "coins": coins},
                "title": TITLES[v] + f" (против {'d1 ×5' if ref_of(v) == 'base' else 'd3 ×5'})", "verdict": "не проверено",
                "note_ru": "координатор 19.12: улучшение реального DCA, только история"}
               for v in tested if f"dcai{tag}_{v}" not in have])
    res = {}
    for v in vs:
        t1 = time.time()
        st, eq, ex = sim(D, coins, F, sig, i_2y, n, v)
        kmax = DD.VARIANTS[rules_of(v)[0]]["k"] + 1
        for x in st["closed"]:
            x["kmax"] = kmax
        w = {"2y": window_metrics(D, st, eq, i_2y, i_2y, i_hold), "12m": window_metrics(D, st, eq, i_2y, i_12, i_hold),
             "holdout": window_metrics(D, st, eq, i_2y, i_hold, n)}
        res[v] = {"w": w, "ex": ex, "daily": daily(D, eq, i_2y)}
        print(f"{v}: 2y {json.dumps(w['2y'], ensure_ascii=False)} | 12m {w['12m'].get('net_per_100')} | hold {w['holdout'].get('net_per_100')} "
              f"| kills {ex['kills']} liq {ex['liq']} (early {ex['liq_early']}) stuck3 {ex['stuck3']:.2%} [{time.time() - t1:.0f}s]", flush=True)
    d_hold, d_12 = day(int(T[i_hold])), day(int(T[i_12]))
    rows = []
    for v in tested:
        db, dv = res[ref_of(v)]["daily"], res[v]["daily"]
        m2, t2 = paired_t(dv, db, "0000", d_hold)
        m12, _ = paired_t(dv, db, d_12, d_hold)
        mh, _ = paired_t(dv, db, d_hold, "9999")
        res[v]["test"] = {"diff_day_2y": m2, "t": t2, "diff_day_12m": m12, "diff_day_holdout": mh}
        rows.append({"id": f"dcai{tag}_{v}", "family": FAMILY, "tested": int(time.time() * 1000), "t": t2, "avg_r": m2, "n": len(db),
                     "unit": "$ в день против отсчёта", "windows": {"12m": {"avg_r": m12}, "holdout": {"avg_r": mh}},
                     "metrics": res[v]["w"], "ref_metrics": res[ref_of(v)]["w"]})
    RL.append(rows)
    passed = RL.bh_pass(list(RL.latest(RL.load()).values()))
    fin = []
    for r in rows:
        cur = RL.latest(RL.load())[r["id"]]
        vv = RL.verdict(cur, passed) if r.get("t") is not None else "мало данных"
        fin.append({"id": r["id"], "verdict": vv, **({"state": "paper", "paper_since": int(time.time() * 1000)} if vv == "прошла" else {})})
    RL.append(fin)
    vmap = {x["id"].split("_", 1)[1]: x["verdict"] for x in fin}
    crashes, worst3, nokill = crash_table(D, coins, sig, F)
    os.makedirs("data/research", exist_ok=True)
    json.dump({"res": {v: {"w": res[v]["w"], "ex": res[v]["ex"], "test": res[v].get("test")} for v in vs}, "verdicts": vmap,
               "crashes": crashes, "worst3": worst3, "nokill": nokill}, open("data/research/dca_improve.json", "w"), ensure_ascii=False, indent=1)
    report(res, vs, vmap, crashes, worst3, nokill, coins, day(int(T[i_2y])), d_12, d_hold, day(t_end), day_tag)


def report(res, vs, vmap, crashes, worst3, nokill, coins, d2y, d12, dh, dend, tagday):
    g = lambda s, k: "—" if s.get(k) is None else s.get(k)  # noqa: E731
    head = ("| Вариант | Сделок | % в плюсе | $ на $100 | в месяц на $100 | Худший бот, $ | Макс. просадка рукава, $ | Держит: медиана / p90 / макс, ч | "
            "≥3 страховок, доля времени | Ликвидаций (до последней страховки) | Стопов рукава (долив за всё окно) | 12 мес., $ на $100 | Отложенные, $ на $100 | t к отсчёту | Вердикт |")
    sep = "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"

    def line(v):
        a, b, h = res[v]["w"]["2y"], res[v]["w"]["12m"], res[v]["w"]["holdout"]
        te = res[v].get("test") or {}
        return (f"| {v} — {TITLES[v]} | {a.get('n', 0)} | {g(a, 'win_pct')} | {g(a, 'net_per_100')} | {g(a, 'per_100_month')} | {g(a, 'worst_bot')} | "
                f"{g(a, 'max_dd_usd')} | {g(a, 'hold_med_h')} / {g(a, 'hold_p90_h')} / {g(a, 'hold_max_h')} | {res[v]['ex']['stuck3']:.1%} | "
                f"{g(a, 'liq')} ({g(a, 'liq_early')}) | {res[v]['ex']['kills']} (долив ${res[v]['ex'].get('refilled_usd', 0):.0f}) | {g(b, 'net_per_100')} | {g(h, 'net_per_100')} | {te.get('t', '—')} | "
                f"{vmap.get(v, 'отсчёт')} |")
    md = [f"# Улучшение реального DCA · {tagday}", "",
          f"Только история, реальный счёт не трогается. База — реальный пилот как сейчас: правила d1, 10 ботов × $50 изолированной маржи ×5, "
          f"обе стороны, монеты пилота ({len(coins)}: {', '.join(coins)}), стоп рукава −$200 (всё закрыть, сутки без новых ботов, потом снова с новыми $500, "
          "как если бы владелец перезапустил; долив не считается прибылью — все убытки остаются в итоге). "
          f"Данные Binance 15м (lab.npz). Окна: 2 года {d2y}–{dh}, 12 месяцев {d12}–{dh}, отложенные 90 дней {dh}–{dend}. Ликвидация — изолированная "
          "маржа OKX, ставка поддержания первого уровня по монете (BTC/ETH 0,4 %, крупные 0,5 %, малые 1 %), пересчёт цены ликвидации после каждой "
          f"страховки. Семейство «{FAMILY}», BH по всем вариантам; проверка — разница дневного P/L вариант − отсчёт за 2 года (t), плюс разница > 0 "
          "за 12 месяцев и в отложенных. «$ на $100» — результат рукава $500 в долларах на каждые $100 бюджета за окно.", "",
          "## Улучшения против базы (2 года до отложенных)", "", head, sep] + [line(v) for v in vs if not v.startswith("lev")]
    md += ["", "## Плечо (та же маржа $50 на бота)", "", head, sep] + [line(v) for v in ["base"] + [x for x in vs if x.startswith("lev")]]
    md += ["", "«Ликвидаций (до последней страховки)» — сколько ботов ликвидировано, и в скобках — сколько из них ещё до того, как исполнилась "
           "последняя страховка (лестница не успела отработать). Худший бот и просадка — в долларах на рукав $500. «≥3 страховок» — доля времени "
           "ботов, когда исполнено 3 и больше страховок («завис в сделке»).", "",
           f"## d1 в обвалах (без стопа рукава: насколько глубоко ушёл бы рукав $500; история с {nokill['from']})", "",
           "| День | BTC, мин. за 3 дня | Рукав, $ от закрытия прошлого дня | Худший бот, $ | Ликвидаций | Стоп −$200 сработал бы |", "|---|---|---|---|---|---|"]
    for r in crashes:
        if not r.get("in_data"):
            md.append(f"| {r['day']} | нет в данных | | | | |")
            continue
        md.append(f"| {r['day']} | {r['btc_drop_pct']}% | {r['sleeve_drop_usd']} | {r['worst_bot']} | {r['liq']} | {'да' if r['kill_fires'] else 'нет'} |")
    md += ["", "Худшие 3-дневные провалы рукава за всю историю (без стопа): " + "; ".join(f"{x['day']}: {x['sleeve_drop_usd']} $" for x in worst3) + ".",
           f"Без стопа рукава за всю историю: итог {nokill['no_kill_total_usd']} $, ликвидаций {nokill['liq_total']}, худший бот {nokill['worst_bot_ever']} $.", "",
           f"Журнал петли: {RL.publish(RL.load())['line_ru']}"]
    os.makedirs("docs/research", exist_ok=True)
    open("docs/research/dca_improve.md", "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("report written", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], set(sys.argv[2:]) or None)
