"""Researcher deep study 06.12.2026 09:20 Kyiv — backlog item 367: «the strongest coin bounces first» after a BTC crash day.

Source of the idea: BitMEX blog «Are bullbacks the new pullbacks» (anecdotal: SNX/TAO/ZEC after 11.10.2025). Live case now:
O/ACT/STRK/ZEC rising while BTC fell −15 % (03–05.12.2026).
Question: after a BTC crash day, do the coins that fell least (top quintile of 72 h relative strength) beat the coins that fell
most over the next 7 / 14 days — and by more than relative strength does on an ordinary day?

RULES — fixed in this file BEFORE the first run (06.12.2026 07:30 UTC), no tuning afterwards:
  data     : data.binance.vision USDⓈ-M monthly 1d klines, every USDT perpetual in the archive (S3 listing, delisted included),
             2024-09 .. 2026-11; daily 1d files 2026-12-01 .. 2026-12-05 only for the live (forward) listing.
             Evaluation event days 2024-12-01 .. 2026-11-16 (so that +14 d fits before 2026-11-30); halves A < 2025-12-01 <= B
  exclude  : BTCUSDT itself, non-USDT, quarterlies ("_"), USDC/FDUSD/BUSD/TUSD/USDP/DAI, BTCDOM/DEFI, XAU/XAG
  event    : day d (UTC close) with BTC close_d / close_{d-1} - 1 <= -5 %  (E5, primary). A new event needs >= 7 days since the
             previous one (first day of a cluster counts). E8 (<= -8 %) is descriptive only.
  universe : on day d — symbols with all 31 daily closes d-30..d, top 50 by quote volume summed over d-29..d (point in time).
  signal   : RS = close_d / close_{d-3} - 1. Sort; Q5 = 10 highest RS (fell least / rose), Q1 = 10 lowest.
  forward  : close_{d+H} / close_d - 1, H = 7 (primary) and 14; a coin without a bar on d+H uses its last close before d+H
             (delisting counted, not dropped). Entry at close_d (known at the close).
  costs    : 0.10 % round trip per leg. Spread S = mean(Q5) - mean(Q1) - 0.20 %.
  control  : the same S computed on EVERY day of the evaluation window (unconditional RS effect), and on non-event days.
  tests    : 2 (H = 7, 14) -> Bonferroni t >= 2.24.
             PASS (H = 7 decides, H = 14 must have the same sign): event mean S > 0 in both halves AND t(S over events) >= 2.24
             AND event mean S > unconditional mean S.
  description: Q5 long-only net and Q5 minus the universe equal-weight; Q1; BTC; hit rate; every event with its top/bottom 3;
             E8 subset; live listing for the latest BTC down day in 01..05.12.2026 (forward record, checked later).

usage: python scripts/research/rs_bounce367.py docs/research/rs_bounce367.md docs/research/rs_bounce367.json
"""
import csv, io, json, math, os, re, sys, time, urllib.error, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

VISION = "https://data.binance.vision/data/futures/um"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
CACHE = os.environ.get("RS_CACHE", "/tmp/rscache")
MONTHS = [f"{y}-{m:02d}" for y in (2024, 2025, 2026) for m in range(1, 13) if "2024-09" <= f"{y}-{m:02d}" <= "2026-11"]
LIVE_DAYS = [f"2026-12-{d:02d}" for d in range(1, 6)]
DAY = 86400 * 1000
def ms(y, m, d): return int(datetime(y, m, d, tzinfo=timezone.utc).timestamp() * 1000)
EVAL0, SPLIT, EVAL1 = ms(2024, 12, 1), ms(2025, 12, 1), ms(2026, 11, 16)
TOPN, Q, HIST, RSN, GAP = 50, 10, 31, 3, 7
COST_LEG, TCRIT, HOLDS, PRIMARY = 0.001, 2.24, (7, 14), 7
TH, TH8 = -0.05, -0.08
EXCL = re.compile(r"^(USDC|FDUSD|BUSD|TUSD|USDP|DAI|BTCDOM|DEFI|XAU|XAG)USDT$")


def note(title, msg, level="notice"):
    m = str(msg).replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{level} title={title}::{m}", flush=True)


def http(url, binary=False, tries=4):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research/1.0"}), timeout=60) as r:
                b = r.read()
            return 200, (b if binary else b.decode())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, b""
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1 + k)
    return 0, b""


def symbols():
    syms, marker = set(), ""
    for _ in range(20):
        s, b = http(f"{S3}?delimiter=/&prefix=data/futures/um/monthly/klines/" + (f"&marker={marker}" if marker else ""))
        if s != 200:
            break
        p = re.findall(r"<Prefix>data/futures/um/monthly/klines/([A-Z0-9_]+)/</Prefix>", b)
        syms |= set(p)
        if "<IsTruncated>true</IsTruncated>" not in b or not p:
            break
        marker = f"data/futures/um/monthly/klines/{p[-1]}/"
    return sorted(s for s in syms if s.endswith("USDT") and "_" not in s and not EXCL.match(s))


def fetch(job):
    kind, sym, per = job
    os.makedirs(CACHE, exist_ok=True)
    loc = os.path.join(CACHE, f"{sym}-1d-{per}.zip")
    if os.path.exists(loc):
        return job, loc
    if os.path.exists(loc + ".none"):
        return job, None
    s, b = http(f"{VISION}/{kind}/klines/{sym}/1d/{sym}-1d-{per}.zip", binary=True)
    if s == 200:
        open(loc, "wb").write(b)
        return job, loc
    if s == 404:
        open(loc + ".none", "w").close()
    return job, None


def parse(loc):
    try:
        with zipfile.ZipFile(loc) as z:
            txt = z.open(z.namelist()[0]).read().decode()
    except Exception:  # noqa: BLE001
        return []
    out = []
    for r in csv.reader(io.StringIO(txt)):
        if not r or not r[0][:1].isdigit():
            continue
        t = int(r[0]); t = t // 1000 if t > 10**14 else t
        out.append((t - t % DAY, float(r[4]), float(r[7])))  # day, close, quote-vol
    return out


def load():
    syms = symbols()
    note("data", f"{len(syms)} USDT perpetual symbols in the archive")
    jobs = [("monthly", s, m) for s in syms for m in MONTHS]
    D = {}
    with ThreadPoolExecutor(48) as ex:
        for (_, sym, _), loc in ex.map(fetch, jobs):
            if loc:
                for t, c, v in parse(loc):
                    D.setdefault(sym, {})[t] = (c, v)
    nov = ms(2026, 11, 29)
    live = [("daily", s, d) for s in D if nov in D[s] for d in LIVE_DAYS]
    with ThreadPoolExecutor(48) as ex:
        for (_, sym, _), loc in ex.map(fetch, live):
            if loc:
                for t, c, v in parse(loc):
                    D[sym][t] = (c, v)
    return D


def tstat(x):
    n = len(x)
    if n < 3:
        return None
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-12
    return m / (sd / math.sqrt(n))


def mean(x):
    return sum(x) / len(x) if x else None


def day_str(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%d.%m.%Y")


def close_at_or_before(rows, t, t0):
    k = t
    while k > t0:
        if k in rows:
            return rows[k][0]
        k -= DAY
    return None


def section(D, d, holds=HOLDS):
    """Quintiles on day d; returns dict or None."""
    u = []
    for s, rows in D.items():
        if s == "BTCUSDT":
            continue
        if all((d - k * DAY) in rows for k in range(HIST)):
            vol = sum(rows[d - k * DAY][1] for k in range(30))
            u.append((vol, s))
    if len(u) < TOPN:
        return None
    u = [s for _, s in sorted(u, reverse=True)[:TOPN]]
    rs = sorted((D[s][d][0] / D[s][d - RSN * DAY][0] - 1, s) for s in u)
    q1, q5 = rs[:Q], rs[-Q:]
    out = {"q1": q1, "q5": q5, "u": u}
    for H in holds:
        f = {}
        for s in u:
            c = close_at_or_before(D[s], d + H * DAY, d)
            if c is None:
                continue
            f[s] = c / D[s][d][0] - 1
        if not f:
            continue
        a5 = [f[s] for _, s in q5 if s in f]
        a1 = [f[s] for _, s in q1 if s in f]
        ew = mean(list(f.values()))
        out[H] = {"q5": mean(a5) - COST_LEG, "q1": mean(a1) - COST_LEG, "ew": ew - COST_LEG,
                  "S": mean(a5) - mean(a1) - 2 * COST_LEG, "q5x": mean(a5) - ew}
    return out


def main(md_path, js_path):
    D = load()
    btc = D.get("BTCUSDT", {})
    if not btc:
        note("data", "no BTCUSDT", "error"); sys.exit(1)
    days = sorted(t for t in btc if EVAL0 <= t <= EVAL1)
    events, last = [], None
    for d in days:
        p = btc.get(d - DAY)
        if not p:
            continue
        r = btc[d][0] / p[0] - 1
        if r <= TH and (last is None or d - last >= GAP * DAY):
            events.append((d, r)); last = d
    note("events", f"{len(events)} E5 events: " + ", ".join(f"{day_str(d)} {r*100:+.1f}%" for d, r in events))

    # control: every evaluation day
    ctrl = {H: [] for H in HOLDS}; ctrl_ne = {H: [] for H in HOLDS}
    ev_days = {d for d, _ in events}
    near = {d + k * DAY for d, _ in events for k in range(-3, 15)}
    for d in days:
        sec = section(D, d)
        if not sec:
            continue
        for H in HOLDS:
            if H in sec:
                ctrl[H].append(sec[H]["S"])
                if d not in near:
                    ctrl_ne[H].append(sec[H]["S"])

    rows = []
    for d, r in events:
        sec = section(D, d)
        if not sec:
            continue
        b = {H: (close_at_or_before(btc, d + H * DAY, d) or btc[d][0]) / btc[d][0] - 1 for H in HOLDS}
        rows.append({"day": day_str(d), "t": d, "btc_day": r, "half": "A" if d < SPLIT else "B", "e8": r <= TH8,
                     "top3": [s.replace("USDT", "") for _, s in sec["q5"][-3:]][::-1],
                     "bot3": [s.replace("USDT", "") for _, s in sec["q1"][:3]],
                     **{f"H{H}": sec[H] for H in HOLDS if H in sec}, **{f"btc{H}": b[H] for H in HOLDS}})

    res = {}
    for H in HOLDS:
        S = [x[f"H{H}"]["S"] for x in rows if f"H{H}" in x]
        A = [x[f"H{H}"]["S"] for x in rows if f"H{H}" in x and x["half"] == "A"]
        B = [x[f"H{H}"]["S"] for x in rows if f"H{H}" in x and x["half"] == "B"]
        res[H] = {"n": len(S), "S": mean(S), "t": tstat(S), "A": mean(A), "nA": len(A), "B": mean(B), "nB": len(B),
                  "hit": sum(1 for v in S if v > 0) / len(S) if S else None,
                  "ctrl": mean(ctrl[H]), "ctrl_ne": mean(ctrl_ne[H]), "nctrl": len(ctrl[H]),
                  "q5": mean([x[f"H{H}"]["q5"] for x in rows if f"H{H}" in x]),
                  "q1": mean([x[f"H{H}"]["q1"] for x in rows if f"H{H}" in x]),
                  "ew": mean([x[f"H{H}"]["ew"] for x in rows if f"H{H}" in x]),
                  "q5x": mean([x[f"H{H}"]["q5x"] for x in rows if f"H{H}" in x]),
                  "btc": mean([x[f"btc{H}"] for x in rows]),
                  "S8": mean([x[f"H{H}"]["S"] for x in rows if f"H{H}" in x and x["e8"]]),
                  "n8": sum(1 for x in rows if f"H{H}" in x and x["e8"])}

    def ok(H):
        r = res[H]
        return (r["n"] >= 3 and r["A"] is not None and r["B"] is not None and r["A"] > 0 and r["B"] > 0
                and (r["t"] or 0) >= TCRIT and r["S"] > (r["ctrl"] or 0))
    p7 = ok(PRIMARY)
    same = res[14]["S"] is not None and res[7]["S"] is not None and (res[14]["S"] > 0) == (res[7]["S"] > 0)
    verdict = "ПРОШЛО" if (p7 and same) else "не прошло"

    # live forward record
    live = []
    for ds in LIVE_DAYS:
        d = ms(int(ds[:4]), int(ds[5:7]), int(ds[8:]))
        if d in btc and (d - DAY) in btc:
            r = btc[d][0] / btc[d - DAY][0] - 1
            sec = section(D, d, holds=())
            live.append({"day": day_str(d), "btc_day": r,
                         "q5": [[s.replace("USDT", ""), round(v * 100, 1), D[s][d][0]] for v, s in sec["q5"][::-1]] if sec else None,
                         "q1": [[s.replace("USDT", ""), round(v * 100, 1), D[s][d][0]] for v, s in sec["q1"]] if sec else None})
    live_pick = min(live, key=lambda x: x["btc_day"]) if live else None

    f = lambda v: "—" if v is None else f"{v*100:+.2f} %"
    L = ["# П. 367 — «сильнейшая монета первой отскакивает» после дня обвала BTC", "",
         "Исследователь 06.12.2026. Правила записаны в scripts/research/rs_bounce367.py до первого прогона. Данные: data.binance.vision, "
         "дневные свечи всех USDT-фьючерсов Binance (снятые включены), события 01.12.2024–16.11.2026, половины A < 01.12.2025 ≤ B. "
         "Событие: день BTC ≤ −5 % (новое — не раньше 7 дней после прошлого). Вселенная: топ-50 по обороту за 30 дней. "
         "Сила: доходность за 3 дня до закрытия дня обвала; Q5 — 10 самых сильных, Q1 — 10 самых слабых. Издержки 0.10 % на ногу.", "",
         f"**Итог: {verdict}.** Порог t ≥ {TCRIT} (2 проверки), обе половины > 0, событие лучше обычного дня.", "",
         f"Событий E5: {len(rows)} ({', '.join(x['day'] + ' ' + f'{x['btc_day']*100:+.1f}%' for x in rows)}).", "",
         "| Удержание | n | Q5 − Q1 (нетто) | t | A | B | доля > 0 | обычный день | без окна событий | Q5 | Q1 | равновес | Q5 − равновес | BTC | E8: n / Q5−Q1 |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for H in HOLDS:
        r = res[H]
        L.append(f"| {H} дн. | {r['n']} | {f(r['S'])} | {'—' if r['t'] is None else f'{r['t']:.2f}'} | {f(r['A'])} ({r['nA']}) | "
                 f"{f(r['B'])} ({r['nB']}) | {'—' if r['hit'] is None else f'{r['hit']*100:.0f} %'} | {f(r['ctrl'])} ({r['nctrl']}) | "
                 f"{f(r['ctrl_ne'])} | {f(r['q5'])} | {f(r['q1'])} | {f(r['ew'])} | {f(r['q5x'])} | {f(r['btc'])} | {r['n8']} / {f(r['S8'])} |")
    L += ["", "## События", "", "| День | BTC за день | сильнейшие (Q5) | слабейшие (Q1) | Q5−Q1 7 дн. | Q5−Q1 14 дн. | BTC 7 дн. |", "|---|---|---|---|---|---|---|"]
    for x in rows:
        L.append(f"| {x['day']} | {x['btc_day']*100:+.1f} % | {', '.join(x['top3'])} | {', '.join(x['bot3'])} | "
                 f"{f(x.get('H7', {}).get('S'))} | {f(x.get('H14', {}).get('S'))} | {f(x['btc7'])} |")
    L += ["", "## Запись вперёд (декабрь 2026)", ""]
    if live_pick and live_pick.get("q5"):
        L.append(f"Самый слабый день BTC 01–05.12: {live_pick['day']} ({live_pick['btc_day']*100:+.1f} %). Цены закрытия этого дня — база для проверки через 7 и 14 дней.")
        L.append("")
        L.append("Q5 (сильнейшие за 3 дня): " + ", ".join(f"{a} {b:+.1f}% @{c:g}" for a, b, c in live_pick["q5"]))
        L.append("")
        L.append("Q1 (слабейшие): " + ", ".join(f"{a} {b:+.1f}% @{c:g}" for a, b, c in live_pick["q1"]))
    else:
        L.append("Дневные файлы декабря недоступны — записи нет.")
    L += ["", "Только исследование; реальных сделок и изменений денег нет."]
    os.makedirs(os.path.dirname(md_path), exist_ok=True)
    open(md_path, "w").write("\n".join(L) + "\n")
    json.dump({"verdict": verdict, "res": {str(k): v for k, v in res.items()}, "events": rows, "live": live, "live_pick": live_pick},
              open(js_path, "w"), ensure_ascii=False, indent=1, default=str)
    r = res[PRIMARY]
    note("367", f"{verdict}: n {r['n']}, Q5-Q1 7d {f(r['S'])} t {r['t']}, A {f(r['A'])} B {f(r['B'])}, обычный день {f(r['ctrl'])}; "
                f"14d {f(res[14]['S'])}; live {live_pick['day'] if live_pick else '—'}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
