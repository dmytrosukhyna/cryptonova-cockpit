"""Researcher deep study 08.12.2026 09:30 Kyiv — backlog item 371: rule-based pairs trading on Binance USDT perpetuals.

Source: Lebiedź, Ślepaczuk (arXiv 2606.04574) — cointegrated pairs of the top-100 perpetuals on 1h bars, monthly formation,
±2σ entry, exit at the mean, plus a PPO-LSTM agent (p ≈ 0.06). We test ONLY the rule base, on our costs, 2 years, both halves.

RULES — fixed in this file BEFORE the first run (08.12.2026 07:15 UTC), no tuning afterwards:
  data      : data.binance.vision USDⓈ-M monthly 1h klines, every USDT perpetual in the archive (S3 listing, delisted included),
              2024-11 .. 2026-11. Trading months 2024-12 .. 2026-11; halves A = 2024-12..2025-11, B = 2025-12..2026-11.
  exclude   : non-USDT, quarterlies ("_"), USDC/FDUSD/BUSD/TUSD/USDP/DAI, BTCDOM/DEFI index, XAU/XAG.
  formation : the calendar month before each trading month. Universe = symbols with closes on >= 98 % of the month's hours,
              top 100 by quote volume in that month (gaps forward-filled). For every ordered pair (a, b): OLS of log a on log b
              (intercept) -> beta, residual e; Engle-Granger ADF on e (no constant, 1 lag) -> t. Keep t < -3.34 (5 % EG critical),
              sort by t ascending, take greedily the best K pairs with every coin used at most once.
  trading   : z_t = (e_t - mean_form) / sd_form with the formation alpha/beta (fixed for the month), at every 1h close.
              Flat: z >= +2 -> short the spread (short a, long beta·b); z <= -2 -> long the spread. Exit when z crosses 0.
              Forced exit at the last close of the trading month. If a leg has no bar any more (delisted) -> exit at its last close.
              Pair return per bar = pos · (r_a − beta·r_b) / (1 + |beta|)  (gross = 1 per pair), simple close-to-close returns.
              Portfolio = K equal slots of 1/K. Costs 0.05 % per side on the pair gross (0.10 % round trip); funding ignored.
  variants  : V0 PRIMARY K = 10, in 2.0, out 0, no stop.  Robustness (must not contradict = 2-year mean < 0):
              V1 = V0 + stop at |z| >= 4 (no re-entry in that pair until |z| < 2), V2 = entry 2.5, V3 = K = 20.
  placebo   : the same V0 rule on K = 10 RANDOM disjoint pairs of the same universe (beta and z from the same formation OLS,
              no ADF filter), 20 seeds -> average. Separates "cointegration selection" from generic short-term reversal.
  PASS      : V0 weekly (Mon->Mon) net mean > 0 in both halves AND t >= 2.0 over the 2 years AND V0 − placebo > 0 in both halves
              AND no robustness variant with a negative 2-year mean.
  description: trades, win %, mean net per trade, share of forced month-end exits, share of selected pairs that still pass
              ADF in their trading month (formation beta), most frequent pairs (to see stock perps or same-family coins).

usage (research-analyze workflow, the npz argument is ignored):  python scripts/pairs371.py okx15m.npz --md results.md
"""
import csv, io, json, math, os, random, re, sys, time, urllib.error, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import numpy as np

VISION = "https://data.binance.vision/data/futures/um/monthly/klines"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
CACHE = os.environ.get("PT_CACHE", "/tmp/ptcache")
MONTHS = [f"{y}-{m:02d}" for y in (2024, 2025, 2026) for m in range(1, 13) if "2024-11" <= f"{y}-{m:02d}" <= "2026-11"]
H = 3600 * 1000
T0 = int(datetime(2024, 11, 1, tzinfo=timezone.utc).timestamp() * 1000)
T1 = int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
SPLIT = int(datetime(2025, 12, 1, tzinfo=timezone.utc).timestamp() * 1000)
TOPN, COVER, EGCRIT, SIDE_COST, TCRIT = 100, 0.98, -3.34, 0.0005, 2.0
EXCL = re.compile(r"^(USDC|FDUSD|BUSD|TUSD|USDP|DAI|BTCDOM|DEFI|XAU|XAG)USDT$")
VARIANTS = {"V0": dict(K=10, zin=2.0, stop=None), "V1": dict(K=10, zin=2.0, stop=4.0),
            "V2": dict(K=10, zin=2.5, stop=None), "V3": dict(K=20, zin=2.0, stop=None)}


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
    loc = os.path.join(CACHE, f"{sym}-1h-{mo}.zip")
    if os.path.exists(loc):
        return job, loc
    if os.path.exists(loc + ".none"):
        return job, None
    s, b = http(f"{VISION}/{sym}/1h/{sym}-1h-{mo}.zip", binary=True)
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
        out.append((t, float(r[4]), float(r[7])))
    return out


def load():
    os.makedirs(CACHE, exist_ok=True)
    syms = symbols()
    note("data", f"{len(syms)} USDT perpetual symbols in the archive")
    n = (T1 - T0) // H
    C = np.full((n, len(syms)), np.nan); V = np.zeros((n, len(syms)))
    idx = {s: j for j, s in enumerate(syms)}
    jobs = [(s, m) for s in syms for m in MONTHS]
    with ThreadPoolExecutor(48) as ex:
        for (sym, mo), loc in ex.map(fetch, jobs):
            if not loc:
                continue
            j = idx[sym]
            for t, c, qv in parse(loc):
                i = (t - T0) // H
                if 0 <= i < n and c > 0:
                    C[i, j] = c; V[i, j] = qv
    keep = [j for j in range(len(syms)) if np.isfinite(C[:, j]).any()]
    return [syms[j] for j in keep], C[:, keep], V[:, keep]


def month_bounds():
    out = []
    for mo in MONTHS:
        y, m = map(int, mo.split("-"))
        a = int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp() * 1000)
        b = int(datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
        out.append((mo, (a - T0) // H, (b - T0) // H))
    return out


def ffill(X):
    X = X.copy()
    for i in range(1, len(X)):
        m = np.isnan(X[i]); X[i, m] = X[i - 1, m]
    return X


def eg_all(L):
    """L: T x N log prices (no nan). Returns beta[N,N] (row a on col b), alpha, resid mean/sd, ADF t[N,N]."""
    T, N = L.shape
    Lc = L - L.mean(0)
    var = (Lc ** 2).sum(0)
    cov = Lc.T @ Lc
    beta = cov / var[None, :]  # beta[a,b] = cov(a,b)/var(b)
    alpha = L.mean(0)[:, None] - beta * L.mean(0)[None, :]
    tst = np.full((N, N), np.inf); sd = np.zeros((N, N))
    for b in range(N):
        E = Lc - Lc[:, [b]] * beta[:, b][None, :]  # T x N residuals (mean 0)
        dE = np.diff(E, axis=0)
        y, x1, x2 = dE[1:], E[1:-1], dE[:-1]
        s11, s22, s12 = (x1 * x1).sum(0), (x2 * x2).sum(0), (x1 * x2).sum(0)
        s1y, s2y = (x1 * y).sum(0), (x2 * y).sum(0)
        det = s11 * s22 - s12 ** 2
        with np.errstate(divide="ignore", invalid="ignore"):
            g = (s22 * s1y - s12 * s2y) / det
            ph = (s11 * s2y - s12 * s1y) / det
            res = y - x1 * g - x2 * ph
            s2 = (res ** 2).sum(0) / (len(y) - 2)
            se = np.sqrt(s2 * s22 / det)
            t = g / se
        t[b] = np.inf
        tst[:, b] = np.where(np.isfinite(t), t, np.inf)
        sd[:, b] = E.std(0)
    return beta, alpha, sd, tst


def select(tst, K, used=None):
    N = tst.shape[0]
    order = np.argsort(tst, axis=None)
    used, out = set(), []
    for f in order:
        a, b = divmod(int(f), N)
        if tst[a, b] >= EGCRIT:
            break
        if a in used or b in used or a == b:
            continue
        out.append((a, b)); used |= {a, b}
        if len(out) >= K:
            break
    return out


def adf_t(e):
    dE = np.diff(e); y, x1, x2 = dE[1:], e[1:-1] - e[1:-1].mean(), dE[:-1]
    s11, s22, s12 = (x1 * x1).sum(), (x2 * x2).sum(), (x1 * x2).sum()
    det = s11 * s22 - s12 ** 2
    if det <= 0:
        return 0.0
    g = (s22 * (x1 * y).sum() - s12 * (x2 * y).sum()) / det
    ph = (s11 * (x2 * y).sum() - s12 * (x1 * y).sum()) / det
    res = y - x1 * g - x2 * ph
    se = math.sqrt((res ** 2).sum() / (len(y) - 2) * s22 / det) or 1e-12
    return g / se


def trade_pair(Ca, Cb, avail_a, avail_b, alpha, beta, mu, sd, zin, stop):
    """Ca/Cb: closes over the trading month (ffilled); avail: real bar present up to the coin's last bar.
    Returns per-bar pair returns (gross-1 basis, net of costs) and trade list (net %, forced)."""
    n = len(Ca)
    r = np.zeros(n); trades = []
    pos, locked, cur = 0, False, 0.0
    g = 1 + abs(beta)
    for i in range(n):
        alive = avail_a[i] and avail_b[i]
        if pos != 0 and i > 0:
            ra, rb = Ca[i] / Ca[i - 1] - 1, Cb[i] / Cb[i - 1] - 1
            if alive:
                x = pos * (ra - beta * rb) / g
                r[i] += x; cur = (1 + cur) * (1 + x) - 1
        if not alive:
            if pos != 0:
                r[i] -= SIDE_COST; trades.append(((cur - 2 * SIDE_COST) * 100, True)); pos, cur = 0, 0.0
            continue
        z = (math.log(Ca[i]) - alpha - beta * math.log(Cb[i]) - mu) / sd
        last = i == n - 1
        if pos != 0:
            out = (pos > 0 and z >= 0) or (pos < 0 and z <= 0)
            st = stop is not None and abs(z) >= stop
            if out or st or last:
                r[i] -= SIDE_COST; trades.append(((cur - 2 * SIDE_COST) * 100, bool(last and not out and not st)))
                pos, cur = 0, 0.0
                if st:
                    locked = True
                continue
        if locked and abs(z) < zin:
            locked = False
        if pos == 0 and not locked and not last:
            if z >= zin:
                pos, cur = -1, 0.0; r[i] -= SIDE_COST
            elif z <= -zin:
                pos, cur = 1, 0.0; r[i] -= SIDE_COST
    return r, trades


def weekly(ts, rets):
    W = {}
    for t, x in zip(ts, rets):
        d = datetime.fromtimestamp(t / 1000, timezone.utc)
        wk = t - (d.weekday() * 24 + d.hour) * H
        W[wk] = W.get(wk, 1.0) * (1 + x)
    return {k: (v - 1) * 100 for k, v in sorted(W.items())}


def tstat(x):
    n = len(x)
    if n < 3:
        return 0.0
    m = sum(x) / n; sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-12
    return m / (sd / math.sqrt(n))


def stats(W, keys):
    v = [W[k] for k in keys]; a = [W[k] for k in keys if k < SPLIT]; b = [W[k] for k in keys if k >= SPLIT]
    def sh(x):
        if len(x) < 3:
            return None
        m = sum(x) / len(x); s = math.sqrt(sum((y - m) ** 2 for y in x) / (len(x) - 1)) or 1e-12
        return round(m / s * math.sqrt(52), 2)
    eq, pk, dd = 1.0, 1.0, 0.0
    for x in v:
        eq *= 1 + x / 100; pk = max(pk, eq); dd = min(dd, eq / pk - 1)
    return {"n": len(v), "mean": round(sum(v) / len(v), 3), "A": round(sum(a) / max(1, len(a)), 3),
            "B": round(sum(b) / max(1, len(b)), 3), "t": round(tstat(v), 2), "tA": round(tstat(a), 2), "tB": round(tstat(b), 2),
            "sharpe": sh(v), "total": round((eq - 1) * 100, 1), "maxdd": round(dd * 100, 1)}


def main(md):
    syms, C, V = load()
    n = C.shape[0]
    ts = [T0 + i * H for i in range(n)]
    note("data", f"{len(syms)} symbols with 1h bars, {n} hours")
    if "BTCUSDT" not in syms:
        note("data", "no BTCUSDT — abort", "error"); sys.exit(1)
    last_real = np.array([np.where(np.isfinite(C[:, j]))[0].max() for j in range(C.shape[1])])
    CF = ffill(C)
    mb = month_bounds()
    port = {k: np.zeros(n) for k in VARIANTS}
    plc = np.zeros(n); NSEED = 20
    tr = {k: [] for k in VARIANTS}
    still, pairfreq, nsel, ncand = [], {}, [], []
    for mi in range(1, len(mb)):
        fmo, fa, fb = mb[mi - 1]; tmo, ta, tb = mb[mi]
        cover = np.isfinite(C[fa:fb]).mean(0)
        ok = np.where(cover >= COVER)[0]
        vol = V[fa:fb, ok].sum(0)
        uni = ok[np.argsort(-vol)[:TOPN]]
        L = np.log(CF[fa:fb][:, uni])
        if np.isnan(L).any():
            good = ~np.isnan(L).any(0); uni = uni[good]; L = L[:, good]
        beta, alpha, sd, tst = eg_all(L)
        mu = 0.0  # residual mean in formation is 0 by OLS
        ncand.append(int((tst < EGCRIT).sum()))
        sel_all = select(tst, 20)
        nsel.append(len(sel_all))
        for a, b in sel_all[:10]:
            key = f"{syms[uni[a]][:-4]}/{syms[uni[b]][:-4]}"; pairfreq[key] = pairfreq.get(key, 0) + 1
        for name, cfg in VARIANTS.items():
            for a, b in sel_all[:cfg["K"]]:
                ja, jb = uni[a], uni[b]
                Ca, Cb = CF[ta:tb, ja], CF[ta:tb, jb]
                av_a = np.arange(ta, tb) <= last_real[ja]; av_b = np.arange(ta, tb) <= last_real[jb]
                r, t_ = trade_pair(Ca, Cb, av_a, av_b, alpha[a, b], beta[a, b], mu, sd[a, b], cfg["zin"], cfg["stop"])
                port[name][ta:tb] += r / cfg["K"]
                tr[name] += [(tmo, x, f) for x, f in t_]
                if name == "V0":
                    e = np.log(Ca) - alpha[a, b] - beta[a, b] * np.log(Cb)
                    still.append(adf_t(e) < EGCRIT)
        rng = random.Random(371 * 100 + mi)
        for s in range(NSEED):
            perm = list(range(len(uni))); rng.shuffle(perm)
            for k in range(10):
                a, b = perm[2 * k], perm[2 * k + 1]
                ja, jb = uni[a], uni[b]
                Ca, Cb = CF[ta:tb, ja], CF[ta:tb, jb]
                av_a = np.arange(ta, tb) <= last_real[ja]; av_b = np.arange(ta, tb) <= last_real[jb]
                r, _ = trade_pair(Ca, Cb, av_a, av_b, alpha[a, b], beta[a, b], 0.0, sd[a, b], 2.0, None)
                plc[ta:tb] += r / 10 / NSEED
        note(f"month {tmo}", f"universe {len(uni)}, EG-cointegrated ordered pairs {ncand[-1]}, selected {len(sel_all)}; "
             f"V0 month {(np.prod(1 + port['V0'][ta:tb]) - 1) * 100:+.2f} %, placebo {(np.prod(1 + plc[ta:tb]) - 1) * 100:+.2f} %")
    e0 = mb[1][1]
    W = {k: weekly(ts[e0:], port[k][e0:]) for k in VARIANTS}
    WP = weekly(ts[e0:], plc[e0:])
    btc = CF[:, syms.index("BTCUSDT")]
    WB = weekly(ts[e0 + 1:], (btc[e0 + 1:] / btc[e0:-1] - 1))
    keys = [k for k in W["V0"] if k in WP and k + 7 * 24 * H <= T1 and k >= ts[e0]]
    S = {k: stats(W[k], keys) for k in VARIANTS}
    SP = stats(WP, keys); SB = stats(WB, [k for k in keys if k in WB])
    D = {k: W["V0"][k] - WP[k] for k in keys}; SD = stats(D, keys)
    contra = [k for k in ("V1", "V2", "V3") if S[k]["mean"] < 0]
    v0 = S["V0"]
    prim = v0["A"] > 0 and v0["B"] > 0 and v0["t"] >= TCRIT and SD["A"] > 0 and SD["B"] > 0
    final = prim and not contra
    def trs(name):
        x = [v for _, v, _ in tr[name]]
        f = [f for _, _, f in tr[name]]
        return {"n": len(x), "mean": round(sum(x) / max(1, len(x)), 3), "win": round(100 * sum(v > 0 for v in x) / max(1, len(x))),
                "forced": round(100 * sum(f) / max(1, len(f)))}
    T = {k: trs(k) for k in VARIANTS}
    top = sorted(pairfreq.items(), key=lambda x: -x[1])[:12]
    st = round(100 * sum(still) / max(1, len(still)))
    summ = (f"ИТОГ п.371: {'ПРОШЛО' if final else 'НЕ ПРОШЛО'}. V0 неделя {v0['mean']:+.3f} % (A {v0['A']:+.3f} / B {v0['B']:+.3f}, "
            f"t {v0['t']}), Шарп {v0['sharpe']}, итог 2 г. {v0['total']:+.1f} %, просадка {v0['maxdd']} %; плацебо (случайные пары) "
            f"{SP['mean']:+.3f} (A {SP['A']:+.3f} / B {SP['B']:+.3f}); V0−плацебо {SD['mean']:+.3f} (A {SD['A']:+.3f} / B {SD['B']:+.3f}, t {SD['t']}); "
            f"V1 стоп4 {S['V1']['mean']:+.3f}, V2 вход2.5 {S['V2']['mean']:+.3f}, V3 K20 {S['V3']['mean']:+.3f}; противоречат {contra or 'нет'}. "
            f"Сделки V0 {T['V0']['n']}, среднее {T['V0']['mean']:+.3f} %, в плюсе {T['V0']['win']} %, принудительно в конце месяца {T['V0']['forced']} %; "
            f"пары коинтегрированы и в месяце торговли {st} %.")
    note("SUMMARY", summ, "notice" if final else "warning")
    out = {"summary": summ, "variants": S, "placebo": SP, "v0_minus_placebo": SD, "btc": SB, "trades": T, "still_coint_pct": st,
           "top_pairs": top, "cand_per_month": ncand, "selected_per_month": nsel, "pass": final, "contradicting": contra}
    print(json.dumps(out, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    def row(name, s):
        return f"| {name} | {s['mean']:+.3f} | {s['A']:+.3f} | {s['B']:+.3f} | {s['t']} | {s['sharpe']} | {s['total']:+.1f} | {s['maxdd']:.1f} |"
    lines = [f"# П. 371 — парный трейдинг (правило-база), результаты", "", summ, "",
             "| ряд (неделя, %) | среднее | A | B | t | Шарп/год | итог 2 г., % | просадка, % |", "|---|---|---|---|---|---|---|---|",
             row("V0 K10 ±2σ→0", S["V0"]), row("V1 + стоп z≥4", S["V1"]), row("V2 вход ±2.5σ", S["V2"]), row("V3 K20", S["V3"]),
             row("плацебо: случайные пары", SP), row("V0 − плацебо", SD), row("BTC держать", SB), "",
             "Сделки: " + "; ".join(f"{k} n {v['n']}, среднее {v['mean']:+.3f} %, в плюсе {v['win']} %, в конце месяца {v['forced']} %" for k, v in T.items()), "",
             f"Кандидатов (EG t < −3.34, упорядоченные пары) по месяцам: {ncand}; отобрано (≤20): {nsel}.", "",
             "Частые пары (V0, месяцев): " + ", ".join(f"{p} {c}" for p, c in top)]
    open(md, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[a.index("--md") + 1] if "--md" in a else "results.md")
