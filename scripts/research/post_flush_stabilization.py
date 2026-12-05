"""«Направление рынка» daily study 05.12.2026 — what happens AFTER a flush once the low stops updating?

Question (the analyst's own 24 h call after the 04→05.12 crash 48.1k → 41.5k): does «the low has not been renewed for 8 h»
predict a bounce over the next 24 / 72 h, or is it a pause before the next leg down?

RULES — fixed in this file BEFORE the first run (05.12.2026 07:45 UTC), no tuning afterwards:
  data   : data.binance.vision USDⓈ-M 1h klines BTCUSDT / ETHUSDT and daily metrics (OI, 5-min), 2024-12-01 .. today−2 d (last 2 years)
  event  : first 1h close where close / close 24 h earlier − 1 ≤ −T  (T ∈ {6 %, 8 %}); a new event only ≥ 72 h after the previous one
  S1 now : long from the event close
  S2 calm: within 24 h after the event, the first hour where the running low (min of 1h lows since the event hour, incl.) has not been
           undercut for 8 consecutive hours → long from that hour's close
  S3 calm+washout: S2 AND OI at that hour ≤ 0.90 × OI 24 h before the event (deleveraging done) → long
  horizons 24 h, 72 h; costs 0.10 % round trip + funding is ignored (≤ 0.03 % over 3 d in these episodes; noted)
  base   : mean 24 h / 72 h return of a long from EVERY hour in the same period (drift) — edge = mean − base
  tests  : 3 setups × 2 thresholds × 2 horizons = 12 (Bonferroni ×12). PASS (BTC): n ≥ 15, net mean > 0 in both halves
           (A = before 2025-12-01, B = after), one-sided t p·12 < 0.05, ETH net mean > 0.
  also reported (description, not a test): share of S2 episodes where price undercut the event low within the next 72 h
  («retest of the low»), and max drawdown from entry inside 72 h.

usage: python scripts/research/post_flush_stabilization.py docs/research/post_flush_2026-12-05.md docs/research/post_flush_2026-12-05.json
"""
import json, math, os, sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # fetch / rows / pool / months / days (public files only)

BASE = M.BASE
START = date(2024, 11, 28)
EVAL0 = datetime(2024, 12, 1, tzinfo=timezone.utc)
SPLIT = datetime(2025, 12, 1, tzinfo=timezone.utc)
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
COST, NTESTS, H = 0.10, 12, 3600000


def load(sym):
    K = {}
    urls = [f"{BASE}/monthly/klines/{sym}/1h/{sym}-1h-{y}-{m:02d}.zip" for y, m in M.months(START, END)]
    urls += [f"{BASE}/daily/klines/{sym}/1h/{sym}-1h-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            t = int(r[0])
            t = t // 1000 if t > 10**14 else t
            K[t] = (float(r[2]), float(r[3]), float(r[4]))  # high, low, close
    OI = {}
    ds = list(M.days(START, END))
    for p in M.pool([f"{BASE}/daily/metrics/{sym}/{sym}-metrics-{d:%Y-%m-%d}.zip" for d in ds]):
        for r in M.rows(p):
            if not isinstance(r, dict):
                continue
            try:
                ts = datetime.strptime(r["create_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                OI[int(ts.timestamp() * 1000) // H * H] = float(r["sum_open_interest"])
            except (KeyError, ValueError):
                pass
    return K, OI


def tstat(x):
    n = len(x)
    if n < 3:
        return None, None
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-9
    t = m / (sd / math.sqrt(n))
    return t, 0.5 * math.erfc(t / math.sqrt(2))


def study(K, OI):
    ts = sorted(K)
    idx = {t: i for i, t in enumerate(ts)}
    e0 = int(EVAL0.timestamp() * 1000)

    def ret(t, h):
        j = idx[t] + h
        if j >= len(ts) or ts[j] - t != h * H:
            return None
        return (K[ts[j]][2] / K[t][2] - 1) * 100

    def path(t, h):
        i = idx[t]
        return [K[ts[k]] for k in range(i + 1, min(len(ts), i + h + 1))]

    base = {h: [r for t in ts if t >= e0 and (r := ret(t, h)) is not None] for h in (24, 72)}
    base = {h: sum(v) / len(v) for h, v in base.items()}
    out = {"base": base, "setups": {}}
    for T in (6, 8):
        events, last = [], None
        for t in ts:
            if t < e0 or t - 24 * H not in K:
                continue
            if K[t][2] / K[t - 24 * H][2] - 1 <= -T / 100 and (last is None or t - last >= 72 * H):
                events.append(t)
                last = t
        for name in ("S1", "S2", "S3"):
            for h in (24, 72):
                eps = []
                for ev in events:
                    entry = ev
                    if name != "S1":
                        lo, since, entry = K[ev][1], 0, None
                        i = idx[ev]
                        for k in range(i + 1, min(len(ts), i + 25)):
                            hi_, lo_, _ = K[ts[k]]
                            if lo_ < lo:
                                lo, since = lo_, 0
                            else:
                                since += 1
                            if since >= 8:
                                entry = ts[k]
                                break
                        if entry is None:
                            continue
                        if name == "S3":
                            o_now, o_pre = OI.get(entry), OI.get(ev - 24 * H)
                            if not o_now or not o_pre or o_now > 0.90 * o_pre:
                                continue
                    r = ret(entry, h)
                    if r is None:
                        continue
                    ev_low = min(K[ts[k]][1] for k in range(idx[ev], idx[entry] + 1))
                    p = path(entry, 72)
                    retest = any(b[1] < ev_low for b in p)
                    dd = (min(b[1] for b in p) / K[entry][2] - 1) * 100 if p else None
                    eps.append({"ev": datetime.fromtimestamp(ev / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M"),
                                "entry": datetime.fromtimestamp(entry / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M"),
                                "B": entry >= SPLIT.timestamp() * 1000, "r": round(r, 2), "net": round(r - COST, 2),
                                "retest72": retest, "dd72": round(dd, 2) if dd is not None else None})
                x = [e["net"] for e in eps]
                t_, p_ = tstat(x)
                A = [e["net"] for e in eps if not e["B"]]
                B = [e["net"] for e in eps if e["B"]]
                mean = lambda v: round(sum(v) / len(v), 2) if v else None  # noqa: E731
                out["setups"][f"{name}_T{T}_{h}h"] = {
                    "n": len(eps), "mean": mean(x), "edge_vs_base": round(mean(x) - base[h], 2) if x else None,
                    "A": [len(A), mean(A)], "B": [len(B), mean(B)], "hit": round(sum(v > 0 for v in x) / len(x) * 100) if x else None,
                    "t": round(t_, 2) if t_ else None, "p12": round(min(1, p_ * NTESTS), 3) if p_ is not None else None,
                    "retest72_pct": round(sum(e["retest72"] for e in eps) / len(eps) * 100) if eps else None,
                    "dd72_median": sorted(e["dd72"] for e in eps if e["dd72"] is not None)[len(eps) // 2] if eps else None,
                    "episodes": eps}
    return out


def main(md, js):
    R = {}
    for sym in ("BTCUSDT", "ETHUSDT"):
        R[sym[:3]] = study(*load(sym))
    res = {}
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        ok = bool(b["n"] >= 15 and (b["A"][1] or 0) > 0 and (b["B"][1] or 0) > 0 and b["p12"] is not None and b["p12"] < 0.05
                  and (e["mean"] or 0) > 0)
        res[k] = ok
    out = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "end": str(END), "results": R, "pass": res}
    json.dump(out, open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# После пролива: «минимум не обновляется 8 ч» — отскок или пауза? ({out['generated'][:16]} UTC)", "",
         "Скрипт `scripts/research/post_flush_stabilization.py`, правила записаны в нём до прогона (05.12 07:45 UTC). Данные: data.binance.vision, "
         f"1h BTCUSDT/ETHUSDT и OI, {EVAL0:%Y-%m-%d}..{END}. Издержки 0.10 %. 12 проверок (поправка ×12). База — средний ход лонга из любого часа.", "",
         f"База BTC: 24 ч {R['BTC']['base'][24]:+.2f} %, 72 ч {R['BTC']['base'][72]:+.2f} %.", "",
         "| Сетап | BTC n | Нетто, % | Против базы | A / B (n, %) | Попаданий | p·12 | Повтор минимума за 72 ч | Мед. просадка 72 ч | ETH n / нетто | Прошло |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, b in R["BTC"]["setups"].items():
        e = R["ETH"]["setups"][k]
        L.append(f"| {k} | {b['n']} | {b['mean']} | {b['edge_vs_base']} | {b['A']} / {b['B']} | {b['hit']}% | {b['p12']} | "
                 f"{b['retest72_pct']}% | {b['dd72_median']} | {e['n']} / {e['mean']} | {'ДА' if res[k] else 'нет'} |")
    L += ["", "S1 — лонг сразу на событии; S2 — после 8 ч без нового минимума (≤ 24 ч после события); S3 — S2 + OI ≤ 90 % от уровня за 24 ч до события.",
          "T6 / T8 — падение за 24 ч ≥ 6 % / 8 %.", "", "## Эпизоды BTC S2_T6_72h", "", "| Событие | Вход | 72 ч, % | Повтор минимума | Просадка, % |", "|---|---|---|---|---|"]
    for e in R["BTC"]["setups"]["S2_T6_72h"]["episodes"]:
        L.append(f"| {e['ev']} | {e['entry']} | {e['r']} | {'да' if e['retest72'] else 'нет'} | {e['dd72']} |")
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
