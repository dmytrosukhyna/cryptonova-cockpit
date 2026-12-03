"""Gold as a hedge against crypto shocks (owner 03.12.2026 17:15): PAXG (Binance spot daily, data.binance.vision) vs BTC over the last
2 years — the correlation overall and on crypto-shock days (BTC ≤ −5 % in a day; DeFiLlama hacks ≥ $100M), the gold move on those days
and the next 3 days. Usage: gold_shock.py"""
import io, json, math, statistics, urllib.request, zipfile
import datetime as dt


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def get(url, binary=False):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research"}), timeout=60) as r:
            b = r.read()
        return b if binary else json.loads(b.decode())
    except Exception:  # noqa: BLE001
        return None


def daily(sym):
    out = {}
    d = dt.date(2024, 12, 1)
    today = dt.date.today()
    while d < today.replace(day=1):
        b = get(f"https://data.binance.vision/data/spot/monthly/klines/{sym}USDT/1d/{sym}USDT-1d-{d:%Y-%m}.zip", binary=True)
        if b:
            z = zipfile.ZipFile(io.BytesIO(b))
            for ln in z.read(z.namelist()[0]).decode().splitlines():
                x = ln.split(",")
                if x and x[0].isdigit():
                    t = int(x[0]); t = t // 1000 if t > 10 ** 14 else t
                    out[dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).date()] = float(x[4])
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def corr(a, b):
    ma, mb = statistics.mean(a), statistics.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return round(num / den, 3) if den else None


def main():
    btc, gold = daily("BTC"), daily("PAXG")
    days = sorted(set(btc) & set(gold))
    rb = {d: btc[d] / btc[p] - 1 for p, d in zip(days, days[1:])}
    rg = {d: gold[d] / gold[p] - 1 for p, d in zip(days, days[1:])}
    ds = sorted(rb)
    shock = [d for d in ds if rb[d] <= -0.05]
    hacks = get("https://api.llama.fi/hacks") or []
    hd = sorted({dt.datetime.fromtimestamp(int(h["date"]), dt.timezone.utc).date() for h in hacks if float(h.get("amount") or 0) >= 1e8} & set(ds))
    def fwd(d, n):
        i = days.index(d)
        return (gold[days[min(i + n, len(days) - 1)]] / gold[d] - 1) * 100
    res = {"days": len(ds), "corr_all": corr([rb[d] for d in ds], [rg[d] for d in ds]),
           "btc_shock_days": len(shock), "gold_on_shock_day_mean_pct": round(statistics.mean([rg[d] * 100 for d in shock]), 2) if shock else None,
           "gold_up_share_on_shock_days": round(sum(1 for d in shock if rg[d] > 0) / len(shock), 2) if shock else None,
           "gold_next3d_after_shock_mean_pct": round(statistics.mean([fwd(d, 3) for d in shock]), 2) if shock else None,
           "corr_on_down5_days": corr([rb[d] for d in shock], [rg[d] for d in shock]) if len(shock) > 2 else None,
           "hack_days_100m": len(hd), "gold_on_hack_days_mean_pct": round(statistics.mean([rg[d] * 100 for d in hd]), 2) if hd else None,
           "btc_on_hack_days_mean_pct": round(statistics.mean([rb[d] * 100 for d in hd]), 2) if hd else None,
           "shock_list": [[str(d), round(rb[d] * 100, 1), round(rg[d] * 100, 2)] for d in shock]}
    note("gold vs crypto shocks (PAXG, 2y)", json.dumps(res))


if __name__ == "__main__":
    main()
