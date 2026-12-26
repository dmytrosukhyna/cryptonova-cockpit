"""Researcher deep block 26.12.2026 (backlog 428) — is BTC weak in the 24 h BEFORE the monthly Deribit expiry?

Origin: a side observation of study 419 (24.12), found AFTER looking at the data: in 12.2024–11.2026 BTC fell in the 24 h before
the last-Friday 08:00 UTC expiry in 18 of 24 months (mean pre24 ≈ −1.6 %). A pattern found by looking is not evidence. So it is
tested ONLY on months that 419 never touched: 01.2020 – 11.2024 (59 months; SOL from 09.2020).

RULES — fixed in this file BEFORE the first run (26.12.2026 01:30 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M 1h klines, BTCUSDT / ETHUSDT / SOLUSDT, monthly archives 2020-01 … 2024-11 ONLY
  event   : last Friday of the month, T = close of the 1h bar opening 07:00 UTC (= 08:00 UTC)
  trade   : short from close(T−24h) to close(T); net = −pre24 − 0.10 % cost
  tests   : two, BOTH on BTC alone (the claim is about BTC), two-sided, Bonferroni ×2:
            T1 vs all hours      : net short − base(−r24 over every hour of BTC)          (one-sample t)
            T2 vs other Fridays  : pre24 on the last Friday − pre24 on every other Friday 08:00 UTC (Welch t; negative = claim)
            PASS (each): n ≥ 30, p2·2 < 0.05, the claimed sign (short better) AND the same sign in both halves (split at 06.2022)
  also (description, not a test): ETH and SOL the same numbers; pooled; share of negative pre24; the in-sample 419 window
            (12.2024–11.2026) repeated for reference; pre48 and the 08:00 → 16:00 UTC drift after T.
A pass goes to the DEMO desk only (a paper short, Thursday 08:00 → Friday 08:00 UTC before the last Friday). No keys, no trading.
usage: PYTHONPATH=scripts python scripts/research/expiry_pre428.py OUT.md OUT.json
"""
import datetime as dt
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fetch_alt100 as FA  # noqa: E402

H = 3600
COST, NT = 0.10, 2
COINS = ("BTC", "ETH", "SOL")
OOS = ("2020-01", "2024-11")
INS = ("2024-12", "2026-11")
SPLIT = int(dt.datetime(2022, 6, 1, tzinfo=dt.timezone.utc).timestamp())


def month_list(a, b):
    y, m = map(int, a.split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def hourly(coin, a, b):
    sym = f"{coin}USDT"
    out = {}

    def one(mo):
        s, body = FA.http(f"{FA.VISION}/monthly/klines/{sym}/1h/{sym}-1h-{mo}.zip", binary=True)
        return FA.read_zip_csv(body) if s == 200 else []
    with ThreadPoolExecutor(6) as ex:
        for rows in ex.map(one, month_list(a, b)):
            for x in rows:
                try:
                    t = int(x[0])
                    t = t // 1000 if t > 10 ** 14 else t
                    t //= 1000
                    out[t] = (t, float(x[1]), float(x[2]), float(x[3]), float(x[4]))
                except (ValueError, IndexError):
                    pass
    return [out[k] for k in sorted(out)]


def fridays(t0, t1):
    """every Friday 07:00 UTC bar in range → (ts, is_last_friday_of_month)"""
    out = []
    d = dt.datetime.utcfromtimestamp(t0).date()
    while d.weekday() != 4:
        d += dt.timedelta(days=1)
    while True:
        ts = int(dt.datetime(d.year, d.month, d.day, 7, tzinfo=dt.timezone.utc).timestamp())
        if ts > t1:
            break
        out.append((ts, (d + dt.timedelta(days=7)).month != d.month))
        d += dt.timedelta(days=7)
    return out


def tstat(x):
    n = len(x)
    if n < 3:
        return None, None
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-9
    t = m / (sd / math.sqrt(n))
    return round(t, 2), math.erfc(abs(t) / math.sqrt(2))


def welch(a, b):
    if len(a) < 3 or len(b) < 3:
        return None, None
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    t = (ma - mb) / (math.sqrt(va / len(a) + vb / len(b)) or 1e-9)
    return round(t, 2), math.erfc(abs(t) / math.sqrt(2))


def mean(v):
    v = [a for a in v if a is not None]
    return round(sum(v) / len(v), 3) if v else None


def study(rows):
    if not rows:
        return None
    idx = {r[0]: i for i, r in enumerate(rows)}

    def ret(i, h):
        j = idx.get(rows[i][0] + h * H)
        if j is None:
            return None
        return (rows[j][4] / rows[i][4] - 1) * 100 if h > 0 else (rows[i][4] / rows[j][4] - 1) * 100
    base = mean([ret(i, -24) for i in range(len(rows))])
    last, other = [], []
    for ts, is_last in fridays(rows[0][0] + 3 * 86400, rows[-1][0]):
        i = idx.get(ts)
        if i is None:
            continue
        e = {"t": ts, "pre24": ret(i, -24), "pre48": ret(i, -48), "post8": ret(i, 8)}
        if e["pre24"] is None:
            continue
        (last if is_last else other).append(e)
    return {"base_r24": base, "last": last, "other": other}


def block(res, coin):
    r = res.get(coin)
    if not r:
        return None
    L = [e["pre24"] for e in r["last"]]
    return {"n": len(L), "pre24_mean": mean(L), "neg_share": round(100 * sum(1 for x in L if x < 0) / max(1, len(L))),
            "short_net": mean([-x - COST for x in L]), "base_r24": r["base_r24"],
            "other_fri_n": len(r["other"]), "other_fri_pre24": mean([e["pre24"] for e in r["other"]]),
            "pre48_mean": mean([e["pre48"] for e in r["last"]]), "post8_mean": mean([e["post8"] for e in r["last"]])}


def main(md, js):
    oos = {c: study(hourly(c, *OOS)) for c in COINS}
    ins = {c: study(hourly(c, *INS)) for c in COINS}
    b = oos["BTC"]
    L = b["last"]
    x1 = [-e["pre24"] - COST - (-b["base_r24"]) for e in L]
    t1, p1 = tstat(x1)
    A1 = mean([v for e, v in zip(L, x1) if e["t"] < SPLIT])
    B1 = mean([v for e, v in zip(L, x1) if e["t"] >= SPLIT])
    m1 = mean(x1)
    pass1 = bool(len(x1) >= 30 and p1 is not None and p1 * NT < 0.05 and m1 > 0 and A1 > 0 and B1 > 0)
    lp = [e["pre24"] for e in L]
    op = [e["pre24"] for e in b["other"]]
    t2, p2 = welch(lp, op)
    m2 = None if mean(lp) is None or mean(op) is None else round(mean(lp) - mean(op), 3)

    def half(lst, early):
        return [e["pre24"] for e in lst if (e["t"] < SPLIT) == early]
    A2 = None if mean(half(L, True)) is None else round(mean(half(L, True)) - mean(half(b["other"], True)), 3)
    B2 = None if mean(half(L, False)) is None else round(mean(half(L, False)) - mean(half(b["other"], False)), 3)
    pass2 = bool(len(lp) >= 30 and p2 is not None and p2 * NT < 0.05 and m2 < 0 and A2 < 0 and B2 < 0)
    tests = [{"test": "T1 BTC шорт 24 ч до экспирации нетто − база всех часов", "n": len(x1), "edge": m1, "t": t1,
              "p2": None if p1 is None else round(min(1, p1 * NT), 3), "half_A": A1, "half_B": B1, "pass": pass1},
             {"test": "T2 BTC pre24 последней пятницы − прочих пятниц", "n": len(lp), "edge": m2, "t": t2,
              "p2": None if p2 is None else round(min(1, p2 * NT), 3), "half_A": A2, "half_B": B2, "pass": pass2}]
    desc = {"oos": {c: block(oos, c) for c in COINS}, "ins_419_window": {c: block(ins, c) for c in COINS},
            "pooled_oos_short_net": mean([-e["pre24"] - COST for c in COINS if oos.get(c) for e in oos[c]["last"]]),
            "btc_oos_events": [{"d": dt.datetime.utcfromtimestamp(e["t"]).date().isoformat(), "pre24": round(e["pre24"], 2)} for e in L]}
    out = {"study": "expiry_pre428", "date": "2026-12-26", "oos": OOS, "ins": INS, "tests": tests, "desc": desc,
           "passed": sum(1 for x in tests if x["pass"])}
    os.makedirs(os.path.dirname(js) or ".", exist_ok=True)
    with open(js, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = ["# П. 428 — BTC слабеет за 24 ч до месячной экспирации Deribit? (проверка вне окна, где это заметили)", "",
             "Правила записаны в `scripts/research/expiry_pre428.py` до прогона (26.12.2026 01:30 UTC). Наблюдение из п. 419 "
             "(12.2024–11.2026: BTC в минусе за 24 ч до экспирации 18 из 24 раз) проверяется только на месяцах, которых 419 не видел: "
             f"{OOS[0]} … {OOS[1]}. data.binance.vision 1h. Шорт close(T−24 ч) → close(T), T = последняя пятница 08:00 UTC, издержки 0.10 %, "
             "две проверки на BTC, поправка ×2, n ≥ 30, нужный знак в обеих половинах (раздел 06.2022).", "",
             "| Проверка | n | Отклонение, п.п. | t | p·2 | Половина A | Половина B | Прошло |", "|---|---|---|---|---|---|---|---|"]
    for x in tests:
        lines.append(f"| {x['test']} | {x['n']} | {x['edge']} | {x['t']} | {x['p2']} | {x['half_A']} | {x['half_B']} | {'да' if x['pass'] else 'нет'} |")
    lines += ["", "Описание (не тест), pre24 последней пятницы, %:", "",
              "| Окно | Монета | n | pre24 ср. | доля минусов | шорт нетто | база r24 | прочие пятницы pre24 | pre48 | post 8 ч |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for w, key in (("вне окна (тест)", "oos"), ("окно 419 (где заметили)", "ins_419_window")):
        for c in COINS:
            d = desc[key][c]
            if d:
                lines.append(f"| {w} | {c} | {d['n']} | {d['pre24_mean']} | {d['neg_share']} % | {d['short_net']} | {d['base_r24']} | "
                             f"{d['other_fri_pre24']} ({d['other_fri_n']}) | {d['pre48_mean']} | {d['post8_mean']} |")
    lines += ["", f"Три монеты вместе вне окна: шорт нетто {desc['pooled_oos_short_net']} %.", "",
              "BTC вне окна по событиям (pre24, %): " + "; ".join(f"{e['d']} {e['pre24']}" for e in desc["btc_oos_events"]),
              "", f"Итог: прошло {out['passed']} из 2. Прошедшее — только ДЕМО-стол."]
    with open(md, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("::notice title=expiry_pre428::" + json.dumps({"passed": out["passed"], "tests": tests,
                                                         "btc_oos": desc["oos"]["BTC"], "btc_ins": desc["ins_419_window"]["BTC"]}, ensure_ascii=False)[:3900])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
