"""«Новостной импульс» — PAPER desk (coordinator 04.12.2026, after scripts/research/news_pump.py: the short after exhaustion, exit after
3 days — 2 years n 77, +0.15R, PF 1.31, t 0.92; 12 months n 56, +0.14R). PAPER ONLY: nothing here touches an account; a real version
needs a separate «Да» from the owner.
Every 15 min (from the API's velocity loop): one OKX SWAP tickers call. An EVENT = a USDT perp (top-50 by 24 h turnover, tokenized
stocks / commodities excluded) +25 % or more over 24 h (last vs open24h) while BTC is ≤ +1 %; at most one event per coin per 14 days.
For 72 h after an event the coin's closed 1h bars (4h bars aligned to UTC built from them) are watched: the first 4h close below the
previous 4h bar's low → a paper SHORT at the last price; stop = the higher high of those two 4h bars + 0.25 × ATR(1h, 14) (skipped if
> 15 % away); out at the stop or after 72 h. Costs 0.2 % a round trip, in R. Each entry and exit goes to the inbox."""
from __future__ import annotations

H = 3_600_000
EXCLUDE = {"SOXL", "NVDA", "TSLA", "AAPL", "MSTR", "COIN", "AMD", "TSM", "ORCL", "MRVL", "TQQQ", "QQQ", "SPY", "EWY", "SAMSUNG", "SKHYNIX",
           "SNDK", "DRAM", "XAU", "XAG", "XPT", "ANTHROPIC", "OPENAI", "CBRS", "HOOD", "GOOGL", "META", "AMZN", "MSFT", "NFLX", "PLTR", "CRCL",
           "INTC", "AVGO", "MU", "BABA", "SMCI", "ARM", "GME", "USDC", "BTC", "TSLAX", "NVDAX", "SPCX", "CL", "WTI", "BRENT", "NG", "COPPER"}
COST = 0.002


def universe(tickers: list, n: int = 50) -> list:
    rows = []
    for x in tickers or []:
        iid = str(x.get("instId", ""))
        if not iid.endswith("-USDT-SWAP"):
            continue
        c = iid.split("-")[0]
        if c in EXCLUDE or str(x.get("instCategory") or "1") not in ("1", ""):
            continue
        try:
            rows.append((float(x.get("volCcy24h") or 0) * float(x.get("last") or 0), c, float(x["last"]), float(x.get("open24h") or 0)))
        except (TypeError, ValueError):
            continue
    return sorted(rows, reverse=True)[:n]


def atr(rows: list, n: int = 14) -> float:
    tr = [max(r[2] - r[3], abs(r[2] - p[4]), abs(r[3] - p[4])) for p, r in zip(rows, rows[1:])][-n:]
    return sum(tr) / len(tr) if tr else 0.0


def exhaustion(rows1h: list, t_event: int) -> dict | None:
    """closed 1h bars → the signal at the latest complete 4h bar after the event, or None"""
    b4 = {}
    for r in sorted(rows1h):
        k = r[0] // (4 * H)
        x = b4.setdefault(k, [k * 4 * H, r[1], r[2], r[3], r[4], 0])
        x[2], x[3], x[4], x[5] = max(x[2], r[2]), min(x[3], r[3]), r[4], x[5] + 1
    ks = [k for k in sorted(b4) if b4[k][5] == 4]
    for p, q in zip(ks, ks[1:]):
        P, Q = b4[p], b4[q]
        if q != p + 1 or Q[0] + 4 * H <= t_event or Q[0] > t_event + 72 * H:
            continue
        if Q[4] < P[3]:
            return {"t4": Q[0], "close": Q[4], "hi": max(P[2], Q[2])}
    return None


def step(st: dict, now: int, tickers: list, candles, inbox) -> dict:
    """candles(coin) → closed 1h bars [t, o, h, l, c] (≥ 100); inbox(text) queues a block. Returns what happened this pass."""
    st.setdefault("events", {})
    st.setdefault("open", [])
    st.setdefault("closed", [])
    out = {"events": [], "opened": [], "closed": []}
    tk = {str(x.get("instId", "")).split("-")[0]: x for x in tickers or [] if str(x.get("instId", "")).endswith("-USDT-SWAP")}
    b = tk.get("BTC") or {}
    try:
        btc24 = float(b["last"]) / float(b["open24h"]) - 1
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        btc24 = None
    px = {c: float(x.get("last") or 0) for c, x in tk.items()}
    # 1. exits
    for p in list(st["open"]):
        last = px.get(p["coin"])
        why = None
        hi = None
        try:
            rows = [r for r in candles(p["coin"]) if r[0] >= p["t"] - H]
            hi = max([r[2] for r in rows if r[0] + H > p["t"]] or [0])
        except Exception:  # noqa: BLE001
            rows = []
        if hi and hi >= p["stop"]:
            why, x = "стоп", p["stop"]
        elif now - p["t"] >= 72 * H and last:
            why, x = "3 дня", last
        if why:
            risk = p["stop"] - p["entry"]
            r = (p["entry"] - x) / risk - COST * p["entry"] / risk
            st["open"].remove(p)
            c = {**p, "exit": x, "closed_t": now, "why": why, "R": round(r, 3)}
            st["closed"].append(c)
            out["closed"].append(c)
            inbox(f"Новостной импульс (бумага): шорт {p['coin']} закрыт ({why}) по {x:g}, вход {p['entry']:g} → {r:+.2f}R. "
                  f"Итог стола: {len(st['closed'])} сделок, {sum(z['R'] for z in st['closed']):+.2f}R.")
    # 2. new events
    if btc24 is not None and btc24 <= 0.01:
        for vol, c, last, op in universe(tickers):
            if not op or last / op - 1 < 0.25:
                continue
            if now - int(st["events"].get(c) or 0) < 14 * 24 * H:
                continue
            st["events"][c] = now
            out["events"].append(c)
            inbox(f"Новостной импульс (бумага): {c} +{(last / op - 1) * 100:.0f}% за 24 ч при BTC {btc24 * 100:+.1f}% — наблюдаю 72 ч, "
                  f"жду истощения (4ч закрытие ниже минимума прошлой 4ч).")
    # 3. watched events → the exhaustion short
    for c, t_ev in list(st["events"].items()):
        if now - t_ev > 72 * H or any(p["coin"] == c for p in st["open"]) or (st.get("done") or {}).get(c) == t_ev:
            continue
        try:
            rows = candles(c)
        except Exception:  # noqa: BLE001
            continue
        sg = exhaustion(rows, t_ev)
        if not sg:
            continue
        st.setdefault("done", {})[c] = t_ev
        e = px.get(c) or sg["close"]
        a = atr(rows)
        stop = sg["hi"] + 0.25 * a
        if not e or stop <= e or (stop - e) / e > 0.15:
            inbox(f"Новостной импульс (бумага): {c} — сигнал истощения пропущен (стоп {stop:.6g} дальше 15 % от цены {e:g}).")
            continue
        p = {"coin": c, "t": now, "entry": e, "stop": round(stop, 10), "event_t": t_ev}
        st["open"].append(p)
        out["opened"].append(p)
        inbox(f"Новостной импульс (бумага): шорт {c} по {e:g}, стоп {stop:.6g} ({(stop / e - 1) * 100:.1f}%), выход через 3 дня "
              f"или по стопу. Только бумага.")
    st["closed"] = st["closed"][-500:]
    return out
