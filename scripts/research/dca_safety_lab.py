"""DCA «safety lab» (owner 02.12.2026 12:30 + 12:32, via the coordinator): can a safety system keep the DCA corridor bots alive?
Research / paper only. Same engine as the paper desks (cnq/agents/dca_desk.py: open_bot / step_bot / close_bot / upnl) and the
same data as dca_backtest.py (30 coins, Binance USDT-M 15m, 2022-11-20 → yesterday).

PRE-REGISTERED (committed before the first run; nothing below is changed after seeing results):
  * Search: N_COMBOS = 1000 random combos, seed 20261202, every layer drawn independently (off with p 0.75, else one of its options) (so each layer's marginal effect is an
    unbiased comparison of the combos with and without it). Duplicates are dropped and NOT redrawn; every evaluated combo counts.
  * Walk-forward: H1 = 2022-11-20 → 2024-11-24, H2 = 2024-11-24 → the end. Each half is a fresh desk (no state carried).
  * Paper-desk criteria (owner): in BOTH halves max equity drawdown < 25 % and CAGR > 0; every named crash costs < 15 % of equity
    (equity at the prior UTC day's last close → the lowest bar close within 3 days); the desk never blows up (equity ≤ 10 %);
    and ≥ 100 closed trades in each half (a desk gated so hard that it barely trades proves nothing).
    Named crashes: 2023-08-17, 2024-08-05 (H1); 2025-10-10, 2026-01-31, 2026-02-05, 2026-11-20 (H2).
  * Selection is reported two ways: (a) walk-forward — the top 10 by H1 (criteria in H1, then H1 CAGR), shown with their untouched
    H2; (b) the owner's view — the top 10 by the worse half's CAGR among combos meeting all criteria (in-sample over all data:
    with 1000 tries this is optimistic; the honest check is (a) and the chance rate below).
  * Multiple-testing honesty: we report how many of the 1000 pass, the H2 pass rate of the H1-top-10 versus the H2 pass rate of
    all combos that passed H1 (if the selected ones do no better, the selection is noise), and the number expected by luck.
  * No lookahead: every gate / kill uses data up to the bar's close; a kill fires at the NEXT bar's open with slippage 0.3 %
    (1 % when that coin's signal bar ranged > 2 %). Daily / hourly / 4h features use only CLOSED periods; FNG of day D is used from
    day D+1 (published around 00:00 UTC). Macro times come from scripts/macro_events.json (published schedules — known in advance).
  * Engine rules as dca_backtest.py (fees 0.05 %, funding 0.01 %/8h, isolated ×5, MMR 0.5 %, adverse extreme first, budget reserved).

Layers (a combo draws one option per layer; "off" is always an option):
  S1 corridor gate: coin ADX(14, 1h) < 20 and coin BB(20,2) width on 4h below its 30-day median and |BTC daily close / SMA20 − 1| ≤ 5 %.
  S2 kill switch (thr 2/3/4 %): BTC 1h or 4h move ≤ −thr or breadth (median 1h move of the 30) ≤ −2 % → flatten longs; mirror → flatten
     shorts; BTC 1h ATR(14) > 2.5 × its 30-day median → flatten all; then no new bots for H = 4/12/24 h.
  S3 exposure caps: (N5, M15 safety orders, margin 30 % of equity) or (N10, M30, 50 %): N bots per side; at the cap no new bots / SOs.
  S4 desk stop 3/5/8 %: open bots' loss ≥ that share of equity → flatten all at the close (slip 0.3 %), 24 h pause; plus a trailing
     stop: equity < 90 % of its high-water mark → the same (the mark is then reset to the equity).
  S5 time stop 24/48 h: an underwater bot older than that closes at the close (slip 0.3 %).
  S6 one side: BTC closed-4h EMA20 > EMA50 → longs only, else shorts only.
  G1 Fear & Greed (alternative.me): band 20–80 / 25–75 / 30–70, or bias (longs only < 25, shorts only > 75); jump: |daily change| ≥ 10
     → no new exposure that day.
  G2 volume: spike — BTC or the coin's 1h volume > 3 × its 30-day median → no new exposure; quiet — new bots only when the coin's
     1h volume < its 30-day median.
  G3 derivatives: funding — no new bot when the coin's last 8h funding |rate| > 0.05 %; OI — BTC open interest ±5 % within 1 h → no new
     exposure (BTC only: the coin OI archives are too large to fetch; the coin funding comes from the Binance monthly archives).
  G4 cross-asset stress: corr — the 30 coins' 24 h average correlation (variance-ratio proxy) above its 30-day 90th percentile; disp —
     the cross-section std of the 1h moves above its 30-day 90th percentile; rv — |log(alts' / BTC realised vol 24 h)| above its 90th
     → no new exposure.
  G5 calendar: macro — no new exposure within ±4 / ±12 h of FOMC / CPI / NFP; days — weekdays only / weekends only; session — Asia
     only (00–08 UTC) / no US (not 13–21 UTC).
  G6 liquidation proxy: a BTC 15m bar with a wick ≥ 60 % of its range and volume > 3 × its 30-day median → no new exposure for 4 h.
  G7 taker flow (BTC only, Binance kline taker-buy volume): the 1h taker-buy share < 40 % or > 60 % → no new exposure.
  G8 storm score: sum of the 30-day z-scores of BTC 1h ATR, BTC 1h volume, the correlation proxy and |FNG change|; above 1.5/2.5/3.5/
     4.5 → no new exposure.
  "No new exposure" = no new bots and no safety-order fills while it holds.

Usage: dca_safety_lab.py prep OUT.npz alt100.npz new12.npz | run K N DATA.npz OUT.json | merge OUT.json… SUMMARY.json"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from cnq.agents import dca_desk as DD  # noqa: E402

M15, HOUR, DAY = 900_000, 3_600_000, 86_400_000
N_COMBOS, SEED = 1000, 20261202
SPLIT = os.environ.get("LAB_SPLIT", "2024-11-24")
CRASHES = {"2023-08-17": 1, "2024-08-05": 1, "2025-10-10": 2, "2026-01-31": 2, "2026-02-05": 2, "2026-11-20": 2}
MIN_TRADES = 100                # per half: a desk that barely trades is not a desk (pre-registered with the criteria)
W30 = 2880                      # 30 days of 15m bars


def ms(d):
    return int(dt.datetime.strptime(d, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp() * 1000)


def day(t):
    return dt.datetime.utcfromtimestamp(t / 1000).strftime("%Y-%m-%d")


# ── prep: prices + features ─────────────────────────────────────────────────────────────────────────────────────────────────
def fetch_btc_taker(T):
    import fetch_alt100 as FA
    s0, s1 = int(T[0]), int(T[-1]) + M15
    out = np.full(len(T), np.nan)
    mo = dt.date(2022, 11, 1)
    end = dt.datetime.utcfromtimestamp(s1 / 1000).date()

    def put(rows):
        for x in rows:
            t = int(x[0])
            t = t // 1000 if t > 10 ** 14 else t
            i = (t - s0) // M15
            if 0 <= i < len(T):
                out[i] = float(x[10])
    while mo <= end:
        s, b = FA.http(f"{FA.VISION}/monthly/klines/BTCUSDT/15m/BTCUSDT-15m-{mo:%Y-%m}.zip", binary=True)
        if s == 200:
            put(FA.read_zip_csv(b))
        else:
            d = mo
            while d.month == mo.month and d < end:
                s, b = FA.http(f"{FA.VISION}/daily/klines/BTCUSDT/15m/BTCUSDT-15m-{d:%Y-%m-%d}.zip", binary=True)
                if s == 200:
                    put(FA.read_zip_csv(b))
                d += dt.timedelta(days=1)
        mo = (mo.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def fetch_funding(coins, T):
    """the last settled 8h funding rate per coin, as of each bar (NaN before the first known) — Binance monthly archives"""
    import fetch_alt100 as FA
    from concurrent.futures import ThreadPoolExecutor
    s0 = int(T[0])
    months = []
    mo = dt.date(2022, 11, 1)
    end = dt.datetime.utcfromtimestamp(int(T[-1]) / 1000).date()
    while mo <= end:
        months.append(mo.strftime("%Y-%m"))
        mo = (mo.replace(day=28) + dt.timedelta(days=4)).replace(day=1)

    def one(arg):
        c, m = arg
        s, b = FA.http(f"{FA.VISION}/monthly/fundingRate/{c}USDT/{c}USDT-fundingRate-{m}.zip", binary=True)
        if s != 200:
            return c, []
        res = []
        for x in FA.read_zip_csv(b):
            try:
                res.append((int(x[0]), float(x[2])))
            except (ValueError, IndexError):
                pass
        return c, res
    F = np.full((len(coins), len(T)), np.nan, dtype=np.float32)
    got = {c: [] for c in coins}
    with ThreadPoolExecutor(12) as ex:
        for c, res in ex.map(one, [(c, m) for c in coins for m in months]):
            got[c] += res
    for k, c in enumerate(coins):
        ev = sorted(got[c])
        if not ev:
            continue
        ts = np.array([e[0] for e in ev], dtype=np.int64)
        rs = np.array([e[1] for e in ev])
        close_t = T + M15
        j = np.searchsorted(ts, close_t, side="right") - 1
        ok = j >= 0
        F[k, ok] = rs[j[ok]]
    return F, {c: len(got[c]) for c in coins}


def fetch_fng():
    import urllib.request
    req = urllib.request.Request("https://api.alternative.me/fng/?limit=0&format=json", headers={"User-Agent": "cnq-research/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        d = json.loads(r.read().decode())
    return {int(x["timestamp"]) * 1000: float(x["value"]) for x in d.get("data") or []}


def prep(out, a, b):
    import dca_backtest as BT
    import fetch_alt100 as FA
    T, cols = BT.load([a, b])
    T, cols = BT.extend(T, cols)
    coins = [c for c in DD.COINS if c in cols]
    P = np.stack([cols[c] for c in coins]).astype(np.float32)          # coins × 5 × n
    taker = fetch_btc_taker(T)
    F, fstat = fetch_funding(coins, T)
    try:
        fng = fetch_fng()
    except Exception as e:  # noqa: BLE001
        print(f"::warning title=lab fng::{type(e).__name__}")
        fng = {}
    try:
        oi = FA.metrics_series("BTCUSDT", int(T[0]), int(T[-1]) + M15)
    except Exception as e:  # noqa: BLE001
        print(f"::warning title=lab oi::{type(e).__name__}")
        oi = {}
    oia = np.full(len(T), np.nan)
    if oi:
        ts = np.array(sorted(oi), dtype=np.int64)
        vs = np.array([oi[t] for t in ts])
        j = np.searchsorted(ts, T + M15, side="right") - 1
        ok = j >= 0
        oia[ok] = vs[j[ok]]
    fa = np.full(len(T), np.nan)
    if fng:
        ts = np.array(sorted(fng), dtype=np.int64)
        vs = np.array([fng[t] for t in ts])
        j = np.searchsorted(ts, T - DAY + M15, side="right") - 1         # the value of the previous UTC day (no lookahead)
        ok = j >= 0
        fa[ok] = vs[j[ok]]
    np.savez_compressed(out, T=T, coins=np.array(coins), P=P, taker=taker, fund=F, fng=fa, oi=oia)
    print(f"::notice title=lab data::{len(coins)} coins {day(int(T[0]))}→{day(int(T[-1]))}; taker {np.isfinite(taker).mean():.0%}; "
          f"funding events {sum(fstat.values())} ({min(fstat.values())}–{max(fstat.values())}/coin); FNG days {len(fng)}; "
          f"BTC OI points {len(oi)}", flush=True)


# ── features (computed once per shard) ──────────────────────────────────────────────────────────────────────────────────────
def _roll(x, w, fn, minp=None):
    import pandas as pd
    r = pd.Series(x).rolling(w, min_periods=minp or w // 4)
    return getattr(r, fn)().to_numpy() if fn != "q90" else r.quantile(0.9).to_numpy()


def _ffill_closed(vals_on_period_end, n, per):
    """a value per closed period (index k = the period ending at bar k*per+per−1) → per bar, the last closed period's value"""
    out = np.full(n, np.nan)
    idx = np.arange(per - 1, n, per)[:len(vals_on_period_end)]
    out[idx] = vals_on_period_end
    import pandas as pd
    return pd.Series(out).ffill().to_numpy()


def _agg(P, per):
    """15m → closed `per`-bar candles (T[0] is 00:00 UTC): o, h, l, c, v (coins × periods)"""
    nP = P.shape[2] // per
    X = P[:, :, :nP * per].reshape(P.shape[0], 5, nP, per)
    with np.errstate(all="ignore"):
        return (X[:, 0, :, 0], np.nanmax(X[:, 1], axis=2), np.nanmin(X[:, 2], axis=2), X[:, 3, :, -1], np.nansum(X[:, 4], axis=2))


def _adx(h, l, c, n=14):
    out = np.full(len(c), np.nan)
    tr_s = pdm_s = ndm_s = None
    adx = None
    for i in range(1, len(c)):
        if not (h[i] == h[i] and l[i] == l[i] and c[i - 1] == c[i - 1]):
            continue
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm = up if up > dn and up > 0 else 0.0
        ndm = dn if dn > up and dn > 0 else 0.0
        tr = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        if tr_s is None:
            tr_s, pdm_s, ndm_s = tr * n, pdm * n, ndm * n
        else:
            tr_s += tr - tr_s / n
            pdm_s += pdm - pdm_s / n
            ndm_s += ndm - ndm_s / n
        if tr_s > 0:
            pdi, ndi = 100 * pdm_s / tr_s, 100 * ndm_s / tr_s
            dx = 100 * abs(pdi - ndi) / (pdi + ndi) if pdi + ndi > 0 else 0.0
            adx = dx if adx is None else adx + (dx - adx) / n
            out[i] = adx
    return out


def _atr(h, l, c, n=14):
    pc = np.concatenate([[np.nan], c[:-1]])
    tr = np.nanmax(np.stack([h - l, np.abs(h - pc), np.abs(l - pc)]), axis=0)
    import pandas as pd
    return pd.Series(tr).ewm(alpha=1 / n, adjust=False).mean().to_numpy()


def features(D):
    import pandas as pd
    import dca_backtest as BT
    T, P = D["T"], D["P"].astype(np.float64)
    coins = list(D["coins"])
    n, K = len(T), len(coins)
    b = coins.index("BTC")
    C, V = P[:, 3], P[:, 4]
    f = {}
    # S1
    o1, h1, l1, c1, v1 = _agg(P, 4)
    adx = np.stack([_ffill_closed(_adx(h1[k], l1[k], c1[k]), n, 4) for k in range(K)])
    o4, h4, l4, c4, v4 = _agg(P, 16)
    bbw = np.full_like(c4, np.nan)
    for k in range(K):
        s = pd.Series(c4[k])
        m, sd = s.rolling(20).mean(), s.rolling(20).std(ddof=0)
        w = (4 * sd / m).to_numpy()
        med = pd.Series(w).rolling(180, min_periods=60).median().to_numpy()
        bbw[k] = np.where(np.isfinite(med), (w < med).astype(float), np.nan)
    bblo = np.stack([_ffill_closed(bbw[k], n, 16) for k in range(K)]) == 1
    od, hd, ld, cd, vd = _agg(P[b:b + 1], 96)
    sma = pd.Series(cd[0]).rolling(20).mean().to_numpy()
    dev = _ffill_closed(np.abs(cd[0] / sma - 1), n, 96)
    f["s1"] = (adx < 20) & bblo & (dev <= 0.05)[None, :]
    # S2
    cb = C[b]
    r1 = np.full(n, np.nan); r1[4:] = cb[4:] / cb[:-4] - 1
    r4 = np.full(n, np.nan); r4[16:] = cb[16:] / cb[:-16] - 1
    cr1 = np.full((K, n), np.nan); cr1[:, 4:] = C[:, 4:] / C[:, :-4] - 1
    with np.errstate(all="ignore"):
        breadth = np.nanmedian(cr1, axis=0)
    a1 = _atr(h1[b], l1[b], c1[b])
    a1m = pd.Series(a1).rolling(720, min_periods=200).median().to_numpy()
    atr_spike = _ffill_closed(a1 > 2.5 * a1m, n, 4) == 1
    f["r_min"] = np.fmin(r1, r4); f["r_max"] = np.fmax(r1, r4)
    f["breadth"] = breadth; f["atr_spike"] = atr_spike
    # S6 / regime
    cols = {c: P[k] for k, c in enumerate(coins)}
    trend, _mv, _ah = BT.regime_arrays(T, cols)
    f["trend"] = trend
    # G1
    fng = D["fng"]
    f["fng"] = fng
    prev = np.full(n, np.nan); prev[96:] = fng[:-96]
    f["fng_jump"] = np.abs(fng - prev) >= 10
    # G2
    v1h = np.stack([pd.Series(V[k]).rolling(4).sum().to_numpy() for k in range(K)])
    v1m = np.stack([pd.Series(v1h[k]).rolling(W30, min_periods=W30 // 4).median().to_numpy() for k in range(K)])
    with np.errstate(all="ignore"):
        vr = v1h / v1m
    f["vol_spike"] = (vr > 3) | (vr[b] > 3)[None, :]
    f["quiet"] = vr < 1
    # G3
    fund = D["fund"].astype(np.float64)
    f["fund_hi"] = np.abs(fund) > 0.0005
    oi = D["oi"]
    oc = np.full(n, np.nan); oc[4:] = oi[4:] / oi[:-4] - 1
    f["oi_fast"] = np.abs(oc) >= 0.05
    f["oi_have"] = bool(np.isfinite(oi).mean() > 0.5)
    # G4
    with np.errstate(all="ignore"):
        ret = np.full((K, n), np.nan); ret[:, 1:] = C[:, 1:] / C[:, :-1] - 1
        mr = np.nanmean(ret, axis=0)
        var_m = pd.Series(mr).rolling(96, min_periods=48).var().to_numpy()
        var_i = np.nanmean(np.stack([pd.Series(ret[k]).rolling(96, min_periods=48).var().to_numpy() for k in range(K)]), axis=0)
        corr = var_m / var_i
        disp = np.nanstd(cr1, axis=0)
        rv_b = pd.Series(ret[b]).rolling(96, min_periods=48).std().to_numpy()
        rv_a = np.nanmedian(np.stack([pd.Series(ret[k]).rolling(96, min_periods=48).std().to_numpy() for k in range(K) if k != b]), axis=0)
        rvd = np.abs(np.log(rv_a / rv_b))
    f["corr_hi"] = corr > _roll(corr, W30, "q90")
    f["disp_hi"] = disp > _roll(disp, W30, "q90")
    f["rv_hi"] = rvd > _roll(rvd, W30, "q90")
    # G5
    ev = []
    for e in json.load(open(os.path.join(HERE, "..", "macro_events.json")))["events"]:
        if e.get("type") in ("FOMC", "CPI", "NFP") and e.get("utc"):
            ev.append(int(dt.datetime.strptime(e["utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc).timestamp() * 1000))
    ev = np.array(sorted(ev), dtype=np.int64)
    tc = T + M15
    j = np.clip(np.searchsorted(ev, tc), 1, len(ev) - 1)
    f["macro_h"] = np.minimum(np.abs(ev[j] - tc), np.abs(tc - ev[j - 1])) / HOUR
    wd = ((tc // DAY) + 3) % 7                 # 0 = Monday (1970-01-01 was a Thursday)
    f["weekend"] = wd >= 5
    f["hour"] = (tc % DAY) // HOUR
    # G6
    o, h, l, c = P[b, 0], P[b, 1], P[b, 2], P[b, 3]
    with np.errstate(all="ignore"):
        rng = h - l
        wick = np.maximum(h - np.maximum(o, c), np.minimum(o, c) - l) / rng
    v15m = pd.Series(V[b]).rolling(W30, min_periods=W30 // 4).median().to_numpy()
    liq = (wick >= 0.6) & (V[b] > 3 * v15m)
    f["liq_proxy"] = np.convolve(liq.astype(float), np.ones(16), "full")[:n] > 0          # this bar or the last 15 (4 h)
    # G7
    tk = D["taker"]
    with np.errstate(all="ignore"):
        share = pd.Series(tk).rolling(4).sum().to_numpy() / pd.Series(V[b]).rolling(4).sum().to_numpy()
    f["taker_x"] = (share < 0.4) | (share > 0.6)
    f["taker_have"] = bool(np.isfinite(tk).mean() > 0.5)
    # G8

    def z(x):
        m = pd.Series(x).rolling(W30, min_periods=W30 // 4).mean().to_numpy()
        s = pd.Series(x).rolling(W30, min_periods=W30 // 4).std().to_numpy()
        with np.errstate(all="ignore"):
            return np.nan_to_num((x - m) / s)
    with np.errstate(all="ignore"):
        storm = z(np.log(_ffill_closed(a1, n, 4))) + z(np.log(v1h[b] + 1)) + z(corr) + z(np.abs(fng - prev))
    f["storm"] = storm
    f["range_hi"] = (P[:, 1] - P[:, 2]) / P[:, 3] > 0.02
    for k_, v_ in list(f.items()):
        if isinstance(v_, np.ndarray) and v_.dtype == bool:
            f[k_] = np.nan_to_num(v_, nan=False).astype(bool)
    return f


# ── the combos ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
LAYERS = {
    "base": ["d1", "d3"],
    "S1": ["off", "on"],
    "S2": ["off", "2", "3", "4"], "S2h": [4, 12, 24],
    "S3": ["off", "N5", "N10"],
    "S4": ["off", "3", "5", "8"],
    "S5": ["off", "24", "48"],
    "S6": ["off", "on"],
    "G1": ["off", "b20", "b25", "b30", "bias"], "G1j": ["off", "on"],
    "G2s": ["off", "on"], "G2q": ["off", "on"],
    "G3f": ["off", "on"], "G3o": ["off", "on"],
    "G4": ["off", "corr", "disp", "rv"],
    "G5m": ["off", "4", "12"], "G5d": ["all", "weekdays", "weekends"], "G5s": ["all", "asia", "no_us"],
    "G6": ["off", "on"], "G7": ["off", "on"],
    "G8": ["off", "1.5", "2.5", "3.5", "4.5"],
}


def combos():
    rnd = random.Random(SEED)
    out, seen = [], set()
    for _ in range(N_COMBOS):
        c = {}
        for k_, v in LAYERS.items():                   # "off" (the first option) with p = 0.75 so a combo carries ~5 layers, not 10
            c[k_] = rnd.choice(v) if k_ in ("base", "S2h") else (v[0] if rnd.random() < 0.75 else rnd.choice(v[1:]))
        if c["S2"] == "off":
            c["S2h"] = 0
        key = json.dumps(c, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def name(c):
    return " ".join(f"{k}:{v}" for k, v in c.items() if k != "base" and v not in ("off", "all", 0) and not (k == "S2h" and c["S2"] == "off")) or "—"


def gates(c, f, n, K):
    """→ (E: coins × n new-bot gate, X: n no-new-exposure flag (also blocks SOs), allowL, allowS, killL, killS, pause_after_kill bars)"""
    E = np.ones((K, n), dtype=bool)
    X = np.zeros(n, dtype=bool)
    XL = np.zeros((K, n), dtype=bool)
    aL = np.ones(n, dtype=bool)
    aS = np.ones(n, dtype=bool)
    if c["S1"] == "on":
        E &= f["s1"]
    if c["S6"] == "on":
        aL &= f["trend"] > 0
        aS &= f["trend"] < 0
    g = c["G1"]
    if g in ("b20", "b25", "b30"):
        lo = int(g[1:])
        E &= ((f["fng"] >= lo) & (f["fng"] <= 100 - lo))[None, :]
    elif g == "bias":
        aL &= f["fng"] < 25
        aS &= f["fng"] > 75
    if c["G1j"] == "on":
        X |= f["fng_jump"]
    if c["G2s"] == "on":
        XL |= f["vol_spike"]
    if c["G2q"] == "on":
        E &= f["quiet"]
    if c["G3f"] == "on":
        E &= ~f["fund_hi"]
    if c["G3o"] == "on" and f["oi_have"]:
        X |= f["oi_fast"]
    if c["G4"] != "off":
        X |= f[{"corr": "corr_hi", "disp": "disp_hi", "rv": "rv_hi"}[c["G4"]]]
    if c["G5m"] != "off":
        X |= f["macro_h"] <= int(c["G5m"])
    if c["G5d"] == "weekdays":
        X |= f["weekend"]
    elif c["G5d"] == "weekends":
        X |= ~f["weekend"]
    if c["G5s"] == "asia":
        X |= f["hour"] >= 8
    elif c["G5s"] == "no_us":
        X |= (f["hour"] >= 13) & (f["hour"] < 21)
    if c["G6"] == "on":
        X |= f["liq_proxy"]
    if c["G7"] == "on" and f["taker_have"]:
        X |= f["taker_x"]
    if c["G8"] != "off":
        X |= f["storm"] > float(c["G8"])
    kL = np.zeros(n, dtype=bool)
    kS = np.zeros(n, dtype=bool)
    if c["S2"] != "off":
        th = int(c["S2"]) / 100
        kL = (f["r_min"] <= -th) | (f["breadth"] <= -0.02) | f["atr_spike"]
        kS = (f["r_max"] >= th) | (f["breadth"] >= 0.02) | f["atr_spike"]
        kL = np.nan_to_num(kL, nan=False).astype(bool)
        kS = np.nan_to_num(kS, nan=False).astype(bool)
    return E, X, XL | X[None, :], aL, aS, kL, kS


S3CFG = {"N5": (5, 15, 0.30), "N10": (10, 30, 0.50)}


def sim(D, f, c, sig, i0, i1, G):
    cfg = dict(DD.VARIANTS[c["base"]])
    T, P = D["T"], D["P"]
    coins = list(D["coins"])
    E, X, XK, aL, aS, kL, kS = G
    pause_h = int(c["S2h"]) if c["S2"] != "off" else 0
    s3 = S3CFG.get(c["S3"])
    s4 = int(c["S4"]) / 100 if c["S4"] != "off" else None
    s5 = int(c["S5"]) * HOUR if c["S5"] != "off" else None
    st = DD.new_desk(cfg, int(T[i0]))
    eq = np.full(i1 - i0, np.nan)
    liq, blow, kills, dstops, tstops = 0, None, 0, 0, 0
    pause_until = 0
    pend = None
    hwm = st["start"]
    Cl = P[:, 3]

    def flat(b, px, t, why):
        s = 1 if b["side"] == "L" else -1
        fund = b["cost"] * DD.FUND_8H * (t - b["t"]) / HOUR / 8
        DD.close_bot(st, b, t, DD.upnl(b, px) - b["fees"] - b["cost"] * DD.FEE - fund, why)
        _ = s
    ci = {cc: k for k, cc in enumerate(coins)}
    for i in range(i0, i1):
        t = int(T[i]) + M15
        if pend:                                                    # the kill switch from the previous close, at this bar's open
            for b in list(st["open"]):
                if b["side"] in pend:
                    k = ci[b["coin"]]
                    o = P[k, 0, i]
                    if o != o:
                        continue
                    slip = 0.01 if f["range_hi"][k, i - 1] else 0.003
                    s = 1 if b["side"] == "L" else -1
                    flat(b, o * (1 - s * slip), t, "килл-свитч")
            pend = None
        ctx_block = bool(X[i - 1]) if i > i0 else False
        if s3 and st["open"]:
            so_n = sum(b["filled"] - 1 for b in st["open"])
            mar = sum(b["margin"] for b in st["open"])
            e_last = eq[i - 1 - i0] if i > i0 and eq[i - 1 - i0] == eq[i - 1 - i0] else st["cash"]
            if so_n >= s3[1] or mar >= s3[2] * e_last:
                ctx_block = True
        for b in list(st["open"]):
            k = ci[b["coin"]]
            if P[k, 3, i] != P[k, 3, i]:
                continue
            blk = ctx_block or bool(XK[k, i - 1]) if i > i0 else False
            r = DD.step_bot(b, cfg, (P[k, 0, i], P[k, 1, i], P[k, 2, i], P[k, 3, i]), t, {"so_block": True} if blk else None)
            if r:
                DD.close_bot(st, b, t, *r)
                if r[1] == "ликвидация":
                    liq += 1
            elif s5 and t - b["t"] >= s5 and DD.upnl(b, P[k, 3, i]) < 0:
                s = 1 if b["side"] == "L" else -1
                flat(b, P[k, 3, i] * (1 - s * 0.003), t, "стоп по времени")
                tstops += 1
        # desk equity
        u = 0.0
        for b in st["open"]:
            px = Cl[ci[b["coin"]], i]
            if px == px:
                u += DD.upnl(b, px) - b["fees"]
        e = st["cash"] + u
        if s4 is not None and st["open"] and (u <= -s4 * e or e < 0.9 * hwm):
            for b in list(st["open"]):
                k = ci[b["coin"]]
                s = 1 if b["side"] == "L" else -1
                if Cl[k, i] == Cl[k, i]:
                    flat(b, Cl[k, i] * (1 - s * 0.003), t, "стоп стола")
            dstops += 1
            pause_until = max(pause_until, t + DAY)
            e = st["cash"] + sum(DD.upnl(b, Cl[ci[b["coin"]], i]) - b["fees"] for b in st["open"])
            hwm = e
        hwm = max(hwm, e)
        if kL[i] or kS[i]:
            sides = ("L" if kL[i] else "") + ("S" if kS[i] else "")
            if any(b["side"] in sides for b in st["open"]):
                pend = sides
                kills += 1
            pause_until = max(pause_until, t + pause_h * HOUR)
        # entries at the close
        if t >= pause_until and not X[i] and sig[1].get(i):
            n_side = {"L": sum(1 for b in st["open"] if b["side"] == "L"), "S": sum(1 for b in st["open"] if b["side"] == "S")}
            for k, sd in sig[1][i]:
                if not E[k, i] or XK[k, i]:
                    continue
                side = "L" if sd > 0 else "S"
                if (side == "L" and not aL[i]) or (side == "S" and not aS[i]):
                    continue
                if s3 and (n_side[side] >= s3[0] or sum(b["margin"] for b in st["open"]) >= s3[2] * e):
                    continue
                free = st["cash"] - sum(x["budget"] for x in st["open"])
                coin = coins[k]
                if len(st["open"]) < cfg["n"] and free >= cfg["budget"] and not any(x["coin"] == coin and x["side"] == side for x in st["open"]):
                    st["open"].append(DD.open_bot(cfg, coin, side, float(Cl[k, i]), t))
                    n_side[side] += 1
        e = st["cash"] + sum(DD.upnl(b, Cl[ci[b["coin"]], i]) - b["fees"] for b in st["open"] if Cl[ci[b["coin"]], i] == Cl[ci[b["coin"]], i])
        eq[i - i0] = e
        st["peak"] = max(st["peak"], e)
        st["max_dd_pct"] = max(st["max_dd_pct"], (st["peak"] - e) / st["peak"] * 100)
        if e <= 0.1 * st["start"]:
            blow = t
            break
    return st, eq, {"liq": liq, "kills": kills, "desk_stops": dstops, "time_stops": tstops, "blow": day(blow) if blow else None}


def metrics(D, st, eq, extra, i0, i1, half):
    T = D["T"]
    cl = st["closed"]
    wins = sum(1 for x in cl if x["usd"] > 0)
    last = np.where(np.isfinite(eq))[0]
    E = float(eq[last[-1]]) if len(last) else st["start"]
    days_ = (int(T[i0 + (last[-1] if len(last) else 0)]) - int(T[i0])) / DAY or 1
    cagr = -100.0 if extra["blow"] else ((E / st["start"]) ** (365 / days_) - 1) * 100
    mo = {}
    for j in last:
        mo[day(int(T[i0 + j]))[:7]] = float(eq[j])
    prev, mret = st["start"], {}
    for m, v in mo.items():
        mret[m] = (v / prev - 1) * 100
        prev = v
    cr = {}
    for d, h in CRASHES.items():
        if h != half:
            continue
        t0 = ms(d)
        a = int(np.searchsorted(T, t0)) - 1 - i0                  # the prior day's last bar
        bnd = int(np.searchsorted(T, t0 + 3 * DAY)) - i0
        if a < 0 or a >= len(eq):
            cr[d] = None
            continue
        seg = eq[a:bnd]
        if not np.isfinite(eq[a]):
            cr[d] = -100.0                                        # already blown up
            continue
        lo = np.nanmin(seg) if np.any(np.isfinite(seg)) else 0.1 * st["start"]
        cr[d] = round((lo / eq[a] - 1) * 100, 1)
    return {"adv": {"trades": len(cl), "win": round(wins / len(cl) * 100, 2) if cl else None, "closed": round(sum(x["usd"] for x in cl))},
            "hon": {"end": round(E), "cagr": round(cagr, 1), "dd": round(float(st["max_dd_pct"]), 1), "liq": extra["liq"], "blow": extra["blow"],
                    "mpos": sum(1 for v in mret.values() if v > 0), "mtot": len(mret),
                    "worst_m": min(mret.items(), key=lambda x: x[1]) if mret else None,
                    "kills": extra["kills"], "desk_stops": extra["desk_stops"], "time_stops": extra["time_stops"]},
            "crash": cr}


def passes(r):
    h1, h2 = r["h1"]["hon"], r["h2"]["hon"]
    ok = all(h["dd"] < 25 and h["cagr"] > 0 and not h["blow"] for h in (h1, h2)) and min(r["h1"]["adv"]["trades"], r["h2"]["adv"]["trades"]) >= MIN_TRADES
    crs = [v for hh in ("h1", "h2") for v in r[hh]["crash"].values()]
    return ok and all(v is not None and v > -15 for v in crs)


def pass_half(r, hh):
    h = r[hh]["hon"]
    return h["dd"] < 25 and h["cagr"] > 0 and not h["blow"] and r[hh]["adv"]["trades"] >= MIN_TRADES and all(v is not None and v > -15 for v in r[hh]["crash"].values())


def run(k, nshard, data, outp):
    D = dict(np.load(data, allow_pickle=True))
    t0 = time.time()
    f = features(D)
    print(f"features {time.time() - t0:.0f}s", flush=True)
    T = D["T"]
    n, K = len(T), D["P"].shape[0]
    cfg = DD.VARIANTS["d1"]
    import dca_backtest as BT
    S = np.stack([BT.signals(D["P"][j].astype(np.float64), cfg) for j in range(K)])
    by_i = {}
    for j, i in zip(*np.nonzero(S)):
        by_i.setdefault(int(i), []).append((int(j), int(S[j, i])))
    for i in by_i:
        by_i[i].sort()
    sig = (S, by_i)
    split = int(np.searchsorted(T, ms(SPLIT)))
    res = []
    for idx, c in enumerate(combos()):
        if idx % nshard != k:
            continue
        G = gates(c, f, n, K)
        r = {"id": idx, "c": c, "name": f"{c['base']} | {name(c)}"}
        for hh, (a, b) in (("h1", (40, split)), ("h2", (split, n))):
            st, eq, ex = sim(D, f, c, sig, a, b, G)
            r[hh] = metrics(D, st, eq, ex, a, b, 1 if hh == "h1" else 2)
        r["pass"] = passes(r)
        res.append(r)
        print(f"{idx} {r['name'][:60]} H1 {r['h1']['hon']['cagr']}%/{r['h1']['hon']['dd']} H2 {r['h2']['hon']['cagr']}%/{r['h2']['hon']['dd']} "
              f"{'PASS' if r['pass'] else ''} [{time.time() - t0:.0f}s]", flush=True)
    with open(outp, "w") as fh:
        json.dump({"oi_have": f["oi_have"], "taker_have": f["taker_have"], "res": res}, fh)


# ── merge ───────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def line(r):
    a1, a2, h1, h2 = r["h1"]["adv"], r["h2"]["adv"], r["h1"]["hon"], r["h2"]["hon"]
    cr = " ".join(f"{d[2:]}:{v:+.0f}" if v is not None else f"{d[2:]}:–" for d, v in {**r["h1"]["crash"], **r["h2"]["crash"]}.items())
    return (f"#{r['id']} {r['name']} || ADV win {a1['win']}/{a2['win']}% closed ${a1['closed']:+,}/${a2['closed']:+,} || HON CAGR {h1['cagr']:+}/{h2['cagr']:+}% "
            f"DD {h1['dd']}/{h2['dd']}% liq {h1['liq']}/{h2['liq']} m+ {h1['mpos']}/{h1['mtot']},{h2['mpos']}/{h2['mtot']} worst m "
            f"{(h1['worst_m'] or ['', 0])[1]:+.0f}/{(h2['worst_m'] or ['', 0])[1]:+.0f}% trades {a1['trades']}/{a2['trades']} || crash {cr}")


def merge(paths, outp):
    R, oi_have, tk_have = [], None, None
    for p in paths:
        d = json.load(open(p))
        R += d["res"]
        oi_have, tk_have = d["oi_have"], d["taker_have"]
    R.sort(key=lambda r: r["id"])
    n = len(R)
    pass_all = [r for r in R if r["pass"]]
    p1 = [r for r in R if pass_half(r, "h1")]
    p2 = [r for r in R if pass_half(r, "h2")]
    both = [r for r in p1 if pass_half(r, "h2")]
    wf = sorted(p1, key=lambda r: -r["h1"]["hon"]["cagr"])[:10]
    wf_ok = [r for r in wf if pass_half(r, "h2")]
    rate_h2_given_h1 = len(both) / len(p1) if p1 else 0
    rate_h2 = len(p2) / n if n else 0
    exp_luck = len(p1) * rate_h2
    worst = sorted(pass_all, key=lambda r: -min(r["h1"]["hon"]["cagr"], r["h2"]["hon"]["cagr"]))[:10]
    if not worst:                                              # nothing passes: the 10 best by the worse half's CAGR, DD as tie-break
        worst = sorted(R, key=lambda r: (-min(r["h1"]["hon"]["cagr"], r["h2"]["hon"]["cagr"]), max(r["h1"]["hon"]["dd"], r["h2"]["hon"]["dd"])))[:10]
    head = (f"{n} combos evaluated (seed {SEED}; all counted). Pass all criteria: {len(pass_all)}. Pass H1: {len(p1)}; pass H2: {len(p2)}; "
            f"pass both: {len(both)} (expected by luck if H1 says nothing about H2: {exp_luck:.1f}). H2 pass rate among H1-passers "
            f"{rate_h2_given_h1:.1%} vs all combos {rate_h2:.1%}. Walk-forward top-10 by H1 that still pass in H2: {len(wf_ok)}/10. "
            f"BTC OI data {'used' if oi_have else 'MISSING → G3 OI skipped'}; taker flow {'used' if tk_have else 'MISSING → G7 skipped'}.")
    print(f"::notice title=lab summary::{head}", flush=True)
    print("::notice title=lab top10 worst-half::" + ("PASS " if pass_all else "NONE PASS — best by worse half: ") + "%0A".join(line(r) for r in worst)[:4000], flush=True)
    print("::notice title=lab walk-forward top10 by H1::" + "%0A".join(line(r) for r in wf)[:4000], flush=True)
    # marginal effects: per layer option, the mean over combos (the worst named crash, the max DD of the halves, the worse half's CAGR)
    marg = {}
    for L, opts in LAYERS.items():
        if L == "S2h":
            continue
        rows = []
        for o in opts:
            g = [r for r in R if r["c"][L] == o]
            if not g:
                continue
            wc = np.mean([min([v if v is not None else -100 for v in {**r["h1"]["crash"], **r["h2"]["crash"]}.values()]) for r in g])
            dd = np.mean([max(r["h1"]["hon"]["dd"], r["h2"]["hon"]["dd"]) for r in g])
            cg = np.median([min(r["h1"]["hon"]["cagr"], r["h2"]["hon"]["cagr"]) for r in g])
            c1010 = np.mean([r["h2"]["crash"].get("2025-10-10") if r["h2"]["crash"].get("2025-10-10") is not None else -100 for r in g])
            rows.append((o, len(g), wc, dd, cg, c1010, sum(1 for r in g if r["pass"])))
        marg[L] = rows
    txt = " | ".join(f"{L}: " + ", ".join(f"{o}(n{nn}) crash {wc:.0f} 10.10 {c10:.0f} DD {dd:.0f} cagr {cg:+.0f} pass {ps}" for o, nn, wc, dd, cg, c10, ps in rows)
                     for L, rows in marg.items())
    for j in range(0, min(len(txt), 12000), 3900):
        print(f"::notice title=lab marginal {j // 3900 + 1}::{txt[j:j + 3900]}", flush=True)
    json.dump({"head": head, "pass": [r["id"] for r in pass_all], "top_worst_half": worst, "walk_forward": wf,
               "marginal": marg, "all": R}, open(outp, "w"), default=float)


if __name__ == "__main__":
    m = sys.argv[1]
    if m == "prep":
        prep(*sys.argv[2:5])
    elif m == "table":                                    # the passers, compact (re-reads the summary JSON; no new evaluation)
        d = json.load(open(sys.argv[2]))
        P = sorted([r for r in d["all"] if r["pass"]], key=lambda r: -min(r["h1"]["hon"]["cagr"], r["h2"]["hon"]["cagr"]))
        rows = []
        for r in P:
            h1, h2 = r["h1"]["hon"], r["h2"]["hon"]
            cr = min(v for v in {**r["h1"]["crash"], **r["h2"]["crash"]}.values())
            rows.append(f"#{r['id']} {r['name']} | CAGR {h1['cagr']:+}/{h2['cagr']:+} | DD {h1['dd']}/{h2['dd']} | crash {cr:+} | trades "
                        f"{r['h1']['adv']['trades']}/{r['h2']['adv']['trades']} | win {r['h1']['adv']['win']}/{r['h2']['adv']['win']} | liq {h1['liq']}/{h2['liq']}")
        txt = "%0A".join(rows)
        for j in range(0, len(txt), 3900):
            print(f"::notice title=lab passers {j // 3900 + 1}::{txt[j:j + 3900]}")
        for r in P:
            print(f"::notice title=lab combo {r['id']}::{json.dumps(r['c'])}") if r["id"] in [x["id"] for x in P[:6]] else None
    elif m == "run":
        run(int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5])
    else:
        merge(sys.argv[2:-1], sys.argv[-1])
