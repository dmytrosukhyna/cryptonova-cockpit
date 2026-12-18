"""Backlog 398 (18.12.2026): «negative funding streak» (K33, The Block 15.04.2026) — does a long run of a NEGATIVE
30-day average BTC funding rate precede higher BTC returns over 30 / 60 / 90 days?

RULES — fixed in this file BEFORE the first run (18.12.2026 01:40 UTC), no tuning afterwards:
  data    : data.binance.vision USDⓈ-M BTCUSDT (and ETHUSDT, robustness) monthly fundingRate + 1d klines, 2019-09 .. END
            (END = today − 2 d; the current month is read from the daily kline files)
  funding : daily mean of that UTC day's funding prints; F30(D) = mean of the daily means of the last 30 days ending D
            (needs ≥ 25 days with data); known at the close of D
  streak  : S(D) = consecutive days up to D with F30 < 0
  events  : for N ∈ {30, 40}: the first day S reaches N (one event per streak; a new event only after S fell to 0)
  trade   : none — this is a criterion for the «за / против» board; forward return of BTC close D → close D+h,
            h ∈ {30, 60, 90} days, no costs (it is a regime flag, not a trade)
  base    : PHASE = every day with close < SMA200 (200 daily closes, known at D) and a full forward window;
            ALL = every day with a full forward window
  perm    : 20 000 draws of n days from PHASE (and ALL) without replacement; p = share of draws with mean ≥ event mean
  IC      : Spearman(F30(D), fwd 30 d return), sampled every 30 days (non-overlapping), averaged over the 30 offsets;
            halves A = before 2023-01-01, B = from 2023-01-01 (reported for BTC and ETH)
  GATE    : PASS (as a board criterion with a small weight, DEMO only) iff for BTC, N = 30, h = 60:
            n ≥ 4, mean − PHASE mean > 0, share of events with a positive return ≥ 75 %, perm p (PHASE) < 0.10,
            and IC < 0 in BOTH halves (lower funding → higher return). Anything else = not passed.
  also    : current F30 and streak at END (description), per-event table, ETH same rules (description).

Public files only, no keys, no trading. Nothing touches the real account.
usage: python scripts/research/neg_funding398.py out.md out.json
"""
import json, os, random, sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402

BASE = M.BASE
START, SPLIT = date(2019, 9, 1), date(2023, 1, 1)
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
HS, NS, DRAWS = (30, 60, 90), (30, 40), 20000


def _ms(x):
    t = int(float(x))
    return t // 1000 if t > 10**14 else t


def funding(sym):
    urls = [f"{BASE}/monthly/fundingRate/{sym}/{sym}-fundingRate-{y}-{m:02d}.zip" for y, m in M.months(START, END)]
    per = {}
    for p in M.pool(urls):
        for r in M.rows(p):
            try:
                if isinstance(r, dict):
                    t, v = _ms(r.get("calc_time")), float(r.get("last_funding_rate"))
                else:
                    t, v = _ms(r[0]), float(r[-1])
            except (TypeError, ValueError, IndexError):
                continue
            per.setdefault(M.dkey(t), []).append(v)
    return {d: sum(v) / len(v) for d, v in per.items() if d <= END}


def closes(sym):
    urls = [f"{BASE}/monthly/klines/{sym}/1d/{sym}-1d-{y}-{m:02d}.zip" for y, m in M.months(START, END)]
    urls += [f"{BASE}/daily/klines/{sym}/1d/{sym}-1d-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    C = {}
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            try:
                C[M.dkey(_ms(r[0]))] = float(r[4])
            except (ValueError, IndexError):
                pass
    return {d: c for d, c in C.items() if d <= END}


def rank(xs):
    o = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(o):
        j = i
        while j + 1 < len(o) and xs[o[j + 1]] == xs[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 8:
        return None
    ra, rb = rank(a), rank(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb) if va and vb else None


def study(sym):
    F, C = funding(sym), closes(sym)
    days = sorted(C)
    F30, S = {}, {}
    s = 0
    for d in days:
        win = [F[d - timedelta(days=k)] for k in range(30) if (d - timedelta(days=k)) in F]
        if len(win) >= 25:
            F30[d] = sum(win) / len(win)
            s = s + 1 if F30[d] < 0 else 0
        else:
            s = 0
        S[d] = s
    idx = {d: i for i, d in enumerate(days)}

    def fwd(d, h):
        e = d + timedelta(days=h)
        return (C[e] / C[d] - 1) * 100 if e in C else None

    sma = {}
    for i, d in enumerate(days):
        if i >= 199 and (days[i] - days[i - 199]).days == 199:
            sma[d] = sum(C[days[k]] for k in range(i - 199, i + 1)) / 200
    pools = {}
    for h in HS:
        allp = [fwd(d, h) for d in days if fwd(d, h) is not None and d in F30]
        ph = [fwd(d, h) for d in days if fwd(d, h) is not None and d in sma and C[d] < sma[d]]
        pools[h] = {"ALL": allp, "PHASE": ph}
    ev = {}
    for N in NS:
        L, prev = [], 0
        for d in days:
            if S[d] == N and prev == N - 1:
                row = {"date": d.isoformat(), "close": C[d], "F30_bp": round(F30[d] * 1e4, 2),
                       "below_sma200": bool(d in sma and C[d] < sma[d]),
                       "streak_max": None}
                k = idx[d]
                while k < len(days) and S[days[k]] > 0:
                    k += 1
                row["streak_max"] = S[days[k - 1]]
                for h in HS:
                    v = fwd(d, h)
                    row[f"r{h}"] = None if v is None else round(v, 1)
                L.append(row)
            prev = S[d]
        ev[N] = L
    rnd = random.Random(398)
    stats = {}
    for N in NS:
        for h in HS:
            xs = [e[f"r{h}"] for e in ev[N] if e[f"r{h}"] is not None]
            st = {"n": len(xs)}
            if xs:
                m = sum(xs) / len(xs)
                st.update(mean=round(m, 2), pos=round(100 * sum(x > 0 for x in xs) / len(xs)))
                for pn, P in pools[h].items():
                    pm = sum(P) / len(P)
                    hit = sum(sum(rnd.sample(P, len(xs))) / len(xs) >= m for _ in range(DRAWS)) if len(P) > len(xs) else None
                    st[pn] = {"mean": round(pm, 2), "n": len(P), "edge": round(m - pm, 2),
                              "p": None if hit is None else round(hit / DRAWS, 4)}
            stats[f"N{N}_h{h}"] = st
    ic = {}
    for half, lo, hi in (("A", START, SPLIT), ("B", SPLIT, END + timedelta(days=1)), ("ALL", START, END + timedelta(days=1))):
        vals = []
        for off in range(30):
            a, b = [], []
            ds = [d for d in days if lo <= d < hi and d in F30 and fwd(d, 30) is not None]
            for d in ds[off::30]:
                a.append(F30[d])
                b.append(fwd(d, 30))
            r = spearman(a, b)
            if r is not None:
                vals.append(r)
        ic[half] = round(sum(vals) / len(vals), 3) if vals else None
    last = max(d for d in days if d in F30)
    cur = {"date": last.isoformat(), "F30_bp": round(F30[last] * 1e4, 2), "streak": S[last],
           "close": C[last], "below_sma200": bool(last in sma and C[last] < sma[last])}
    return {"events": ev, "stats": stats, "ic": ic, "current": cur, "first_day": days[0].isoformat(),
            "funding_days": len(F)}


def main(out_md, out_js):
    R = {s: study(s) for s in ("BTCUSDT", "ETHUSDT")}
    b = R["BTCUSDT"]
    g = b["stats"]["N30_h60"]
    gate = {
        "n>=4": g["n"] >= 4,
        "edge>0": g.get("PHASE", {}).get("edge", -1) > 0,
        "pos>=75": g.get("pos", 0) >= 75,
        "p<0.10": (g.get("PHASE", {}).get("p") or 1) < 0.10,
        "IC<0 both": all(b["ic"][h] is not None and b["ic"][h] < 0 for h in ("A", "B")),
    }
    passed = all(gate.values())
    L = [f"# Backlog 398 — negative 30-day funding streak → BTC forward returns ({datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC)",
         "", f"Verdict: **{'PASS (criterion, DEMO only)' if passed else 'NOT PASSED'}** — gate {gate}", ""]
    for s, r in R.items():
        L += [f"## {s} (data from {r['first_day']}, funding days {r['funding_days']})",
              f"current: {r['current']}", f"IC Spearman(F30, fwd 30 d), non-overlapping: {r['ic']}", ""]
        for N in NS:
            L.append(f"### N = {N} days: {len(r['events'][N])} events")
            L.append("| date | close | F30 bp | <SMA200 | streak max | 30 d % | 60 d % | 90 d % |")
            L.append("|---|---|---|---|---|---|---|---|")
            for e in r["events"][N]:
                L.append(f"| {e['date']} | {e['close']:.0f} | {e['F30_bp']} | {e['below_sma200']} | {e['streak_max']} | "
                         f"{e['r30']} | {e['r60']} | {e['r90']} |")
            for h in HS:
                L.append(f"- h {h}: {r['stats'][f'N{N}_h{h}']}")
            L.append("")
    txt = "\n".join(L)
    open(out_md, "w").write(txt)
    json.dump({"verdict": "pass" if passed else "fail", "gate": gate, "res": R}, open(out_js, "w"), default=str, indent=1)
    head = (f"VERDICT {'PASS' if passed else 'NOT PASSED'} gate={gate} | BTC now {b['current']} | IC {b['ic']} | "
            f"ETH IC {R['ETHUSDT']['ic']} now {R['ETHUSDT']['current']}")
    parts = [head] + [txt[i:i + 3500] for i in range(0, len(txt), 3500)]
    for k, part in enumerate(parts[:10]):
        print(f"::notice title=neg398 {k + 1}::" + part.replace("%", "%25").replace("\n", "%0A"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
