"""Factor scorecard (owner 03.12.2026 16:48 / 17:21): each market factor's predictive value for BTC and ETH over 4h / 24h / 72h on the
last 2 years — the information coefficient (Spearman correlation of the signal with the forward return), rolling fit 6 m → test 3 m
(is the sign learned in-sample still right out-of-sample?), and by the BTC 1d regime (up / down / range / high-vol). Signals are the
live definitions of web/factors.json / config/criteria.json, sampled every 4 h (daily factors carried forward). Weekly; the result
updates config/factor_weights.json and the criteria weights (scripts/research/factor_update.py).
Status: works — mean OOS IC > 0.02 with ≥ 60 % of folds right and OOS t ≥ 2; dead — mean OOS IC ≤ 0; unclear — otherwise.
Usage: factor_scorecard.py OUT.json"""
import io, json, math, statistics, sys, time, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
import datetime as dt

import numpy as np
import pandas as pd

T0 = pd.Timestamp("2024-12-01", tz="UTC")
UA = {"User-Agent": "cnq-research"}
MAP = {  # factor → the criteria id it feeds
    "mvrv": "mvrv", "realized_price": "realized_price", "stablecoin_mint": "stablecoin_mint", "etf_flows": "etf_flows",
    "coinbase_premium": "coinbase_premium", "funding_neg_selloff": "funding_neg_selloff", "fng": "fng_extreme",
}


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def get(url, binary=False, timeout=60):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                b = r.read()
            return b if binary else json.loads(b.decode())
        except Exception as e:  # noqa: BLE001
            if getattr(e, "code", None) == 404:
                return None
            time.sleep(2 + 3 * i)
    return None


def months():
    now = pd.Timestamp.utcnow()
    return [m.strftime("%Y-%m") for m in pd.period_range("2024-12", (now - pd.offsets.MonthBegin(1)).strftime("%Y-%m"), freq="M")]


def kl_1h(sym):
    def one(m):
        b = get(f"https://data.binance.vision/data/spot/monthly/klines/{sym}USDT/1h/{sym}USDT-1h-{m}.zip", binary=True)
        if not b:
            return None
        z = zipfile.ZipFile(io.BytesIO(b))
        df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), header=None, usecols=[0, 4], names=["t", "c"])
        t = df["t"].astype("int64")
        t = np.where(t > 10 ** 14, t // 1000, t)
        return pd.Series(df["c"].astype(float).values, index=pd.to_datetime(t, unit="ms", utc=True))
    with ThreadPoolExecutor(8) as ex:
        parts = [x for x in ex.map(one, months()) if x is not None]
    return pd.concat(parts).sort_index() if parts else pd.Series(dtype=float)


def funding():
    def one(m):
        b = get(f"https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-{m}.zip", binary=True)
        if not b:
            return None
        z = zipfile.ZipFile(io.BytesIO(b))
        df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
        tcol = [c for c in df.columns if "time" in c.lower()][0]
        rcol = [c for c in df.columns if "rate" in c.lower()][0]
        t = df[tcol].astype("int64")
        return pd.Series(df[rcol].astype(float).values, index=pd.to_datetime(t, unit="ms", utc=True))
    with ThreadPoolExecutor(8) as ex:
        parts = [x for x in ex.map(one, months()) if x is not None]
    return pd.concat(parts).sort_index() if parts else pd.Series(dtype=float)


def daily_series():
    out = {}
    d = get("https://api.alternative.me/fng/?limit=0&format=json")
    if d:
        out["fng"] = pd.Series({pd.Timestamp(int(x["timestamp"]), unit="s", tz="UTC"): float(x["value"]) for x in d["data"]}).sort_index()
    d = get("https://stablecoins.llama.fi/stablecoincharts/all")
    if d:
        out["stables"] = pd.Series({pd.Timestamp(int(x["date"]), unit="s", tz="UTC"): float((x.get("totalCirculatingUSD") or {}).get("peggedUSD") or 0)
                                    for x in d}).sort_index()
    d = get("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc&metrics=CapMVRVCur,CapRealUSD,SplyCur"
            "&frequency=1d&start_time=2024-06-01&page_size=10000")
    if d and d.get("data"):
        rows = d["data"]
        idx = [pd.Timestamp(r["time"]) for r in rows]
        out["mvrv"] = pd.Series([float(r.get("CapMVRVCur") or np.nan) for r in rows], index=idx)
        out["rp"] = pd.Series([float(r["CapRealUSD"]) / float(r["SplyCur"]) if r.get("CapRealUSD") and r.get("SplyCur") else np.nan for r in rows], index=idx)
    b = None
    try:
        with urllib.request.urlopen(urllib.request.Request("https://farside.co.uk/bitcoin-etf-flow-all-data/", headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r:
            b = r.read().decode("utf-8", "ignore")
    except Exception:  # noqa: BLE001
        b = None
    if b:
        import re
        etf = {}
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", b, re.S):
            cells = [re.sub(r"<[^>]+>|&nbsp;", "", c).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
            if len(cells) < 3:
                continue
            try:
                day = pd.Timestamp(dt.datetime.strptime(cells[0], "%d %b %Y"), tz="UTC")
            except ValueError:
                continue
            v = cells[-1].replace(",", "")
            neg = v.startswith("(") and v.endswith(")")
            try:
                etf[day] = (-1 if neg else 1) * float(v.strip("()"))
            except ValueError:
                pass
        if etf:
            out["etf"] = pd.Series(etf).sort_index()
    return out


def coinbase_1h():
    out = {}
    end = pd.Timestamp.utcnow().floor("h")
    t = T0
    while t < end:
        t2 = min(end, t + pd.Timedelta(hours=300))
        d = get(f"https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=3600&start={t.isoformat()}&end={t2.isoformat()}")
        for r in d or []:
            out[pd.Timestamp(int(r[0]), unit="s", tz="UTC")] = float(r[4])
        t = t2
        time.sleep(0.25)
    return pd.Series(out).sort_index()


def z(s, n):
    return (s - s.rolling(n, min_periods=n // 3).mean()) / s.rolling(n, min_periods=n // 3).std()


def spear(a, b):
    m = ~(np.isnan(a) | np.isnan(b))
    if m.sum() < 30:
        return None
    ra, rb = pd.Series(a[m]).rank().values, pd.Series(b[m]).rank().values
    c = np.corrcoef(ra, rb)[0, 1]
    return float(c) if c == c else None


def main(outp):
    t_start = time.time()
    btc, eth = kl_1h("BTC"), kl_1h("ETH")
    fr = funding()
    D = daily_series()
    cb = coinbase_1h()
    note("factor data", f"BTC {len(btc)} h, ETH {len(eth)} h, funding {len(fr)}, coinbase {len(cb)} h, daily: " +
         ", ".join(f"{k} {len(v)}" for k, v in D.items()) + f" · {time.time() - t_start:.0f}s")
    grid = pd.date_range(T0, btc.index[-1].floor("4h"), freq="4h")
    px = btc.reindex(grid, method="ffill")
    pe = eth.reindex(grid, method="ffill")
    daily = lambda s: s.sort_index().reindex(grid, method="ffill")       # noqa: E731
    S = {}
    if "mvrv" in D:
        S["mvrv"] = -z(daily(D["mvrv"]), 6 * 365)
    if "rp" in D:
        rp = daily(D["rp"])
        S["realized_price"] = ((px <= rp * 1.05).astype(float)).where(rp.notna())
    if "stables" in D:
        st = daily(D["stables"])
        S["stablecoin_mint"] = z(st.pct_change(6 * 7), 6 * 90)
    if "etf" in D:
        e5 = D["etf"].rolling(5).sum()
        S["etf_flows"] = z(daily(e5), 6 * 90)
    if len(cb):
        prem = (cb.reindex(btc.index, method="nearest", tolerance=pd.Timedelta("30min")) / btc - 1) * 100
        S["coinbase_premium"] = z(prem.rolling(24).mean().reindex(grid, method="ffill"), 6 * 30)
    if len(fr):
        f = fr.reindex(grid, method="ffill")
        S["funding"] = -z(f, 6 * 30)
        r24 = px.pct_change(6)
        S["funding_neg_selloff"] = ((f < 0) & (r24 < -0.03)).astype(float)
    if "fng" in D:
        S["fng"] = -(daily(D["fng"]) - 50) / 50
    S["eth_btc_7d"] = (pe / px).pct_change(6 * 7)
    # the regime (BTC 1d)
    d1 = btc.resample("1D").last().dropna()
    e50 = d1.ewm(span=50, adjust=False).mean()
    slope = e50 - e50.shift(10)
    atrp = d1.pct_change().abs().rolling(14).mean()
    q80 = atrp.rolling(365, min_periods=60).quantile(0.8)
    reg = pd.Series(np.where(atrp >= q80, "highvol", np.where((d1 > e50) & (slope > 0), "up", np.where((d1 < e50) & (slope < 0), "down", "range"))),
                    index=d1.index).shift(1).reindex(grid, method="ffill")
    H = {"4h": 1, "24h": 6, "72h": 18}
    fwd = {(a, h): (s.shift(-k) / s - 1).values for a, s in (("BTC", px), ("ETH", pe)) for h, k in H.items()}
    res = {}
    t_end = grid[-1]
    for name, sig in S.items():
        sv = sig.reindex(grid).values.astype(float)
        R = {}
        for (asset, h), fr_ in fwd.items():
            ic_all = spear(sv, fr_)
            folds, f0 = [], T0
            while f0 + pd.Timedelta(days=275) <= t_end:
                fe, te = f0 + pd.Timedelta(days=183), f0 + pd.Timedelta(days=275)
                mi = (grid >= f0) & (grid < fe)
                mo = (grid >= fe) & (grid < te)
                ici, ico = spear(sv[mi], fr_[mi]), spear(sv[mo], fr_[mo])
                if ici is not None and ico is not None:
                    folds.append(ico * (1 if ici >= 0 else -1))          # the OOS IC in the direction learned in-sample
                f0 += pd.Timedelta(days=92)
            byreg = {g: spear(sv[(reg.values == g)], fr_[(reg.values == g)]) for g in ("up", "down", "range", "highvol")}
            m6 = grid >= t_end - pd.Timedelta(days=183)
            m3 = grid >= t_end - pd.Timedelta(days=92)
            oos = float(np.mean(folds)) if folds else None
            t = (oos / (statistics.stdev(folds) / math.sqrt(len(folds)))) if folds and len(folds) > 1 and statistics.stdev(folds) > 0 else None
            right = sum(1 for x in folds if x > 0) / len(folds) if folds else None
            status = ("works" if oos and oos > 0.02 and (right or 0) >= 0.6 and (t or 0) >= 2 else "dead" if oos is not None and oos <= 0 else "unclear")
            R[f"{asset}|{h}"] = {"ic": None if ic_all is None else round(ic_all, 3), "oos_ic": None if oos is None else round(oos, 3),
                                 "oos_t": None if t is None else round(t, 2), "folds_right": None if right is None else round(right, 2),
                                 "ic_6m": None if spear(sv[m6], fr_[m6]) is None else round(spear(sv[m6], fr_[m6]), 3),
                                 "ic_3m": None if spear(sv[m3], fr_[m3]) is None else round(spear(sv[m3], fr_[m3]), 3),
                                 "by_regime": {g: None if v is None else round(v, 3) for g, v in byreg.items()}, "status": status}
        res[name] = R
    # one verdict per factor: its best horizon on BTC (ETH for eth_btc_7d)
    verdict = {}
    for name, R in res.items():
        keys = [k for k in R if k.startswith("ETH|" if name == "eth_btc_7d" else "BTC|")]
        best = max(keys, key=lambda k: (R[k]["oos_ic"] or -9))
        r = R[best]
        oi = max(0.0, r["oos_ic"] or 0)                                    # the best of 3 horizons is picked → only «works» earns a full weight
        w = min(1.0, oi * 10) if r["status"] == "works" else min(0.3, oi * 5) if r["status"] == "unclear" else 0.0
        verdict[name] = {"best": best, "status": r["status"], "oos_ic": r["oos_ic"], "oos_t": r["oos_t"], "weight": round(w, 2),
                         "criteria_id": MAP.get(name), "by_regime": r["by_regime"], "ic_6m": r["ic_6m"], "ic_3m": r["ic_3m"]}
    note("factor scorecard (best horizon per factor; OOS IC in the learned direction)", "\n".join(
        f"{n}: {v['status']} · {v['best']} OOS IC {v['oos_ic']} (t {v['oos_t']}) · 6m {v['ic_6m']} 3m {v['ic_3m']} · weight {v['weight']} · regimes {v['by_regime']}"
        for n, v in verdict.items()))
    note("factor scorecard — all horizons (OOS IC)", "\n".join(
        f"{n}: " + "; ".join(f"{k} {v['oos_ic']}" for k, v in R.items()) for n, R in res.items()))
    json.dump({"asof": int(time.time() * 1000), "verdict": verdict, "detail": res}, open(outp, "w"), default=float)


if __name__ == "__main__":
    main(sys.argv[1])
