"""Opening-range breakout (ORB) — the owner's idea from a blogger (06.12) and his follow-up grid. Research only, nothing here trades.
PRE-REGISTERED (the ledger rows are written before the first number is computed): ONE family «orb», 26 configurations, each pooled
over BTC + ETH + SOL (the per-coin numbers are a breakdown, not separate tests), Benjamini–Hochberg over all 26.
Base rule (a): the opening range = the first L minutes from the session open (high H, low Lo); bias = the first later L-minute
candle that CLOSES above H (long-only for the day) or below Lo (short-only); only the first breakout counts; entry = a limit at the
broken level once it is touched again (5m candles, from the candle after the breakout); stop = the other side of the range; target
2R; one trade a session; neither hit → closed at the session end. A 5m candle that touches both the stop and the target counts as
the stop; on the fill candle only the stop counts.
Variants: (b) stop at the range midpoint; (c) no retest — entry at the breakout candle's close; (d15)/(d30) target 1.5R / 3R.
Sessions (weekdays): NY 09:30–16:00 New York time (14:30 UTC winter / 13:30 UTC summer, zoneinfo); London 08:00–16:00 UTC;
Asia 00:00–08:00 UTC. Range lengths 5 / 15 / 30 / 60 minutes (the confirmation candle has the same length).
Context filters (on NY 5m, rule a; a day whose bias disagrees is skipped): previous UTC day's direction; Monday only — Friday's NY
session direction, Friday's close vs Friday's range mid; prior week direction; the session-open price vs the prior week's mid;
Monday only — the weekend move Fri 21:00 → Mon 14:30 UTC, agree or fade.
CME gap (Monday): the price at Sunday 17:00 Chicago vs Friday 16:00 Chicago (CME close); a gap ≥ 0.5 % → trade toward the fill at
the Sunday open, target = Friday's close, stop = the same distance beyond the entry (1:1), exit Monday 16:00 Chicago.
Costs 0.05 % taker + 0.02 % slippage a side (in R: 2 × 0.07 % × entry / risk); every number is also shown with zero costs.
Data: Binance spot 5m (data.binance.vision), else OKX swap history. Windows as the loop: holdout = the last 90 days of the data,
«12m» / «2y» before it. NQ / QQQ: no legitimate free 5m source in GitHub Actions — skipped. Usage: orb_study.py"""
import bisect
import csv
import datetime as dt
import io
import json
import math
import os
import statistics
import sys
import time
import urllib.request
import zipfile
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cnq.agents import research_loop as RL  # noqa: E402

NY, CHI, UTC = ZoneInfo("America/New_York"), ZoneInfo("America/Chicago"), dt.timezone.utc
M5, H1, DAY = 300_000, 3_600_000, 86_400_000
SIDE_COST = 0.0005 + 0.0002
COINS = ("BTC", "ETH", "SOL")
WD = ["пн", "вт", "ср", "чт", "пт"]
RULES = {"a": {"stop": "range", "entry": "retest", "k": 2.0}, "b": {"stop": "mid", "entry": "retest", "k": 2.0},
         "c": {"stop": "range", "entry": "close", "k": 2.0}, "d15": {"stop": "range", "entry": "retest", "k": 1.5},
         "d30": {"stop": "range", "entry": "retest", "k": 3.0}}
FILTERS = {"prev_day": "по направлению прошлого дня (UTC)", "mon_fri_session": "пн: по направлению пятничной сессии NY",
           "mon_fri_mid": "пн: по закрытию пятницы относительно середины её диапазона", "week_dir": "по направлению прошлой недели",
           "week_mid": "цена открытия сессии выше / ниже середины прошлой недели", "wkend_follow": "пн: по ходу выходных (пт 21:00 → пн 14:30 UTC)",
           "wkend_fade": "пн: против хода выходных (пт 21:00 → пн 14:30 UTC)"}
# the 26 pre-registered configurations: (session, range minutes, rule, filter)
GRID = [("ny", 5, r, None) for r in RULES] + [("ny", 5, "a", f) for f in FILTERS] + \
       [("ny", 15, "a", None), ("ny", 30, "a", None), ("ny", 60, "a", None), ("ny", 15, "b", None), ("ny", 15, "c", None)] + \
       [(s, m, "a", None) for s in ("asia", "london") for m in (5, 15, 30, 60)] + [("cme_gap", 0, "gap", None)]
SESS_RU = {"ny": "Нью-Йорк", "london": "Лондон", "asia": "Азия", "cme_gap": "гэп CME"}


def cfg_id(s, m, r, f):
    return f"{s}{m}_{r}" + (f"_{f}" if f else "")


def cfg_title(s, m, r, f):
    if s == "cme_gap":
        return "гэп CME в понедельник ≥ 0,5 %: вход на открытии CME в вс 17:00 Чикаго в сторону закрытия гэпа, цель — закрытие пятницы, стоп 1:1, выход пн 16:00 Чикаго"
    base = {"a": "ретест уровня, стоп за другой край, цель 2R", "b": "ретест, стоп на середине диапазона, цель 2R", "c": "вход на закрытии свечи пробоя, цель 2R",
            "d15": "ретест, цель 1,5R", "d30": "ретест, цель 3R"}[r]
    return f"пробой первых {m} мин сессии {SESS_RU[s]} (BTC+ETH+SOL) · {base}" + (f" · фильтр: {FILTERS[f]}" if f else "") + "; одна сделка за сессию"


def _get(url, timeout=60):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research/1.0"}), timeout=timeout) as r:
        return r.read()


def vision(coin, months, days):
    out, miss = {}, 0
    sym = f"{coin}USDT"
    urls = [f"https://data.binance.vision/data/spot/monthly/klines/{sym}/5m/{sym}-5m-{m}.zip" for m in months] + \
           [f"https://data.binance.vision/data/spot/daily/klines/{sym}/5m/{sym}-5m-{d}.zip" for d in days]
    for u in urls:
        try:
            z = zipfile.ZipFile(io.BytesIO(_get(u)))
        except Exception:  # noqa: BLE001
            miss += 1
            continue
        for row in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8")):
            try:
                t = int(row[0])
            except ValueError:
                continue
            if t > 10 ** 14:
                t //= 1000
            out[t] = (float(row[1]), float(row[2]), float(row[3]), float(row[4]))
    return out, miss


def okx(coin, t0):
    out, after = {}, int(time.time() * 1000)
    for _ in range(5000):
        try:
            d = json.loads(_get(f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar=5m&limit=100&after={after}")).get("data") or []
        except Exception:  # noqa: BLE001
            time.sleep(2)
            continue
        if not d:
            break
        for r in d:
            out[int(r[0])] = (float(r[1]), float(r[2]), float(r[3]), float(r[4]))
        after = min(int(r[0]) for r in d)
        if after <= t0:
            break
        time.sleep(0.11)
    return out


class Px:
    """5m candles of one coin with time lookups"""
    def __init__(self, K):
        self.t = sorted(K)
        self.K = K

    def bars(self, t0, t1):
        i, j = bisect.bisect_left(self.t, t0), bisect.bisect_left(self.t, t1)
        return [(x, *self.K[x]) for x in self.t[i:j]]

    def close_at(self, t):
        """the close of the last candle that ENDED by t"""
        i = bisect.bisect_right(self.t, t - M5) - 1
        return self.K[self.t[i]][3] if i >= 0 else None

    def open_at(self, t):
        i = bisect.bisect_left(self.t, t)
        return self.K[self.t[i]][0] if i < len(self.t) and self.t[i] - t < 30 * 60_000 else None

    def hl(self, t0, t1):
        b = self.bars(t0, t1)
        return (max(x[2] for x in b), min(x[3] for x in b)) if b else (None, None)


def session_window(s, d):
    """(open ms, end ms) of session s on date d, or None"""
    if s == "ny":
        o = dt.datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY)
        e = dt.datetime(d.year, d.month, d.day, 16, 0, tzinfo=NY)
    elif s == "london":
        o, e = dt.datetime(d.year, d.month, d.day, 8, 0, tzinfo=UTC), dt.datetime(d.year, d.month, d.day, 16, 0, tzinfo=UTC)
    else:
        o, e = dt.datetime(d.year, d.month, d.day, 0, 0, tzinfo=UTC), dt.datetime(d.year, d.month, d.day, 8, 0, tzinfo=UTC)
    return int(o.timestamp() * 1000), int(e.timestamp() * 1000)


def day_trade(bars, var, mins=5, allow=None):
    """bars = the session's 5m candles from the open → (gross R, cost R, side) or None. allow: +1 / −1 = the only side allowed"""
    v = RULES[var]
    k = max(1, mins // 5)
    if len(bars) < k + 2:
        return None
    H, L = max(b[2] for b in bars[:k]), min(b[3] for b in bars[:k])
    if H <= L:
        return None
    bias, e = None, None
    for g in range(k, len(bars) - k + 1, k):          # the L-minute confirmation candles
        c = bars[g + k - 1][4]
        if c > H:
            bias, e = 1, g + k - 1
            break
        if c < L:
            bias, e = -1, g + k - 1
            break
    if bias is None or (allow and bias != allow):
        return None
    level = H if bias > 0 else L
    stop = (L if bias > 0 else H) if v["stop"] == "range" else (H + L) / 2
    if v["entry"] == "close":
        entry, fi, first = bars[e][4], e, e + 1
    else:
        fi = next((j for j in range(e + 1, len(bars)) if (bias > 0 and bars[j][3] <= level) or (bias < 0 and bars[j][2] >= level)), None)
        if fi is None:
            return None
        entry, first = level, fi
    risk = (entry - stop) * bias
    if risk <= 0:
        return None
    tgt = entry + bias * v["k"] * risk
    cost = 2 * SIDE_COST * entry / risk
    for j in range(first, len(bars)):
        _, o, h, l, c = bars[j]
        if (bias > 0 and l <= stop) or (bias < 0 and h >= stop):
            return -1.0, cost, bias
        if j > fi and ((bias > 0 and h >= tgt) or (bias < 0 and l <= tgt)):
            return v["k"], cost, bias
    return (bars[-1][4] - entry) * bias / risk, cost, bias


def side_of(x):
    return None if x is None or x == 0 else (1 if x > 0 else -1)


def context(P, d, t_open, f):
    """the side the filter allows on date d (None = no trade that day for a Monday-only filter / no data)"""
    wd = d.weekday()
    if f == "prev_day":
        a, b = P.open_at(t_open - DAY - (t_open % DAY)), P.close_at(t_open - (t_open % DAY))
        return side_of(b - a) if a and b else None
    if f in ("mon_fri_session", "mon_fri_mid", "wkend_follow", "wkend_fade"):
        if wd != 0:
            return None
        fri = d - dt.timedelta(days=3)
        if f == "mon_fri_session":
            o, e = session_window("ny", fri)
            a, b = P.open_at(o), P.close_at(e)
            return side_of(b - a) if a and b else None
        if f == "mon_fri_mid":
            t0 = int(dt.datetime(fri.year, fri.month, fri.day, tzinfo=UTC).timestamp() * 1000)
            h, l = P.hl(t0, t0 + DAY)
            c = P.close_at(t0 + DAY)
            return side_of(c - (h + l) / 2) if h and c else None
        t_fri = int(dt.datetime(fri.year, fri.month, fri.day, 21, 0, tzinfo=UTC).timestamp() * 1000)
        t_mon = int(dt.datetime(d.year, d.month, d.day, 14, 30, tzinfo=UTC).timestamp() * 1000)
        a, b = P.close_at(t_fri), P.close_at(min(t_mon, t_open))
        s = side_of(b - a) if a and b else None
        return s if f == "wkend_follow" or s is None else -s
    mon = d - dt.timedelta(days=wd)
    t_w = int(dt.datetime(mon.year, mon.month, mon.day, tzinfo=UTC).timestamp() * 1000)
    if f == "week_dir":
        a, b = P.open_at(t_w - 7 * DAY), P.close_at(t_w)
        return side_of(b - a) if a and b else None
    if f == "week_mid":
        h, l = P.hl(t_w - 7 * DAY, t_w)
        p = P.open_at(t_open)
        return side_of(p - (h + l) / 2) if h and p else None
    return None


def cme_gap(P, d):
    """Monday d: (gross R, cost R, side) for the gap-fill trade, or None"""
    if d.weekday() != 0:
        return None
    fri, sun = d - dt.timedelta(days=3), d - dt.timedelta(days=1)
    t_fc = int(dt.datetime(fri.year, fri.month, fri.day, 16, 0, tzinfo=CHI).timestamp() * 1000)
    t_so = int(dt.datetime(sun.year, sun.month, sun.day, 17, 0, tzinfo=CHI).timestamp() * 1000)
    t_end = int(dt.datetime(d.year, d.month, d.day, 16, 0, tzinfo=CHI).timestamp() * 1000)
    fc, so = P.close_at(t_fc), P.open_at(t_so)
    if not fc or not so or abs(so / fc - 1) < 0.005:
        return None
    side = -1 if so > fc else 1
    entry, tgt = so, fc
    risk = abs(so - fc)
    stop = entry - side * risk
    cost = 2 * SIDE_COST * entry / risk
    for _, o, h, l, c in P.bars(t_so, t_end):
        if (side > 0 and l <= stop) or (side < 0 and h >= stop):
            return -1.0, cost, side
        if (side > 0 and h >= tgt) or (side < 0 and l <= tgt):
            return 1.0, cost, side
    b = P.bars(t_so, t_end)
    return ((b[-1][4] - entry) * side / risk, cost, side) if b else None


def stats(xs):
    if not xs:
        return {"n": 0}
    net = [x[1] for x in xs]
    gross = [x[2] for x in xs]
    cum = peak = dd = 0.0
    for r in net:
        cum += r
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
    sd = statistics.stdev(net) if len(net) > 2 else 0
    return {"n": len(net), "win_pct": round(100 * sum(r > 0 for r in net) / len(net), 1), "avg_r": round(statistics.mean(net), 3),
            "avg_r_gross": round(statistics.mean(gross), 3), "t": round(statistics.mean(net) / (sd / math.sqrt(len(net))), 2) if sd and len(net) > 2 else None,
            "max_dd_r": round(dd, 1), "sum_r": round(sum(net), 1)}


def run_cfg(P, days, s, m, r, f):
    """→ [(t, net R, gross R, weekday)]"""
    out = []
    for d in days:
        if d.weekday() > 4:
            continue
        if s == "cme_gap":
            x = cme_gap(P, d)
            t_ = int(dt.datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp() * 1000)
        else:
            o, e = session_window(s, d)
            bars = P.bars(o, e)
            if len(bars) < (e - o) // M5 - 3 or not bars or bars[0][0] != o:
                continue
            allow = None
            if f:
                allow = context(P, d, o, f)
                if allow is None:
                    continue
            x = day_trade(bars, r, m, allow)
            t_ = o
        if x:
            g, cost, _ = x
            out.append((t_, g - cost, g, d.weekday()))
    return out


def main():
    now = dt.datetime.now(UTC)
    start = (now - dt.timedelta(days=2 * 365 + 90 + 40)).replace(day=1)
    months, mm = [], start
    while (mm.year, mm.month) < (now.year, now.month):
        months.append(f"{mm.year}-{mm.month:02d}")
        mm = (mm.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    dfiles = [(now.replace(day=1) + dt.timedelta(days=i)).strftime("%Y-%m-%d") for i in range(now.day - 1)]
    day_tag = dt.datetime.now(dt.timezone(dt.timedelta(hours=2))).strftime("%Y-%m-%d")
    tag = day_tag.replace("-", "")
    rid = lambda c: f"orb{tag}_{cfg_id(*c)}"  # noqa: E731
    have = {r["id"] for r in RL.load()}
    RL.append([{"id": rid(c), "source": "owner", "family": "orb", "template": "orb_" + cfg_id(*c), "date": day_tag,
                "params": {"session": c[0], "range_min": c[1], "rule": c[2], "filter": c[3], "coins": list(COINS), "cost_side_pct": SIDE_COST * 100},
                "title": cfg_title(*c), "verdict": "не проверено", "note_ru": "владелец 06.12: идея блогера (Instagram) + сетка владельца"}
               for c in GRID if rid(c) not in have])
    PX, srcs = {}, {}
    for coin in COINS:
        K, miss = vision(coin, months, dfiles)
        src = "data.binance.vision"
        if len(K) < 50_000:
            K, src, miss = okx(coin, int(start.timestamp() * 1000)), "OKX swap history", 0
        PX[coin] = Px(K)
        srcs[coin] = f"{src}: {len(K)} свечей" + (f", нет файлов {miss}" if miss else "")
    t_end = min(max(P.t) for P in PX.values())
    t_hold = t_end - RL.HOLDOUT_DAYS * DAY
    t_2y, t_12 = t_hold - 730 * DAY, t_hold - 365 * DAY
    d0 = dt.datetime.fromtimestamp(t_2y / 1000, UTC).date()
    days = [d0 + dt.timedelta(days=i) for i in range((dt.datetime.fromtimestamp(t_end / 1000, UTC).date() - d0).days)]
    res, new = {}, []
    for c in GRID:
        per = {coin: run_cfg(PX[coin], days, *c) for coin in COINS}
        xs = sorted(x for v in per.values() for x in v)
        win = lambda ys: {"2y": stats([y for y in ys if t_2y <= y[0] < t_hold]), "12m": stats([y for y in ys if t_12 <= y[0] < t_hold]),  # noqa: E731
                          "holdout": stats([y for y in ys if y[0] >= t_hold])}
        w = win(xs)
        wd = {WD[k]: stats([y for y in xs if y[3] == k]) for k in range(5)}
        res[c] = {"w": w, "coins": {coin: win(v) for coin, v in per.items()}, "wd": wd}
        new.append({"id": rid(c), "tested": int(time.time() * 1000), "n": w["2y"]["n"], "avg_r": w["2y"].get("avg_r"), "t": w["2y"].get("t"),
                    "windows": w, "coins": res[c]["coins"], "weekday": wd})
    RL.append(new)
    rows = list(RL.latest(RL.load()).values())
    passed = RL.bh_pass(rows)
    fin = []
    for r in new:
        cur = RL.latest(RL.load())[r["id"]]
        v = RL.verdict(cur, passed) if r.get("t") is not None else "мало сделок"
        fin.append({"id": r["id"], "verdict": v, **({"state": "paper", "paper_since": int(time.time() * 1000)} if v == "прошла" else {})})
    RL.append(fin)
    vmap = {x["id"]: x["verdict"] for x in fin}
    g = lambda s, k: s.get(k, "—") if s.get("n") else "—"  # noqa: E731
    md = [f"# Пробой диапазона открытия (ORB) · {day_tag}", "",
          f"26 конфигураций записаны в журнал до проверки (семейство «orb», поправка Бенджамини–Хохберга на все 26; монеты BTC+ETH+SOL "
          f"вместе, разбивка по монетам ниже). Окна: 2 года и 12 месяцев до отложенных 90 дней ({dt.datetime.fromtimestamp(t_hold / 1000, UTC):%d.%m.%Y}–"
          f"{dt.datetime.fromtimestamp(t_end / 1000, UTC):%d.%m.%Y}). Издержки 0,05 % + 0,02 % на сторону; «без изд.» — то же с нулевой комиссией.",
          "", "Данные: " + "; ".join(f"{c} — {s}" for c, s in srcs.items()) + ". NQ / QQQ пропущены: нет законного бесплатного источника 5-минутной истории.", "",
          "## Все конфигурации (2 года до отложенных → 12 месяцев → отложенные 90 дней)", "",
          "| Сессия | Мин | Правило | Фильтр | 2г n | win % | ср. R | без изд. | просадка R | t | 12м ср. R | отлож. n | отлож. ср. R | Вердикт |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in GRID:
        w = res[c]["w"]
        a, b, h = w["2y"], w["12m"], w["holdout"]
        md.append(f"| {SESS_RU[c[0]]} | {c[1] or '—'} | {c[2]} | {FILTERS.get(c[3], '—') if c[3] else '—'} | {a.get('n', 0)} | {g(a, 'win_pct')} | {g(a, 'avg_r')} | "
                  f"{g(a, 'avg_r_gross')} | {g(a, 'max_dd_r')} | {g(a, 't')} | {g(b, 'avg_r')} | {h.get('n', 0)} | {g(h, 'avg_r')} | {vmap.get(rid(c), '')} |")
    md += ["", "## Где сидит преимущество: сессия × длина диапазона (правило a, без фильтров; 2 года, ср. R чистыми / без издержек, n)", "",
           "| Сессия | 5 мин | 15 мин | 30 мин | 60 мин |", "|---|---|---|---|---|"]
    for s in ("ny", "london", "asia"):
        cells = []
        for m in (5, 15, 30, 60):
            a = res.get((s, m, "a", None), {}).get("w", {}).get("2y", {})
            cells.append(f"{g(a, 'avg_r')} / {g(a, 'avg_r_gross')} ({a.get('n', 0)})" if a else "—")
        md.append(f"| {SESS_RU[s]} | " + " | ".join(cells) + " |")
    md += ["", "## По монетам (2 года: n, win %, ср. R чистыми, просадка R)", "", "| Конфигурация | BTC | ETH | SOL |", "|---|---|---|---|"]
    for c in GRID:
        md.append(f"| {cfg_id(*c)} | " + " | ".join(f"{x['2y'].get('n', 0)}, {g(x['2y'], 'win_pct')}%, {g(x['2y'], 'avg_r')}, {g(x['2y'], 'max_dd_r')}"
                                                   for x in res[c]["coins"].values()) + " |")
    md += ["", "## По дням недели (все окна вместе: ср. R чистыми, n)", "", "| Конфигурация | " + " | ".join(WD) + " |", "|---|" + "---|" * len(WD)]
    for c in GRID:
        md.append(f"| {cfg_id(*c)} | " + " | ".join(f"{g(res[c]['wd'][k], 'avg_r')} ({res[c]['wd'][k].get('n', 0)})" for k in WD) + " |")
    md += ["", f"Прошли: {sum(1 for v in vmap.values() if v == 'прошла')} из {len(GRID)}. Прошедшие идут только на бумагу.", "",
           f"Журнал петли: {RL.publish(RL.load())['line_ru']}"]
    os.makedirs("docs/research", exist_ok=True)
    with open("docs/research/orb.md", "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    for c in GRID:
        print(f"::notice title=orb {cfg_id(*c)}::" + json.dumps({k: res[c]["w"][k] for k in ("2y", "12m", "holdout")}, ensure_ascii=False)[:700]
              + f" → {vmap.get(rid(c))}", flush=True)
    print("::notice title=orb sources::" + json.dumps(srcs, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
