"""A quick public-data look at coins (no keys, no orders): OKX perp funding, OI, 24h / 7d change, the 4h structure (EMA20/50,
ATR, the last pivot highs / lows, the 20-bar range) and a structural stop (the last 4h pivot low − 0.3 ATR). Usage: peek.py ZEC PAXG"""
import json, sys, urllib.request


def get(p):
    with urllib.request.urlopen(urllib.request.Request("https://www.okx.com" + p, headers={"User-Agent": "cnq-peek"}), timeout=15) as r:
        return json.loads(r.read().decode()).get("data") or []


def ema(xs, n):
    e = xs[0]
    for x in xs[1:]:
        e += (x - e) * 2 / (n + 1)
    return e


def look(coin):
    out = {"coin": coin}
    inst = f"{coin}-USDT-SWAP"
    try:
        fr = get(f"/api/v5/public/funding-rate?instId={inst}")[0]
        out["funding_pct_8h"] = round(float(fr["fundingRate"]) * 100, 4)
        out["next_funding_pct"] = round(float(fr.get("nextFundingRate") or 0) * 100, 4) if fr.get("nextFundingRate") else None
    except Exception as e:  # noqa: BLE001
        out["funding_err"] = type(e).__name__
        inst = f"{coin}-USDT"
    try:
        oi = get(f"/api/v5/public/open-interest?instType=SWAP&instId={coin}-USDT-SWAP")[0]
        out["oi_usd"] = round(float(oi.get("oiUsd") or 0))
    except Exception:  # noqa: BLE001
        pass
    rows = sorted(([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in get(f"/api/v5/market/candles?instId={inst}&bar=4H&limit=120")
                   if str(r[8]) == "1"), key=lambda r: r[0])
    d1 = sorted(([int(r[0]), float(r[4])] for r in get(f"/api/v5/market/candles?instId={inst}&bar=1Dutc&limit=10")), key=lambda r: r[0])
    c = [r[4] for r in rows]
    last = float(get(f"/api/v5/market/ticker?instId={inst}")[0]["last"])
    tr = [max(r[2] - r[3], abs(r[2] - p[4]), abs(r[3] - p[4])) for p, r in zip(rows, rows[1:])]
    atr = sum(tr[-14:]) / 14
    piv_l = [(rows[i][0], rows[i][3]) for i in range(2, len(rows) - 2) if rows[i][3] == min(r[3] for r in rows[i - 2:i + 3])]
    piv_h = [(rows[i][0], rows[i][2]) for i in range(2, len(rows) - 2) if rows[i][2] == max(r[2] for r in rows[i - 2:i + 3])]
    import time as _t
    f = lambda t: _t.strftime("%d.%m %H:%M", _t.gmtime(t / 1000))  # noqa: E731
    out.update({"last": last, "chg_24h_pct": round((last / rows[-7][4] - 1) * 100, 2), "chg_7d_pct": round((last / rows[-43][4] - 1) * 100, 2),
                "ema20_4h": round(ema(c, 20), 4), "ema50_4h": round(ema(c, 50), 4), "atr_4h": round(atr, 4),
                "range20_4h": [min(r[3] for r in rows[-20:]), max(r[2] for r in rows[-20:])],
                "pivot_lows": [[f(t), p] for t, p in piv_l[-4:]], "pivot_highs": [[f(t), p] for t, p in piv_h[-4:]],
                "daily_closes": [c_ for _, c_ in d1[-7:]]})
    if piv_l:
        stop = piv_l[-1][1] - 0.3 * atr
        out["stop_struct"] = round(stop, 4)
        out["stop_dist_pct"] = round((last / stop - 1) * 100, 2)
    hl = len(piv_l) >= 2 and piv_l[-1][1] > piv_l[-2][1]
    hh = len(piv_h) >= 2 and piv_h[-1][1] > piv_h[-2][1]
    out["structure"] = "HH+HL (up)" if hh and hl else "LH+LL (down)" if not hh and not hl else "mixed"
    return out


for c in sys.argv[1:]:
    try:
        r = look(c)
    except Exception as e:  # noqa: BLE001
        r = {"coin": c, "error": f"{type(e).__name__}: {e}"}
    print(f"::notice title=peek {c}::" + json.dumps(r).replace("%", "%25"))
