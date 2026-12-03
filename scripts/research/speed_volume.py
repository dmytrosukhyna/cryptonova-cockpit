"""Speed × volume sell-offs (owner 03.12.2026 17:18: «a fast drop on heavy volume usually continues; a wavy downtrend does not»).
Last 2 years, Binance USDT-M 1m klines (volume, taker-buy volume) + the 5m metrics archive (open interest), BTC / ETH / SOL + the
top-5-beta alts (TIA SUI FET ARB INJ). Rules fixed before the run:
  signal at a 1m close: a drop ≥ x % over w minutes (w = 1 / 5 / 15), AND the window's volume ≥ k × the median of its previous 20
  windows (k = 1 [no filter] / 2 / 3 / 5), AND the window's taker-SELL share ≥ s (0 [no filter] / 60 / 65 / 70 %), AND the OI over the
  window: any / rising («new selling») / falling («liquidation flush»); one signal per coin per 60 min.
  outcome: a SHORT at the next 1m open, held 15 / 60 / 240 min (costs: 0.05 % taker + 0.05 % slippage a side, alts 0.10 %);
  the false-alarm rate = the share of signals with no continuation (60-min short ≤ 0).
Bonferroni over the cells (the 60-min horizon is the test; 15 / 240 descriptive); walk-forward fit 6 m → test 3 m per window w;
the last 6 and 3 months. Usage: speed_volume.py OUT.json"""
import io, json, math, statistics, sys, time, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

COINS = ["BTC", "ETH", "SOL", "TIA", "SUI", "FET", "ARB", "INJ"]
MAJ = ("BTC", "ETH", "SOL")
T0 = int(pd.Timestamp("2024-12-01", tz="UTC").timestamp() * 1000)
MIN = 60_000
XS = {1: [0.3, 0.5, 0.75], 5: [0.5, 0.75, 1.0, 1.5], 15: [0.75, 1.0, 1.5, 2.0]}
KS = [1, 2, 3, 5]
SS = [0.0, 0.60, 0.65, 0.70]
OIS = ["any", "rising", "falling"]
HOR = (15, 60, 240)


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def get(url):
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research"}), timeout=90) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            if getattr(e, "code", None) == 404:
                return None
            time.sleep(2 + 3 * i)
    return None


def kl(coin, tag, kind):
    b = get(f"https://data.binance.vision/data/futures/um/{kind}/klines/{coin}USDT/1m/{coin}USDT-1m-{tag}.zip")
    if not b:
        return None
    z = zipfile.ZipFile(io.BytesIO(b))
    df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), header=None, usecols=[0, 1, 4, 5, 9], names=["t", "o", "c", "v", "tb"], dtype=str)
    df = df[df["t"].str.isdigit()]
    return df.astype({"t": "int64", "o": "float64", "c": "float64", "v": "float64", "tb": "float64"})


def metrics(coin, day):
    b = get(f"https://data.binance.vision/data/futures/um/daily/metrics/{coin}USDT/{coin}USDT-metrics-{day}.zip")
    if not b:
        return None
    z = zipfile.ZipFile(io.BytesIO(b))
    df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
    ts = pd.to_datetime(df["create_time"], utc=True)
    ms = ((ts - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(milliseconds=1)).astype("int64")      # unit-safe (pandas 3 keeps µs)
    return pd.DataFrame({"t": ms, "oi": df["sum_open_interest"].astype(float)})


def load(coin):
    now = pd.Timestamp.utcnow()
    months = [m.strftime("%Y-%m") for m in pd.period_range("2024-12", (now - pd.offsets.MonthBegin(1)).strftime("%Y-%m"), freq="M")]
    days = [d.strftime("%Y-%m-%d") for d in pd.date_range("2024-12-01", (now - pd.Timedelta(days=2)).strftime("%Y-%m-%d"))]
    with ThreadPoolExecutor(12) as ex:
        ks = [x for x in ex.map(lambda m: kl(coin, m, "monthly"), months) if x is not None]
        cur = [d for d in days if d >= now.strftime("%Y-%m-01")]
        ks += [x for x in ex.map(lambda d: kl(coin, d, "daily"), cur) if x is not None]
        ms = [x for x in ex.map(lambda d: metrics(coin, d), days) if x is not None]
    k = pd.concat(ks).drop_duplicates("t").sort_values("t")
    m = pd.concat(ms).drop_duplicates("t").sort_values("t") if ms else pd.DataFrame({"t": [], "oi": []})
    k = k[k["t"] >= T0]
    idx = pd.Index(np.arange(T0, int(k["t"].max()) + MIN, MIN))
    k = k.set_index("t").reindex(idx)
    k["c"] = k["c"].ffill()
    k["o"] = k["o"].fillna(k["c"])
    k[["v", "tb"]] = k[["v", "tb"]].fillna(0.0)
    oi = m.set_index("t")["oi"].reindex(idx, method="ffill") if len(m) else pd.Series(np.nan, index=idx)
    return {"t": idx.values, "o": k["o"].values, "c": k["c"].values, "v": k["v"].values, "tb": k["tb"].values, "oi": oi.values}


def cells_for(D, w):
    c, v, tb, oi = D["c"], D["v"], D["tb"], D["oi"]
    n = len(c)
    drop = np.full(n, np.nan)
    drop[w:] = (c[w:] / c[:-w] - 1) * 100
    ws = pd.Series(v).rolling(w).sum().values
    wtb = pd.Series(tb).rolling(w).sum().values
    sell = 1 - np.where(ws > 0, wtb / np.maximum(ws, 1e-12), np.nan)
    prev = np.vstack([np.r_[np.full(j * w, np.nan), ws[:-j * w]] for j in range(1, 21)])
    med = np.nanmedian(prev, axis=0)
    vr = np.where(med > 0, ws / med, np.nan)
    doi = np.full(n, np.nan)
    doi[w:] = oi[w:] / oi[:-w] - 1
    return drop, vr, sell, doi


def triggers(mask):
    idx = np.where(mask)[0]
    out, last = [], -10 ** 9
    for i in idx:
        if i - last >= 60:
            out.append(i)
            last = i
    return np.array(out, dtype=np.int64)


def main(outp):
    t_start = time.time()
    data = {}
    for coin in COINS:
        try:
            data[coin] = load(coin)
        except Exception as e:  # noqa: BLE001
            note(f"sv load {coin}", f"{type(e).__name__}: {e}")
    note("sv data", f"{sorted(data)} · {time.time() - t_start:.0f}s · OI coverage / share of minutes with an OI change " + ", ".join(
        f"{c} {float(np.isfinite(d['oi']).mean()):.2f}/{float((np.diff(d['oi']) != 0).mean()):.2f}" for c, d in data.items()))
    res = {}
    t_end = max(int(d["t"][-1]) for d in data.values())
    t6, t3 = t_end - 183 * 86_400_000, t_end - 92 * 86_400_000
    for coin, D in data.items():
        o, c, t = D["o"], D["c"], D["t"]
        n = len(c)
        cost = 0.2 if coin in MAJ else 0.3
        for w, xs in XS.items():
            drop, vr, sell, doi = cells_for(D, w)
            for x in xs:
                base = drop <= -x
                for k in KS:
                    mk = base & ((vr >= k) if k > 1 else True)
                    for s in SS:
                        ms = mk & ((sell >= s) if s > 0 else True)
                        for oc in OIS:
                            m = ms & (doi > 0 if oc == "rising" else doi < 0 if oc == "falling" else True)
                            ev = triggers(np.nan_to_num(m, nan=0).astype(bool))
                            ev = ev[ev + 1 + max(HOR) < n]
                            if len(ev) == 0:
                                continue
                            e = o[ev + 1]
                            out = {h: (e - c[ev + h]) / e * 100 - cost for h in HOR}
                            key = f"w{w}|x{x}|k{k}|s{s}|oi_{oc}"
                            L = res.setdefault(key, {"t": [], **{h: [] for h in HOR}, "coin": []})
                            L["t"] += list(t[ev])
                            for h in HOR:
                                L[h] += list(out[h])
                            L["coin"] += [coin] * len(ev)
        print(f"sv {coin} done · {time.time() - t_start:.0f}s", flush=True)

    def cst(ts, xs):
        g = {}
        for a, b in zip(ts, xs):
            g.setdefault(a, []).append(b)
        m = [sum(v) / len(v) for v in g.values()]
        if len(m) < 2:
            return {"n": len(xs)}
        sd = statistics.stdev(m)
        return {"n": len(xs), "mean": round(float(np.mean(xs)), 3), "t": round(statistics.mean(m) / (sd / math.sqrt(len(m))), 2) if sd else 0.0,
                "false": round(float(np.mean(np.array(xs) <= 0)), 2)}
    rows = []
    for key, L in res.items():
        if len(L[60]) < 30:
            continue
        T = np.array(L["t"])
        r = {"key": key, "n": len(L[60])}
        for h in HOR:
            s = cst(L["t"], L[h])
            r[f"m{h}"], r[f"t{h}"] = s.get("mean"), s.get("t")
            if h == 60:
                r["false60"] = s.get("false")
        a6 = np.array(L[60])[T >= t6]
        a3 = np.array(L[60])[T >= t3]
        r["m60_6m"] = round(float(a6.mean()), 3) if len(a6) else None
        r["m60_3m"] = round(float(a3.mean()), 3) if len(a3) else None
        r["n6"] = int(len(a6))
        rows.append(r)
    zb = round(__import__("statistics").NormalDist().inv_cdf(1 - 0.025 / max(1, len(rows))), 2)
    rows.sort(key=lambda r: -(r.get("t60") or -9))
    passed = [r for r in rows if (r.get("t60") or 0) >= zb and (r.get("m60_6m") or 0) > 0 and (r.get("m60_3m") or 0) > 0]
    note("sv top (60-min short after costs)", f"cells {len(rows)}, Bonferroni t ≥ {zb}, passed {len(passed)}\n" + "\n".join(
        f"{r['key']}: n{r['n']} 15m {r['m15']}% (t{r['t15']}) 60m {r['m60']}% (t{r['t60']}) false {r['false60']} 240m {r['m240']}% (t{r['t240']}) | 6m {r['m60_6m']} 3m {r['m60_3m']}"
        for r in rows[:18]))
    # the key split: rising OI (new selling) vs falling OI (liquidation flush), same speed / volume / taker
    pairs = []
    for r in rows:
        if r["key"].endswith("oi_rising"):
            f = next((q for q in rows if q["key"] == r["key"].replace("oi_rising", "oi_falling")), None)
            if f and r["n"] >= 30 and f["n"] >= 30:
                pairs.append((r, f))
    pairs.sort(key=lambda p: -(p[0]["n"] + p[1]["n"]))
    note("sv split: new selling (OI ↑) vs liquidation flush (OI ↓)", "\n".join(
        f"{r['key'][:-10]}: OI↑ n{r['n']} 60m {r['m60']}% false {r['false60']} 240m {r['m240']}% | OI↓ n{f['n']} 60m {f['m60']}% false {f['false60']} 240m {f['m240']}%"
        for r, f in pairs[:16]))
    # walk-forward per window
    wf = {}
    for w in XS:
        keys = [k for k in res if k.startswith(f"w{w}|") and len(res[k][60]) >= 30]
        oos, f0 = [], T0
        folds = []
        while f0 + 275 * 86_400_000 <= t_end:
            fe, te = f0 + 183 * 86_400_000, f0 + 275 * 86_400_000
            best, bt = None, -1e9
            for k in keys:
                T = np.array(res[k]["t"])
                xs = np.array(res[k][60])[(T >= f0) & (T < fe)]
                if len(xs) >= 20 and xs.mean() > bt:
                    best, bt = k, float(xs.mean())
            if best:
                T = np.array(res[best]["t"])
                xs = np.array(res[best][60])[(T >= fe) & (T < te)]
                oos += list(xs)
                folds.append([pd.Timestamp(f0, unit="ms").strftime("%Y-%m"), best, round(bt, 3), round(float(xs.mean()), 3) if len(xs) else None, int(len(xs))])
            f0 += 92 * 86_400_000
        wf[w] = {"oos_mean": round(float(np.mean(oos)), 3) if oos else None, "n": len(oos), "folds": folds}
    note("sv walk-forward (fit 6m → test 3m, 60-min short)", json.dumps(wf))
    passed = [r for r in passed if ((wf.get(int(r["key"].split("|")[0][1:])) or {}).get("oos_mean") or 0) > 0]
    note("sv verdict", f"passed (Bonferroni + last 6m and 3m > 0 + its window's walk-forward > 0): {len(passed)}\n" + "\n".join(r["key"] for r in passed[:10]))
    json.dump({"rows": rows, "passed": passed, "bonferroni_t": zb, "wf": wf}, open(outp, "w"), default=float)
    note("sv done", f"{time.time() - t_start:.0f}s")


if __name__ == "__main__":
    main(sys.argv[1])
