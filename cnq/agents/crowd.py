"""«Толпа vs крупные» (owner 06.12 20:50, from a video about the retail long/short count against the price). Research and paper only:
nothing here trades. The crypto analog of the retail-positioning indicator:
  • толпа — Binance USDT-M globalLongShortAccountRatio (the share of ALL accounts that are net long), OKX rubik
    long-short-account-ratio as the second source;
  • крупные — Binance topLongShortAccountRatio (top 20 % accounts by margin) and topLongShortPositionRatio (their positions);
  • open interest (openInterestHist) and the taker buy / sell ratio; the price (OKX).
The indicator per coin: the crowd's long share and its 4 h / 24 h change (percentage points), the large traders' long share, the
divergence (the crowd adds longs while the large traders cut, or the reverse, by ≥ DIV_PP over 4 h), where the crowd stands in its
own 30-day range (percentile, once ≥ 7 days are logged), the price.
Signals (for the post-mortem's «первым увидел» via the hit log): an extreme (top / bottom 10 % of 30 days), a surge (± SURGE_PP in
4 h against the price), a divergence. Stdlib only; http is injectable for the tests."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

COINS = ("BTC", "ETH", "SOL")
BN = "https://fapi.binance.com"
OKX = "https://www.okx.com"
H, M5, DAY = 3_600_000, 300_000, 86_400_000
DIV_PP = 3.0          # the divergence threshold: crowd and large traders 4 h changes in opposite directions, ≥ 3 pp apart
SURGE_PP = 3.0        # the surge: the crowd's long share ± 3 pp in 4 h while the price moves the other way
EXT_PCT = 10          # the extreme: the crowd's long share in its top / bottom 10 % of the last 30 days
UA = {"User-Agent": "cnq-crowd/1.0"}

BN_EP = {"crowd": "/futures/data/globalLongShortAccountRatio", "top_acc": "/futures/data/topLongShortAccountRatio",
         "top_pos": "/futures/data/topLongShortPositionRatio", "oi": "/futures/data/openInterestHist", "taker": "/futures/data/takerlongshortRatio"}


def http_get(url: str, timeout: int = 15):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return json.loads(r.read().decode())


def bn_series(coin: str, metric: str, period: str = "5m", limit: int = 500, start: int | None = None, end: int | None = None, http=http_get) -> dict:
    """{t: value} — crowd / top_acc / top_pos: the LONG share in % (longAccount × 100); oi: USD value; taker: buy / sell ratio"""
    q = {"symbol": f"{coin}USDT", "period": period, "limit": limit}
    if start is not None:
        q["startTime"] = start
    if end is not None:
        q["endTime"] = end
    rows = http(BN + BN_EP[metric] + "?" + urllib.parse.urlencode(q)) or []
    out = {}
    if not isinstance(rows, list):
        return out
    for r in rows:
        try:
            t = int(r["timestamp"])
            if metric in ("crowd", "top_acc", "top_pos"):
                out[t] = round(float(r["longAccount"]) * 100, 2)
            elif metric == "oi":
                out[t] = round(float(r["sumOpenInterestValue"]), 0)
            else:
                out[t] = round(float(r["buySellRatio"]), 4)
        except (KeyError, TypeError, ValueError):
            pass
    return out


def okx_crowd(coin: str, period: str = "1H", http=http_get, begin: int | None = None, end: int | None = None) -> dict:
    """OKX rubik long/short ACCOUNT ratio of the coin's USDT swap → {t: long share %} (ratio r → r / (1 + r))"""
    q = {"instId": f"{coin}-USDT-SWAP", "period": period}
    if begin is not None:
        q["begin"] = begin
    if end is not None:
        q["end"] = end
    d = (http(OKX + "/api/v5/rubik/stat/contracts/long-short-account-ratio-contract?" + urllib.parse.urlencode(q)) or {}).get("data") or []
    out = {}
    for r in d:
        try:
            x = float(r[1])
            out[int(r[0])] = round(x / (1 + x) * 100, 2)
        except (TypeError, ValueError, IndexError):
            pass
    return out


def okx_px(coin: str, bar: str = "5m", limit: int = 300, http=http_get) -> dict:
    d = (http(OKX + "/api/v5/market/candles?" + urllib.parse.urlencode({"instId": f"{coin}-USDT-SWAP", "bar": bar, "limit": limit})) or {}).get("data") or []
    return {int(r[0]): float(r[4]) for r in d if len(r) > 4}


def _at(rows: list, t: int, key: str):
    """the value of `key` at or before t (rows sorted by t)"""
    v = None
    for r in rows:
        if r["t"] > t:
            break
        if r.get(key) is not None:
            v = r[key]
    return v


def pctile(xs: list, x: float) -> int:
    return round(100 * (sum(1 for y in xs if y < x) + 0.5 * sum(1 for y in xs if y == x)) / len(xs)) if xs else None   # mid-rank


def indicator(rows: list, now: int | None = None) -> dict | None:
    """rows = [{t, crowd, top_acc, top_pos, oi, taker, okx_crowd, px}] of ONE coin (5-minute log) → the panel's numbers"""
    rows = sorted((r for r in rows if r.get("crowd") is not None), key=lambda r: r["t"])
    if not rows:
        return None
    last = rows[-1]
    t = last["t"]
    out = {"t": t, "crowd": last["crowd"], "top_acc": last.get("top_acc"), "top_pos": last.get("top_pos"), "oi": last.get("oi"),
           "taker": last.get("taker"), "okx_crowd": _at(rows, t, "okx_crowd"), "px": _at(rows, t, "px")}
    for lab, dt_ in (("4h", 4 * H), ("24h", 24 * H)):
        c0, p0, tp0 = _at(rows, t - dt_, "crowd"), _at(rows, t - dt_, "px"), _at(rows, t - dt_, "top_pos")
        ok = rows[0]["t"] <= t - dt_
        out[f"d_crowd_{lab}"] = round(last["crowd"] - c0, 2) if ok and c0 is not None else None
        out[f"d_top_{lab}"] = round(last["top_pos"] - tp0, 2) if ok and tp0 is not None and last.get("top_pos") is not None else None
        out[f"d_px_{lab}"] = round((out["px"] / p0 - 1) * 100, 2) if ok and p0 and out["px"] else None
    win = [r["crowd"] for r in rows if r["t"] >= t - 30 * DAY]
    days = (t - rows[0]["t"]) / DAY
    out["days"] = round(days, 1)
    out["pctile_30d"] = pctile(win, last["crowd"]) if days >= 7 else None
    dc, dtp = out.get("d_crowd_4h"), out.get("d_top_4h")
    div = None
    if dc is not None and dtp is not None and dc * dtp < 0 and abs(dc - dtp) >= DIV_PP:
        div = "толпа набирает лонги, крупные сокращают" if dc > 0 else "толпа сокращает лонги, крупные набирают"
    out["divergence_ru"] = div
    return out


def signals(ind: dict, coin: str) -> list:
    """the events for the hit log: [(t, text)]"""
    if not ind:
        return []
    out = []
    p = ind.get("pctile_30d")
    if p is not None and (p >= 100 - EXT_PCT or p <= EXT_PCT):
        out.append((ind["t"], f"{coin}: доля лонгов толпы {ind['crowd']:.1f}% — {'верх' if p >= 50 else 'низ'} 10% за 30 дней"))
    dc, dp = ind.get("d_crowd_4h"), ind.get("d_px_4h")
    if dc is not None and dp is not None and abs(dc) >= SURGE_PP and dc * dp < 0:
        out.append((ind["t"], f"{coin}: толпа {dc:+.1f} п.п. лонгов за 4ч против цены ({dp:+.1f}%)"))
    if ind.get("divergence_ru"):
        out.append((ind["t"], f"{coin}: {ind['divergence_ru']} (толпа {ind['d_crowd_4h']:+.1f}, крупные {ind['d_top_4h']:+.1f} п.п. за 4ч)"))
    return out


def line_ru(ind: dict, coin: str = "BTC") -> str | None:
    """one line for the market view / the forecast"""
    if not ind:
        return None
    s = f"Толпа {coin}: {ind['crowd']:.0f}% счетов в лонге"
    if ind.get("d_crowd_24h") is not None:
        s += f" ({ind['d_crowd_24h']:+.1f} п.п. за сутки)"
    if ind.get("top_pos") is not None:
        s += f", крупные — {ind['top_pos']:.0f}% позиций в лонге"
    if ind.get("pctile_30d") is not None:
        s += f"; {ind['pctile_30d']}-й процентиль за 30 дней"
    if ind.get("divergence_ru"):
        s += f"; расхождение: {ind['divergence_ru']}"
    return s + ". Информация, не сигнал."


def public_doc(by_coin: dict, now: int, src_err: dict | None = None) -> dict:
    """web/crowd.json: per coin the indicator + the last 7 days at 1 h (the panel's lines)"""
    coins = {}
    for c, rows in by_coin.items():
        rows = sorted(rows, key=lambda r: r["t"])
        ind = indicator(rows, now)
        hist, seen = [], set()
        for r in rows:
            if r["t"] < now - 7 * DAY or r.get("crowd") is None:
                continue
            h = r["t"] // H
            if h in seen:
                continue
            seen.add(h)
            hist.append([r["t"], r.get("crowd"), r.get("top_pos"), r.get("px")])
        coins[c] = {"now": ind, "line_ru": line_ru(ind, c), "hist_1h": hist}
    return {"asof": now, "title_ru": "Толпа vs крупные", "about_ru": "Толпа — доля всех счетов Binance USDT-M, которые в лонге "
            "(globalLongShortAccountRatio); крупные — доля лонгов в позициях топ-20 % счетов (topLongShortPositionRatio). Расхождение — "
            f"за 4 ч толпа и крупные идут в разные стороны на ≥ {DIV_PP:g} п.п. Информация, не сигнал: гипотезы проверяются в журнале петли.",
            "coins": coins, "errors": src_err or {}}
