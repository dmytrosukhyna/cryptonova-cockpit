"""Researcher deep study 06.12.2026 03:20 Kyiv — backlog item 366: AdaptiveTrend (Bui, Nguyen, arXiv 2602.11708) without the grid.

The paper: 6h momentum over ~150 Binance perpetuals, 2.5 ATR trailing stop, 70/30 long/short capital split, claimed OOS Sharpe
2.41 (1.62 at 12 bp costs) — with a monthly grid search of the lookback, which we suspect is the source of the edge.
Question: with ONE fixed lookback and our costs, is there anything beyond plain weekly top/bottom-decile momentum?

RULES — fixed in this file BEFORE the first run (06.12.2026 01:25 UTC), no tuning afterwards:
  data     : data.binance.vision USDⓈ-M monthly 6h klines, every USDT perpetual in the archive (S3 listing, delisted included),
             2024-08 .. 2026-11; evaluation 2024-12-01 00:00 .. 2026-11-30 18:00 UTC; halves A < 2025-12-01 <= B
  exclude  : non-USDT, quarterlies ("_"), USDC/FDUSD/BUSD/TUSD/USDP/DAI USDT pairs, BTCDOM/DEFI index, XAU/XAG
  universe : re-picked every Monday 00:00 UTC: symbols with >= 112 6h bars before that bar, top 150 by quote volume over the
             last 112 bars (28 days) — point-in-time, nothing from the future
  signal   : M = close_t / close_{t-L} - 1 ; L = 28 bars (7 d) is the PRIMARY test; L = 12 (3 d) and 56 (14 d) are robustness
  AT       : at every 6h close t, among this week's universe with a valid M: rank by M. Not holding the coin ->
               long  if M in the top 10 % and M > 0 ; short if M in the bottom 10 % and M < 0  (enter at close_t)
             ATR = mean true range of the 14 bars up to t. Trailing stop: long  stop = max(stop, best close - 2.5 ATR),
             short stop = min(stop, best close + 2.5 ATR), set at each close; next bar: low <= stop (high >= stop) -> exit at
             stop, or at the open if it gapped through. Also exit after 120 bars (30 d) or when the coin has no more bars.
             Weights fixed per position: long 0.70 / 15, short 0.30 / 15 (15 = a decile of 150); no cap on count.
  B1       : plain momentum — every Monday 00:00: long the top decile by M, short the bottom decile, weights 0.70/n and 0.30/n,
             held a week; costs on turnover.
  EW       : equal-weight long of the universe (beta reference, weekly rebalance, costs on turnover). BTC hold for reference.
  costs    : 0.05 % per side per unit weight (0.10 % round trip); funding ignored (stated in the report)
  tests    : 3 lookbacks (Bonferroni x3 -> t >= 2.40). Weekly (Mon->Mon) net returns.
             PASS (L = 28 decides; 12 / 56 must not contradict): AT net weekly mean > 0 in both halves AND
             AT - B1 weekly mean > 0 in both halves with t >= 2.40 over the whole 2 years.
  description: per-trade mean net % for AT longs / shorts, average gross exposure, AT beta to EW, annualised Sharpe of
             every series, max drawdown.

usage: python scripts/research/adaptive_trend366.py docs/research/adaptive_trend366.md docs/research/adaptive_trend366.json
"""
import csv, io, json, math, os, re, sys, time, urllib.error, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

VISION = "https://data.binance.vision/data/futures/um/monthly/klines"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
CACHE = os.environ.get("AT_CACHE", "/tmp/atcache")
MONTHS = [f"{y}-{m:02d}" for y in (2024, 2025, 2026) for m in range(1, 13) if "2024-08" <= f"{y}-{m:02d}" <= "2026-11"]
BAR = 6 * 3600 * 1000
EVAL0 = int(datetime(2024, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
SPLIT = int(datetime(2025, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
END = int(datetime(2026, 11, 30, 18, tzinfo=timezone.utc).timestamp() * 1000)
TOPN, HIST, DEC, ATRN, KATR, MAXH = 150, 112, 0.10, 14, 2.5, 120
WL, WS, SIDE_COST = 0.70 / 15, 0.30 / 15, 0.0005
LOOKS, PRIMARY, TCRIT = (28, 12, 56), 28, 2.40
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
    sym, mo = job
    os.makedirs(CACHE, exist_ok=True)
    loc = os.path.join(CACHE, f"{sym}-6h-{mo}.zip")
    if os.path.exists(loc):
        return job, loc
    if os.path.exists(loc + ".none"):
        return job, None
    s, b = http(f"{VISION}/{sym}/6h/{sym}-6h-{mo}.zip", binary=True)
    if s == 200:
        open(loc, "wb").write(b)
        return job, loc
    if s == 404:
        open(loc + ".none", "w").close()
    return job, None


def parse(loc):
    with zipfile.ZipFile(loc) as z:
        txt = z.open(z.namelist()[0]).read().decode()
    out = []
    for r in csv.reader(io.StringIO(txt)):
        if not r or not r[0][:1].isdigit():
            continue
        t = int(r[0]); t = t // 1000 if t > 10**14 else t
        out.append((t, float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7])))  # t o h l c quote-vol
    return out


def load():
    syms = symbols()
    note("data", f"{len(syms)} USDT perpetual symbols in the archive")
    jobs = [(s, m) for s in syms for m in MONTHS]
    D = {}
    with ThreadPoolExecutor(48) as ex:
        for (sym, mo), loc in ex.map(fetch, jobs):
            if loc:
                for row in parse(loc):
                    D.setdefault(sym, {})[row[0]] = row[1:]
    return D


def tstat(x):
    n = len(x)
    if n < 3:
        return None
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-12
    return m / (sd / math.sqrt(n))


def run(D, grid, L):
    """Bar-by-bar AT, B1 and EW portfolios. Returns per-bar net returns and AT trades."""
    gi = {t: i for i, t in enumerate(grid)}
    S = {}
    for s, rows in D.items():
        a = [rows.get(t) for t in grid]
        S[s] = a
    univ, ewu = [], []
    pos = {}  # sym -> dict(side, entry, stop, best, n)
    trades, at_r, b1_r, ew_r, expo = [], [], [], [], []
    b1w, eww = {}, {}

    def c(s, i):
        x = S[s][i] if 0 <= i < len(grid) else None
        return x[3] if x else None

    def atr(s, i):
        tr = []
        for k in range(i - ATRN + 1, i + 1):
            x, p = S[s][k] if k >= 0 else None, (S[s][k - 1] if k >= 1 else None)
            if not x or not p:
                return None
            tr.append(max(x[1] - x[2], abs(x[1] - p[3]), abs(x[2] - p[3])))
        return sum(tr) / len(tr)

    def mom(s, i):
        a, b = c(s, i), c(s, i - L)
        return a / b - 1 if a and b else None

    def ranks(i, u):
        v = [(m, s) for s in u if (m := mom(s, i)) is not None]
        v.sort()
        k = max(1, int(round(len(v) * DEC)))
        return v, k

    for i, t in enumerate(grid):
        if i < HIST:
            continue
        # 1) returns of bar i for positions held from close i-1
        if t >= EVAL0:
            r_at, cost = 0.0, 0.0
            for s, p in list(pos.items()):
                x, pc = S[s][i], c(s, i - 1)
                w = WL if p["side"] > 0 else WS
                if not x or not pc:  # no more bars: exit at last close
                    trades.append((p["t0"], p["side"], p["ret"] - 2 * SIDE_COST * 100))
                    cost += w * SIDE_COST; del pos[s]; continue
                o, h, lo, cl = x[0], x[1], x[2], x[3]
                hit = (lo <= p["stop"]) if p["side"] > 0 else (h >= p["stop"])
                px = (min(o, p["stop"]) if p["side"] > 0 else max(o, p["stop"])) if hit else cl
                rr = p["side"] * (px / pc - 1)
                r_at += w * rr
                p["ret"] = ((1 + p["ret"] / 100) * (1 + rr) - 1) * 100
                p["n"] += 1
                if hit or p["n"] >= MAXH:
                    trades.append((p["t0"], p["side"], p["ret"] - 2 * SIDE_COST * 100))
                    cost += w * SIDE_COST; del pos[s]
            at_r.append((t, r_at - cost))
            expo.append((t, sum(WL if p["side"] > 0 else WS for p in pos.values())))
            r = sum(w * (c(s, i) / c(s, i - 1) - 1) for s, w in b1w.items() if c(s, i) and c(s, i - 1))
            b1_r.append((t, r))
            r = sum(w * (c(s, i) / c(s, i - 1) - 1) for s, w in eww.items() if c(s, i) and c(s, i - 1))
            ew_r.append((t, r))
        # 2) weekly universe at Monday 00:00
        dtt = datetime.fromtimestamp(t / 1000, timezone.utc)
        if not univ or (dtt.weekday() == 0 and dtt.hour == 0):
            vol = []
            for s in S:
                hist = [S[s][k] for k in range(i - HIST, i)]
                if all(hist):
                    vol.append((sum(x[4] for x in hist), s))
            vol.sort(reverse=True)
            univ = [s for _, s in vol[:TOPN]]
            if dtt.weekday() == 0 and dtt.hour == 0 and t >= EVAL0 - BAR:
                v, k = ranks(i, univ)
                nw = {}
                for _, s in v[-k:]:
                    nw[s] = nw.get(s, 0) + 0.70 / k
                for _, s in v[:k]:
                    nw[s] = nw.get(s, 0) - 0.30 / k
                turn = sum(abs(nw.get(s, 0) - b1w.get(s, 0)) for s in set(nw) | set(b1w))
                if b1_r:
                    b1_r[-1] = (b1_r[-1][0], b1_r[-1][1] - turn * SIDE_COST)
                b1w = nw
                ne = {s: 1 / len(univ) for s in univ}
                turn = sum(abs(ne.get(s, 0) - eww.get(s, 0)) for s in set(ne) | set(eww))
                if ew_r:
                    ew_r[-1] = (ew_r[-1][0], ew_r[-1][1] - turn * SIDE_COST)
                eww = ne
        # 3) AT: update stops, new entries at close i
        for s, p in pos.items():
            a, cl = atr(s, i), c(s, i)
            if a and cl:
                if p["side"] > 0:
                    p["best"] = max(p["best"], cl); p["stop"] = max(p["stop"], p["best"] - KATR * a)
                else:
                    p["best"] = min(p["best"], cl); p["stop"] = min(p["stop"], p["best"] + KATR * a)
        if t >= EVAL0 - BAR and t < END:
            v, k = ranks(i, univ)
            new_cost = 0.0
            for side, sel in ((1, v[-k:]), (-1, v[:k])):
                for m, s in sel:
                    if s in pos or (side > 0 and m <= 0) or (side < 0 and m >= 0):
                        continue
                    a, cl = atr(s, i), c(s, i)
                    if not a or not cl:
                        continue
                    pos[s] = {"side": side, "t0": t, "best": cl, "stop": cl - side * KATR * a, "ret": 0.0, "n": 0}
                    new_cost += (WL if side > 0 else WS) * SIDE_COST
            if at_r:
                at_r[-1] = (at_r[-1][0], at_r[-1][1] - new_cost)
    return at_r, b1_r, ew_r, trades, expo


def weekly(series):
    W = {}
    for t, r in series:
        d = datetime.fromtimestamp(t / 1000, timezone.utc)
        wk = (t - ((d.weekday() * 24 + d.hour) * 3600 * 1000)) // 1000 * 1000  # Monday 00:00 of that bar's week
        W[wk] = W.get(wk, 1.0) * (1 + r)
    return {k: (v - 1) * 100 for k, v in sorted(W.items())}


def stats(W, keys):
    v = [W[k] for k in keys]
    a = [W[k] for k in keys if k < SPLIT]
    b = [W[k] for k in keys if k >= SPLIT]
    def sh(x):
        if len(x) < 3:
            return None
        m = sum(x) / len(x); sd = math.sqrt(sum((y - m) ** 2 for y in x) / (len(x) - 1)) or 1e-12
        return round(m / sd * math.sqrt(52), 2)
    eq, pk, dd = 1.0, 1.0, 0.0
    for x in v:
        eq *= 1 + x / 100; pk = max(pk, eq); dd = min(dd, eq / pk - 1)
    return {"n": len(v), "mean": round(sum(v) / len(v), 3), "A": round(sum(a) / len(a), 3), "B": round(sum(b) / len(b), 3),
            "sharpe": sh(v), "sharpeA": sh(a), "sharpeB": sh(b), "total": round((eq - 1) * 100, 1), "maxdd": round(dd * 100, 1)}


def main(md, js):
    D = load()
    if "BTCUSDT" not in D:
        note("data", "no BTCUSDT 6h files — abort", "error"); sys.exit(1)
    t0 = min(t for r in D.values() for t in r)
    grid = list(range(t0, END + BAR, BAR))
    note("data", f"{len(D)} symbols with 6h bars, grid {len(grid)} bars")
    btc = [(t, D["BTCUSDT"][t][3] / D["BTCUSDT"][t - BAR][3] - 1) for t in grid if t >= EVAL0 and t in D["BTCUSDT"] and t - BAR in D["BTCUSDT"]]
    out, lines = {"lookbacks": {}}, []
    verdict = {}
    for L in LOOKS:
        at_r, b1_r, ew_r, trades, expo = run(D, grid, L)
        WA, WB, WE, WBT = weekly(at_r), weekly(b1_r), weekly(ew_r), weekly(btc)
        keys = [k for k in WA if k in WB and k in WE and EVAL0 <= k <= END - 7 * 24 * 3600 * 1000]
        diff = {k: WA[k] - WB[k] for k in keys}
        sA, sB, sE, sT, sD = stats(WA, keys), stats(WB, keys), stats(WE, keys), stats(WBT, [k for k in keys if k in WBT]), stats(diff, keys)
        tD = tstat([diff[k] for k in keys])
        # beta of AT weekly to EW weekly
        xa, xe = [WA[k] for k in keys], [WE[k] for k in keys]
        me, ma = sum(xe) / len(xe), sum(xa) / len(xa)
        beta = sum((e - me) * (a - ma) for e, a in zip(xe, xa)) / (sum((e - me) ** 2 for e in xe) or 1e-12)
        tl = [r for t, s, r in trades if s > 0 and t >= EVAL0]
        ts_ = [r for t, s, r in trades if s < 0 and t >= EVAL0]
        ex = [e for _, e in expo]
        ok = sA["A"] > 0 and sA["B"] > 0 and sD["A"] > 0 and sD["B"] > 0 and (tD or 0) >= TCRIT
        verdict[L] = ok
        out["lookbacks"][L] = {"AT": sA, "B1": sB, "EW": sE, "BTC": sT, "AT_minus_B1": sD, "t_diff": round(tD or 0, 2),
                               "beta_AT_EW": round(beta, 2), "trades_long": len(tl), "trades_short": len(ts_),
                               "mean_long_net": round(sum(tl) / len(tl), 2) if tl else None,
                               "mean_short_net": round(sum(ts_) / len(ts_), 2) if ts_ else None,
                               "win_long": round(sum(r > 0 for r in tl) / len(tl) * 100) if tl else None,
                               "win_short": round(sum(r > 0 for r in ts_) / len(ts_) * 100) if ts_ else None,
                               "gross_expo": round(sum(ex) / len(ex), 2) if ex else None, "pass": ok}
        note(f"L={L}", f"AT {sA} | B1 {sB} | EW {sE} | AT-B1 {sD} t {tD and round(tD, 2)} | beta {beta:.2f} | "
             f"longs {len(tl)} {out['lookbacks'][L]['mean_long_net']}% shorts {len(ts_)} {out['lookbacks'][L]['mean_short_net']}% | pass {ok}")
    prim = verdict[PRIMARY]
    contra = [L for L in LOOKS if L != PRIMARY and out["lookbacks"][L]["AT_minus_B1"]["mean"] < 0]
    final = prim and not contra
    out["verdict"] = {"pass": final, "primary": prim, "contradicting": contra}
    note("verdict", f"PASS={final} (primary L=28 {prim}; contradicting lookbacks {contra})", "notice" if final else "warning")
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)

    def row(name, s):
        return f"| {name} | {s['mean']:+.3f} | {s['A']:+.3f} | {s['B']:+.3f} | {s['sharpe']} | {s['total']:+.1f} | {s['maxdd']:.1f} |"
    L_ = []
    L_ += ["# П. 366 — AdaptiveTrend без подбора параметров (06.12.2026)", "",
           "Скрипт `scripts/research/adaptive_trend366.py`, правила записаны в нём до прогона (06.12 01:25 UTC). Данные: data.binance.vision, "
           "6ч свечи всех USDT-перпетуалов архива (снятые с торгов включены), вселенная — топ-150 по обороту за 28 дней, пересчёт по понедельникам. "
           "Издержки 0.10 % за круг, фандинг не учтён. Оценка 01.12.2024–30.11.2026, половины A / B по 01.12.2025. "
           "AT: вход при попадании в верхний / нижний дециль импульса за L баров, выход трейлингом 2.5 ATR(14) или через 30 дней; веса 70/30. "
           "B1: простой недельный импульс топ/низ дециля, те же 70/30. EW: равновесный лонг вселенной.", "",
           f"**Итог: {'ПРОШЛО' if final else 'НЕ ПРОШЛО'}** (основной L = 28 баров / 7 дней: {'да' if prim else 'нет'}; "
           f"противоречат: {', '.join(map(str, contra)) or 'нет'}). Порог: AT > 0 в обеих половинах и AT − B1 > 0 в обеих половинах при t ≥ 2.40.", ""]
    for L in LOOKS:
        o = out["lookbacks"][L]
        L_ += [f"## L = {L} баров ({L * 6 // 24} дн.)", "",
               "| ряд (неделя, %) | среднее | A | B | Шарп/год | итог 2 г., % | макс. просадка, % |", "|---|---|---|---|---|---|---|",
               row("AT", o["AT"]), row("B1 простой импульс", o["B1"]), row("EW лонг вселенной", o["EW"]), row("BTC", o["BTC"]),
               row("AT − B1", o["AT_minus_B1"]), "",
               f"t(AT − B1) = {o['t_diff']}; Шарп не зависит от загрузки — сравнение AT и B1 по Шарпу честное и при разной загрузке; бета AT к EW = {o['beta_AT_EW']}; средняя валовая загрузка AT = {o['gross_expo']}. "
               f"Сделки AT: лонги {o['trades_long']} (среднее {o['mean_long_net']} %, в плюсе {o['win_long']} %), "
               f"шорты {o['trades_short']} (среднее {o['mean_short_net']} %, в плюсе {o['win_short']} %).", ""]
    open(md, "w").write("\n".join(L_) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
