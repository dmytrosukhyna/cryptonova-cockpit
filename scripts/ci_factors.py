"""web/factors.json (owner 03.12.2026 16:48: «добавляй всё в анализ рынка»): the free, reachable market factors in one public file for
the analyst, «Ситуация сейчас» and the reports (sessions read it; they never fetch these sources themselves). Each factor carries its
value, a short reading (bull / bear / neutral) and its source; a failed source is listed in «errors», never invented.
  • on-chain: BTC realized price and MVRV (CoinMetrics community API: CapRealUSD / SplyCur, CapMVRVCur);
  • market structure: BTC and ETH dominance, total market cap 24h (CoinGecko /global); ETH/BTC (OKX);
  • stablecoins: USDT + USDC + all stablecoins supply now vs 1 and 7 days ago (DefiLlama) — mint / burn;
  • flows: US spot BTC ETF net flow, last day and 5-day sum (Farside); Coinbase premium (Coinbase BTC-USD vs OKX BTC-USDT);
    Korea premium (Upbit KRW-BTC vs OKX BTC-USDT × USD/KRW from frankfurter.app);
  • derivatives: BTC perp funding (OKX), BTC OI 24h change and the long/short account ratio (OKX rubik);
  • sentiment: Fear & Greed (alternative.me).
Usage: ci_factors.py web/factors.json"""
import json, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = {"User-Agent": "Mozilla/5.0 (cnq-factors)"}


def get(url, raw=False, timeout=15):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        b = r.read().decode("utf-8", "ignore")
    return b if raw else json.loads(b)


def okx(path):
    d = get("https://www.okx.com" + path)
    if str(d.get("code")) != "0":
        raise RuntimeError(d.get("msg") or "okx")
    return d.get("data") or []


def lean(x, bull, bear):
    """«bull» if x ≥ bull, «bear» if x ≤ bear (thresholds in the factor's own unit), else «neutral»"""
    if x is None:
        return None
    return "bull" if x >= bull else "bear" if x <= bear else "neutral"


def f_onchain():
    d = get("https://community-api.coinmetrics.io/v4/timeseries/asset-metrics?assets=btc&metrics=CapRealUSD,SplyCur,CapMVRVCur,PriceUSD"
            "&frequency=1d&page_size=10&paging_from=end")
    rows = [r for r in d.get("data") or [] if r.get("CapRealUSD") and r.get("SplyCur")]
    r = rows[-1]
    rp = float(r["CapRealUSD"]) / float(r["SplyCur"])
    mv = float(r["CapMVRVCur"]) if r.get("CapMVRVCur") else None
    return {"btc_realized_price": round(rp, 0), "btc_mvrv": round(mv, 3) if mv else None, "btc_price_cm": float(r.get("PriceUSD") or 0),
            "day": r["time"][:10], "lean": lean(-(mv or 1.5), -1.0, -3.0) if mv else None,
            "note_ru": "MVRV < 1 — цена ниже средней цены покупки всех монет (исторически зона дна); > 3 — перегрев"}


def f_global():
    g = get("https://api.coingecko.com/api/v3/global")["data"]
    return {"btc_dominance": round(g["market_cap_percentage"]["btc"], 2), "eth_dominance": round(g["market_cap_percentage"]["eth"], 2),
            "total_mcap_usd": round(g["total_market_cap"]["usd"]), "mcap_chg_24h_pct": round(g.get("market_cap_change_percentage_24h_usd") or 0, 2)}


def f_ethbtc():
    rows = sorted(okx("/api/v5/market/candles?instId=ETH-BTC&bar=1D&limit=8"), key=lambda r: int(r[0]))
    c = [float(r[4]) for r in rows]
    return {"eth_btc": c[-1], "eth_btc_chg_7d_pct": round((c[-1] / c[0] - 1) * 100, 2), "lean": lean((c[-1] / c[0] - 1) * 100, 3, -3)}


def f_stables():
    d = get("https://stablecoins.llama.fi/stablecoins?includePrices=false")
    out = {}
    tot = {"now": 0.0, "d1": 0.0, "d7": 0.0}
    for a in d.get("peggedAssets") or []:
        if a.get("pegType") != "peggedUSD":
            continue
        now = float((a.get("circulating") or {}).get("peggedUSD") or 0)
        d1 = float((a.get("circulatingPrevDay") or {}).get("peggedUSD") or 0)
        d7 = float((a.get("circulatingPrevWeek") or {}).get("peggedUSD") or 0)
        tot["now"] += now
        tot["d1"] += d1
        tot["d7"] += d7
        if a.get("symbol") in ("USDT", "USDC"):
            out[a["symbol"]] = {"supply_usd": round(now), "chg_1d_usd": round(now - d1), "chg_7d_usd": round(now - d7)}
    out["all"] = {"supply_usd": round(tot["now"]), "chg_1d_usd": round(tot["now"] - tot["d1"]), "chg_7d_usd": round(tot["now"] - tot["d7"])}
    out["lean"] = lean(out["all"]["chg_7d_usd"] / 1e9, 1.0, -0.5)
    out["note_ru"] = "Рост предложения стейблкоинов (минт) — новые деньги в крипту; сжатие (сжигание) — отток"
    return out


def f_etf():
    b = get("https://farside.co.uk/bitcoin-etf-flow-all-data/", raw=True, timeout=25)
    days = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", b, re.S):
        cells = [re.sub(r"<[^>]+>|&nbsp;", "", c).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if len(cells) < 3 or not re.match(r"\d{1,2} \w{3} \d{4}", cells[0]):
            continue
        v = cells[-1].replace(",", "")
        neg = v.startswith("(") and v.endswith(")")
        try:
            days.append((cells[0], (-1 if neg else 1) * float(v.strip("()"))))
        except ValueError:
            continue
    if not days:
        raise RuntimeError("no rows (blocked?)")
    last5 = days[-5:]
    s5 = sum(v for _, v in last5)
    return {"btc_etf_last_day": days[-1][0], "btc_etf_net_musd": days[-1][1], "btc_etf_5d_musd": round(s5, 1),
            "lean": lean(s5, 500, -500), "note_ru": "Чистый приток в спотовые BTC-ETF США, млн $ (Farside)"}


def f_premiums():
    okx_btc = float(okx("/api/v5/market/ticker?instId=BTC-USDT")[0]["last"])
    cb = float(get("https://api.exchange.coinbase.com/products/BTC-USD/ticker")["price"])
    out = {"coinbase_premium_pct": round((cb / okx_btc - 1) * 100, 3), "okx_btc_usdt": okx_btc, "coinbase_btc_usd": cb}
    out["lean"] = lean(out["coinbase_premium_pct"], 0.05, -0.05)
    try:
        up = float(get("https://api.upbit.com/v1/ticker?markets=KRW-BTC")[0]["trade_price"])
        krw = float(get("https://api.frankfurter.app/latest?from=USD&to=KRW")["rates"]["KRW"])
        out["korea_premium_pct"] = round((up / krw / okx_btc - 1) * 100, 2)
    except Exception as e:  # noqa: BLE001
        out["korea_error"] = type(e).__name__
    out["note_ru"] = "Премия Coinbase > 0 — спрос американских покупателей; < 0 — продают в США. Корейская премия — розница Азии"
    return out


def f_derivs():
    fr = float(okx("/api/v5/public/funding-rate?instId=BTC-USDT-SWAP")[0]["fundingRate"])
    oi = sorted(okx("/api/v5/rubik/stat/contracts/open-interest-volume?ccy=BTC&period=1H"), key=lambda r: int(r[0]))
    ls = sorted(okx("/api/v5/rubik/stat/contracts/long-short-account-ratio?ccy=BTC&period=1H"), key=lambda r: int(r[0]))
    out = {"btc_funding_pct_8h": round(fr * 100, 4), "lean_funding": lean(-fr * 100, 0.005, -0.03)}
    if len(oi) >= 25:
        out["btc_oi_chg_24h_pct"] = round((float(oi[-1][1]) / float(oi[-25][1]) - 1) * 100, 2)
    if ls:
        out["btc_long_short_ratio"] = float(ls[-1][1])
    out["note_ru"] = "Отрицательный фандинг в падении — толпа в шортах (топливо для отскока); высокий положительный — перегрев лонгов"
    return out


def f_fng():
    d = get("https://api.alternative.me/fng/?limit=2")["data"]
    v = int(d[0]["value"])
    return {"fng": v, "fng_label": d[0]["value_classification"], "fng_prev": int(d[1]["value"]),
            "lean": "bull" if v <= 20 else "bear" if v >= 80 else "neutral",
            "note_ru": "Крайний страх (≤ 20) исторически чаще зона покупок; крайняя жадность (≥ 80) — осторожность"}


JOBS = {"onchain": f_onchain, "market": f_global, "eth_btc": f_ethbtc, "stablecoins": f_stables, "etf": f_etf, "premiums": f_premiums,
        "derivatives": f_derivs, "sentiment": f_fng}


def main(outp):
    doc = {"asof": int(time.time() * 1000), "factors": {}, "errors": {},
           "note_ru": "Факторы рынка (бесплатные источники). «lean» — сторона, которую фактор подсказывает сам по себе; веса — в карточке факторов."}

    def one(kv):
        k, f = kv
        try:
            return k, f(), None
        except Exception as e:  # noqa: BLE001
            return k, None, f"{type(e).__name__}: {str(e)[:120]}"
    with ThreadPoolExecutor(8) as ex:
        for k, v, err in ex.map(one, JOBS.items()):
            if v is not None:
                doc["factors"][k] = v
            else:
                doc["errors"][k] = err
    leans = [v.get("lean") for v in doc["factors"].values() if isinstance(v, dict) and v.get("lean")]
    doc["leans"] = {"bull": leans.count("bull"), "bear": leans.count("bear"), "neutral": leans.count("neutral")}
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    print("factors:", sorted(doc["factors"]), "errors:", doc["errors"])


if __name__ == "__main__":
    main(sys.argv[1])
