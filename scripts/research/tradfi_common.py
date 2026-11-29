"""Yahoo Finance chart API reader (the source that answers from a GitHub runner, probe 29.11: hourly 730 days, daily full history).
Stooq needs a key now and Dukascopy answered 503 — not used."""
import json, time, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}


def yahoo(sym, interval="1h", rng="730d", period1=None):
    """[(t ms, o, h, l, c)] ascending, bars with all four prices"""
    q = f"interval={interval}" + (f"&period1={period1}&period2={int(time.time())}" if period1 is not None else f"&range={rng}")
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?{q}"
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60) as r:
                j = json.loads(r.read())
            res = j["chart"]["result"][0]
            ts = res["timestamp"]
            qd = res["indicators"]["quote"][0]
            out = [(int(t) * 1000, o, h, l, c) for t, o, h, l, c in zip(ts, qd["open"], qd["high"], qd["low"], qd["close"])
                   if None not in (o, h, l, c)]
            return out
        except Exception:  # noqa: BLE001
            time.sleep(3 + 3 * k)
    return []
