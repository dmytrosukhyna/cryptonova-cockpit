"""Stocks & metals track — the first three classic strategies on daily data (owner 29.11.2026 21:45). RESEARCH ONLY.

PRE-REGISTERED 29.11.2026 ~20:15 UTC, before any run:
Data: Yahoo daily (period from 1993, or the listing): SPY, QQQ, IWM, GLD, GC=F. Halves: the middle of each series.
S1 overnight drift: the close → next open return vs the open → close return, per day; the strategy = hold overnight only. Test: the
   mean overnight return − a 0.02 % cost per night vs 0 (t per day).
S2 turn of the month: the days −1 … +3 around the month change (close → close) vs all other days (Welch t); the strategy holds those
   4 days only.
S3 opening-gap fade: open ≥ +0.5 % above the previous close → short open → close; ≤ −0.5 % → long open → close; vs 0 after a 0.02 %
   cost; the fill share (the day trades back to the previous close) reported.
COUNT: 3 × 5 = 15 → Bonferroni two-sided |t| ≥ 2.94. PASS: |t| ≥ 2.94 and the same sign in both halves, n ≥ 100 a half (S3: ≥ 30).
Usage: tradfi_daily.py OUT.json"""
import datetime as dt, json, math, statistics as st, sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from tradfi_common import yahoo  # noqa: E402

Z = 2.94


def tstat(xs):
    if len(xs) < 3 or not st.stdev(xs):
        return None
    return round(st.mean(xs) / (st.stdev(xs) / math.sqrt(len(xs))), 2)


def welch(a, b):
    v = st.variance(a) / len(a) + st.variance(b) / len(b)
    return round((st.mean(a) - st.mean(b)) / math.sqrt(v), 2) if v else None


def halves(rows, key, mid, base=None):
    out = []
    for f in (lambda r: r["t"] < mid, lambda r: r["t"] >= mid):
        a = [r[key] for r in rows if f(r)]
        out.append({"n": len(a), "mean": round(st.mean(a), 4) if a else None, **({"base": round(st.mean([r[key] for r in base if f(r)]), 4)} if base else {})})
    return out


def main(outp):
    res = {"z": Z, "source": "Yahoo Finance daily", "assets": {}}
    for sym in ("SPY", "QQQ", "IWM", "GLD", "GC=F"):
        b = yahoo(sym, "1d", period1=725846400)              # 1993-01-01
        if len(b) < 500:
            res["assets"][sym] = {"bars": len(b)}
            continue
        rows = []
        for i in range(1, len(b)):
            t, o, h, l, c = b[i]
            pc = b[i - 1][4]
            d = dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).date()
            rows.append({"t": t, "d": d, "on": (o / pc - 1) * 100, "id": (c / o - 1) * 100, "cc": (c / pc - 1) * 100, "gap": (o / pc - 1) * 100,
                         "fill": (l <= pc) if o > pc else (h >= pc)})
        # turn of month: the trading-day index relative to the first trading day of each month
        for i, r in enumerate(rows):
            r["tom"] = False
        for i in range(1, len(rows)):
            if rows[i]["d"].month != rows[i - 1]["d"].month:
                for k in range(i - 1, min(len(rows), i + 3)):
                    rows[k]["tom"] = True
        mid = rows[len(rows) // 2]["t"]
        A = {"bars": len(b), "from": str(rows[0]["d"])}
        on = [r["on"] - 0.02 for r in rows]
        r1 = {"n": len(on), "mean_overnight": round(st.mean(on), 4), "mean_intraday": round(st.mean(r["id"] for r in rows), 4), "t": tstat(on)}
        for r in rows:
            r["on_net"] = r["on"] - 0.02
        r1["h1"], r1["h2"] = halves(rows, "on_net", mid)
        r1["passes"] = bool(abs(r1["t"] or 0) >= Z and r1["h1"]["mean"] * r1["h2"]["mean"] > 0 and min(r1["h1"]["n"], r1["h2"]["n"]) >= 100)
        A["S1 overnight"] = r1
        ins, outs = [r for r in rows if r["tom"]], [r for r in rows if not r["tom"]]
        r2 = {"n": len(ins), "mean": round(st.mean(r["cc"] for r in ins), 4), "others": round(st.mean(r["cc"] for r in outs), 4),
              "t": welch([r["cc"] for r in ins], [r["cc"] for r in outs])}
        h = halves(ins, "cc", mid, outs)
        r2["h1"], r2["h2"] = h
        r2["passes"] = bool(abs(r2["t"] or 0) >= Z and (h[0]["mean"] - h[0]["base"]) * (h[1]["mean"] - h[1]["base"]) > 0 and min(h[0]["n"], h[1]["n"]) >= 100)
        A["S2 turn-of-month"] = r2
        g = [r for r in rows if abs(r["gap"]) >= 0.5]
        for r in g:
            r["fade"] = -(1 if r["gap"] > 0 else -1) * r["id"] - 0.02
        r3 = {"n": len(g), "mean": round(st.mean(r["fade"] for r in g), 4) if g else None, "t": tstat([r["fade"] for r in g]),
              "fill_share": round(sum(r["fill"] for r in g) / len(g), 2) if g else None}
        r3["h1"], r3["h2"] = halves(g, "fade", mid)
        r3["passes"] = bool(abs(r3["t"] or 0) >= Z and (r3["h1"]["mean"] or 0) * (r3["h2"]["mean"] or 0) > 0 and min(r3["h1"]["n"], r3["h2"]["n"]) >= 30)
        A["S3 gap fade"] = r3
        res["assets"][sym] = A
    json.dump(res, open(outp, "w"), indent=1, default=str)
    for s, A in res["assets"].items():
        print(f"::notice title=td {s}::" + json.dumps(A, default=str)[:4000])
    print("::notice title=td pass::" + json.dumps([f"{s}|{k}" for s, A in res["assets"].items() for k, r in A.items() if isinstance(r, dict) and r.get("passes")]))


if __name__ == "__main__":
    main(sys.argv[1])
