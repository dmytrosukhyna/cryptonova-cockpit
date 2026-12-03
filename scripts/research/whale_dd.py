"""Due diligence on OKX lead traders (owner 03.12.2026 20:53: «если хорошие, адекватные трейдера — подключаться»). OKX public
copy-trading API only (no keys): the lead-trader card, PnL over 7 / 30 / 90 / 365 days, weekly PnL, stats, the current sub-positions and
the closed sub-position history (paged). Computed: win rate, average win / loss, profit factor, max drawdown of the closed-trade
curve, leverage, size vs equity, trades per day, median hold, losers held to a big loss (no stop), averaging (adds to a loser),
hedging (long + short of the same coin at once), the share of stock tokens / non-crypto, losing weeks, the top trade's share of PnL, and
our copy on the last 30 days (risk 0.5 % of $10 000 equity, margin ≤ $60, our ATR stop = 1.5 × ATR1h from OKX candles, a 60 s copy lag).
Usage: whale_dd.py CODE[:NAME] …"""
import json, math, statistics, sys, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (cnq-research)"}
OKX = "https://www.okx.com"
STOCKS = {"SOXL", "TSLA", "NVDA", "AAPL", "MSTR", "COIN", "QQQ", "SPY", "HOOD", "AMZN", "GOOGL", "META", "MSFT", "CRCL", "SKHYNIX", "XAU", "XAG", "PAXG", "XAUT"}
EQ, RISK, MAXM = 10_000.0, 0.005, 60.0


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def get(path):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(OKX + path, headers=UA), timeout=20) as r:
                d = json.loads(r.read().decode())
            if str(d.get("code")) == "0":
                return d.get("data") or []
            return {"_err": d.get("msg") or d.get("code")}
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__} {getattr(e, 'code', '')}"
            time.sleep(1 + 2 * i)
    return {"_err": err}


def f(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def history(code):
    out, after = [], ""
    for _ in range(30):
        d = get(f"/api/v5/copytrading/public-subpositions-history?instType=SWAP&uniqueCode={code}&limit=100" + (f"&after={after}" if after else ""))
        if not isinstance(d, list) or not d:
            break
        out += d
        after = d[-1].get("subPosId")
        if len(d) < 100:
            break
        time.sleep(0.25)
    return out


def card(code):
    for page in range(1, 40):
        d = get(f"/api/v5/copytrading/public-lead-traders?instType=SWAP&sortType=pnl&page={page}")
        if not isinstance(d, list) or not d:
            return None
        for blk in d:
            for r in blk.get("ranks") or []:
                if r.get("uniqueCode") == code:
                    return r
        time.sleep(0.2)
    return None


def atr1h(inst, t):
    d = get(f"/api/v5/market/history-candles?instId={inst}&bar=1H&limit=24&after={t}")
    if not isinstance(d, list) or len(d) < 15:
        return None
    rows = sorted(([float(x[2]), float(x[3]), float(x[4])] for x in d), key=lambda r: 0)
    tr = [max(a[0] - a[1], abs(a[0] - b[2]), abs(a[1] - b[2])) for a, b in zip(rows[1:], rows)]
    return sum(tr[:14]) / 14


def path_after(inst, t0, t1):
    """1m candles from t0 to t1 (≤ 300 bars back from t1+): highs / lows for our stop"""
    d = get(f"/api/v5/market/history-candles?instId={inst}&bar=5m&limit=100&after={t1 + 300_000}")
    if not isinstance(d, list):
        return []
    return sorted(([int(x[0]), float(x[2]), float(x[3]), float(x[4])] for x in d if t0 <= int(x[0]) <= t1), key=lambda r: r[0])


def analyse(code, name):
    now = int(time.time() * 1000)
    R = {"code": code, "name": name}
    c = card(code)
    if c:
        R["card"] = {k: c.get(k) for k in ("nickName", "aum", "copyTraderNum", "maxCopyTraderNum", "leadDays", "pnl", "pnlRatio", "winRatio", "accFollowerNum",
                                           "traderInsts", "ccy")}
    for ld, nm in ((1, "7d"), (2, "30d"), (3, "90d"), (4, "365d")):
        s = get(f"/api/v5/copytrading/public-stats?instType=SWAP&uniqueCode={code}&lastDays={ld}")
        if isinstance(s, list) and s:
            R[f"stats_{nm}"] = s[0]
        time.sleep(0.2)
    wk = get(f"/api/v5/copytrading/public-weekly-pnl?instType=SWAP&uniqueCode={code}")
    if isinstance(wk, list):
        R["weeks"] = [[int(x.get("beginTs") or 0), f(x.get("pnl")), f(x.get("pnlRatio"))] for x in wk]
        R["losing_weeks"] = sum(1 for _, p, _ in R["weeks"] if p < 0)
    cur = get(f"/api/v5/copytrading/public-current-subpositions?instType=SWAP&uniqueCode={code}&limit=100")
    R["open"] = [{"inst": x.get("instId"), "side": x.get("posSide"), "lev": f(x.get("lever")), "margin": f(x.get("margin")), "entry": f(x.get("openAvgPx")),
                  "upl": f(x.get("upl")), "t": int(x.get("openTime") or 0)} for x in (cur if isinstance(cur, list) else [])]
    H = history(code)
    rows = []
    for x in H:
        rows.append({"inst": x.get("instId"), "coin": str(x.get("instId", "")).split("-")[0], "side": x.get("posSide"), "lev": f(x.get("lever")),
                     "margin": f(x.get("margin")), "open_t": int(x.get("openTime") or 0), "close_t": int(x.get("closeTime") or 0),
                     "open_px": f(x.get("openAvgPx")), "close_px": f(x.get("closeAvgPx")), "pnl": f(x.get("pnl")), "pnl_ratio": f(x.get("pnlRatio")),
                     "type": x.get("type"), "subPosId": x.get("subPosId")})
    rows.sort(key=lambda r: r["open_t"])
    R["n_closed"] = len(rows)
    if rows:
        pn = [r["pnl"] for r in rows]
        wins, losses = [p for p in pn if p > 0], [p for p in pn if p < 0]
        eq, peak, dd = 0.0, 0.0, 0.0
        for r in sorted(rows, key=lambda r: r["close_t"]):
            eq += r["pnl"]
            peak = max(peak, eq)
            dd = min(dd, eq - peak)
        span_d = max(1.0, (rows[-1]["close_t"] - rows[0]["open_t"]) / 86_400_000)
        holds = [(r["close_t"] - r["open_t"]) / 3_600_000 for r in rows if r["close_t"] > r["open_t"]]
        # averaging: a new sub-position on the same coin and side opened while an earlier one is open and losing
        avg_down = 0
        for i, r in enumerate(rows):
            for q in rows[:i]:
                if q["coin"] == r["coin"] and q["side"] == r["side"] and q["open_t"] < r["open_t"] < q["close_t"]:
                    worse = (r["open_px"] < q["open_px"]) if r["side"] == "long" else (r["open_px"] > q["open_px"])
                    if worse:
                        avg_down += 1
                        break
        hedge = sum(1 for i, r in enumerate(rows) for q in rows[:i] if q["coin"] == r["coin"] and q["side"] != r["side"]
                    and q["open_t"] < r["open_t"] < q["close_t"])
        big_loss = sum(1 for r in rows if r["pnl_ratio"] < -0.5)
        stock = sum(abs(r["pnl"]) for r in rows if r["coin"] in STOCKS) / max(1e-9, sum(abs(r["pnl"]) for r in rows))
        top = max(pn) / sum(pn) if sum(pn) > 0 else None
        months = {}
        for r in rows:
            m = time.strftime("%Y-%m", time.gmtime(r["close_t"] / 1000))
            months[m] = months.get(m, 0.0) + r["pnl"]
        R["closed"] = {"pnl_sum": round(sum(pn), 2), "win": round(len(wins) / len(pn), 3), "avg_win": round(statistics.mean(wins), 2) if wins else None,
                       "avg_loss": round(statistics.mean(losses), 2) if losses else None,
                       "pf": round(sum(wins) / -sum(losses), 2) if losses else None, "max_dd": round(dd, 2), "per_day": round(len(rows) / span_d, 2),
                       "hold_med_h": round(statistics.median(holds), 2) if holds else None, "lev_med": statistics.median([r["lev"] for r in rows]),
                       "lev_max": max(r["lev"] for r in rows), "margin_med": round(statistics.median([r["margin"] for r in rows]), 2),
                       "averaging_adds": avg_down, "hedged_opens": hedge, "losers_over_50pct_margin": big_loss, "stock_share_pnl": round(stock, 3),
                       "top_trade_share": None if top is None else round(top, 3), "months": {k: round(v, 2) for k, v in sorted(months.items())},
                       "losing_months": sum(1 for v in months.values() if v < 0), "span_days": round(span_d, 1),
                       "since": time.strftime("%Y-%m-%d", time.gmtime(rows[0]["open_t"] / 1000)),
                       "coins": sorted({r["coin"] for r in rows}), "pnl_7d": round(sum(r["pnl"] for r in rows if r["close_t"] >= now - 7 * 86_400_000), 2),
                       "pnl_30d": round(sum(r["pnl"] for r in rows if r["close_t"] >= now - 30 * 86_400_000), 2),
                       "pnl_90d": round(sum(r["pnl"] for r in rows if r["close_t"] >= now - 90 * 86_400_000), 2),
                       "pnl_180d": round(sum(r["pnl"] for r in rows if r["close_t"] >= now - 180 * 86_400_000), 2)}
        # our copy over the last 30 days: entry at their open price + the 60 s lag slippage proxy (0.05 %), our stop 1.5 × ATR1h,
        # exit at their close; risk 0.5 % of $10 000 → size = $50 / stop distance; margin ≤ $60 at ×3 caps it
        ours, skipped = [], 0
        for r in [r for r in rows if r["close_t"] >= now - 30 * 86_400_000][:60]:
            if r["coin"] in STOCKS:
                skipped += 1
                continue
            a = atr1h(r["inst"], r["open_t"])
            if not a:
                skipped += 1
                continue
            s = 1 if r["side"] == "long" else -1
            e = r["open_px"] * (1 + s * 0.0005)
            stop = e - s * 1.5 * a
            qty = min(EQ * RISK / abs(e - stop), MAXM * 3 / e)
            bars = path_after(r["inst"], r["open_t"], r["close_t"])
            hit = any((s > 0 and b[2] <= stop) or (s < 0 and b[1] >= stop) for b in bars)
            ex = stop if hit else r["close_px"] * (1 - s * 0.0005)
            pnl = qty * (ex - e) * s - qty * e * 0.001
            ours.append({"coin": r["coin"], "pnl": round(pnl, 2), "stopped": hit})
            time.sleep(0.15)
        R["our_copy_30d"] = {"n": len(ours), "skipped": skipped, "pnl": round(sum(x["pnl"] for x in ours), 2),
                             "win": round(sum(1 for x in ours if x["pnl"] > 0) / len(ours), 2) if ours else None,
                             "stopped_by_us": sum(1 for x in ours if x["stopped"])}
    return R


def main():
    out = []
    for a in sys.argv[1:]:
        code, _, name = a.partition(":")
        R = analyse(code, name or code)
        out.append(R)
        c = R.get("closed") or {}
        note(f"DD {R['name']} — card / stats", json.dumps({"card": R.get("card"), "stats_7d": R.get("stats_7d"), "stats_30d": R.get("stats_30d"),
                                                          "stats_90d": R.get("stats_90d"), "stats_365d": R.get("stats_365d"),
                                                          "losing_weeks": R.get("losing_weeks"), "weeks_n": len(R.get("weeks") or [])}, ensure_ascii=False))
        note(f"DD {R['name']} — closed trades ({R.get('n_closed')})", json.dumps(c, ensure_ascii=False))
        note(f"DD {R['name']} — open now / our copy 30d", json.dumps({"open": R.get("open"), "our_copy_30d": R.get("our_copy_30d")}, ensure_ascii=False))
    json.dump(out, open("whale_dd.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
