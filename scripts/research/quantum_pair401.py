"""Backlog 404 (18.12.2026; files named 401 — the number was taken the same morning): is the paper «квант-стол» THREAT pair (long ZEC/STRK/ALGO/IOTA equal weights / short BTC, 72 h,
cost 0.2 %) a news effect, or just the basket's December run against BTC? Research only. Rules fixed before the run:
  events  = every «квант-новость · УГРОЗА» block in docs/inbox/*.md (Kyiv time = UTC+2 in December), entry at the next 1h open;
            primary sample = the first THREAT of each UTC day (overlapping 72 h windows are not independent);
  base W  = the same pair entered at EVERY hour of the same window (first event day … last day with a full 72 h);
  base Y  = every hour over the last 2 years (12.2024–), by 3-month block; and the momentum control: the pair's next 72 h after its
            trailing 72 h was > +3 % vs the rest (is the spread trending on its own?).
  pass    = distinct-day event mean − base W ≥ +1.0 p.p., Welch t ≥ 2, and the difference positive in both halves of the event days.
            Passing only means a DEMO note; the desk is paper and stays paper.
Prices: OKX public 1H swap candles (fetched inside GitHub Actions only). Usage: quantum_pair401.py OUT.md OUT.json"""
import datetime as dt
import glob
import json
import math
import os
import re
import statistics as stx
import sys
import time
import urllib.request

H = 3_600_000
COST = 0.002
BASKET = ["ZEC", "STRK", "ALGO", "IOTA"]
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")


def note(t, m):
    print(f"::notice title={t}::" + str(m).replace("%", "%25").replace("\n", "%0A")[:3900], flush=True)


def get(url):
    for _ in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research/1.0"}), timeout=25) as r:
                return json.loads(r.read().decode())
        except Exception:  # noqa: BLE001
            time.sleep(2)
    return {}


def candles(coin, t0):
    out, after = {}, None
    for _ in range(260):
        u = f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar=1H&limit=100" + (f"&after={after}" if after else "")
        d = get(u).get("data") or []
        if not d:
            break
        for r in d:
            if str(r[8] if len(r) > 8 else "1") == "1":
                out[int(r[0])] = float(r[1])            # open
        after = min(int(r[0]) for r in d)
        if after < t0:
            break
        time.sleep(0.11)
    return out


def events():
    ev = []
    for f in sorted(glob.glob(os.path.join(ROOT, "docs", "inbox", "2026-*.md"))):
        day = os.path.basename(f)[:10]
        txt = open(f, encoding="utf-8").read()
        for m in re.finditer(r"^## (\d\d):(\d\d) Киев · квант-новость[^\n]*\n+(УГРОЗА|ХОРОШО)", txt, re.M):
            if m.group(3) != "УГРОЗА":
                continue
            t = dt.datetime.fromisoformat(f"{day}T{m.group(1)}:{m.group(2)}:00+02:00").timestamp() * 1000
            ev.append(int(t))
    return sorted(set(ev))


def pair(px, t):
    """72 h pair return entered at the 1h open after t (t already an hour start → that hour)"""
    h0 = (t // H + (0 if t % H == 0 else 1)) * H
    h1 = h0 + 72 * H
    try:
        lb = sum(px[c][h1] / px[c][h0] - 1 for c in BASKET) / len(BASKET)
        sb = -(px["BTC"][h1] / px["BTC"][h0] - 1)
    except KeyError:
        return None
    return 100 * ((lb + sb) / 2 - COST)


def st(xs):
    xs = [x for x in xs if x is not None]
    if len(xs) < 2:
        return {"n": len(xs), "mean": round(xs[0], 2) if xs else None}
    m, s = stx.mean(xs), stx.stdev(xs)
    return {"n": len(xs), "mean": round(m, 2), "t": round(m / (s / math.sqrt(len(xs))), 2) if s else None,
            "pos": round(100 * sum(x > 0 for x in xs) / len(xs)), "worst": round(min(xs), 2)}


def welch(a, b):
    a, b = [x for x in a if x is not None], [x for x in b if x is not None]
    if len(a) < 2 or len(b) < 2:
        return None
    va, vb = stx.variance(a) / len(a), stx.variance(b) / len(b)
    return round((stx.mean(a) - stx.mean(b)) / math.sqrt(va + vb), 2) if va + vb else None


def main(out_md, out_js):
    now = int(time.time() * 1000)
    t0 = now - 2 * 365 * 24 * H - 10 * 24 * H
    px = {c: candles(c, t0) for c in BASKET + ["BTC"]}
    note("401 data", {c: (len(v), dt.datetime.utcfromtimestamp(min(v) / 1000).date().isoformat() if v else None) for c, v in px.items()})
    ev = events()
    days, first = set(), []
    for t in ev:
        d = t // (24 * H)
        if d not in days:
            days.add(d)
            first.append(t)
    e_all = [pair(px, t) for t in ev]
    e_day = [pair(px, t) for t in first]
    ok_day = [(t, r) for t, r in zip(first, e_day) if r is not None]
    w0 = (min(ev) // H) * H
    w1 = max(t for t, _ in ok_day) if ok_day else w0
    base_w = [pair(px, h) for h in range(w0, w1 + H, H)]
    hrs = sorted(set(px["BTC"]) & set.intersection(*[set(px[c]) for c in BASKET]))
    base_y = {h: pair(px, h) for h in hrs}
    base_y = {h: r for h, r in base_y.items() if r is not None}
    blocks = {}
    for h, r in base_y.items():
        k = dt.datetime.utcfromtimestamp(h / 1000)
        blocks.setdefault(f"{k.year}Q{(k.month - 1) // 3 + 1}", []).append(r)
    # momentum control: trailing 72 h pair (gross) > +3 %
    mom_up, mom_rest = [], []
    for h, r in base_y.items():
        tr = pair(px, h - 72 * H)
        if tr is None:
            continue
        (mom_up if tr + 100 * COST > 3 else mom_rest).append(r)
    half = len(ok_day) // 2
    bw = st(base_w)["mean"] or 0
    h1 = [r for _, r in ok_day[:half]]
    h2 = [r for _, r in ok_day[half:]]
    res = {
        "events_all": st(e_all), "events_day": st(e_day), "base_window": st(base_w), "welch_day_vs_window": welch(e_day, base_w),
        "diff_day_vs_window": round((st(e_day)["mean"] or 0) - bw, 2), "halves": [st(h1), st(h2)],
        "halves_diff": [round((st(h1).get("mean") or 0) - bw, 2), round((st(h2).get("mean") or 0) - bw, 2)],
        "window": [dt.datetime.utcfromtimestamp(w0 / 1000).isoformat(), dt.datetime.utcfromtimestamp(w1 / 1000).isoformat()],
        "base_2y": st(list(base_y.values())), "blocks": {k: st(v) for k, v in sorted(blocks.items())},
        "momentum_up": st(mom_up), "momentum_rest": st(mom_rest), "n_threat_items": len(ev), "n_days": len(first),
        "per_day": [[dt.datetime.utcfromtimestamp(t / 1000).isoformat(), round(r, 2)] for t, r in ok_day],
    }
    d = res
    passed = (d["diff_day_vs_window"] >= 1.0 and (d["welch_day_vs_window"] or 0) >= 2 and all(x > 0 for x in d["halves_diff"]))
    res["passed"] = passed
    md = [f"# 401 · квант-стол: новость или режим корзины — {'ПРОШЛО' if passed else 'не прошло'}", "",
          f"Угроз в inbox: {len(ev)}, дней с угрозой (первая за сутки): {len(first)}, с полными 72 ч: {len(ok_day)}; окно {res['window'][0][:10]} … {res['window'][1][:10]}.",
          f"- события, первая за день: {d['events_day']}",
          f"- все события: {d['events_all']}",
          f"- база окна (каждый час): {d['base_window']}",
          f"- разница день − база окна: {d['diff_day_vs_window']} п.п., Welch t {d['welch_day_vs_window']}; по половинам {d['halves_diff']}",
          f"- база 2 года (каждый час): {d['base_2y']}",
          f"- импульс: после хвоста 72 ч > +3 %: {d['momentum_up']}; остальное: {d['momentum_rest']}",
          "- по кварталам: " + "; ".join(f"{k} {v.get('mean')} (n {v['n']})" for k, v in d["blocks"].items()),
          "- по дням: " + ", ".join(f"{t[5:10]} {r:+.2f}" for t, r in d["per_day"])]
    open(out_md, "w", encoding="utf-8").write("\n".join(md) + "\n")
    json.dump(res, open(out_js, "w"), ensure_ascii=False, indent=1)
    note("401 result", "\n".join(md))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
