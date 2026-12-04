"""«Квантовая тема» event study (owner 04.12.2026 17:42). Research only. Rules fixed before the run.
News, as far back as the data goes: (1) every news item our own pipeline published (the git history of web/decision.json and
web/broadcast.json: dicts with a title and a published / created time), (2) GDELT DOC 2.0 (public, its rolling ~3-month window).
Each item is classed by cnq/agents/quantum.classify (GOOD / THREAT, the coins named); one event per class (and coin) per UTC day.
Prices: OKX public 1H candles (history-candles), the basket (cnq/agents/quantum.basket over OKX's live instruments) + BTC, ETH.
  GOOD on a basket coin: the coin's return +1d / +3d / +7d from the event hour; trades (exit A: half at 2R, the rest trails 1.5 ATR,
     floored at entry + fees, ≤ 72 h; costs 0.2 %): «now» = long at the next 1h open, stop 1.5 ATR(1h); «4h» = long at the first 4h close
     above the previous 4h high within 72 h, stop that bar's low − 0.3 ATR.
  THREAT: BTC and ETH +1d / +3d vs the basket's mean; the pair long basket / short BTC over 3 days.
Honest small n: n, mean, t. Usage: quantum_study.py OUT.json (a full-history checkout)"""
import datetime as dt
import json
import math
import statistics
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "..", ".."))
from cnq.agents import quantum as QT  # noqa: E402

H = 3_600_000
UA = {"User-Agent": "cnq-research/1.0"}


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def get(url, timeout=25):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            time.sleep(2)
    return {}


def walk(x, out):
    if isinstance(x, dict):
        t = x.get("published") or x.get("created") or x.get("received")
        if x.get("title") and t:
            try:
                out.append((int(t), str(x.get("title_en") or x["title"]), str(x.get("summary") or ""), str(x.get("source") or "")))
            except (TypeError, ValueError):
                pass
        for v in x.values():
            walk(v, out)
    elif isinstance(x, list):
        for v in x:
            walk(v, out)


def own_news():
    out = []
    for f, step in (("web/decision.json", 15), ("web/broadcast.json", 15)):
        hs = subprocess.run(["git", "log", "--format=%H", "--", f], capture_output=True, text=True).stdout.split()
        for h in hs[::step]:
            try:
                walk(json.loads(subprocess.run(["git", "show", f"{h}:{f}"], capture_output=True, text=True).stdout), out)
            except ValueError:
                continue
    return out


def gdelt():
    q = '(quantum bitcoin) OR (quantum crypto) OR "post-quantum" OR "quantum-resistant" OR "quantum resistant" OR "Q-Day"'
    d = get("https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode({"query": q, "mode": "artlist", "maxrecords": 250,
                                                                                     "format": "json", "timespan": "3months", "sourcelang": "english"}), 40)
    out = []
    for a in d.get("articles") or []:
        try:
            t = int(dt.datetime.strptime(a["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
            out.append((t, a.get("title") or "", "", a.get("domain") or "gdelt"))
        except (KeyError, ValueError):
            pass
    return out


def candles(coin, t0):
    out, after = {}, None
    for _ in range(200):
        u = f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar=1H&limit=100" + (f"&after={after}" if after else "")
        d = get(u).get("data") or []
        if not d:
            break
        for r in d:
            if str(r[8] if len(r) > 8 else "1") == "1":
                out[int(r[0])] = (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]))
        after = min(int(r[0]) for r in d)
        if after < t0:
            break
        time.sleep(0.12)
    return [out[k] for k in sorted(out)]


def idx(rows, t):
    for i, r in enumerate(rows):
        if r[0] >= t:
            return i
    return None


def ret(rows, i, n):
    j = min(len(rows) - 1, i + n)
    return rows[j][4] / rows[i][1] - 1 if i is not None and j > i else None


def exit_a(rows, i, e, stop):
    risk = e - stop
    if risk <= 0:
        return None
    half, s, best, out = False, stop, e, 0.0
    a = QT.atr(rows[max(0, i - 15):i])
    end = min(len(rows), i + 72)
    for j in range(i, end):
        if rows[j][3] <= s:
            return out + (0.5 if half else 1.0) * (s - e) / risk - 0.002 * e / risk
        if not half and rows[j][2] >= e + 2 * risk:
            half, out = True, 1.0
        best = max(best, rows[j][4])
        if half:
            s = max(s, e * 1.0012, best - 1.5 * a)
    return out + (0.5 if half else 1.0) * (rows[end - 1][4] - e) / risk - 0.002 * e / risk


def st_(xs):
    xs = [x for x in xs if x is not None and math.isfinite(x)]
    if len(xs) < 2:
        return {"n": len(xs), "mean": round(xs[0], 4) if xs else None}
    sd = statistics.stdev(xs)
    return {"n": len(xs), "mean": round(statistics.mean(xs), 4), "t": round(statistics.mean(xs) / (sd / math.sqrt(len(xs))), 2) if sd else 0.0,
            "pos": round(sum(1 for x in xs if x > 0) / len(xs), 2)}


def main(outp):
    sw = get("https://www.okx.com/api/v5/public/instruments?instType=SWAP").get("data") or []
    listed = sorted({x["instId"].split("-")[0] for x in sw if str(x.get("instId", "")).endswith("-USDT-SWAP")})
    bq = QT.basket(listed)
    items = own_news() + gdelt()
    ev, seen = [], set()
    for t, title, summ, src in sorted(items):
        q = QT.classify(title, summ, bq)
        if not q:
            continue
        day = t // 86_400_000
        key = (day, q["cls"], tuple(q["coins"]))
        if key in seen:
            continue
        seen.add(key)
        ev.append({"t": t, "cls": q["cls"], "coins": q["coins"], "title": title[:120], "src": src})
    t0 = min([e["t"] for e in ev] or [int(time.time() * 1000)]) - 10 * 86_400_000
    px = {c: candles(c, t0) for c in bq + ["BTC", "ETH"]}
    good = {"+1d": [], "+3d": [], "+7d": [], "now_R": [], "4h_R": []}
    threat = {"BTC +1d": [], "BTC +3d": [], "ETH +1d": [], "ETH +3d": [], "basket +1d": [], "basket +3d": [], "pair 3d": []}
    for e in ev:
        if e["cls"] == "GOOD":
            for c in [c for c in e["coins"] if c in bq]:
                rows = px.get(c) or []
                i = idx(rows, e["t"] + H)
                if i is None or i < 20 or i + 2 >= len(rows):
                    continue
                for k, n in (("+1d", 24), ("+3d", 72), ("+7d", 168)):
                    good[k].append(ret(rows, i, n))
                a = QT.atr(rows[i - 15:i])
                good["now_R"].append(exit_a(rows, i, rows[i][1], rows[i][1] - 1.5 * a))
                sg = QT.breakout_4h(rows[:i + 72], e["t"])
                if sg:
                    j = idx(rows, sg["t4"] + 4 * H)
                    if j is not None and j + 2 < len(rows):
                        good["4h_R"].append(exit_a(rows, j, rows[j][1], sg["low"] - 0.3 * a))
        else:
            ib, ie = idx(px["BTC"], e["t"] + H), idx(px["ETH"], e["t"] + H)
            if ib is None or ib + 72 >= len(px["BTC"]):
                continue
            threat["BTC +1d"].append(ret(px["BTC"], ib, 24))
            threat["BTC +3d"].append(ret(px["BTC"], ib, 72))
            threat["ETH +1d"].append(ret(px["ETH"], ie, 24))
            threat["ETH +3d"].append(ret(px["ETH"], ie, 72))
            b1, b3 = [], []
            for c in bq:
                rows = px.get(c) or []
                i = idx(rows, e["t"] + H)
                if i is not None and i + 72 < len(rows):
                    b1.append(ret(rows, i, 24))
                    b3.append(ret(rows, i, 72))
            if b3:
                threat["basket +1d"].append(sum(b1) / len(b1))
                threat["basket +3d"].append(sum(b3) / len(b3))
                threat["pair 3d"].append((sum(b3) / len(b3) - ret(px["BTC"], ib, 72)) / 2 - 0.002)
    G = {k: st_(v) for k, v in good.items()}
    T = {k: st_(v) for k, v in threat.items()}
    first = dt.datetime.fromtimestamp(min([e["t"] for e in ev] or [0]) / 1000, dt.timezone.utc).strftime("%d.%m.%Y") if ev else "—"
    note("quantum — data", f"basket {bq}; news items {len(items)} (own archive + GDELT 3 m); quantum events {len(ev)} since {first}: "
         f"GOOD {sum(1 for e in ev if e['cls'] == 'GOOD')}, THREAT {sum(1 for e in ev if e['cls'] == 'THREAT')}")
    note("quantum — GOOD (returns as fractions; trades in R)", json.dumps(G))
    note("quantum — THREAT", json.dumps(T))
    note("quantum — events (sample)", "\n".join(f"{dt.datetime.fromtimestamp(e['t'] / 1000, dt.timezone.utc):%d.%m %H:%M} {e['cls']} {e['coins']} {e['title']}" for e in ev[-25:]))
    json.dump({"basket": bq, "events": ev, "good": G, "threat": T}, open(outp, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
