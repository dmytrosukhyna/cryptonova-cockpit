"""DCA bot backtest (owner 01.12.2026): the paper desks d1–d4 (cnq/agents/dca_desk.py — the SAME engine, step_bot/open_bot) on 30 coins,
Binance 15m, 2022-11-20 → yesterday (lab-data-core18 alt100.npz + the 12 new coins + an extension to yesterday from the daily archives).

Rules (fixed before the run, descriptive — no parameter search, nothing is tuned on this data):
  * signals exactly as live: RSI(14, plain sums of the last 14 changes) ≤ lo and close < lower BB(20, 2) → long; ≥ hi and close >
    upper BB → short; d4 also needs the bar's quote volume ≥ 2 × the previous 20 bars' mean. Entry at the signal bar's close.
  * coins scanned in the fixed COINS order each bar; at most N bots; one per coin + side; a new bot needs free cash ≥ its budget
    (every open bot reserves its whole budget). Fixed budgets, no compounding. Fees 0.05 %/fill, funding 0.01 %/8 h, MMR 0.5 %.
  * intrabar: safety orders, liquidation, emergency stop on the adverse extreme first; TP on the favourable extreme, or on the close
    only when a safety order filled in that bar.
  * the desk "blows up" when its equity (cash + open bots marked at the close) ≤ 10 % of the start; it then stops.
  * d5/d6 (01.12 follow-up, fixed before their run): the BTC regime as of each close — trend = closed-4h EMA20 vs EMA50 (longs only
    when up, shorts only when down), no safety order while BTC moved > 3 % against the bot over the last 16 bars or the closed daily
    ATR(14)% is above the 90th percentile of its last 365 days (ctx of the previous close; a blocked level is skipped for good); d6 adds
    at most 3 safety orders per bot (d1 sizing) and a desk stop: open bots together down ≥ 8 % of equity → close all, no entries 24 h.
    Promotion rule: a variant that lasts the 4 years with max equity drawdown < 30 % becomes a live paper desk.
  * reported per variant: the ADVERTISED view (closed trades, win rate, closed P&L) next to the HONEST view (equity with the open
    bots, max drawdown of that equity at each bar close, liquidations, worst open loss, worst calendar month by equity), the
    equity at each month end; the 10 worst BTC UTC days (close→close) plus 20.11.2026 and what each did to every desk (equity from the
    prior day's close to the lowest bar close within 3 days, liquidations in those 3 days); and a fresh start on 16.11.2026 (their
    window) to the end of the data.
Usage: dca_backtest.py alt100.npz new12.npz OUT.json"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cnq.agents import dca_desk as DD  # noqa: E402

M15 = 900_000
DAY = 86_400_000


def _sym(s):
    s = str(s)
    return s[:-4] if s.endswith("USDT") else s


def load(paths):
    T = None
    cols = {}
    for p in paths:
        d = np.load(p, allow_pickle=True)
        t = d["times"].astype(np.int64)
        if T is None:
            T = t
        assert len(t) == len(T) and t[0] == T[0], "archives must share the time axis"
        for k, s in enumerate(d["syms"]):
            c = _sym(s)
            if c in DD.COINS and c not in cols:
                cols[c] = np.stack([d[x][k].astype(np.float64) for x in ("open", "high", "low", "close", "volume_quote")])
    return T, cols


def extend(T, cols):
    """append bars from the archive's end to yesterday from the Binance daily archives (best effort; a missing coin stays NaN)"""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import fetch_alt100 as FA
    s0 = int(T[-1]) + M15
    s1 = int(time.time() * 1000) // DAY * DAY
    if s1 <= s0:
        return T, cols
    T2 = np.arange(s0, s1, M15, dtype=np.int64)
    for c in DD.COINS:
        A = np.full((5, len(T2)), np.nan)
        try:
            kl = FA.kl_series(f"{c}USDT", "klines", s0, s1)
        except Exception as e:  # noqa: BLE001
            print(f"::warning title=dca ext {c}::{type(e).__name__}", flush=True)
            kl = {}
        for t, v in kl.items():
            i = (t - s0) // M15
            if 0 <= i < len(T2):
                A[:, i] = v
        print(f"ext {c}: {len(kl)} bars", flush=True)
        cols[c] = np.concatenate([cols.get(c, np.full((5, len(T)), np.nan)), A], axis=1)
    return np.concatenate([T, T2]), cols


def signals(C, cfg):
    """→ int8 array: +1 long, −1 short, 0 none (identical arithmetic to dca_desk.signal)"""
    o, h, l, c, v = C
    n = len(c)
    d = np.diff(c, prepend=np.nan)
    g = np.where(d > 0, d, 0.0)
    ls = np.where(d < 0, -d, 0.0)
    cg = np.convolve(np.nan_to_num(g), np.ones(14), "full")[:n]
    cl = np.convolve(np.nan_to_num(ls), np.ones(14), "full")[:n]
    with np.errstate(divide="ignore", invalid="ignore"):
        rsi = np.where(cl == 0, 100.0, 100 - 100 / (1 + cg / cl))
    k = np.ones(20)
    s1 = np.convolve(np.nan_to_num(c), k, "full")[:n]
    s2 = np.convolve(np.nan_to_num(c) ** 2, k, "full")[:n]
    mu = s1 / 20
    sd = np.sqrt(np.maximum(s2 / 20 - mu ** 2, 0))
    lo, hi = cfg["rsi"]
    out = np.zeros(n, dtype=np.int8)
    out[(rsi <= lo) & (c < mu - 2 * sd)] = 1
    out[(rsi >= hi) & (c > mu + 2 * sd)] = -1
    if cfg.get("vol"):
        vm = np.convolve(np.nan_to_num(v), k, "full")[:n] / 20
        vm = np.concatenate([[np.nan], vm[:-1]])
        out[~(v >= 2 * vm)] = 0
    nanw = np.convolve(np.isnan(c).astype(float), np.ones(40), "full")[:n] > 0
    out[nanw] = 0
    out[:40] = 0
    return out


def regime_arrays(T, cols):
    """the BTC regime as of each bar's close, the same arithmetic as dca_desk.regime (incremental): trend from the closed 4h EMA20/50,
    the 16-bar BTC move, the closed daily ATR(14)% above the 90th percentile of the last 365 days"""
    C = cols["BTC"]
    n = len(T)
    trend = np.zeros(n, dtype=np.int8)
    atr_hi = np.zeros(n, dtype=bool)
    c = C[3]
    mv = np.zeros(n)
    mv[16:] = c[16:] / c[:-16] - 1
    mv = np.nan_to_num(mv)
    e20 = e50 = None
    k4 = 0
    days, last_c, tr, atrs = [], None, [], []
    tr_now, hi_now = 0, False
    for i in range(n):
        end = int(T[i]) + M15
        if end % (4 * 3_600_000) == 0 and c[i] == c[i]:
            x = float(c[i])
            e20 = x if e20 is None else e20 + (x - e20) * 2 / 21
            e50 = x if e50 is None else e50 + (x - e50) * 2 / 51
            k4 += 1
            tr_now = 0 if k4 < 50 else (1 if e20 > e50 else -1)
        if end % DAY == 0 and i >= 95:
            h, l, cc = np.nanmax(C[1, i - 95:i + 1]), np.nanmin(C[2, i - 95:i + 1]), c[i]
            if h == h and cc == cc:
                if last_c is not None:
                    tr.append(max(h - l, abs(h - last_c), abs(l - last_c)) / cc)
                    if len(tr) >= 14:
                        atrs.append(sum(tr[-14:]) / 14)
                        a = atrs[-365:]
                        hi_now = len(a) >= 60 and a[-1] > sorted(a)[int(0.9 * (len(a) - 1))]
                last_c = cc
        trend[i] = tr_now
        atr_hi[i] = hi_now
    return trend, mv, atr_hi


REG = None


def sim(T, cols, cfg, i0=0, i1=None):
    i1 = i1 or len(T)
    coins = [c for c in DD.COINS if c in cols]
    SIG = {c: signals(cols[c], cfg) for c in coins}
    st = DD.new_desk(cfg, int(T[i0]))
    eq = np.full(len(T), np.nan)
    liq_t, blow = [], None
    worst_bot = 0.0
    rg = cfg.get("regime")

    def ctx(i):
        return {"trend": int(REG[0][i]), "btc4h": float(REG[1][i]), "atr_hi": bool(REG[2][i])} if rg and i >= 0 else None
    for i in range(i0, i1):
        t = int(T[i]) + M15
        cp, cn = ctx(i - 1), ctx(i)
        for b in list(st["open"]):
            C = cols[b["coin"]]
            if np.isnan(C[3, i]):
                continue
            r = DD.step_bot(b, cfg, (C[0, i], C[1, i], C[2, i], C[3, i]), t, cp)
            worst_bot = min(worst_bot, b["worst"])
            if r:
                DD.close_bot(st, b, t, *r)
                if r[1] == "ликвидация":
                    liq_t.append((t, b["coin"], b["side"], round(r[0], 2)))
        if cfg.get("eq_stop") and st["open"]:
            DD.eq_stop(st, cfg, {b["coin"]: float(cols[b["coin"]][3, i]) for b in st["open"] if cols[b["coin"]][3, i] == cols[b["coin"]][3, i]}, t)
        for c in coins:
            s = SIG[c][i]
            if s:
                side = "L" if s > 0 else "S"
                if not DD.entry_ok(st, cfg, side, t, cn):
                    continue
                free = st["cash"] - sum(x["budget"] for x in st["open"])
                if len(st["open"]) < cfg["n"] and free >= cfg["budget"] and not any(x["coin"] == c and x["side"] == side for x in st["open"]):
                    st["open"].append(DD.open_bot(cfg, c, side, float(cols[c][3, i]), t))
        u = 0.0
        for b in st["open"]:
            px = cols[b["coin"]][3, i]
            if px == px:
                u += DD.upnl(b, px) - b["fees"]
        e = st["cash"] + u
        eq[i] = e
        st["peak"] = max(st["peak"], e)
        st["max_dd_pct"] = max(st["max_dd_pct"], (st["peak"] - e) / st["peak"] * 100)
        if e <= 0.1 * st["start"]:
            blow = t
            break
    return st, eq, liq_t, blow, worst_bot


def day(t):
    return dt.datetime.utcfromtimestamp(t / 1000).strftime("%Y-%m-%d")


def summarize(st, eq, liq_t, blow, worst_bot, T, i0=0):
    cl = st["closed"]
    wins = sum(1 for x in cl if x["usd"] > 0)
    last = int(np.nanargmax(np.where(np.isnan(eq), -np.inf, np.arange(len(eq))))) if np.any(~np.isnan(eq)) else i0
    E = float(eq[last])
    months, prev, mo_end = {}, st["start"], {}
    for i in range(i0, last + 1):
        if eq[i] == eq[i]:
            mo_end[day(int(T[i]))[:7]] = float(eq[i])
    for m, e in mo_end.items():
        months[m] = round((e / prev - 1) * 100, 1)
        prev = e
    worst_m = min(months.items(), key=lambda x: x[1]) if months else None
    held = [(x["closed_t"] - x["t"]) / 3_600_000 for x in cl]
    return {"advertised": {"trades": len(cl), "wins": wins, "win_pct": round(wins / len(cl) * 100, 2) if cl else None,
                           "closed_usd": round(sum(x["usd"] for x in cl), 0),
                           "closed_wins_usd": round(sum(x["usd"] for x in cl if x["usd"] > 0), 0),
                           "median_hold_h": round(float(np.median(held)), 2) if held else None},
            "honest": {"start": st["start"], "end_equity": round(E, 0), "ret_pct": round((E / st["start"] - 1) * 100, 1),
                       "max_dd_pct": round(st["max_dd_pct"], 1), "liquidations": st["liq"],
                       "liq_usd": round(sum(x[3] for x in liq_t), 0), "stops": sum(1 for x in cl if x["why"] == "аварийный стоп"),
                       "stops_usd": round(sum(x["usd"] for x in cl if x["why"] == "аварийный стоп"), 0),
                       "desk_stops": st.get("eq_stops", 0), "desk_stop_usd": round(sum(x["usd"] for x in cl if x["why"] == "стоп стола"), 0),
                       "worst_bot_open_usd": round(worst_bot, 0), "open_at_end": len(st["open"]),
                       "open_upnl_end": round(E - st["cash"], 0), "blowup": day(blow) if blow else None,
                       "worst_month": worst_m, "months_down": sum(1 for v in months.values() if v < 0), "months": len(months)},
            "monthly_pct": months, "equity_month_end": {k: round(v, 0) for k, v in mo_end.items()},
            "liq_days": sorted({day(x[0]) for x in liq_t})}


def crashes(T, cols):
    b = cols["BTC"][3]
    days = {}
    for i in range(len(T)):
        if b[i] == b[i]:
            days[day(int(T[i]))] = (i, float(b[i]))
    ks = sorted(days)
    ch = [(ks[j], (days[ks[j]][1] / days[ks[j - 1]][1] - 1) * 100) for j in range(1, len(ks))]
    top = sorted(ch, key=lambda x: x[1])[:10]
    if "2026-11-20" in dict(ch) and all(x[0] != "2026-11-20" for x in top):
        top.append(("2026-11-20", dict(ch)["2026-11-20"]))
    return sorted(top), days


def episode(d, chg, days, T, eq, liq_t):
    ks = sorted(days)
    j = ks.index(d)
    i_prev = days[ks[j - 1]][0]
    i_end = days[ks[min(j + 3, len(ks) - 1)]][0]
    e0 = eq[i_prev]
    seg = eq[i_prev:i_end + 1]
    if e0 != e0 or np.all(np.isnan(seg)):
        return None
    lo = float(np.nanmin(seg))
    t0, t1 = int(T[i_prev]), int(T[i_end]) + M15
    lq = [x for x in liq_t if t0 <= x[0] <= t1]
    return {"btc_day_pct": round(chg, 1), "eq_before": round(float(e0), 0), "eq_low_3d": round(lo, 0),
            "drop_pct": round((lo / e0 - 1) * 100, 1), "liq": len(lq), "liq_usd": round(sum(x[3] for x in lq), 0),
            "liq_coins": sorted({x[1] + x[2] for x in lq})[:8]}


def main():
    a, b, outp = sys.argv[1:4]
    T, cols = load([a, b])
    T, cols = extend(T, cols)
    print(f"::notice title=dca data::{len(cols)} coins, {day(int(T[0]))} → {day(int(T[-1]))}, {len(T)} bars", flush=True)
    top, days = crashes(T, cols)
    i16 = int(np.searchsorted(T, int(dt.datetime(2026, 11, 16, tzinfo=dt.timezone.utc).timestamp() * 1000)))
    global REG
    REG = regime_arrays(T, cols)
    out = {"data": {"coins": sorted(cols), "from": day(int(T[0])), "to": day(int(T[-1]))}, "variants": {}}
    ks = sorted(days)
    for v, cfg in DD.VARIANTS.items():
        t0 = time.time()
        st, eq, lq, blow, wb = sim(T, cols, cfg)
        r = summarize(st, eq, lq, blow, wb, T)
        r["crashes"] = {d: episode(d, c, days, T, eq, lq) for d, c in top}
        fresh = {}
        for d, c in top:                     # the same crash met by a fresh desk started 30 days before (so a blown desk still shows it)
            j = ks.index(d)
            a0, a1 = days[ks[max(j - 30, 0)]][0], days[ks[min(j + 4, len(ks) - 1)]][0]
            s3, e3, l3, b3, w3 = sim(T, cols, cfg, i0=a0, i1=a1)
            fresh[d] = episode(d, c, days, T, e3, l3)
        r["crashes_fresh"] = fresh
        r["equity_daily"] = {dd: round(float(eq[i]), 0) for dd, (i, _) in days.items() if eq[i] == eq[i]}
        if i16 < len(T):
            st2, eq2, lq2, bl2, wb2 = sim(T, cols, cfg, i0=i16)
            r2 = summarize(st2, eq2, lq2, bl2, wb2, T, i0=i16)
            r["their_window"] = {"advertised": r2["advertised"], "honest": {k: r2["honest"][k] for k in
                                 ("end_equity", "ret_pct", "max_dd_pct", "liquidations", "open_at_end", "open_upnl_end", "worst_bot_open_usd")}}
        out["variants"][v] = r
        A, H = r["advertised"], r["honest"]
        msg = (f"FULL: ADVERTISED trades {A['trades']} win {A['win_pct']}% closed ${A['closed_usd']:+,.0f} (winners only "
               f"${A['closed_wins_usd']:+,.0f}) hold med {A['median_hold_h']}h | HONEST equity ${H['start']:,.0f}→${H['end_equity']:,.0f} "
               f"({H['ret_pct']:+}%) maxDD {H['max_dd_pct']}% liq {H['liquidations']} (${H['liq_usd']:,.0f}) stops {H['stops']} "
               f"(${H['stops_usd']:,.0f}) desk stops {H['desk_stops']} (${H['desk_stop_usd']:,.0f}) worst bot ${H['worst_bot_open_usd']:,.0f} "
               f"blowup {H['blowup']} worst month {H['worst_month']} down months {H['months_down']}/{H['months']} open at end "
               f"{H['open_at_end']} (${H['open_upnl_end']:+,.0f})")
        if "their_window" in r:
            w = r["their_window"]
            msg += (f"\n16.11→: ADVERTISED {w['advertised']['trades']} trades win {w['advertised']['win_pct']}% closed "
                    f"${w['advertised']['closed_usd']:+,.0f} | HONEST equity ${w['honest']['end_equity']:,.0f} ({w['honest']['ret_pct']:+}%) "
                    f"maxDD {w['honest']['max_dd_pct']}% liq {w['honest']['liquidations']} open {w['honest']['open_at_end']} "
                    f"(${w['honest']['open_upnl_end']:+,.0f})")
        msg += "\nCRASH (fresh desk 30d before; eq prev close→3d low, liq): " + " | ".join(
            f"{d} BTC{e['btc_day_pct']}% eq{e['drop_pct']:+} L{e['liq']} ${e['liq_usd']:,.0f} {','.join(e['liq_coins'][:4])}"
            for d, e in fresh.items() if e)
        msg += "\nMONTHS: " + " ".join(f"{m[2:]}:{p:+.0f}" for m, p in r["monthly_pct"].items())
        print(f"::notice title=dca {v} [{time.time() - t0:.0f}s]::" + msg.replace("\n", "%0A")[:4090], flush=True)
        with open(outp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False)

if __name__ == "__main__":
    main()
