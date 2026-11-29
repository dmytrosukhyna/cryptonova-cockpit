"""Which public price sources answer from a GitHub runner (owner 29.11.2026 21:45: stocks & metals track). Prints sizes only."""
import json, urllib.request
UA = {"User-Agent": "Mozilla/5.0"}
P = {"yahoo_1h_GC": "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1h&range=730d",
     "yahoo_1h_ES": "https://query1.finance.yahoo.com/v8/finance/chart/ES=F?interval=1h&range=730d",
     "yahoo_1d_SPY": "https://query1.finance.yahoo.com/v8/finance/chart/SPY?interval=1d&range=max",
     "yahoo_1d_GC": "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1d&range=max",
     "stooq_1d_xauusd": "https://stooq.com/q/d/l/?s=xauusd&i=d",
     "stooq_1h_xauusd": "https://stooq.com/q/d/l/?s=xauusd&i=60",
     "dukascopy_xau": "https://datafeed.dukascopy.com/datafeed/XAUUSD/2025/00/06/10h_ticks.bi5"}
out = {}
for k, u in P.items():
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
            b = r.read()
        n = None
        if "yahoo" in k:
            j = json.loads(b)
            n = len(((j.get("chart") or {}).get("result") or [{}])[0].get("timestamp") or [])
        elif "stooq" in k:
            n = b.count(b"\n")
        out[k] = {"status": 200, "bytes": len(b), "rows": n}
    except Exception as e:  # noqa: BLE001
        out[k] = {"error": type(e).__name__ + " " + str(e)[:80]}
print("::notice title=probe::" + json.dumps(out))
