"""«Направление рынка» daily study 01.01.2027 (backlog 452) — after a drop, market buyers come back for one 4h bar: bounce or nothing?

Question (the analyst's own reason on 01.01.2027 07:35 UTC): BTC −3.2 % in 24 h (51 335 → 48 812), then on the first morning of the year
the 4h taker-buy share flipped 46.5 % → 55.7 %, $0.62 M of shorts were liquidated on OKX, OI +0.95 %. The analyst moved 24 h «short 51» →
«neutral 50» on it. Does «market buyers return after a drop» predict the next 24 / 72 h better than «after a drop» alone?

RULES — fixed in this file BEFORE the first run (01.01.2027 07:40 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines, BTCUSDT / ETHUSDT / SOLUSDT, the last 24 full months; 4h bars built on UTC 00/04/08/…
            from four complete hours; taker share = Σ taker-buy base volume / Σ volume (kline col 9 / col 5)
  drop    : at a 4h close t: close(t) / close(t − 24 h) − 1 ≤ −2.5 %
  flip    : taker share of bar t ≥ 0.55 AND of bar t−1 ≤ 0.48; event = drop AND flip; lockout 24 h per coin
  trade   : long from close(t); horizons 24 h and 72 h; costs 0.10 % round trip (funding ignored)
  base    : mean long return over EVERY 4h close of the same coin with «drop» true (the question is what the flip adds to the drop)
  regime  : DOWN = close(t) below the mean of the previous 180 4h closes (≈ 30 days); ALL = no filter
  tests   : pooled BTC+ETH+SOL, 2 regimes × 2 horizons = 4, TWO-sided t on (net − base), Bonferroni ×4.
            PASS: n ≥ 30, p2·4 < 0.05, the edge of the same sign in both halves (split at the middle time) AND for BTC alone.
  also (description, not a test): the drop alone vs every bar; a weaker flip (≥ 0.53 after ≤ 0.49); the mirror (rise ≥ +2.5 % and
            taker share ≤ 0.45 after ≥ 0.52 → short).

Public files only, no keys, no trading. A pass goes to the DEMO desk only.
usage: python scripts/research/taker_flip452.py OUT.md OUT.json
"""
import datetime as dt
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fetch_alt100 as FA  # noqa: E402

H4 = 4 * 3600
COST, NT, LOCK, DROP, WIN = 0.10, 4, 24 * 3600, -2.5, 180
COINS = ("BTC", "ETH", "SOL")


def months(n=24):
    d = dt.date.today().replace(day=1)
    out = []
    for _ in range(n):
        d = (d - dt.timedelta(days=1)).replace(day=1)
        out.append(d.strftime("%Y-%m"))
    return sorted(out)


def bars4(coin):
    sym = f"{coin}USDT"
    hrs = {}

    def one(mo):
        s, b = FA.http(f"{FA.VISION}/monthly/klines/{sym}/1h/{sym}-1h-{mo}.zip", binary=True)
        return FA.read_zip_csv(b) if s == 200 else []
    with ThreadPoolExecutor(6) as ex:
        for rows in ex.map(one, months()):
            for x in rows:
                try:
                    t = int(x[0])
                    t = t // 1000 if t > 10 ** 14 else t
                    t //= 1000
                    hrs[t] = (float(x[1]), float(x[4]), float(x[5]), float(x[9]))
                except (ValueError, IndexError):
                    pass
    out = []
    for b0 in sorted({t - t % H4 for t in hrs}):
        hs = [hrs.get(b0 + k * 3600) for k in range(4)]
        if any(h is None for h in hs):
            continue
        v = sum(h[2] for h in hs)
        out.append((b0 + H4, hs[3][1], (sum(h[3] for h in hs) / v) if v > 0 else None))  # (close time, close, taker share)
    return out


def tstat(x):
    n = len(x)
    if n < 3:
        return None, None
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-9
    t = m / (sd / math.sqrt(n))
    p1 = 0.5 * math.erfc(t / math.sqrt(2))
    return round(t, 2), min(1.0, 2 * min(p1, 1 - p1))


def mean(v):
    v = [a for a in v if a is not None]
    return round(sum(v) / len(v), 3) if v else None


def study(rows):
    idx = {r[0]: i for i, r in enumerate(rows)}
    n = len(rows)

    def back(i, h):
        j = idx.get(rows[i][0] - h * 3600)
        return None if j is None else (rows[i][1] / rows[j][1] - 1) * 100

    def fwd(i, h):
        j = idx.get(rows[i][0] + h * 3600)
        return None if j is None else (rows[j][1] / rows[i][1] - 1) * 100
    info = []
    cs = 0.0
    for i in range(n):
        down = (rows[i][1] < cs / WIN) if i >= WIN else None
        cs += rows[i][1]
        if i >= WIN:
            cs -= rows[i - WIN][1]
        info.append({"t": rows[i][0], "ch24": back(i, 24), "tb": rows[i][2], "tbp": rows[i - 1][2] if i and rows[i - 1][0] == rows[i][0] - H4 else None,
                     "down": down, "r24": fwd(i, 24), "r72": fwd(i, 72)})
    info = info[WIN:]

    def events(cond):
        ev, last = [], -10 ** 12
        for x in info:
            if x["ch24"] is None or x["tb"] is None or x["tbp"] is None or x["t"] - last < LOCK:
                continue
            if cond(x):
                ev.append(x)
                last = x["t"]
        return ev
    main = events(lambda x: x["ch24"] <= DROP and x["tb"] >= 0.55 and x["tbp"] <= 0.48)
    weak = events(lambda x: x["ch24"] <= DROP and x["tb"] >= 0.53 and x["tbp"] <= 0.49)
    mirror = events(lambda x: x["ch24"] >= -DROP and x["tb"] <= 0.45 and x["tbp"] >= 0.52)
    base = {}
    for R in ("ALL", "DOWN"):
        for h in (24, 72):
            k = f"r{h}"
            base[(R, h)] = mean([x[k] for x in info if x["ch24"] is not None and x["ch24"] <= DROP and (R == "ALL" or x["down"])]) or 0.0
            base[("ANY", R, h)] = mean([x[k] for x in info if (R == "ALL" or x["down"])]) or 0.0
    return {"events": main, "weak": weak, "mirror": mirror, "base": base}


def main(md, js):
    data = {c: bars4(c) for c in COINS}
    rng = {c: (dt.datetime.utcfromtimestamp(data[c][0][0]).date().isoformat(), dt.datetime.utcfromtimestamp(data[c][-1][0]).date().isoformat())
           for c in COINS if data[c]}
    res = {c: study(data[c]) for c in COINS if len(data[c]) > WIN + 10}
    t0 = min(data[c][WIN][0] for c in res)
    t1 = max(data[c][-1][0] for c in res)
    split = t0 + (t1 - t0) // 2
    tests = []
    for R in ("ALL", "DOWN"):
        for h in (24, 72):
            k = f"r{h}"
            ex, A, B, btc, raw = [], [], [], [], []
            for c, r in res.items():
                b = r["base"][(R, h)]
                for e in r["events"]:
                    if e[k] is None or (R == "DOWN" and not e["down"]):
                        continue
                    x = e[k] - b  # both legs are longs: costs cancel in the edge; net shown separately
                    ex.append(x)
                    raw.append(e[k] - COST)
                    (A if e["t"] < split else B).append(x)
                    if c == "BTC":
                        btc.append(x)
            t, p = tstat(ex)
            me = mean(ex)
            same = me is not None and all(v is not None and (v > 0) == (me > 0) for v in (mean(A), mean(B), mean(btc)))
            ok = len(ex) >= 30 and p is not None and p * NT < 0.05 and same
            tests.append({"regime": R, "h": h, "n": len(ex), "net_long": mean(raw), "edge": me, "t": t,
                          "p4": None if p is None else round(min(1, p * NT), 3), "half_A": mean(A), "half_B": mean(B),
                          "btc_n": len(btc), "btc_edge": mean(btc),
                          "win_long": round(100 * sum(1 for v in raw if v > 0) / len(raw)) if raw else None, "pass": ok})
    desc = {}
    for h in (24, 72):
        for R in ("ALL", "DOWN"):
            desc[f"после пролива (база) {R} {h} ч, лонг"] = {c: r["base"][(R, h)] for c, r in res.items()}
            desc[f"любой 4ч-бар {R} {h} ч, лонг"] = {c: r["base"][("ANY", R, h)] for c, r in res.items()}
        v = [e[f"r{h}"] - COST for r in res.values() for e in r["weak"] if e[f"r{h}"] is not None]
        desc[f"слабый разворот (≥ 0.53 после ≤ 0.49) {h} ч, лонг нетто"] = {"n": len(v), "mean": mean(v), "t": tstat(v)[0]}
        v = [-e[f"r{h}"] - COST for r in res.values() for e in r["mirror"] if e[f"r{h}"] is not None]
        desc[f"зеркало (рост ≥ +2.5 % и продажи по рынку) {h} ч, шорт нетто"] = {"n": len(v), "mean": mean(v), "t": tstat(v)[0]}
        v = [e[f"r{h}"] - COST for e in res.get("BTC", {"events": []})["events"] if e[f"r{h}"] is not None]
        desc[f"BTC сами события {h} ч, лонг нетто"] = {"n": len(v), "mean": mean(v), "t": tstat(v)[0]}
    nev = {c: len(r["events"]) for c, r in res.items()}
    out = {"study": "taker_flip452", "date": "2027-01-01", "range": rng, "events_per_coin": nev, "tests": tests, "desc": desc,
           "passed": sum(1 for x in tests if x["pass"])}
    os.makedirs(os.path.dirname(js) or ".", exist_ok=True)
    with open(js, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = ["# П. 452 — после пролива покупатели по рынку вернулись на один 4ч-бар: отскок или ничего (24 / 72 ч)", "",
             "Правила записаны в `scripts/research/taker_flip452.py` до прогона (01.01.2027 07:40 UTC). Данные — data.binance.vision 1h → 4h, "
             f"BTC/ETH/SOL, диапазон {rng}. Событие: 24 ч ≤ −2.5 %, доля покупок по рынку бара ≥ 55 % после ≤ 48 %. База — лонг после "
             "любого такого пролива (что добавляет разворот потока). Издержки 0.10 %, поправка ×4, n ≥ 30, знак края одинаков в обеих половинах и у BTC.", "",
             f"События: {nev}.", "",
             "| Режим | Срок | n | Лонг нетто, % | Край к базе, % | t | p·4 | Половина A | Половина B | BTC (n / край) | Лонг в плюсе | Прошло |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in tests:
        lines.append(f"| {x['regime']} | {x['h']} ч | {x['n']} | {x['net_long']} | {x['edge']} | {x['t']} | {x['p4']} | {x['half_A']} | "
                     f"{x['half_B']} | {x['btc_n']} / {x['btc_edge']} | {x['win_long']}% | {'да' if x['pass'] else 'нет'} |")
    lines += ["", "Описание (не тест):", ""] + [f"- {k}: {v}" for k, v in desc.items()]
    lines += ["", f"Итог: прошло {out['passed']} из 4. Прошедшее — только ДЕМО-стол."]
    with open(md, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("::notice title=taker_flip452::" + json.dumps({"passed": out["passed"], "tests": tests, "nev": nev}, ensure_ascii=False)[:3900])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
