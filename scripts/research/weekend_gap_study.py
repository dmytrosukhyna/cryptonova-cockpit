"""Weekend move → Monday / Tuesday, and the CME gap fill (owner 29.11.2026 21:41: «акции толкнули на выходных — в понедельник рост,
опоздавшие догоняют; лонговать мейджоры?»). RESEARCH ONLY — no desk unless it passes; the real account is unchanged.

PRE-REGISTERED 29.11.2026 ~19:50 UTC, before any run:
Data: lab-data-core18 (Binance USDT-M 15m) BTC, ETH, SOL, 2022-11-20 → 2026-11-04; price at a time = the open of the 15m bar there.
Times (A, as asked): Friday 21:00 UTC (CME close) → Sunday 22:00 UTC (CME open); outcomes Sunday 22:00 → Monday 21:00 and → Tuesday 21:00.
Times (B, CME's real clock): the same in Chicago time (close Friday 16:00 CT, open Sunday 17:00 CT; outcomes to Monday / Tuesday 16:00 CT)
  — in US winter time one hour later in UTC. Weekend move w = P(open) / P(close) − 1.
Buckets: w ≥ +1 %, w ≥ +2 %, w ≤ −1 %, w ≤ −2 %, each vs all OTHER weeks (Welch t on the mean outcome), per coin and pooled, both
  halves (split 2024-11-12). Tests: 4 buckets × 2 horizons × 2 clocks × (3 coins + pooled) = 64 → Bonferroni 0.05 / 64 two-sided →
  |t| ≥ 3.16. A bucket PASSES only with n ≥ 20 in each half, the same sign of the difference in both halves and |t| ≥ 3.16 overall.
Gap fill (clock B): after w ≥ +1 % (gap up), the share of weeks where the price trades back to the Friday close (a 15m low ≤ it)
  by Monday close, by Tuesday close and within 7 days, and the median hours to the fill; the same for w ≤ −1 % (15m high ≥).
S&P weekend: no weekend S&P data in the store (the futures do not trade on the weekend) — skipped, as allowed.
Live (mode «now»): OKX hourly BTC / ETH / SOL swaps — the Friday 27.11 21:00 UTC and 22:00 UTC (CME close, winter) prices vs the last
  price, i.e. the size of tonight's CME gap if the futures opened at the current price.
Usage: weekend_gap_study.py run core18.npz OUT.json | weekend_gap_study.py now"""
import datetime as dt, json, math, os, statistics as st, sys, time, urllib.request
from zoneinfo import ZoneInfo
import numpy as np

H, DAY = 3_600_000, 86_400_000
MID = 1_731_369_600_000
CT = ZoneInfo("America/Chicago")
Z = 3.16


def ms(d):
    return int(d.timestamp() * 1000)


def weeks(t0, t1, clock):
    """[(fri close, sun open, mon end, tue end)] ms"""
    out = []
    d = dt.datetime.fromtimestamp(t0 / 1000, dt.timezone.utc).date()
    while d.weekday() != 4:
        d += dt.timedelta(days=1)
    while ms(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc)) < t1:
        fri, sun, mon, tue = d, d + dt.timedelta(days=2), d + dt.timedelta(days=3), d + dt.timedelta(days=4)
        if clock == "A":
            u = dt.timezone.utc
            row = (ms(dt.datetime(fri.year, fri.month, fri.day, 21, tzinfo=u)), ms(dt.datetime(sun.year, sun.month, sun.day, 22, tzinfo=u)),
                   ms(dt.datetime(mon.year, mon.month, mon.day, 21, tzinfo=u)), ms(dt.datetime(tue.year, tue.month, tue.day, 21, tzinfo=u)))
        else:
            row = (ms(dt.datetime(fri.year, fri.month, fri.day, 16, tzinfo=CT)), ms(dt.datetime(sun.year, sun.month, sun.day, 17, tzinfo=CT)),
                   ms(dt.datetime(mon.year, mon.month, mon.day, 16, tzinfo=CT)), ms(dt.datetime(tue.year, tue.month, tue.day, 16, tzinfo=CT)))
        out.append(row)
        d += dt.timedelta(days=7)
    return out


def welch(a, b):
    if len(a) < 3 or len(b) < 3:
        return None
    va, vb = st.variance(a) / len(a), st.variance(b) / len(b)
    return round((st.mean(a) - st.mean(b)) / math.sqrt(va + vb), 2) if va + vb else None


def main_run(npz, outp):
    d = np.load(npz)
    T = d["times"].astype(np.int64)
    syms = [str(s) for s in d["syms"]]
    res = {"z": Z, "rows": {}, "fill": {}}
    rec = {}
    for clock in ("A", "B"):
        for coin in ("BTC", "ETH", "SOL"):
            k = syms.index(coin)
            o, h, l = (d[x][k].astype(float) for x in ("open", "high", "low"))
            idx = {int(t): i for i, t in enumerate(T)}

            def px(t):
                i = idx.get(t)
                return o[i] if i is not None and np.isfinite(o[i]) and o[i] > 0 else None
            for fc, so, me, te in weeks(int(T[0]), int(T[-1]) - 5 * DAY, clock):
                a, b, c1, c2 = px(fc), px(so), px(me), px(te)
                if not all((a, b, c1, c2)):
                    continue
                w = b / a - 1
                r = {"t": fc, "w": w * 100, "mon": (c1 / b - 1) * 100, "tue": (c2 / b - 1) * 100}
                if clock == "B" and abs(w) >= 0.01:
                    i0, im, it = idx[so], idx[me], idx[te]
                    i7 = min(len(T) - 1, i0 + 7 * 96)
                    seg_l, seg_h = l[i0:i7 + 1], h[i0:i7 + 1]
                    hit = np.flatnonzero(seg_l <= a) if w > 0 else np.flatnonzero(seg_h >= a)
                    r["fill_h"] = (hit[0] / 4.0) if hit.size else None
                    r["fill_mon"] = bool(hit.size and hit[0] <= im - i0)
                    r["fill_tue"] = bool(hit.size and hit[0] <= it - i0)
                rec.setdefault((clock, coin), []).append(r)
    tests = 0
    for clock in ("A", "B"):
        for coin in ("BTC", "ETH", "SOL", "pooled"):
            xs = [r for c in ("BTC", "ETH", "SOL") for r in rec[(clock, c)]] if coin == "pooled" else rec[(clock, coin)]
            for name, cond in (("w>=+1", lambda w: w >= 1), ("w>=+2", lambda w: w >= 2), ("w<=-1", lambda w: w <= -1), ("w<=-2", lambda w: w <= -2)):
                for hz in ("mon", "tue"):
                    tests += 1
                    ins = [r for r in xs if cond(r["w"])]
                    out = [r for r in xs if not cond(r["w"])]
                    row = {"n": len(ins), "mean": round(st.mean([r[hz] for r in ins]), 3) if ins else None,
                           "up_share": round(sum(r[hz] > 0 for r in ins) / len(ins), 2) if ins else None,
                           "others_n": len(out), "others_mean": round(st.mean([r[hz] for r in out]), 3) if out else None,
                           "t": welch([r[hz] for r in ins], [r[hz] for r in out])}
                    for hn, f in (("h1", lambda r: r["t"] < MID), ("h2", lambda r: r["t"] >= MID)):
                        a_ = [r[hz] for r in ins if f(r)]
                        b_ = [r[hz] for r in out if f(r)]
                        row[hn] = {"n": len(a_), "mean": round(st.mean(a_), 3) if a_ else None, "others": round(st.mean(b_), 3) if b_ else None}
                    d1 = (row["h1"]["mean"] or 0) - (row["h1"]["others"] or 0)
                    d2 = (row["h2"]["mean"] or 0) - (row["h2"]["others"] or 0)
                    row["passes"] = bool(row["h1"]["n"] >= 20 and row["h2"]["n"] >= 20 and d1 * d2 > 0 and abs(row["t"] or 0) >= Z)
                    res["rows"][f"{clock}|{coin}|{name}|{hz}"] = row
    res["tests"] = tests
    for coin in ("BTC", "ETH", "SOL", "pooled"):
        xs = [r for c in ("BTC", "ETH", "SOL") for r in rec[("B", c)]] if coin == "pooled" else rec[("B", coin)]
        for side, f in (("up", lambda r: r["w"] >= 1), ("down", lambda r: r["w"] <= -1)):
            g = [r for r in xs if f(r) and "fill_h" in r]
            fh = [r["fill_h"] for r in g if r["fill_h"] is not None]
            res["fill"][f"{coin}|{side}"] = {"n": len(g), "by_mon": round(sum(r["fill_mon"] for r in g) / len(g), 2) if g else None,
                                            "by_tue": round(sum(r["fill_tue"] for r in g) / len(g), 2) if g else None,
                                            "in_7d": round(len(fh) / len(g), 2) if g else None, "median_h": st.median(fh) if fh else None}
    json.dump(res, open(outp, "w"), indent=1)
    keys = list(res["rows"])
    for q in range(0, len(keys), 16):
        print(f"::notice title=wk rows {q // 16 + 1} (n, mean %, up share, others mean, t, h1 n/mean/others, h2, pass)::" +
              json.dumps({k: [r["n"], r["mean"], r["up_share"], r["others_mean"], r["t"], [r["h1"]["n"], r["h1"]["mean"], r["h1"]["others"]],
                              [r["h2"]["n"], r["h2"]["mean"], r["h2"]["others"]], r["passes"]] for k, r in ((k, res["rows"][k]) for k in keys[q:q + 16])})[:4000])
    print("::notice title=wk fill (clock B)::" + json.dumps(res["fill"]))
    print("::notice title=wk pass::" + json.dumps({"tests": tests, "z": Z, "passed": [k for k, r in res["rows"].items() if r["passes"]]}))


def main_now():
    def get(u):
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "cnq-research"}), timeout=20) as r:
            return json.loads(r.read())
    out = {}
    now = int(time.time() * 1000)
    fri21 = ms(dt.datetime(2026, 11, 27, 21, tzinfo=dt.timezone.utc))
    fri22 = ms(dt.datetime(2026, 11, 27, 22, tzinfo=dt.timezone.utc))
    for c in ("BTC", "ETH", "SOL"):
        rows = {}
        for u in (f"https://www.okx.com/api/v5/market/candles?instId={c}-USDT-SWAP&bar=1H&limit=100",
                  f"https://www.okx.com/api/v5/market/history-candles?instId={c}-USDT-SWAP&bar=1H&limit=100"):
            try:
                rows.update({int(r[0]): float(r[1]) for r in (get(u).get("data") or [])})
            except Exception as e:  # noqa: BLE001
                print(f"{c} {u[:60]}: {type(e).__name__} {e}", flush=True)
        try:
            last = float((get(f"https://www.okx.com/api/v5/market/ticker?instId={c}-USDT-SWAP").get("data") or [{}])[0].get("last") or 0)
        except Exception as e:  # noqa: BLE001
            print(f"::warning title=wk ticker::{c} {type(e).__name__}")
            last = rows[max(rows)] if rows else 0
        a, b = rows.get(fri21), rows.get(fri22)
        if not a or not b:
            print(f"::warning title=wk rows::{c} bars {len(rows)} first {min(rows) if rows else None}")
        out[c] = {"fri_21utc": a, "fri_22utc_cme_close": b, "now": last, "vs_21_pct": round((last / a - 1) * 100, 2) if a else None,
                  "gap_vs_cme_close_pct": round((last / b - 1) * 100, 2) if b else None}
    print("::notice title=wk now::" + json.dumps({"utc": time.strftime("%Y-%m-%d %H:%M", time.gmtime(now / 1000)), **out}))


if __name__ == "__main__":
    if sys.argv[1] == "now":
        main_now()
    else:
        main_run(sys.argv[2], sys.argv[3])
