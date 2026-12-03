"""Whale crash-day scorecard (owner 03.12.2026 20:32: «смотреть, как они ловят эти волны… кто качественно споймал темп»).
For every whale the study tracks (web/whales_top.json top / bench / following + web/whales20.json; hedgers excluded): their fills since
03.12 00:00 UTC and over 72 h — Hyperliquid userFillsByTime (public), OKX lead-trader public sub-position history, Binance lead
portfolio history (public «friendly» endpoints, may be geo-blocked) — then: did they SHORT the dump (an entry 03:30–12:00 UTC), LONG the
50.8k bounce (11:00–16:00 UTC), flip SHORT on the 55k pullback (16:00 UTC →), the minutes from the BTC turn to their entry, the realized
P/L today and over 72 h, and their open positions now. Usage: whale_crashday.py OUT.json"""
import json, sys, time, urllib.request
import datetime as dt

T0 = int(dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc).timestamp() * 1000)
H = 3_600_000
TURNS = {"top": T0 + 4 * H, "bottom": T0 + 12 * H, "bounce_top": T0 + 16 * H + 30 * 60_000}     # BTC: 59.4k → 50.8k → 55.0k
UA = {"User-Agent": "Mozilla/5.0 (cnq-research)", "Content-Type": "application/json"}


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def req(url, body=None, timeout=25):
    try:
        data = json.dumps(body).encode() if body is not None else None
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=UA), timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception as e:  # noqa: BLE001
        return {"_err": f"{type(e).__name__} {getattr(e, 'code', '')}"}


def whales():
    out = {}
    try:
        t = json.load(open("web/whales_top.json", encoding="utf-8"))
        for x in (t.get("top") or []) + (t.get("bench") or []) + (t.get("following") or []):
            if x.get("addr") and not str(x["addr"]).startswith("ivan"):
                out[x["addr"]] = {"addr": x["addr"], "name": x.get("short") or x.get("name"), "src": x.get("src"),
                                  "hedger": bool(x.get("hedge") or "хедж" in json.dumps(x.get("excluded_ru") or "", ensure_ascii=False)),
                                  "positions": x.get("positions") or [], "pnl_60d": x.get("pnl_60d")}
    except (OSError, ValueError):
        pass
    try:
        w = json.load(open("web/whales20.json", encoding="utf-8"))
        for x in w.get("following") or []:
            out.setdefault(x["addr"], {"addr": x["addr"], "name": x.get("short") or x.get("name"), "src": x.get("src"), "hedger": False,
                                       "positions": [], "pnl_60d": x.get("pnl_60d")})
    except (OSError, ValueError):
        pass
    try:
        hf = json.load(open("config/hedge_flags.json", encoding="utf-8"))
        flagged = set(hf.get("hedgers") or hf.get("flags") or []) if isinstance(hf, dict) else set()
        for a in out:
            if a in flagged:
                out[a]["hedger"] = True
    except (OSError, ValueError):
        pass
    return list(out.values())


def hl_fills(addr, since):
    d = req("https://api.hyperliquid.xyz/info", {"type": "userFillsByTime", "user": addr, "startTime": since, "aggregateByTime": True})
    if isinstance(d, dict):
        return None, d.get("_err")
    out = []
    for f in d:
        side = "LONG" if f.get("dir", "").endswith("Long") else "SHORT" if f.get("dir", "").endswith("Short") else ("LONG" if f.get("side") == "B" else "SHORT")
        out.append({"t": int(f["time"]), "coin": f.get("coin"), "open": str(f.get("dir", "")).startswith("Open"), "side": side,
                    "px": float(f["px"]), "pnl": float(f.get("closedPnl") or 0)})
    return out, None


def hl_positions(addr):
    d = req("https://api.hyperliquid.xyz/info", {"type": "clearinghouseState", "user": addr})
    if not isinstance(d, dict) or d.get("_err"):
        return []
    out = []
    for p in d.get("assetPositions") or []:
        q = p.get("position") or {}
        sz = float(q.get("szi") or 0)
        if sz:
            out.append({"coin": q.get("coin"), "side": "LONG" if sz > 0 else "SHORT", "entry": float(q.get("entryPx") or 0),
                        "upnl": float(q.get("unrealizedPnl") or 0), "notional": abs(float(q.get("positionValue") or 0))})
    return out


def okx_fills(code, since):
    out = []
    d = req(f"https://www.okx.com/api/v5/copytrading/public-subpositions-history?instType=SWAP&uniqueCode={code}&limit=100")
    if isinstance(d, dict) and d.get("_err"):
        return None, d["_err"]
    for x in (d or {}).get("data") or []:
        ot, ct = int(x.get("openTime") or 0), int(x.get("closeTime") or 0)
        if ct >= since or ot >= since:
            out.append({"t": ot, "coin": str(x.get("instId", "")).split("-")[0], "open": True, "side": "LONG" if x.get("posSide") == "long" else "SHORT",
                        "px": float(x.get("openAvgPx") or 0), "pnl": 0.0, "close_t": ct, "close_pnl": float(x.get("pnl") or 0)})
    return out, None


def okx_positions(code):
    d = req(f"https://www.okx.com/api/v5/copytrading/public-current-subpositions?instType=SWAP&uniqueCode={code}&limit=100")
    out = []
    for x in (d or {}).get("data") or [] if isinstance(d, dict) else []:
        out.append({"coin": str(x.get("instId", "")).split("-")[0], "side": "LONG" if x.get("posSide") == "long" else "SHORT",
                    "entry": float(x.get("openAvgPx") or 0), "upnl": float(x.get("upl") or 0), "t": int(x.get("openTime") or 0)})
    return out


def bn_fills(pid, since):
    d = req("https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/position-history",
            {"portfolioId": pid, "pageNumber": 1, "pageSize": 50, "sort": "OPENING"})
    if isinstance(d, dict) and d.get("_err"):
        return None, d["_err"]
    out = []
    for x in ((d or {}).get("data") or {}).get("list") or []:
        ot, ct = int(x.get("opened") or 0), int(x.get("closed") or 0)
        if ct >= since or ot >= since:
            out.append({"t": ot, "coin": str(x.get("symbol", "")).replace("USDT", ""), "open": True, "side": str(x.get("side") or "").upper(),
                        "px": float(x.get("avgCost") or 0), "pnl": 0.0, "close_t": ct, "close_pnl": float(x.get("closingPnl") or 0)})
    return out, None


def bn_positions(pid):
    d = req(f"https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade/lead-data/positions?portfolioId={pid}")
    out = []
    for x in (d or {}).get("data") or [] if isinstance(d, dict) else []:
        amt = float(x.get("positionAmount") or 0)
        if amt:
            out.append({"coin": str(x.get("symbol", "")).replace("USDT", ""), "side": "LONG" if amt > 0 else "SHORT",
                        "entry": float(x.get("entryPrice") or 0), "upnl": float(x.get("unrealizedProfit") or 0)})
    return out


def legs(fills):
    """the crash-day legs from the opening fills today"""
    o = [f for f in fills if f.get("open") and f["t"] >= T0]
    dump = [f for f in o if f["side"] == "SHORT" and TURNS["top"] - 30 * 60_000 <= f["t"] <= TURNS["bottom"]]
    bounce = [f for f in o if f["side"] == "LONG" and TURNS["bottom"] - H <= f["t"] <= TURNS["bounce_top"]]
    flip = [f for f in o if f["side"] == "SHORT" and f["t"] >= TURNS["bounce_top"] - 30 * 60_000]
    first = lambda xs, ref: round((min(x["t"] for x in xs) - ref) / 60_000) if xs else None      # noqa: E731
    return {"short_dump": bool(dump), "dump_min": first(dump, TURNS["top"]), "long_bounce": bool(bounce), "bounce_min": first(bounce, TURNS["bottom"]),
            "flip_short": bool(flip), "flip_min": first(flip, TURNS["bounce_top"]), "opens_today": len(o),
            "coins": sorted({f["coin"] for f in o})[:8]}


def main(outp):
    W = whales()
    now = int(time.time() * 1000)
    rows = []
    for w in W:
        a, src = w["addr"], w["src"]
        if src == "hl":
            f72, err = hl_fills(a, now - 72 * H)
            pos = hl_positions(a)
        elif src == "okx":
            f72, err = okx_fills(a.split(":", 1)[1], now - 72 * H)
            pos = okx_positions(a.split(":", 1)[1])
        elif src == "bn":
            f72, err = bn_fills(a.split(":", 1)[1], now - 72 * H)
            pos = bn_positions(a.split(":", 1)[1])
        else:
            continue
        time.sleep(0.3)
        if f72 is None:
            rows.append({**w, "err": err})
            continue
        def pnl(xs, since):
            return round(sum((x.get("pnl") or 0) for x in xs if x["t"] >= since) + sum((x.get("close_pnl") or 0) for x in xs if (x.get("close_t") or 0) >= since), 2)
        upnl = round(sum(p.get("upnl") or 0 for p in pos), 2)
        L = legs(f72)
        rows.append({**w, "positions": pos or w.get("positions"), "pnl_today": pnl(f72, T0), "pnl_72h": pnl(f72, now - 72 * H), "upnl_now": upnl, **L,
                     "waves": int(L["short_dump"]) + int(L["long_bounce"]) + int(L["flip_short"])})
    ok = [r for r in rows if "err" not in r]
    good = [r for r in ok if not r.get("hedger") and (r["pnl_today"] + r["upnl_now"]) > 0 and r["pnl_72h"] > 0 and (r["short_dump"] or (r["long_bounce"] and r["flip_short"]) or r["waves"] >= 2)]
    good.sort(key=lambda r: -(r["pnl_today"] + r["upnl_now"]))
    note("crash-day whales — data", f"{len(W)} whales, data for {len(ok)}, errors: " + ", ".join(f"{r['src']}:{r['err']}" for r in rows if "err" in r)[:600])
    note("crash-day whales — caught the waves (today + uPnL > 0, 72h > 0, not hedgers)", "\n".join(
        f"{r['src']} {r['name']}: today {r['pnl_today']} + uPnL {r['upnl_now']} · 72h {r['pnl_72h']} · dump short {r['short_dump']} ({r['dump_min']} min) · bounce long {r['long_bounce']} ({r['bounce_min']} min) · flip {r['flip_short']} ({r['flip_min']} min) · open: "
        + "; ".join(f"{p['coin']} {p['side']} {p.get('entry')}" for p in (r.get('positions') or [])[:4]) for r in good[:12]) or "никто")
    note("crash-day whales — everyone (today, 72h, waves)", "\n".join(
        f"{r['src']} {r['name']}: {r['pnl_today']} / {r['pnl_72h']} / uPnL {r['upnl_now']} / waves {r['waves']} {'(хедж)' if r.get('hedger') else ''}"
        for r in sorted(ok, key=lambda r: -(r['pnl_today'] + r['upnl_now']))[:30]))
    json.dump({"asof": now, "rows": rows, "good": good}, open(outp, "w"), ensure_ascii=False, default=str)


if __name__ == "__main__":
    main(sys.argv[1])
