"""web/candles.json (owner 03.12.2026 12:23): fresh public candles for the scheduled sessions, so they never fetch exchanges themselves.
BTC, ETH, SOL + the 16 DCA coins; 15m (last 96), 1h (last 72), 4h (last 60) closed bars: OKX public candles, falling back to Binance,
then Coinbase (4h aggregated from 1h). Public market data only. Usage: ci_candles.py web/candles.json"""
import json, sys, time, urllib.request

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP",
         "STRK"]   # 04.12: STRK for the «новостной импульс» study (read-only)
WANT = {"15m": 96, "1h": 72, "4h": 60}
UA = {"User-Agent": "cnq-candles/1.0"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
        return json.loads(r.read().decode())


def okx(coin, tf):
    bar = {"15m": "15m", "1h": "1H", "4h": "4H"}[tf]
    d = get(f"https://www.okx.com/api/v5/market/candles?instId={coin}-USDT-SWAP&bar={bar}&limit={WANT[tf] + 1}")
    if str(d.get("code")) != "0":
        raise RuntimeError("okx")
    return sorted([[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7] if len(r) > 7 else r[5])]
                   for r in d.get("data") or [] if str(r[8] if len(r) > 8 else "1") == "1"])


def binance(coin, tf):
    d = get(f"https://api.binance.com/api/v3/klines?symbol={coin}USDT&interval={tf}&limit={WANT[tf] + 1}")
    now = time.time() * 1000
    return [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7])] for r in d if int(r[6]) < now]


def coinbase(coin, tf):
    g = {"15m": 900, "1h": 3600, "4h": 3600}[tf]
    d = get(f"https://api.exchange.coinbase.com/products/{coin}-USD/candles?granularity={g}")
    rows = sorted([[int(r[0]) * 1000, float(r[3]), float(r[2]), float(r[1]), float(r[4]), float(r[5]) * float(r[4])] for r in d])
    now = time.time() * 1000
    rows = [r for r in rows if r[0] + g * 1000 <= now]
    if tf != "4h":
        return rows
    out = {}
    for r in rows:
        k = r[0] // 14_400_000 * 14_400_000
        if k not in out:
            out[k] = [k, r[1], r[2], r[3], r[4], r[5]]
        else:
            o = out[k]
            o[2], o[3], o[4], o[5] = max(o[2], r[2]), min(o[3], r[3]), r[4], o[5] + r[5]
    return [out[k] for k in sorted(out) if k + 14_400_000 <= now]


QUANTUM = ["ZEC", "STRK", "ALGO"]                         # 04.12 (owner 17:42): the «квантовая тема» basket, read-only
Q_CANDIDATES = ["QRL", "IOTA", "QANX", "ABEL", "CELL", "XX"]  # added only if OKX lists them as USDT perps (web/okx_swaps.json)


def okx_swaps(outp):
    """the OKX USDT perps actually listed (public instrument list) → web/okx_swaps.json; the coins of the quantum basket that exist"""
    import os
    try:
        d = get("https://www.okx.com/api/v5/public/instruments?instType=SWAP")
        coins = sorted({x["instId"].split("-")[0] for x in d.get("data") or [] if str(x.get("instId", "")).endswith("-USDT-SWAP") and x.get("state") == "live"})
    except Exception:  # noqa: BLE001
        return []
    if coins:
        with open(os.path.join(os.path.dirname(os.path.abspath(outp)), "okx_swaps.json"), "w", encoding="utf-8") as f:
            json.dump({"asof": int(time.time() * 1000), "source": "OKX /api/v5/public/instruments?instType=SWAP (live)", "coins": coins,
                       "quantum_basket": QUANTUM + [c for c in Q_CANDIDATES if c in coins]}, f)
    return coins


def main(outp):
    doc = {"asof": int(time.time() * 1000), "note_ru": "Публичные свечи для сессий (закрытые бары: t — начало бара, o, h, l, c, объём в $).",
           "coins": {}}
    listed = okx_swaps(outp)
    extra = [c for c in QUANTUM + [c for c in Q_CANDIDATES if c in listed] if c not in COINS]
    for coin in COINS + extra:
        c = {}
        for tf in WANT:
            for name, fn in (("okx", okx), ("binance", binance), ("coinbase", coinbase)):
                try:
                    rows = fn(coin, tf)
                    if rows:
                        c[tf] = rows[-WANT[tf]:]
                        c.setdefault("src", {})[tf] = name
                        break
                except Exception:  # noqa: BLE001
                    continue
        if c.get("15m") or c.get("1h"):
            c["last"] = (c.get("15m") or c.get("1h"))[-1][4]
            doc["coins"][coin] = c
    srcs = sorted({s for c in doc["coins"].values() for s in (c.get("src") or {}).values()})
    print(f"::notice title=candles::{len(doc['coins'])}/{len(COINS)} coins, sources {srcs}")
    if doc["coins"]:
        json.dump(doc, open(outp, "w"), separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "web/candles.json")
