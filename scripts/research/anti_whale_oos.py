"""«Против китов» check (coordinator 03.12.2026): the factory's two inverse specs (`whales|inverse|-|now|s8|tp1` 37 trades PF 3.2 and
`whales|inverse|-|now|s16|tp-` 36 trades PF 3.0, both since the factory's birth 22.11) — replayed on EVERY whale copy our desk made
(web/whales_live.json / whales_top.json «desk.closed» through the git history; the desk exists since 19.10.2026, so that is the limit of
the whale data). Rules fixed before the run:
  each copy → the opposite side at the copy's own entry and time; s8tp1: stop 8 %, target +8 %; s16: stop 16 %; otherwise out when the
  whale closed (the copy's own exit price and time). The path: OKX 1H candles (history-candles, public) of the coin; a bar touching both
  the stop and the target counts as the stop. Copies of coins without OKX candles are replayed on entry → exit only (flagged).
  Costs: taker 0.05 % a side + slippage 0.05 % a side = 0.2 % a round trip. Sizing: 0.5 % of a $10k equity at risk per trade
  ($50 at the stop) → the $ result = 50 × return / stop.
  Splits: before / after 22.11 (the out-of-sample part is BEFORE the factory saw anything), the BTC regime at entry (crash: BTC 7-day ≤
  −10 % or 24 h ≤ −5 %; up: 7-day ≥ +5 %; chop otherwise), the trades open on 03.12 (the crash), PF without the best 1 / 2 trades, by whale.
Usage: anti_whale_oos.py OUT.json   (needs a full-history checkout)"""
import json, subprocess, sys, time, urllib.request
import datetime as dt

H = 3_600_000
BIRTH = int(dt.datetime(2026, 11, 22, 16, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
D03 = int(dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc).timestamp() * 1000)
COST = 0.2
RISK_USD = 50.0
VARS = {"s8tp1": (8.0, 8.0), "s16": (16.0, None)}


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def copies():
    seen = {}
    for f, step in (("web/whales_live.json", 20), ("web/whales_top.json", 40)):
        hs = subprocess.run(["git", "log", "--format=%H", "--", f], capture_output=True, text=True).stdout.split()
        for h in hs[::step] + hs[-3:]:
            try:
                d = json.loads(subprocess.run(["git", "show", f"{h}:{f}"], capture_output=True, text=True).stdout)
            except ValueError:
                continue
            for c in (d.get("desk") or {}).get("closed") or []:
                if isinstance(c, dict) and c.get("opened_t") and c.get("closed_t") and c.get("entry") and c.get("exit"):
                    seen[(c.get("whale"), c.get("coin"), int(c["opened_t"]))] = c
    return sorted(seen.values(), key=lambda c: int(c["opened_t"]))


def get(url):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research"}), timeout=20) as r:
                return json.loads(r.read().decode())
        except Exception:  # noqa: BLE001
            time.sleep(1)
    return {}


CACHE = {}


def bars(coin, t0, t1):
    """OKX 1H bars [t, o, h, l, c] covering t0 … t1 (paged backwards from t1)"""
    out, after = {}, t1 + H
    for _ in range(30):
        d = get(f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar=1H&limit=100&after={after}").get("data") or []
        if not d:
            break
        for r in d:
            out[int(r[0])] = (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]))
        after = min(int(r[0]) for r in d)
        if after <= t0 - H:
            break
        time.sleep(0.12)
    return [out[k] for k in sorted(out) if t0 - H <= k <= t1]


def replay(c, stop, tgt):
    side = "SHORT" if str(c["side"]).upper() == "LONG" else "LONG"
    e, x = float(c["entry"]), float(c["exit"])
    sg = 1 if side == "LONG" else -1
    t0, t1 = int(c["opened_t"]), int(c["closed_t"])
    B = c.get("_bars")
    if B:
        for b in B:
            if b[0] + H <= t0:
                continue
            lo, hi = b[3], b[2]
            adverse = (lo / e - 1) * 100 * sg if sg > 0 else (hi / e - 1) * 100 * sg
            fav = (hi / e - 1) * 100 * sg if sg > 0 else (lo / e - 1) * 100 * sg
            if adverse <= -stop:
                return -stop - COST, "стоп"
            if tgt and fav >= tgt:
                return tgt - COST, "цель"
    r = (x / e - 1) * 100 * sg
    return max(r, -stop) - COST, "кит вышел"


def stats(rs):
    if not rs:
        return {"n": 0}
    g = sum(r for r in rs if r > 0)
    l_ = -sum(r for r in rs if r < 0)
    eq = pk = dd = 0.0
    for r in rs:
        eq += r
        pk = max(pk, eq)
        dd = min(dd, eq - pk)
    return {"n": len(rs), "win": round(sum(1 for r in rs if r > 0) / len(rs), 2), "pf": round(g / l_, 2) if l_ else None,
            "sum_usd": round(sum(rs), 1), "mean_usd": round(sum(rs) / len(rs), 2), "max_dd_usd": round(dd, 1)}


def main(outp):
    C = copies()
    btc = bars("BTC", int(C[0]["opened_t"]) - 8 * 24 * H, int(time.time() * 1000)) if C else []
    bmap = {b[0]: b[4] for b in btc}

    def regime(t):
        k = t - t % H
        now, d1, d7 = bmap.get(k - H), bmap.get(k - 25 * H), bmap.get(k - 169 * H)
        if not (now and d1 and d7):
            return "?"
        if now / d7 - 1 <= -0.10 or now / d1 - 1 <= -0.05:
            return "обвал"
        return "рост" if now / d7 - 1 >= 0.05 else ("падение" if now / d7 - 1 <= -0.05 else "боковик")
    miss = 0
    for c in C:
        b = bars(str(c["coin"]).upper(), int(c["opened_t"]), int(c["closed_t"]))
        c["_bars"] = b
        miss += not b
    res = {}
    for v, (stop, tgt) in VARS.items():
        rows = []
        for c in C:
            r, why = replay(c, stop, tgt)
            rows.append({"t": int(c["opened_t"]), "ct": int(c["closed_t"]), "coin": c["coin"], "whale": c.get("whale"), "inv_side": "SHORT" if str(c["side"]).upper() == "LONG" else "LONG",
                         "pct": round(r, 3), "usd": round(RISK_USD * r / stop, 2), "why": why, "regime": regime(int(c["opened_t"])), "path": bool(c["_bars"])})
        U = [r["usd"] for r in rows]
        top = sorted(U, reverse=True)
        by_reg = {}
        for r in rows:
            by_reg.setdefault(r["regime"], []).append(r["usd"])
        by_wh = {}
        for r in rows:
            by_wh.setdefault(r["whale"], []).append(r["usd"])
        crash = [r["usd"] for r in rows if r["ct"] >= D03 and r["t"] < D03 + 24 * H]
        res[v] = {"all": stats(U), "oos_before_22_11": stats([r["usd"] for r in rows if r["t"] < BIRTH]),
                  "after_22_11": stats([r["usd"] for r in rows if r["t"] >= BIRTH]),
                  "without_03_12": stats([r["usd"] for r in rows if not (r["ct"] >= D03 and r["t"] < D03 + 24 * H)]),
                  "open_on_03_12": stats(crash), "regime": {k: stats(x) for k, x in by_reg.items()},
                  "minus_top1": stats(sorted(U)[:-1]), "minus_top2": stats(sorted(U)[:-2]),
                  "top2_share": round(sum(top[:2]) / sum(x for x in U if x > 0), 2) if any(x > 0 for x in U) else None,
                  "whales": {k: stats(x) for k, x in sorted(by_wh.items(), key=lambda kv: -sum(kv[1]))[:8]},
                  "whales_worst": {k: stats(x) for k, x in sorted(by_wh.items(), key=lambda kv: sum(kv[1]))[:4]},
                  "long_vs_short": {s: stats([r["usd"] for r in rows if r["inv_side"] == s]) for s in ("LONG", "SHORT")}, "rows": rows}
    first = dt.datetime.fromtimestamp(int(C[0]["opened_t"]) / 1000, dt.timezone.utc).strftime("%d.%m") if C else "—"
    note("anti-whale — data", f"{len(C)} whale copies since {first}; no OKX candles for {miss} (entry → exit only)")
    for v, r in res.items():
        note(f"anti-whale {v}", "\n".join(f"{k}: {json.dumps(r[k], ensure_ascii=False)}" for k in
                                         ("all", "oos_before_22_11", "after_22_11", "without_03_12", "open_on_03_12", "minus_top1", "minus_top2", "top2_share",
                                          "regime", "long_vs_short")))
        note(f"anti-whale {v} — by whale", json.dumps({"best": r["whales"], "worst": r["whales_worst"]}, ensure_ascii=False))
    json.dump(res, open(outp, "w"), ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
