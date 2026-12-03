"""«Взлом → шорт» per coin — calibration (owner 03.12.2026 17:15). DeFiLlama hacks ≥ $5M since 2024-12-01 plus the known exchange
incidents (hand list with UTC times) → the entities (cnq/agents/hack_entities.extract: the protocol token, the exchange token, the
chain's native and ecosystem tokens) → Binance spot 1h bars (data.binance.vision).
The DeFiLlama dates are DAYS (no time), so two clocks: (A) from 00:00 UTC of the day (no look-ahead); (B) the «detection» hour =
the day's worst abnormal 1h bar (coin − β·BTC) — biased (it peeks at the day), shown only to size the entry delay and the trail. The
exchange incidents have real times. Short P/L per entry delay {0,1,2,4 h}: 1h / 4h / 24h; a trailing take-profit {3,5,8 %} with a
stop {8,15 %} held ≤ 72 h; the squeeze rate (+5 % above the entry within 24 h). Costs 0.10 % a side + 0.05 % slippage (alts 0.10 %).
Usage: hack_cascade.py OUT.json"""
import io, json, math, os, statistics, sys, time, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
import datetime as dt

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cnq.agents import hack_entities as E

T0 = dt.datetime(2024, 12, 1, tzinfo=dt.timezone.utc)
H = 3_600_000
CEX = [  # (UTC time, text) — public post-mortems / first reports
    ("2025-01-23T05:00", "Phemex hot wallets drained on Ethereum Solana BSC"),
    ("2025-02-21T14:15", "Bybit hacked, $1.5B in ETH drained from a cold wallet"),
    ("2025-06-18T08:00", "Nobitex hacked, Tron and Ethereum hot wallets"),
    ("2025-07-16T09:00", "BigONE hot wallet exploit on Bitcoin Ethereum Tron Solana"),
    ("2025-07-19T07:00", "CoinDCX hacked, Solana and Ethereum"),
    ("2025-07-24T08:00", "WOO X hacked, user accounts drained"),
    ("2025-08-14T10:00", "BtcTurk hot wallets drained on Ethereum and Avalanche"),
    ("2025-11-27T02:00", "Upbit Solana hot wallet hacked"),
]


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def get(url, binary=False, timeout=60):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research"}), timeout=timeout) as r:
            b = r.read()
        return b if binary else json.loads(b.decode())
    except Exception:  # noqa: BLE001
        return None


_K = {}


def klines(sym, month):
    k = (sym, month)
    if k in _K:
        return _K[k]
    b = get(f"https://data.binance.vision/data/spot/monthly/klines/{sym}USDT/1h/{sym}USDT-1h-{month}.zip", binary=True)
    rows = []
    if b:
        z = zipfile.ZipFile(io.BytesIO(b))
        for ln in z.read(z.namelist()[0]).decode().splitlines():
            x = ln.split(",")
            if x and x[0].isdigit():
                t = int(x[0])
                t = t // 1000 if t > 10 ** 14 else t                      # 2025+ archives are in microseconds
                rows.append((t, float(x[1]), float(x[2]), float(x[3]), float(x[4])))
    _K[k] = rows
    return rows


def series(sym, t0):
    """1h bars from 2 days before t0 to 4 days after (two months fetched if needed)"""
    a = dt.datetime.fromtimestamp((t0 - 2 * 86_400_000) / 1000, dt.timezone.utc)
    b = dt.datetime.fromtimestamp((t0 + 4 * 86_400_000) / 1000, dt.timezone.utc)
    ms = sorted({a.strftime("%Y-%m"), b.strftime("%Y-%m")})
    rows = [r for m in ms for r in klines(sym, m)]
    return [r for r in rows if t0 - 2 * 86_400_000 <= r[0] <= t0 + 4 * 86_400_000]


def short_sim(rows, i, trail, stop, cost):
    """short at rows[i] open: trailing take-profit (trail % from the best low), a stop (stop % above), ≤ 72 bars → net %"""
    e = rows[i][1]
    best = e
    for r in rows[i:i + 72]:
        if r[2] >= e * (1 + stop):
            return -stop * 100 - cost
        best = min(best, r[3])
        if best < e and r[2] >= best * (1 + trail):
            return (e - best * (1 + trail)) / e * 100 - cost
    return (e - rows[min(i + 71, len(rows) - 1)][4]) / e * 100 - cost


def st(xs):
    xs = [x for x in xs if x == x]
    if len(xs) < 2:
        return {"n": len(xs)}
    m = sum(xs) / len(xs)
    sd = statistics.stdev(xs)
    return {"n": len(xs), "mean": round(m, 2), "median": round(statistics.median(xs), 2), "win": round(sum(1 for x in xs if x > 0) / len(xs), 2),
            "t": round(m / (sd / math.sqrt(len(xs))), 2) if sd else 0.0}


def main(outp):
    hacks = get("https://api.llama.fi/hacks") or []
    protos = E.protocols_index(get("https://api.llama.fi/protocols") or [])
    events = []
    for h in hacks:
        d = dt.datetime.fromtimestamp(int(h.get("date") or 0), dt.timezone.utc)
        if d < T0 or float(h.get("amount") or 0) < 5e6:
            continue
        ch = h.get("chain") or []
        ch = ch if isinstance(ch, list) else [ch]
        text = f"{h.get('name')} {h.get('technique') or ''} {h.get('classification') or ''}"
        ents = E.extract(text, protos, chain_hint=ch[:1], cex=h.get("targetType") == "CEX")
        events.append({"kind": "defi" if h.get("targetType") != "CEX" else "cex_llama", "t0": int(d.timestamp() * 1000), "timed": False,
                       "name": h.get("name"), "usd": float(h.get("amount") or 0), "ents": ents})
    for ts, text in CEX:
        t0 = int(dt.datetime.fromisoformat(ts).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
        events.append({"kind": "cex", "t0": t0, "timed": True, "name": text, "usd": None, "ents": E.extract(text, protos)})
    note("hack events", f"{len(events)} events ({sum(1 for e in events if e['kind'] == 'defi')} DeFi ≥ $5M, {sum(1 for e in events if e['kind'] == 'cex')} timed CEX); "
         f"entities per event median {statistics.median([len(e['ents']) for e in events]) if events else 0}")
    # prefetch
    need = {(c, e["t0"]) for e in events for c, _ in e["ents"][:6]} | {("BTC", e["t0"]) for e in events}
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(lambda x: series(*x), need))
    res = {"A": {}, "B": {}}
    rows_out = []
    for e in events:
        btc = series("BTC", e["t0"])
        bi = {r[0]: r for r in btc}
        for coin, role in e["ents"][:6]:
            rs = series(coin, e["t0"])
            if len(rs) < 100:
                continue
            idx = {r[0]: k for k, r in enumerate(rs)}
            day0 = e["t0"] // 86_400_000 * 86_400_000
            i0 = idx.get(e["t0"] // H * H if e["timed"] else day0)
            if i0 is None:
                continue
            cost = 0.2 + (0.1 if coin in ("BTC", "ETH") else 0.2)
            grp = role if role in ("protocol", "exchange") else "chain" if role in ("chain", "named", "security", "bridge") else "eco"
            # clock A: from the event hour (timed) / the day open (DeFi days)
            clocks = {"A": i0}
            if not e["timed"]:                                         # clock B: the day's worst abnormal hour (biased)
                ab = []
                for k in range(i0, min(i0 + 24, len(rs))):
                    b0, b1 = bi.get(rs[k][0]), bi.get(rs[k][0])
                    r = rs[k][4] / rs[k][1] - 1
                    br = (b1[4] / b0[1] - 1) if b0 else 0.0
                    ab.append((r - br, k))
                clocks["B"] = min(ab)[1] + 1 if ab else i0
            for ck, ib in clocks.items():
                for delay in (0, 1, 2, 4):
                    i = ib + delay
                    if i + 72 >= len(rs):
                        continue
                    ent = rs[i][1]
                    out = {f"r{hh}h": (ent - rs[i + hh - 1][4]) / ent * 100 - cost for hh in (1, 4, 24)}
                    out["squeeze24"] = max(r[2] for r in rs[i:i + 24]) >= ent * 1.05
                    for tr in (0.03, 0.05, 0.08):
                        for sp in (0.08, 0.15):
                            out[f"trail{int(tr * 100)}_stop{int(sp * 100)}"] = short_sim(rs, i, tr, sp, cost)
                    L = res[ck].setdefault(f"{grp}|d{delay}", [])
                    L.append(out)
                    rows_out.append({"event": e["name"], "kind": e["kind"], "coin": coin, "role": role, "clock": ck, "delay": delay, **out})
    summ = {}
    for ck, cells in res.items():
        for key, L in cells.items():
            s = {k: st([x[k] for x in L]) for k in L[0] if k != "squeeze24"}
            s["squeeze24"] = round(sum(1 for x in L if x["squeeze24"]) / len(L), 2)
            summ[f"{ck}|{key}"] = s
    lines = []
    for k, s in sorted(summ.items()):
        best = max(((n, v) for n, v in s.items() if n.startswith("trail") and isinstance(v, dict) and v.get("n", 0) >= 5), key=lambda x: x[1].get("mean", -99), default=None)
        lines.append(f"{k}: n{s['r24h'].get('n')} 1h {s['r1h'].get('mean')} 4h {s['r4h'].get('mean')} 24h {s['r24h'].get('mean')} (t {s['r24h'].get('t')}) "
                     f"squeeze {s['squeeze24']} best trail {best[0] if best else '-'} {best[1].get('mean') if best else ''} (t {best[1].get('t') if best else ''})")
    note("hack cascade — short P/L % after costs (A = day open / real time, B = worst abnormal hour, biased)", "\n".join(lines))
    cex = [r for r in rows_out if r["kind"] == "cex" and r["delay"] == 0]
    note("hack cascade — timed CEX incidents (delay 0)", "\n".join(f"{r['event'][:40]} {r['coin']}({r['role']}): 1h {r['r1h']:.2f} 4h {r['r4h']:.2f} 24h {r['r24h']:.2f} trail5/15 {r['trail5_stop15']:.2f} squeeze {r['squeeze24']}" for r in cex))
    json.dump({"summary": summ, "rows": rows_out, "events": events}, open(outp, "w"), default=str)


if __name__ == "__main__":
    main(sys.argv[1])
