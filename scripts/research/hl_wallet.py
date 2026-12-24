"""One-off: full Hyperliquid wallet study (owner 24.12: «изучи его все сделки, пойми, по какой стратегии торгует»)."""
import json, sys, time, urllib.request
from collections import defaultdict
A = sys.argv[1]
def q(body):
    for i in range(4):
        try:
            r = urllib.request.Request("https://api.hyperliquid.xyz/info", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            return json.load(urllib.request.urlopen(r, timeout=40))
        except Exception as e:
            time.sleep(2 + i * 3); err = e
    raise err
T = lambda t: time.strftime("%m-%d %H:%M", time.gmtime(t / 1000))
fills = []; start = 0; seen = set()
for _ in range(40):
    f = q({"type": "userFillsByTime", "user": A, "startTime": start, "aggregateByTime": True})
    new = [x for x in f if (x["tid"], x["time"]) not in seen]
    if not new: break
    for x in new: seen.add((x["tid"], x["time"]))
    fills += new; start = max(x["time"] for x in f)
    if len(f) < 2000: break
fills.sort(key=lambda x: (x["time"], x["tid"]))
print("FILLS", len(fills), T(fills[0]["time"]), T(fills[-1]["time"]))
# ledger: deposits / withdrawals / transfers
try:
    led = q({"type": "userNonFundingLedgerUpdates", "user": A, "startTime": 0})
    for e in led: print("LEDGER", T(e["time"]), json.dumps(e["delta"])[:200], e.get("hash", "")[:20])
except Exception as e: print("ledger err", e)
try:
    fu = q({"type": "userFunding", "user": A, "startTime": 0})
    print("FUNDING n", len(fu), "sum", round(sum(float(x["delta"]["usdc"]) for x in fu), 2))
except Exception as e: print("funding err", e)
# round trips per coin: position from 0 back to 0 (or flip)
pos = defaultdict(float); ep = {}
trips = []
for x in fills:
    c = x["coin"]; sz = float(x["sz"]); px = float(x["px"]); side = 1 if x["side"] == "B" else -1
    if c.startswith("@") or "/" in c:          # spot
        continue
    before = pos[c]; after = before + side * sz
    if before == 0:
        ep[c] = {"coin": c, "side": "LONG" if side > 0 else "SHORT", "t0": x["time"], "ein": 0.0, "qin": 0.0, "eout": 0.0, "qout": 0.0, "pnl": 0.0, "fee": 0.0, "maxq": 0.0, "n": 0}
    e = ep[c]
    e["n"] += 1; e["fee"] += float(x.get("fee") or 0); e["pnl"] += float(x.get("closedPnl") or 0)
    if abs(after) > abs(before) and (before == 0 or (before > 0) == (side > 0)):
        e["ein"] += px * sz; e["qin"] += sz
    else:
        q_ = min(sz, abs(before)); e["eout"] += px * q_; e["qout"] += q_
    e["maxq"] = max(e["maxq"], abs(after))
    if abs(after) < 1e-9 or (before != 0 and (before > 0) != (after > 0) and abs(after) > 1e-9):
        e["t1"] = x["time"]; trips.append(e); after = 0.0 if abs(after) < 1e-9 else after
        if after != 0:
            ep[c] = {"coin": c, "side": "LONG" if after > 0 else "SHORT", "t0": x["time"], "ein": px * abs(after), "qin": abs(after), "eout": 0.0, "qout": 0.0, "pnl": 0.0, "fee": 0.0, "maxq": abs(after), "n": 0}
    pos[c] = after if abs(after) > 1e-9 else 0.0
print("TRIPS", len(trips), "wins", sum(1 for t in trips if t["pnl"] > 0), "sum", round(sum(t["pnl"] for t in trips), 2), "fees", round(sum(t["fee"] for t in trips), 2))
for t in trips:
    ein = t["ein"] / t["qin"] if t["qin"] else 0; eo = t["eout"] / t["qout"] if t["qout"] else 0
    mv = (eo / ein - 1) * 100 * (1 if t["side"] == "LONG" else -1) if ein else 0
    print("TRIP", T(t["t0"]), "→", T(t["t1"]), f'{(t["t1"]-t["t0"])/3.6e6:.1f}h', t["coin"], t["side"], "in", round(ein, 4), "out", round(eo, 4), f"mv {mv:+.2f}%", "maxNtl", round(t["maxq"] * ein), "fills", t["n"], "pnl", round(t["pnl"], 2))
for c, v in pos.items():
    if v: print("OPEN", c, v, "since", T(ep[c]["t0"]), "avg", round(ep[c]["ein"] / ep[c]["qin"], 2) if ep[c]["qin"] else None)
# spot
sp = defaultdict(lambda: [0, 0.0, 0.0])
for x in fills:
    if x["coin"].startswith("@") or "/" in x["coin"]:
        s = sp[x["coin"]]; s[0] += 1; s[1] += float(x["sz"]) * float(x["px"]) * (1 if x["side"] == "B" else -1); s[2] += float(x.get("closedPnl") or 0)
print("SPOT", {k: (v[0], round(v[1]), round(v[2])) for k, v in sp.items()})
try:
    meta = q({"type": "spotMeta"}); names = {f'@{u["index"]}': u["name"] for u in meta["universe"]}
    toks = {t["index"]: t["name"] for t in meta["tokens"]}
    for k in sp:
        u = next((u for u in meta["universe"] if f'@{u["index"]}' == k), None)
        print("SPOTNAME", k, names.get(k), [toks.get(i) for i in (u or {}).get("tokens", [])])
except Exception as e: print("spotmeta err", e)
st = q({"type": "clearinghouseState", "user": A}); print("NOW", st.get("marginSummary"))
for p in st.get("assetPositions", []): x = p["position"]; print("NOWPOS", x["coin"], x["szi"], x["entryPx"], x["leverage"], x["unrealizedPnl"])
try:
    oo = q({"type": "frontendOpenOrders", "user": A}); print("ORDERS", len(oo)); [print("ORD", o["coin"], o["side"], o["sz"], o["limitPx"], o.get("orderType"), o.get("triggerPx"), o.get("reduceOnly")) for o in oo[:20]]
except Exception as e: print("orders err", e)
try:
    sb = q({"type": "spotClearinghouseState", "user": A}); print("SPOTBAL", [(b["coin"], b["total"]) for b in sb.get("balances", []) if float(b["total"]) > 0])
except Exception as e: print("spotbal err", e)
