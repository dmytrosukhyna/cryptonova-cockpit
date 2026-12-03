"""web/patterns.json (owner 03.12.2026 15:34): the chart-pattern risk flags (cnq/agents/patterns.py) on the 4h and 1d candles of BTC,
ETH and SOL — for the market view and the owner report (the scheduled sessions read this file, never the exchanges). Public market data:
OKX candles, falling back to Binance. Usage: ci_patterns.py web/patterns.json"""
import json, os, sys, time, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cnq.agents import patterns as P

UA = {"User-Agent": "cnq-patterns/1.0"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15) as r:
        return json.loads(r.read().decode())


def okx(coin, bar, n):
    d = get(f"https://www.okx.com/api/v5/market/candles?instId={coin}-USDT-SWAP&bar={bar}&limit={n}")
    return sorted((int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in d.get("data") or [] if str(r[8]) == "1")


def binance(coin, iv, n):
    now = time.time() * 1000
    return [(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in get(
        f"https://api.binance.com/api/v3/klines?symbol={coin}USDT&interval={iv}&limit={n}") if int(r[6]) < now]


def main(outp):
    flags, errs = [], {}
    for coin in ("BTC", "ETH", "SOL"):
        for tf, bar, iv, n, lb in (("4h", "4H", "4h", 150, 120), ("1d", "1Dutc", "1d", 120, 90)):
            rows = []
            for fn, a in ((okx, bar), (binance, iv)):
                try:
                    rows = fn(coin, a, n)
                    if rows:
                        break
                except Exception as e:  # noqa: BLE001
                    errs[f"{coin}-{tf}"] = type(e).__name__
            flags += [{**p, "text_ru": P.text(p)} for p in P.detect(rows, tf, coin, lb)]
    doc = {"asof": int(time.time() * 1000), "flags": flags, "errors": errs,
           "note_ru": "Фигуры на 4ч и 1д (BTC, ETH, SOL): нисходящий / восходящий треугольник, слабеющая поддержка. Это флаг риска, не сигнал "
                      "на сделку: уровень, линия, высота и цель по фигуре; «пробой» — закрытие свечи за уровнем."}
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    print(f"patterns: {len(flags)} flags", errs or "")


if __name__ == "__main__":
    main(sys.argv[1])
