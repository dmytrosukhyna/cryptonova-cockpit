"""«Импульс BTC → рынок» study (owner 03.12.2026 14:03 / 14:07). Research only; rules fixed before the run.
Data: Binance USDT-M 1m klines (data.binance.vision monthly archives 2024-12 → last month + the daily archives of this month) for
BTC, ETH, SOL and the 30 coins; today's 1m bars from OKX for the replay.
 1) coupling: rolling 30-day correlation and beta to BTC on 1m / 15m / 1h returns; the share of coins moving with BTC on BTC
    moves > 1% in 15 min; the lead / lag (cross-correlation of 1m returns, and how much of the alt's 15-min move is done at t)
 2) the trigger grid: BTC moves {0.5…2.5}% within {1…60} min, and the volatility-normalised z = move / (σ1m·√w) ≥ {3,4,5,6};
    both directions; one trigger per direction per 60 min. Trades: BTC, ETH, SOL or the top-5-beta alts at the next 1m open;
    stops: the move's origin, 1×ATR, 2×ATR (ATR = σ1m·√15 · price); exits: 15m / 1h / 4h, 2R (max 4h), a 1R trail (max 4h).
    Costs: taker 0.05% a side + slippage 0.05% a side (alts: slippage 0.10%). Bonferroni over all variants; walk-forward fit 6
    months → test the next 3; the last 3 and 6 months separately.
 3) «2.5% в час — поздно?»: BTC drops reaching ≥ 4% within 4 h — the minute and % at which each threshold first fired; the false
    alarm rate (no further continuation in the next 60 min) and the daily frequency → the watchdog tiers.
Usage: impulse_study.py OUT.json   (prints ::notice annotations)"""
import io, json, math, os, sys, time, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP",
         "ATOM", "INJ", "ETC", "FIL", "UNI", "AAVE", "XLM", "HBAR", "FET", "ICP", "TIA", "SEI"]
T0 = int(pd.Timestamp("2024-12-01", tz="UTC").timestamp() * 1000)
MIN = 60_000
FEE, SLIP, SLIP_ALT = 0.05, 0.05, 0.10
A_GRID = [0.5, 0.75, 1.0, 1.5, 2.0, 2.5]
W_GRID = [1, 2, 3, 5, 10, 15, 30, 60]
Z_GRID = [3, 4, 5, 6]
UA = {"User-Agent": "cnq-research"}


def note(title, msg):
    print(f"::notice title={title}::" + msg.replace("%", "%25").replace("\n", "%0A"), flush=True)


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            if getattr(e, "code", None) == 404:
                return None
            time.sleep(2 + i * 3)
    return None


def one(coin, kind, tag):
    b = get(f"https://data.binance.vision/data/futures/um/{kind}/klines/{coin}USDT/1m/{coin}USDT-1m-{tag}.zip")
    if not b:
        return None
    z = zipfile.ZipFile(io.BytesIO(b))
    raw = z.read(z.namelist()[0])
    df = pd.read_csv(io.BytesIO(raw), header=None, usecols=[0, 1, 2, 3, 4], names=["t", "o", "h", "l", "c"], dtype=str)
    df = df[df["t"].str.isdigit()]
    return df.astype({"t": "int64", "o": "float32", "h": "float32", "l": "float32", "c": "float32"})


def load():
    now = pd.Timestamp.utcnow()
    months = [m.strftime("%Y-%m") for m in pd.period_range("2024-12", (now - pd.offsets.MonthBegin(1)).strftime("%Y-%m"), freq="M")]
    days = [d.strftime("%Y-%m-%d") for d in pd.date_range(now.strftime("%Y-%m-01"), (now - pd.Timedelta(days=1)).strftime("%Y-%m-%d"))]
    jobs = [(c, "monthly", m) for c in COINS for m in months] + [(c, "daily", d) for c in COINS for d in days]
    with ThreadPoolExecutor(24) as ex:
        res = list(ex.map(lambda j: (j, one(*j)), jobs))
    # a missing last month (not yet published) → its daily archives
    miss = sorted({m for (c, k, m), df in res if df is None and k == "monthly" and m == months[-1]})
    if miss:
        ds = [d.strftime("%Y-%m-%d") for d in pd.date_range(months[-1] + "-01", pd.Period(months[-1]).end_time.strftime("%Y-%m-%d"))]
        with ThreadPoolExecutor(24) as ex:
            res += list(ex.map(lambda j: (j, one(*j)), [(c, "daily", d) for c in COINS for d in ds]))
    t_end = max(int(df["t"].max()) for _, df in res if df is not None)
    M = (t_end - T0) // MIN + 1
    X = np.full((len(COINS), 4, M), np.nan, dtype=np.float32)
    for (c, _, _), df in res:
        if df is None:
            continue
        i = ((df["t"].values - T0) // MIN).astype(np.int64)
        ok = (i >= 0) & (i < M)
        k = COINS.index(c)
        for f, col in enumerate("ohlc"):
            X[k, f, i[ok]] = df[col].values[ok]
    return X, M


def okx_today():
    """today's 1m bars from OKX (history-candles, paged) → {coin: [(t, o, h, l, c)]}"""
    day0 = int(pd.Timestamp.utcnow().normalize().timestamp() * 1000)
    out = {}
    for c in COINS:
        rows, after = [], ""
        for _ in range(20):
            b = get(f"https://www.okx.com/api/v5/market/history-candles?instId={c}-USDT-SWAP&bar=1m&limit=100" + (f"&after={after}" if after else ""))
            d = (json.loads(b or b"{}").get("data") or []) if b else []
            if not d:
                break
            rows += d
            after = d[-1][0]
            if int(after) <= day0:
                break
            time.sleep(0.12)
        out[c] = sorted({int(r[0]): (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in rows if int(r[0]) >= day0 - 300 * MIN}.values())
    return out


def ffill(a):
    m = np.isnan(a)
    idx = np.where(~m, np.arange(len(a)), 0)
    np.maximum.accumulate(idx, out=idx)
    return a[idx]


def stt(xs):
    xs = np.asarray([x for x in xs if x == x], dtype=float)
    if len(xs) < 2:
        return {"n": int(len(xs))}
    sd = xs.std(ddof=1)
    return {"n": int(len(xs)), "mean": round(float(xs.mean()), 3), "win": round(float((xs > 0).mean()), 2),
            "t": round(float(xs.mean() / (sd / math.sqrt(len(xs)))), 2) if sd > 0 else 0.0, "sum": round(float(xs.sum()), 1)}


# ── 1) coupling ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def coupling(C, M):
    lc = np.log(C)
    out = {}
    day = 1440
    for name, step in (("1m", 1), ("15m", 15), ("1h", 60)):
        r = lc[:, step::step] - lc[:, :-step:step][:, : lc[:, step::step].shape[1]]
        win = 30 * day // step
        b = r[0]
        res = {}
        for k, c in enumerate(COINS[1:], 1):
            a = r[k]
            cs, bs = [], []
            for e in range(win, r.shape[1] + 1, max(1, (7 * day) // step)):   # weekly samples of the rolling 30-day window
                x, y = b[e - win:e], a[e - win:e]
                ok = ~(np.isnan(x) | np.isnan(y))
                if ok.sum() < win * 0.6:
                    continue
                x, y = x[ok], y[ok]
                vx = x.var()
                cs.append(float(np.corrcoef(x, y)[0, 1]))
                bs.append(float(((x - x.mean()) * (y - y.mean())).mean() / vx) if vx > 0 else np.nan)
            res[c] = {"corr_med": round(float(np.nanmedian(cs)), 2) if cs else None, "corr_last": round(cs[-1], 2) if cs else None,
                      "beta_med": round(float(np.nanmedian(bs)), 2) if bs else None, "beta_last": round(bs[-1], 2) if bs else None}
        out[name] = res
    # the same-direction share on BTC 15-min moves > 1%, and the lead/lag
    c0 = C[0]
    r15 = c0[15:] / c0[:-15] - 1
    ev = []
    last = -10 ** 9
    for i in np.where(np.abs(r15) > 0.01)[0]:
        if i - last >= 60:
            ev.append(i + 15)
            last = i
    ev = [t for t in ev if t + 15 < M]
    same_at, same_15, done_frac, beta_ev = [], [], {c: [] for c in COINS[1:]}, {c: [] for c in COINS[1:]}
    for t in ev:
        sg = np.sign(c0[t] / c0[t - 15] - 1)
        rb = c0[t] / c0[t - 15] - 1
        ra = C[1:, t] / C[1:, t - 15] - 1
        ra15 = C[1:, t + 15] / C[1:, t - 15] - 1
        ok = ~np.isnan(ra)
        if ok.sum() < 10:
            continue
        same_at.append(float((np.sign(ra[ok]) == sg).mean()))
        ok2 = ~np.isnan(ra15)
        same_15.append(float((np.sign(ra15[ok2]) == sg).mean()))
        for j, c in enumerate(COINS[1:]):
            if ra15[j] == ra15[j] and abs(ra15[j]) > 1e-4 and np.sign(ra15[j]) == sg:
                done_frac[c].append(float(ra[j] / ra15[j]))
            if ra[j] == ra[j]:
                beta_ev[c].append(float(ra[j] / rb))
    r1 = np.diff(lc, axis=1)
    lag = {}
    for k, c in enumerate(COINS[1:], 1):
        x, y = r1[0], r1[k]
        cc = []
        for L in range(0, 6):
            xs, ys = x[: len(x) - L], y[L:]
            ok = ~(np.isnan(xs) | np.isnan(ys))
            cc.append(round(float(np.corrcoef(xs[ok], ys[ok])[0, 1]), 3))
        lag[c] = cc
    out["events_15m_gt1pct"] = {"n": len(same_at), "share_same_at_t": round(float(np.mean(same_at)), 2) if same_at else None,
                                "share_same_after_15m": round(float(np.mean(same_15)), 2) if same_15 else None,
                                "share_ge80pct_follow": round(float(np.mean([s >= 0.8 for s in same_at])), 2) if same_at else None}
    out["alt_move_done_at_trigger"] = {c: round(float(np.median(v)), 2) for c, v in done_frac.items() if v}
    out["event_beta"] = {c: round(float(np.median(v)), 2) for c, v in beta_ev.items() if v}
    out["lag_xcorr_1m_k0_5"] = lag
    return out


# ── 2) the grid ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def triggers(c0, sig, kind, x, w, d):
    """minutes t (bar close) where the BTC move over w minutes crosses the threshold in direction d; ≥ 60 min apart"""
    mv = np.full_like(c0, np.nan)
    mv[w:] = c0[w:] / c0[:-w] - 1
    if kind == "pct":
        hit = d * mv >= x / 100
    else:
        hit = d * mv / (sig * math.sqrt(w)) >= x
    hit = np.nan_to_num(hit, nan=0).astype(bool)
    idx = np.where(hit & ~np.roll(hit, 1))[0]
    out, last = [], -10 ** 9
    for i in idx:
        if i - last >= 60:
            out.append(int(i))
            last = i
    return np.array(out, dtype=np.int64)


def simulate(X, k, ev, w, d, sig_k, H=240):
    """trades on coin k for trigger minutes ev (direction d of the move = the trade side): entry at the next 1m open.
    → dict exit → (stop) → net % per trade arrays"""
    O, Hh, L, C = X[k]
    M = C.shape[0]
    ev = ev[(ev + 1 + H < M) & (ev - w >= 0)]
    if len(ev) == 0:
        return {}, ev
    e = O[ev + 1].astype(np.float64)
    ok = ~np.isnan(e)
    ev, e = ev[ok], e[ok]
    rng = ev[:, None] + 1 + np.arange(H)[None, :]
    hh, ll, cc = Hh[rng].astype(np.float64), L[rng].astype(np.float64), C[rng].astype(np.float64)
    cc = np.where(np.isnan(cc), e[:, None], cc)
    hh = np.where(np.isnan(hh), cc, hh)
    ll = np.where(np.isnan(ll), cc, ll)
    cost = 2 * FEE + 2 * (SLIP if k == 0 else SLIP_ALT)
    origin = C[ev - w].astype(np.float64)
    atr = sig_k[ev] * math.sqrt(15) * e
    stops = {"origin": np.abs(e - origin), "atr1": atr, "atr2": 2 * atr}
    res = {}
    for sn, risk in stops.items():
        risk = np.where((risk > 0) & ~np.isnan(risk), risk, np.nan)
        sp = e - d * risk                                         # the stop price (d=+1 long, −1 short)
        adverse = (ll <= sp[:, None]) if d > 0 else (hh >= sp[:, None])
        first_stop = np.where(adverse.any(1), adverse.argmax(1), H)
        fav = (d * (np.where(d > 0, hh, ll) - e[:, None]))           # favourable excursion per bar
        rr = {}
        for ex, n in (("15m", 15), ("1h", 60), ("4h", 240)):
            stopped = first_stop < n
            out = np.where(stopped, -risk, d * (cc[:, n - 1] - e))
            rr[ex] = out
        tgt = fav >= 2 * risk[:, None]
        first_tgt = np.where(tgt.any(1), tgt.argmax(1), H)
        rr["2R"] = np.where(first_stop <= first_tgt, np.where(first_stop < H, -risk, d * (cc[:, -1] - e)), 2 * risk)
        best = np.maximum.accumulate(fav, axis=1)
        trail_lvl = best - risk[:, None]                             # 1R trail on the favourable excursion
        adv_exc = d * (np.where(d > 0, ll, hh) - e[:, None])
        prev = np.concatenate([-risk[:, None], trail_lvl[:, :-1]], 1)
        hit_tr = adv_exc <= prev
        ft = np.where(hit_tr.any(1), hit_tr.argmax(1), H)
        rr["trail"] = np.where(ft < H, prev[np.arange(len(e)), np.minimum(ft, H - 1)], d * (cc[:, -1] - e))
        for ex, v in rr.items():
            res[(sn, ex)] = (v / e * 100 - cost, risk / e * 100)
    return res, ev


def main(outp):
    t_start = time.time()
    X, M = load()
    for k in range(len(COINS)):
        for f in range(4):
            X[k, f] = ffill(X[k, f]) if not np.isnan(X[k, f]).all() else X[k, f]
    C = X[:, 3]
    note("impulse data", f"{len(COINS)} coins, {M} minutes from 2024-12-01, coverage " +
         ", ".join(f"{c} {float((~np.isnan(C[k])).mean()):.2f}" for k, c in enumerate(COINS) if (~np.isnan(C[k])).mean() < 0.95) + f" · {time.time() - t_start:.0f}s")
    R = {"coupling": coupling(C, M)}
    cp = R["coupling"]
    note("impulse coupling", "corr med 1m/15m/1h · beta 1h · done@t:\n" + "\n".join(
        f"{c}: {cp['1m'][c]['corr_med']}/{cp['15m'][c]['corr_med']}/{cp['1h'][c]['corr_med']} β{cp['1h'][c]['beta_med']} last {cp['1h'][c]['corr_last']}/{cp['1h'][c]['beta_last']} done {cp['alt_move_done_at_trigger'].get(c)}"
        for c in COINS[1:]) + f"\nevents {cp['events_15m_gt1pct']}")
    note("impulse leadlag", "xcorr BTC(t)→alt(t+k) k=0..5:\n" + "\n".join(f"{c}: {v}" for c, v in cp["lag_xcorr_1m_k0_5"].items()))

    c0 = C[0].astype(np.float64)
    lr = np.diff(np.log(c0), prepend=np.nan)
    sig = pd.Series(lr).rolling(1440, min_periods=600).std().shift(1).values             # σ of 1m returns over the last 24 h
    sigs = []
    for k in range(len(COINS)):
        l_ = np.diff(np.log(C[k].astype(np.float64)), prepend=np.nan)
        sigs.append(pd.Series(l_).rolling(1440, min_periods=600).std().shift(1).values)
    tm = T0 + np.arange(M) * MIN
    day_n = M / 1440
    t_6m, t_3m = tm[-1] - 183 * 86_400_000, tm[-1] - 92 * 86_400_000
    betas = cp["1h"]
    top5 = [c for c, _ in sorted(((c, v["beta_med"] or 0) for c, v in betas.items() if c not in ("ETH", "SOL")), key=lambda x: -x[1])[:5]]
    trades = {}           # variant → (t array, net %, risk %)
    freq = {}
    specs = [("pct", a, w) for a in A_GRID for w in W_GRID] + [("z", z, w) for z in Z_GRID for w in W_GRID]
    for kind, x, w in specs:
        for d, dn in ((-1, "dn"), (1, "up")):
            ev = triggers(c0, sig, kind, x, w, d)
            freq[f"{kind}{x}/{w}m/{dn}"] = round(len(ev) / day_n, 3)
            for inst, ks in (("BTC", [0]), ("ETH", [1]), ("SOL", [2]), ("top5", [COINS.index(c) for c in top5])):
                acc = {}
                for k in ks:
                    res, evk = simulate(X, k, ev, w, d, sigs[k])
                    for key, (net, risk) in res.items():
                        a = acc.setdefault(key, [[], [], []])
                        a[0].append(tm[evk]); a[1].append(net); a[2].append(risk)
                for (sn, ex), (tt, nn, rk) in acc.items():
                    trades[(kind, x, w, dn, inst, sn, ex)] = (np.concatenate(tt), np.concatenate(nn), np.concatenate(rk))
    nvar = len(trades)
    zb = 4.0 if nvar < 2000 else 4.3 if nvar < 10000 else 4.6
    rows = []
    for v, (tt, nn, rk) in trades.items():
        ok = ~np.isnan(nn)
        tt, nn, rk = tt[ok], nn[ok], rk[ok]
        s = stt(nn)
        if s.get("n", 0) < 20:
            continue
        s6, s3 = stt(nn[tt >= t_6m]), stt(nn[tt >= t_3m])
        rows.append({"v": "|".join(map(str, v)), **s, "R": round(float(np.nanmean(nn / rk)), 3), "m6": s6.get("mean"), "t6": s6.get("t"), "n6": s6.get("n"),
                     "m3": s3.get("mean"), "t3": s3.get("t"), "n3": s3.get("n")})
    rows.sort(key=lambda r: -r["t"])
    passed = [r for r in rows if r["t"] >= zb and (r.get("t6") or 0) > 0 and (r.get("t3") or 0) > 0]
    # walk-forward: fit 6 months → the best variant by t (n ≥ 30) → its trades in the next 3 months
    wf, folds = [], []
    f0 = T0
    while f0 + (183 + 92) * 86_400_000 <= tm[-1] + 86_400_000:
        fe, te = f0 + 183 * 86_400_000, f0 + (183 + 92) * 86_400_000
        best, bt = None, -1e9
        for v, (tt, nn, rk) in trades.items():
            m = (tt >= f0) & (tt < fe) & ~np.isnan(nn)
            if m.sum() < 30:
                continue
            s = stt(nn[m])
            if s.get("t", -1e9) > bt:
                best, bt = v, s["t"]
        if best:
            tt, nn, _ = trades[best]
            m = (tt >= fe) & (tt < te) & ~np.isnan(nn)
            wf += list(nn[m])
            folds.append({"fit_from": pd.Timestamp(f0, unit="ms").strftime("%Y-%m"), "v": "|".join(map(str, best)), "t_in": bt, "oos": stt(nn[m])})
        f0 += 92 * 86_400_000
    R["grid"] = {"variants": nvar, "bonferroni_t": zb, "passed": passed[:20], "top": rows[:25], "wf": {"pooled": stt(wf), "folds": folds},
                 "top5_beta": top5, "freq_per_day": freq}
    note("impulse grid", f"variants {nvar}, Bonferroni t≥{zb}, passed {len(passed)} (also t6,t3>0)\n" +
         "\n".join(f"{r['v']}: n{r['n']} {r['mean']}% t{r['t']} win{r['win']} R{r['R']} | 6m {r['m6']}% t{r['t6']} | 3m {r['m3']}% t{r['t3']}" for r in rows[:15]))
    note("impulse wf", f"pooled OOS {stt(wf)}\n" + "\n".join(f"{f['fit_from']}: {f['v']} t_in {f['t_in']} → {f['oos']}" for f in folds))
    # recent-weighted list: rank by the last 6 months
    rec = sorted([r for r in rows if (r.get("n6") or 0) >= 20], key=lambda r: -(r.get("t6") or -9))[:10]
    note("impulse recent", "\n".join(f"{r['v']}: 6m n{r['n6']} {r['m6']}% t{r['t6']} | 3m n{r['n3']} {r['m3']}% t{r['t3']} | all {r['mean']}% t{r['t']}" for r in rec))
    R["grid"]["recent_top"] = rec

    # ── 3) the big drops: when would each threshold have fired, and its false alarms ──────────────────────────────────
    hi4 = pd.Series(c0).rolling(240, min_periods=200).max().values
    dd = c0 / hi4 - 1
    eps, last = [], -10 ** 9
    for b in np.where(dd <= -0.04)[0]:
        if b - last >= 720 and b >= 240:
            s = int(b - 240 + np.nanargmax(c0[b - 240:b + 1]))
            eps.append((s, int(b)))
        last = b
    cand = [("pct", a, w) for a in (0.75, 1.0, 1.2, 1.5, 2.0, 2.5, 3.5) for w in (5, 10, 15, 30, 60, 240)] + [("z", z, w) for z in Z_GRID for w in (5, 15, 60)]
    tbl = []
    for kind, x, w in cand:
        ev = triggers(c0, sig, kind, x, w, -1)
        mins, pcts, caught = [], [], 0
        for s, b in eps:
            f = ev[(ev >= s) & (ev <= b)]
            if len(f):
                caught += 1
                mins.append(int(f[0] - s))
                pcts.append(float((c0[f[0]] / c0[s] - 1) * 100))
        fut = np.array([c0[min(t + 60, M - 1)] / c0[t] - 1 for t in ev]) * 100
        big = np.array([np.nanmin(c0[t:t + 240]) / c0[t] - 1 for t in ev if t + 240 < M]) * 100
        tbl.append({"rule": f"{kind}{x}/{w}m", "per_day": round(len(ev) / day_n, 2), "caught": f"{caught}/{len(eps)}",
                    "min_after_start_med": float(np.median(mins)) if mins else None, "pct_at_fire_med": round(float(np.median(pcts)), 2) if pcts else None,
                    "false_alarm_60m": round(float((fut >= 0).mean()), 2) if len(fut) else None,
                    "led_to_4pct": round(float((big <= -4 + 0).mean()), 2) if len(big) else None})
    R["big_drops"] = {"episodes": len(eps), "table": tbl}
    fmt = lambda r: f"{r['rule']}: {r['per_day']}/d | {r['caught']} | {r['min_after_start_med']} | {r['pct_at_fire_med']}% | {r['false_alarm_60m']} | {r['led_to_4pct']}"
    hd = f"BTC drops ≥4% within 4h: {len(eps)} episodes. rule: per day | caught | median minute after the top | median % at fire | false alarm (no continuation 60m) | share then reaching a further −4% in 4h\n"
    note("impulse drops A", hd + "\n".join(fmt(r) for r in tbl[:27]))
    note("impulse drops B", "\n".join(fmt(r) for r in tbl[27:]))
    # breadth (≥ 60% of the coins −2% in 1 h) and the level break frequency
    r60 = C[:, 60:] / C[:, :-60] - 1
    share = np.nanmean(r60[1:] <= -0.02, axis=0)
    shu = np.nanmean(r60[1:] >= 0.02, axis=0)
    def cnt(h):
        idx, last, n = np.where(h)[0], -10 ** 9, 0
        for i in idx:
            if i - last >= 60:
                n += 1
                last = i
        return n
    R["breadth_freq"] = {f"{int(q*100)}%": {"dn": round(cnt(share >= q) / day_n, 3), "up": round(cnt(shu >= q) / day_n, 3)} for q in (0.5, 0.6, 0.7, 0.8)}
    note("impulse breadth", f"≥q of 29 coins ±2% in 1h, alerts/day: {R['breadth_freq']}")

    # ── today's replay ────────────────────────────────────────────────────────────────────────────────────────────────
    try:
        td = okx_today()
        R["today"] = replay(td, rows[:3] if not passed else passed[:3], top5)
        note("impulse today", json.dumps(R["today"], ensure_ascii=False)[:3500] + f" · {time.time() - t_start:.0f}s")
    except Exception as e:  # noqa: BLE001
        note("impulse today", f"replay failed: {type(e).__name__} {e}")
    json.dump(R, open(outp, "w"), default=float)


def replay(td, best, top5):
    """today: the tier rules' first fire times on BTC 1m and the best variants' trades"""
    b = td.get("BTC") or []
    t = np.array([r[0] for r in b]); c = np.array([r[4] for r in b])
    out = {"bars": len(b), "fires": []}
    for kind, x, w, dn in [("pct", 1.2, 15, "dn"), ("pct", 2.0, 60, "dn"), ("pct", 2.5, 60, "dn"), ("pct", 3.5, 240, "dn"), ("pct", 1.0, 15, "dn"),
                           ("pct", 0.75, 5, "dn"), ("pct", 1.0, 5, "dn"), ("pct", 1.0, 10, "dn")]:
        d = -1
        for i in range(w, len(c)):
            if d * (c[i] / c[i - w] - 1) * 100 >= x:
                out["fires"].append({"rule": f"{kind}{x}/{w}m", "utc": pd.Timestamp(int(t[i]), unit="ms").strftime("%H:%M"), "btc": c[i],
                                     "from_day_open": round((c[i] / c[0] - 1) * 100, 2)})
                break
    out["best"] = [r["v"] for r in best]
    out["top5"] = top5
    return out


if __name__ == "__main__":
    main(sys.argv[1])
