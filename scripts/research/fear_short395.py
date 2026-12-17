"""Backlog 395 (17.12.2026): short BTC «on continuation» after a new 7-day low at extreme fear — does the breakdown keep going?

Example that raised it: 16.12 a real BTC short ×3 at 43 708 after the 42 9xx break with Fear & Greed 6 → low 42 466, then +6.8 %.

RULES — fixed in this file BEFORE the first run (17.12.2026 13:25 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M BTCUSDT / ETHUSDT 4h klines; daily metrics (5-min count_long_short_ratio, accounts);
            alternative.me Fear & Greed (daily value dated D is known at 00:00 UTC of D)
  period  : events from 2024-12-17 to END (today − 2 d); halves A = before 2025-12-17, B = from 2025-12-17
  break   : 4h close < min(low of the previous 42 4h bars = 7 days)                     (known at the bar close)
  fear    : F&G of the close's UTC date
  crowd   : last 5-min account long/short ratio at or before the close; «≥ 75 % of accounts long» ⇔ ratio ≥ 3.0
  groups  : F10C = break AND fear ≤ 10 AND crowd ≥ 3.0      (the exact backlog event)
            F10  = break AND fear ≤ 10                       (crowd history may be thin)
            CTRL = break AND fear > 20                       (control, description)
            ALL  = every break                               (description)
  samples : 72 h lockout inside each group (first qualifying close, next one ≥ 18 bars later)
  trade   : short from the close; horizons 24 h (6 bars) and 72 h (18 bars); costs 0.10 % round trip; funding ignored
            (reported separately: mean 8h funding of the event days — at fear the short usually PAYS when funding is negative)
  base    : mean short return over every 4h close of the same regime (DOWN = close < mean of the last 180 4h closes = 30 d)
            in the same period — edge = mean − base
  tests   : {F10C, F10} × {24 h, 72 h} = 4, TWO-sided t-test on the net short return, Bonferroni ×4.
            PASS (BTC): n ≥ 30, net mean > 0 in both halves, p2·4 < 0.05, ETH net mean > 0 (same rule on ETH's own breaks).
  also    : F10 vs CTRL difference (Welch t), worst adverse move (max high in 72 h vs entry) — description only.

Public files only, no keys, no trading. A pass goes to the DEMO desk only; nothing touches the real account.
usage: python scripts/research/fear_short395.py out.md out.json
"""
import json, math, os, sys, urllib.request
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402  (fetch / rows / pool / months / days / BASE)

BASE = M.BASE
START, E0, SPLIT = date(2024, 6, 1), date(2024, 12, 17), date(2025, 12, 17)
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
COST, NTESTS, LOCK, LOOK, H4 = 0.10, 4, 18, 42, 4 * 3600 * 1000


def fng():
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request("https://api.alternative.me/fng/?limit=0&format=json",
                                                               headers={"User-Agent": "cnq-research"}), timeout=60) as r:
                d = json.loads(r.read())["data"]
            return {datetime.fromtimestamp(int(x["timestamp"]), timezone.utc).date(): float(x["value"]) for x in d}
        except Exception:  # noqa: BLE001
            import time
            time.sleep(3 + 3 * i)
    raise RuntimeError("fng unavailable")


def klines(sym):
    K = {}
    urls = [f"{BASE}/monthly/klines/{sym}/4h/{sym}-4h-{y}-{m:02d}.zip" for y, m in M.months(START, END)]
    urls += [f"{BASE}/daily/klines/{sym}/4h/{sym}-4h-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            t = int(r[0])
            t = t // 1000 if t > 10**14 else t
            K[t] = (float(r[2]), float(r[3]), float(r[4]))
    return K


def crowd(sym):
    L = []
    ds = list(M.days(E0 - timedelta(days=1), END))
    for p in M.pool([f"{BASE}/daily/metrics/{sym}/{sym}-metrics-{d:%Y-%m-%d}.zip" for d in ds]):
        for r in M.rows(p):
            if not isinstance(r, dict):
                continue
            try:
                ts = datetime.strptime(r["create_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                L.append((int(ts.timestamp() * 1000), float(r["count_long_short_ratio"])))
            except (KeyError, ValueError):
                pass
    L.sort()
    return L


def funding(sym):
    F = {}
    for p in M.pool([f"{BASE}/monthly/fundingRate/{sym}/{sym}-fundingRate-{y}-{m:02d}.zip" for y, m in M.months(E0, END)]):
        for r in M.rows(p):
            v = list(r.values()) if isinstance(r, dict) else r
            F.setdefault(M.dkey(v[0]), []).append(float(v[2]))
    return {d: sum(v) / len(v) for d, v in F.items()}


def tstat(x):
    n = len(x)
    if n < 3:
        return None, None
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-9
    t = m / (sd / math.sqrt(n))
    return round(t, 2), min(1.0, math.erfc(abs(t) / math.sqrt(2)))


def welch(a, b):
    if len(a) < 3 or len(b) < 3:
        return None
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    return round((ma - mb) / (math.sqrt(va / len(a) + vb / len(b)) or 1e-9), 2)


def mean(v):
    return round(sum(v) / len(v), 3) if v else None


def study(sym, FG):
    K = klines(sym)
    LS = crowd(sym)
    FU = funding(sym)
    ts = sorted(K)
    import bisect
    lst = [a for a, _ in LS]
    ev = {g: [] for g in ("F10C", "F10", "CTRL", "ALL")}
    last = {g: -10**9 for g in ev}
    base = {24: [], 72: []}
    crowd_cov = 0
    for i in range(max(LOOK, 180), len(ts) - 18):
        t = ts[i]
        if (ts[i] - ts[i - LOOK]) != LOOK * H4 or ts[i + 18] - t != 18 * H4:
            continue
        close_ms = t + H4
        d = datetime.fromtimestamp(close_ms / 1000, timezone.utc).date()
        if d < E0 or d > END:
            continue
        c = K[t][2]
        down = c < sum(K[ts[k]][2] for k in range(i - 179, i + 1)) / 180
        r24 = -(K[ts[i + 6]][2] / c - 1) * 100 - COST
        r72 = -(K[ts[i + 18]][2] / c - 1) * 100 - COST
        if down:
            base[24].append(r24)
            base[72].append(r72)
        if c >= min(K[ts[k]][1] for k in range(i - LOOK, i)):
            continue
        fg = FG.get(d)
        j = bisect.bisect_right(lst, close_ms) - 1
        ls = LS[j][1] if j >= 0 and close_ms - LS[j][0] <= 3600 * 1000 else None
        crowd_cov += ls is not None
        adv = (max(K[ts[k]][0] for k in range(i + 1, i + 19)) / c - 1) * 100
        row = {"t": datetime.fromtimestamp(close_ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M"), "px": c, "fg": fg,
               "ls": ls, "r24": round(r24, 3), "r72": round(r72, 3), "adv72": round(adv, 2), "half": "A" if d < SPLIT else "B",
               "fund": FU.get(d), "down": down}
        grp = ["ALL"]
        if fg is not None and fg <= 10:
            grp.append("F10")
            if ls is not None and ls >= 3.0:
                grp.append("F10C")
        if fg is not None and fg > 20:
            grp.append("CTRL")
        for g in grp:
            if i - last[g] >= LOCK:
                ev[g].append(row)
                last[g] = i
    return ev, {h: mean(v) for h, v in base.items()}, crowd_cov


def summ(rows, h, b):
    x = [r[f"r{h}"] for r in rows]
    A = [r[f"r{h}"] for r in rows if r["half"] == "A"]
    B = [r[f"r{h}"] for r in rows if r["half"] == "B"]
    t, p = tstat(x)
    return {"n": len(x), "nA": len(A), "nB": len(B), "mean": mean(x), "A": mean(A), "B": mean(B), "t": t,
            "p4": None if p is None else round(min(1, p * NTESTS), 4), "win": mean([100.0 * (v > 0) for v in x]),
            "edge": None if not x or b is None else round(mean(x) - b, 3), "adv72": mean([r["adv72"] for r in rows]),
            "fund": mean([r["fund"] * 100 for r in rows if r["fund"] is not None])}


def main(md, js):
    FG = fng()
    res = {}
    for sym in ("BTCUSDT", "ETHUSDT"):
        ev, base, cov = study(sym, FG)
        res[sym] = {"base": base, "crowd_cov": cov,
                    "groups": {g: {h: summ(v, h, base[h]) for h in (24, 72)} for g, v in ev.items()},
                    "welch_F10_CTRL": {h: welch([r[f"r{h}"] for r in ev["F10"]], [r[f"r{h}"] for r in ev["CTRL"]]) for h in (24, 72)},
                    "events_F10": ev["F10"]}
    verdict = []
    for g in ("F10C", "F10"):
        for h in (24, 72):
            s = res["BTCUSDT"]["groups"][g][h]
            e = res["ETHUSDT"]["groups"][g][h]
            ok = (s["n"] >= 30 and (s["A"] or 0) > 0 and (s["B"] or 0) > 0 and s["p4"] is not None and s["p4"] < 0.05
                  and (e["mean"] or 0) > 0)
            verdict.append({"g": g, "h": h, "pass": ok})
    res["verdict"] = verdict
    json.dump(res, open(js, "w"), ensure_ascii=False, indent=1, default=str)
    L = [f"# 395 шорт после 7-дневного минимума при страхе ≤ 10 — данные {E0}..{END}", "",
         f"Прошло: {sum(v['pass'] for v in verdict)} из 4", ""]
    for sym in ("BTCUSDT", "ETHUSDT"):
        r = res[sym]
        L.append(f"## {sym} · база шорта в DOWN: 24ч {r['base'][24]} %, 72ч {r['base'][72]} % · crowd на пробоях {r['crowd_cov']}")
        L.append("| группа | ч | n | A/B n | нетто % | A | B | t | p·4 | в плюсе % | край к базе | худший рост 72ч % | фандинг 8ч % |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for g in ("F10C", "F10", "CTRL", "ALL"):
            for h in (24, 72):
                s = r["groups"][g][h]
                L.append(f"| {g} | {h} | {s['n']} | {s['nA']}/{s['nB']} | {s['mean']} | {s['A']} | {s['B']} | {s['t']} | {s['p4']} | "
                         f"{s['win']} | {s['edge']} | {s['adv72']} | {s['fund']} |")
        L.append(f"Welch F10 − CTRL: 24ч {r['welch_F10_CTRL'][24]}, 72ч {r['welch_F10_CTRL'][72]}")
        L.append("F10 события: " + "; ".join(f"{e['t']} fg {e['fg']:.0f} ls {e['ls']} 72ч {e['r72']}" for e in r["events_F10"]))
        L.append("")
    open(md, "w").write("\n".join(L))
    for k, part in enumerate([("\n".join(L))[i:i + 3000] for i in range(0, len("\n".join(L)), 3000)][:10]):
        print(f"::notice title=fear395 {k + 1}::" + part.replace("%", "%25").replace("\n", "%0A"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
