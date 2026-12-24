"""One-off: Hyperliquid wallet profile from the public info API (owner 24.12: «Для анализа: 29 сделок в +»)."""
import json, sys, time, urllib.request
from collections import defaultdict
A = sys.argv[1]
def q(body):
    r = urllib.request.Request("https://api.hyperliquid.xyz/info", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=30))
st = q({"type": "clearinghouseState", "user": A})
print("ACCOUNT", st.get("marginSummary"))
for p in st.get("assetPositions", []):
    x = p["position"]; print("POS", x["coin"], x["szi"], "entry", x["entryPx"], "lev", x["leverage"], "liq", x.get("liquidationPx"), "upnl", x["unrealizedPnl"], "val", x["positionValue"])
try:
    pf = q({"type": "portfolio", "user": A})
    for name, d in pf:
        ah = d.get("accountValueHistory") or []; ph = d.get("pnlHistory") or []
        print("PORT", name, "acct first/last", ah[:1], ah[-1:], "pnl last", ph[-1:], "vlm", d.get("vlm"))
except Exception as e: print("portfolio err", e)
fills = []
end = int(time.time() * 1000)
for _ in range(10):
    f = q({"type": "userFillsByTime", "user": A, "startTime": 0, "endTime": end, "aggregateByTime": True})
    if not f: break
    fills += f; end = min(x["time"] for x in f) - 1
    if len(f) < 2000: break
fills.sort(key=lambda x: x["time"])
T = lambda t: time.strftime("%Y-%m-%d %H:%M", time.gmtime(t / 1000))
print("FILLS", len(fills), T(fills[0]["time"]) if fills else "", T(fills[-1]["time"]) if fills else "")
cl = [x for x in fills if float(x.get("closedPnl") or 0) != 0]
w = [x for x in cl if float(x["closedPnl"]) > 0]
tot = sum(float(x["closedPnl"]) for x in cl); fee = sum(float(x.get("fee") or 0) for x in fills)
print("CLOSING FILLS", len(cl), "wins", len(w), "pnl", round(tot, 2), "fees", round(fee, 2))
by = defaultdict(lambda: [0, 0, 0.0])
for x in cl:
    b = by[x["coin"]]; b[0] += 1; b[1] += float(x["closedPnl"]) > 0; b[2] += float(x["closedPnl"])
print("BY COIN", sorted(((k, v[0], v[1], round(v[2], 2)) for k, v in by.items()), key=lambda r: -abs(r[3]))[:15])
pos = sorted(float(x["closedPnl"]) for x in cl)
print("WORST", pos[:5], "BEST", pos[-5:])
streak = best = 0
for x in cl:
    streak = streak + 1 if float(x["closedPnl"]) > 0 else 0; best = max(best, streak)
print("LONGEST WIN STREAK (closing fills)", best)
for x in cl[-40:]:
    print("C", T(x["time"]), x["coin"], x["dir"], x["sz"], x["px"], "pnl", x["closedPnl"])
for x in fills[-15:]:
    print("F", T(x["time"]), x["coin"], x["dir"], x["sz"], x["px"])
