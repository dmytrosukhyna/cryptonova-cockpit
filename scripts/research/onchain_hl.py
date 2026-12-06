"""Ончейн-кошельки, step (a): Hyperliquid (owner 06.12 20:59: «самые успешные кошельки… отслеживать, есть ли стабильные, связи между
ними»). Research only — nothing here trades; no keys (Hyperliquid's info API and leaderboard are public).
PRE-REGISTERED method (written before the out-of-sample numbers are computed; the ledger rows are appended first):
  • universe — the public leaderboard, accounts ≥ $50k with all-time volume ≥ $5M, ordered by all-time VOLUME (not PnL, to keep the
    out-of-sample months out of the choice as far as the leaderboard allows; survivorship remains and is stated in the report),
    the first UNIVERSE of them;
  • in-sample = months 1–3 = [now − 180 d, now − 90 d), out-of-sample = months 4–6 = [now − 90 d, now);
  • in-sample filter: ≥ 30 closing trades, realised PnL (closedPnl − fees) > 0, ≥ 2 of 3 months positive, not a bot / market maker
    (≤ 100 fills a day, maker share ≤ 80 %, and the API's 10 000-fill cap not hit inside the 6 months); ranked by PnL / max drawdown;
  • the top TOP go to the ledger (source owner, family «ончейн-кошельки», template onchain_copy) and are copied on months 4–6:
    our position follows the wallet's position in a coin from the first time the wallet is flat in it, at the 1-minute open DELAY
    minutes after each fill (1 and 5 min), costs 0.045 % taker + 0.05 % slippage a side; funding ignored (stated);
  • statistic: the daily copy P/L as % of the wallet's peak copied notional, t over the 90 days at the 5-minute delay; Benjamini–
    Hochberg over the family; «прошла» also needs ≥ 2 of 3 out-of-sample months positive and the last month positive;
  • links: transfers between candidate wallets or to a shared counterparty (userNonFundingLedgerUpdates; the first funder), and
    same-coin same-side opens in the same minute (≥ 5 times) → clusters; a cluster is reported when all members are profitable OOS.
Outputs: docs/research/onchain_hl.md, data/research/onchain_hl.json, ledger rows. Usage: onchain_hl.py [UNIVERSE] [TOP]"""
import datetime as dt
import json
import math
import os
import statistics
import sys
import time
import urllib.request
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cnq.agents import research_loop as RL  # noqa: E402

HL, LB = "https://api.hyperliquid.xyz/info", "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
DAY, MIN = 86_400_000, 60_000
COST = 0.00045 + 0.0005
FAMILY = "ончейн-кошельки"
UA = {"User-Agent": "Mozilla/5.0 (cnq-research)", "Content-Type": "application/json"}


def http(url, body=None, timeout=60):
    for k in range(4):
        try:
            req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            if "429" in str(e):
                time.sleep(10)
            time.sleep(1 + 2 * k)
    return None


def hl(body):
    time.sleep(0.3)
    return http(HL, body)


def f(x):
    try:
        return float(x)
    except Exception:  # noqa: BLE001
        return 0.0


def perp(c):
    c = str(c or "")
    return c and not c.startswith("@") and "/" not in c and ":" not in c


def fills(a, t0, t1):
    out, t, capped = [], t0, False
    for _ in range(8):
        fl = hl({"type": "userFillsByTime", "user": a, "startTime": t, "endTime": t1, "aggregateByTime": True})
        if not isinstance(fl, list) or not fl:
            break
        out += fl
        if len(fl) < 2000:
            break
        t = int(fl[-1]["time"]) + 1
    if len(out) >= 10_000:
        capped = True
    return [x for x in out if isinstance(x, dict) and perp(x.get("coin"))], capped


def insample(fl, t0, t1):
    xs = sorted((x for x in fl if t0 <= int(x["time"]) < t1), key=lambda x: int(x["time"]))
    if not xs:
        return None
    pnl, peak, dd, cur = 0.0, 0.0, 0.0, 0.0
    months = [0.0, 0.0, 0.0]
    closes = wins = maker = 0
    for x in xs:
        p = f(x.get("closedPnl")) - f(x.get("fee"))
        cur += p
        peak = max(peak, cur)
        dd = max(dd, peak - cur)
        months[min(2, int((int(x["time"]) - t0) // (30 * DAY)))] += p
        if f(x.get("closedPnl")):
            closes += 1
            wins += f(x.get("closedPnl")) > 0
        maker += x.get("crossed") is False
    days = max(1.0, (t1 - t0) / DAY)
    return {"pnl": round(cur, 2), "max_dd": round(dd, 2), "months": [round(m, 2) for m in months], "months_pos": sum(m > 0 for m in months),
            "closes": closes, "win_pct": round(100 * wins / closes, 1) if closes else None, "fills_day": round(len(xs) / days, 1),
            "maker_pct": round(100 * maker / len(xs), 1), "score": round(cur / max(dd, 1.0), 3)}


CANDLES = {}


def px1m(coin, t):
    """the 1-minute OPEN at minute t (lazy 5000-minute chunks)"""
    k = (coin, t // (5000 * MIN))
    if k not in CANDLES:
        s = k[1] * 5000 * MIN
        d = hl({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1m", "startTime": s, "endTime": s + 5000 * MIN}}) or []
        CANDLES[k] = {int(r["t"]): f(r["o"]) for r in d if isinstance(r, dict)}
    m = CANDLES[k]
    tt = t // MIN * MIN
    for j in range(0, 10):
        if tt + j * MIN in m:
            return m[tt + j * MIN]
    return None


def copy(fl, t0, t1, delay):
    """our position follows the wallet's in each coin from its first flat; → daily P/L (USD at the wallet's scale), peak notional"""
    xs = sorted((x for x in fl if t0 <= int(x["time"]) < t1), key=lambda x: int(x["time"]))
    on, pos, last_px = set(), defaultdict(float), {}
    day_pnl = defaultdict(float)
    peak = 0.0
    for x in xs:
        c = x["coin"]
        sz = f(x["sz"]) * (1 if x.get("side") == "B" else -1)
        start = f(x.get("startPosition"))
        after = start + sz
        if c not in on:
            if abs(start) < 1e-12:
                on.add(c)
            else:
                continue
        tgt = after
        d = tgt - pos[c]
        if abs(d) < 1e-12:
            continue
        p = px1m(c, int(x["time"]) + delay * MIN) or f(x["px"])
        day = (int(x["time"]) - t0) // DAY
        if c in last_px and pos[c]:
            day_pnl[day] += pos[c] * (p - last_px[c])
        day_pnl[day] -= abs(d) * p * COST
        pos[c] = tgt
        last_px[c] = p
        peak = max(peak, sum(abs(pos[k]) * last_px.get(k, 0) for k in pos))
    for c, q in pos.items():                       # open at the end: marked at the last 1m open before t1
        if q and c in last_px:
            p = px1m(c, t1 - 2 * MIN) or last_px[c]
            day_pnl[(t1 - t0) // DAY - 1] += q * (p - last_px[c])
    n_days = int((t1 - t0) // DAY)
    series = [day_pnl.get(d, 0.0) for d in range(n_days)]
    return series, peak


def stat(series, peak):
    if not peak or len(series) < 10:
        return None
    r = [100 * x / peak for x in series]
    m, sd = statistics.mean(r), statistics.stdev(r)
    months = [round(sum(r[i * 30:(i + 1) * 30]), 2) for i in range(3)]
    return {"avg_day_pct": round(m, 4), "t": round(m / (sd / math.sqrt(len(r))), 2) if sd else 0.0, "sum_pct": round(sum(r), 2), "months_pct": months,
            "months_pos": sum(x > 0 for x in months), "peak_usd": round(peak, 0)}


def links(addrs):
    """transfers between the wallets / shared counterparties / first funder"""
    cp = {}
    for a in addrs:
        upd = hl({"type": "userNonFundingLedgerUpdates", "user": a, "startTime": 0}) or []
        s, first = set(), None
        for u in sorted((u for u in upd if isinstance(u, dict)), key=lambda u: int(u.get("time") or 0)):
            d = u.get("delta") or {}
            src, dst = str(d.get("user") or "").lower(), str(d.get("destination") or "").lower()
            other = dst if src == a else src if dst == a else ""
            if other and other.startswith("0x") and other != a:
                s.add(other)
                if first is None and dst == a:
                    first = other
        cp[a] = {"counterparties": s, "first_funder": first}
    return cp


def cotrades(F, addrs):
    opens = defaultdict(set)                       # (coin, side, minute) → wallets
    for a in addrs:
        for x in F[a]:
            if str(x.get("dir", "")).startswith("Open"):
                opens[(x["coin"], x.get("side"), int(x["time"]) // MIN)].add(a)
    pair = defaultdict(int)
    for ws in opens.values():
        ws = sorted(ws)
        for i in range(len(ws)):
            for j in range(i + 1, len(ws)):
                pair[(ws[i], ws[j])] += 1
    return {k: v for k, v in pair.items() if v >= 5}


def main(universe=600, top=50):
    now = int(time.time() * 1000) // MIN * MIN
    t_is0, t_oos, t_end = now - 180 * DAY, now - 90 * DAY, now
    lb = http(LB, None, 180) or {}
    rows = []
    for x in lb.get("leaderboardRows") or []:
        m = {k: v for k, v in (x.get("windowPerformances") or [])}
        av, vlm = f(x.get("accountValue")), f((m.get("allTime") or {}).get("vlm"))
        if av >= 5e4 and vlm >= 5e6:
            rows.append(((x.get("ethAddress") or "").lower(), av, vlm))
    rows.sort(key=lambda r: -r[2])
    uni = [a for a, _, _ in rows[:universe]]
    print(f"::notice title=onchain universe::leaderboard {len(lb.get('leaderboardRows') or [])} rows, eligible {len(rows)}, universe {len(uni)}", flush=True)
    F, IS, skip = {}, {}, defaultdict(int)
    for n, a in enumerate(uni):
        fl, capped = fills(a, t_is0, t_end)
        if capped:
            skip["10 000 сделок за 6 мес. (бот)"] += 1
            continue
        s = insample(fl, t_is0, t_oos)
        if not s:
            skip["нет сделок в мес. 1–3"] += 1
            continue
        why = ("< 30 закрытий" if s["closes"] < 30 else "PnL ≤ 0" if s["pnl"] <= 0 else "< 2 плюсовых мес." if s["months_pos"] < 2
               else "бот (> 100 сделок в день)" if s["fills_day"] > 100 else "маркет-мейкер (maker > 80 %)" if s["maker_pct"] > 80 else None)
        if why:
            skip[why] += 1
            continue
        F[a], IS[a] = fl, s
        if n % 50 == 0:
            print(f"progress {n}/{len(uni)} kept {len(IS)}", flush=True)
    ranked = sorted(IS, key=lambda a: -IS[a]["score"])[:top]
    day = dt.datetime.now(dt.timezone(dt.timedelta(hours=2))).strftime("%Y-%m-%d")
    tag = day.replace("-", "")
    # 1) pre-register (before any out-of-sample number is computed)
    have = {r["id"] for r in RL.load()}
    reg = []
    for k, a in enumerate(ranked, 1):
        rid = f"hl{tag}_{a[:10]}"
        if rid not in have:
            reg.append({"id": rid, "source": "owner", "family": FAMILY, "template": "onchain_copy", "date": day,
                        "params": {"chain": "hyperliquid", "addr": a, "delay_min": [1, 5], "cost_pct": COST * 100, "is_rank": k},
                        "title": f"копия кошелька Hyperliquid {a[:6]}…{a[-4:]} (место {k} по мес. 1–3) с задержкой 1–5 мин, издержки {COST * 100:.3f}% на сторону",
                        "verdict": "не проверено", "in_sample": IS[a], "unit": "% в день от пиковой копируемой позиции"})
    RL.append(reg)
    # 2) out-of-sample
    res = {}
    for a in ranked:
        s1 = stat(*copy(F[a], t_oos, t_end, 1))
        s5 = stat(*copy(F[a], t_oos, t_end, 5))
        own = insample(F[a], t_oos, t_end)
        res[a] = {"d1": s1, "d5": s5, "own_oos": own}
    rows_l = []
    for k, a in enumerate(ranked, 1):
        s5 = res[a]["d5"]
        if not s5:
            continue
        rows_l.append({"id": f"hl{tag}_{a[:10]}", "family": FAMILY, "t": s5["t"], "avg_r": s5["avg_day_pct"], "n": 90,
                       "windows": {"12m": {"avg_r": s5["avg_day_pct"]}, "holdout": {"avg_r": s5["months_pct"][2]}}, "oos": res[a], "tested": now})
    RL.append(rows_l)
    cur = list(RL.latest(RL.load()).values())
    passed = RL.bh_pass(cur)
    fin = []
    for r in rows_l:
        rr = RL.latest(RL.load())[r["id"]]
        v = RL.verdict(rr, passed)
        if v == "прошла" and (rr["oos"]["d5"]["months_pos"] < 2):
            v = "не прошла"
        fin.append({"id": r["id"], "verdict": v})
    RL.append(fin)
    vmap = {x["id"]: x["verdict"] for x in fin}
    # 3) links
    L = links(ranked)
    co = cotrades(F, ranked)
    parent = {a: a for a in ranked}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    why_link = defaultdict(list)
    for i, a in enumerate(ranked):
        for b in ranked[i + 1:]:
            ca, cb = L[a]["counterparties"], L[b]["counterparties"]
            w = []
            if b in ca or a in cb:
                w.append("переводы между собой")
            if ca & cb:
                w.append(f"общий контрагент ({len(ca & cb)})")
            if L[a]["first_funder"] and L[a]["first_funder"] == L[b]["first_funder"]:
                w.append("один первый отправитель")
            n_ = co.get((min(a, b), max(a, b)))
            if n_:
                w.append(f"сделки в одну минуту ×{n_}")
            if w:
                parent[find(a)] = find(b)
                why_link[(a, b)] = w
    cl = defaultdict(list)
    for a in ranked:
        cl[find(a)].append(a)
    clusters = [m for m in cl.values() if len(m) > 1]
    # 4) report
    fmt = lambda a: f"`{a[:6]}…{a[-4:]}`"  # noqa: E731
    md = [f"# Ончейн-кошельки · Hyperliquid · {day}", "",
          f"Метод зафиксирован до проверки (docstring scripts/research/onchain_hl.py; строки журнала записаны до вне-выборочных цифр). "
          f"Выборка: мес. 1–3 = {dt.datetime.utcfromtimestamp(t_is0 / 1000):%d.%m}–{dt.datetime.utcfromtimestamp(t_oos / 1000):%d.%m}, "
          f"проверка: мес. 4–6 = {dt.datetime.utcfromtimestamp(t_oos / 1000):%d.%m}–{dt.datetime.utcfromtimestamp(t_end / 1000):%d.%m.%Y}. "
          f"Вселенная: {len(uni)} кошельков лидерборда (≥ $50k, оборот ≥ $5M, по обороту). Прошли фильтр мес. 1–3: {len(IS)}; отсев: "
          + ", ".join(f"{k} — {v}" for k, v in sorted(skip.items(), key=lambda kv: -kv[1])) + ".",
          "", "Оговорки: лидерборд — это кошельки, которые живы сейчас (ошибка выжившего); фандинг не учтён; копия начинается с первого "
          "момента, когда кошелёк без позиции по монете.", "",
          "| # | Кошелёк | Мес. 1–3: PnL | макс. просадка | закрытий | плюс. мес. | Мес. 4–6 сам: PnL | Копия 1 мин: % / t | Копия 5 мин: % / t | по месяцам (5 мин), % | Вердикт |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, a in enumerate(ranked, 1):
        s, r = IS[a], res[a]
        d1, d5, own = r["d1"] or {}, r["d5"] or {}, r["own_oos"] or {}
        md.append(f"| {k} | {fmt(a)} | {s['pnl']:,.0f}$ | {s['max_dd']:,.0f}$ | {s['closes']} | {s['months_pos']}/3 | {own.get('pnl', 0):,.0f}$ | "
                  f"{d1.get('sum_pct', '—')} / {d1.get('t', '—')} | {d5.get('sum_pct', '—')} / {d5.get('t', '—')} | {d5.get('months_pct', '—')} | "
                  f"{vmap.get(f'hl{tag}_{a[:10]}', 'нет данных')} |".replace(",", " "))
    oos_pos = [a for a in ranked if (res[a]["d5"] or {}).get("sum_pct", 0) > 0]
    md += ["", f"Плюс на мес. 4–6 при копии с задержкой 5 мин: {len(oos_pos)} из {len(ranked)}. Стабильные (≥ 2 из 3 месяцев в плюсе): "
           f"{sum(1 for a in ranked if (res[a]['d5'] or {}).get('months_pos', 0) >= 2)}. Прошли BH по семейству «{FAMILY}»: "
           f"{sum(1 for v in vmap.values() if v == 'прошла')}.", "", "## Связи", ""]
    if clusters:
        for m in clusters:
            allp = all((res[a]["d5"] or {}).get("sum_pct", 0) > 0 for a in m)
            md.append(f"- {'**все в плюсе** · ' if allp else ''}" + ", ".join(fmt(a) for a in m) + " — "
                      + "; ".join(f"{fmt(a)}–{fmt(b)}: {', '.join(w)}" for (a, b), w in why_link.items() if a in m and b in m))
    else:
        md.append("Связанных групп среди топ-кошельков не найдено (переводы, общий контрагент, первый отправитель, сделки в одну минуту ≥ 5).")
    md += ["", f"Журнал петли: {RL.publish(RL.load())['line_ru']}"]
    os.makedirs("docs/research", exist_ok=True)
    with open("docs/research/onchain_hl.md", "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    os.makedirs("data/research", exist_ok=True)
    with open("data/research/onchain_hl.json", "w", encoding="utf-8") as fh:
        json.dump({"asof": now, "is": IS, "ranked": ranked, "oos": res, "verdicts": vmap, "clusters": clusters,
                   "links": {f"{a}|{b}": w for (a, b), w in why_link.items()}, "skip": skip}, fh, ensure_ascii=False)
    print("::notice title=onchain hl::" + " ".join(md[2:3])[:600], flush=True)
    for k, a in enumerate(ranked[:15], 1):
        print(f"::notice title=hl #{k} {a[:10]}::IS {json.dumps(IS[a])[:250]} OOS5 {json.dumps(res[a]['d5'])[:250]}", flush=True)


def probe_arkham():
    for url in ("https://api.arkhamintelligence.com/intelligence/address/0x28c6c06298d514db089934071355e5743bf21d60",
                "https://api.arkm.com/intelligence/address/0x28c6c06298d514db089934071355e5743bf21d60"):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                print(f"::notice title=arkham::{url.split('/')[2]} → HTTP {r.status} (без ключа отвечает)", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"::notice title=arkham::{url.split('/')[2]} → {type(e).__name__}: {str(e)[:80]}", flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["arkham"]:
        probe_arkham()
    else:
        main(*(int(x) for x in sys.argv[1:3]))
