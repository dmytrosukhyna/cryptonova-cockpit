"""Backlog 410 — «Киты» paper desk: are the traders' shorts worse than their longs after BTC rallied ≥ +4 % in 24 h?

Why (19.12 diary): after BTC +4 % / 24 h the desk had 8 closed longs +$139.67 while 11 of 13 open positions were shorts against
the rally (−$197). Question: is that a pattern (→ a side filter for the factory, paper only) or one bad day?

RULES — fixed in this file BEFORE the first run (23.12.2026 07:35 UTC), no tuning afterwards:
  trades A (the desk) : web/whales_live.json desk.closed — every closed paper copy (side, opened_t, pnl $, pnl_pct on margin, whale)
  trades B (reference): data/whale_trades/*.jsonl kind=closed — the followed/studied traders' own closed trades (Nov–Dec 2026),
                        deduped by (trader, id); pnl $ as the trader booked it; notional ≥ $100 only
  BTC 24 h at entry   : data.binance.vision USDⓈ-M BTCUSDT 1h; r24 = close of the last full hour before opened_t /
                        close 24 h earlier − 1. Bucket UP r24 ≥ +4 %, DOWN r24 ≤ −4 %, MID otherwise. No BTC bar → trade dropped.
  metrics per bucket × side: n, PF = Σwins / |Σlosses| on pnl $, mean pnl $, mean pnl_pct (A), share of winners
  halves              : H1 / H2 = trades split at the median opened_t of the set (time halves)
  GATE (set A, bucket UP): n ≥ 20 longs AND n ≥ 20 shorts in UP, AND PF(long) − PF(short) ≥ 0.5 in BOTH halves
           (a half with < 5 trades on a side fails) → «шорты против роста ≥ +4 %» filter into a factory experiment (paper).
           The mirror (DOWN: longs worse than shorts) is checked with the same gate and reported.
  Set B and the per-whale table are description only (no gate).
Trades overlap in time and cluster by trader — no p-values are claimed; counts, PF and signs in both halves decide.
Real copies are not touched in any case (fut_pause_1203).
usage: python scripts/research/whale_btc410.py docs/research/whale_btc410.md docs/research/whale_btc410.json
"""
import glob, json, os, sys
from datetime import datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/w410cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H = 3600000
UP, DN = 0.04, -0.04


def btc_1h(t0):
    a = datetime.fromtimestamp(t0 / 1000, tz=timezone.utc).date() - timedelta(days=3)
    end = (datetime.now(timezone.utc) - timedelta(days=1)).date()
    urls = [f"{M.BASE}/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-{y}-{m:02d}.zip" for y, m in M.months(a.replace(day=1), end)]
    urls += [f"{M.BASE}/daily/klines/BTCUSDT/1h/BTCUSDT-1h-{d:%Y-%m-%d}.zip" for d in M.days(end.replace(day=1), end)]
    C = {}
    for p in M.pool(urls):
        if not p:
            continue
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            try:
                C[int(float(r[0]))] = float(r[4])
            except (ValueError, IndexError, TypeError):
                pass
    return C


def r24(C, t):
    k = (t // H) * H - H          # open time of the last full hour before t
    if k in C and k - 24 * H in C:
        return C[k] / C[k - 24 * H] - 1
    return None


def bucket(x):
    return "UP" if x >= UP else ("DOWN" if x <= DN else "MID")


def stats(rows):
    if not rows:
        return {"n": 0}
    p = [r["pnl"] for r in rows]
    w = sum(x for x in p if x > 0)
    l = -sum(x for x in p if x < 0)
    o = {"n": len(rows), "pf": round(w / l, 2) if l > 0 else (99.0 if w > 0 else 0.0),
         "mean_usd": round(sum(p) / len(p), 2), "sum_usd": round(sum(p), 2),
         "win": round(sum(1 for x in p if x > 0) / len(p), 3)}
    pp = [r["pct"] for r in rows if r.get("pct") is not None]
    if pp:
        o["mean_pct"] = round(sum(pp) / len(pp), 2)
    return o


def table(T):
    ts = sorted(r["t"] for r in T)
    med = ts[len(ts) // 2] if ts else 0
    out = {}
    for b in ("UP", "MID", "DOWN"):
        for s in ("LONG", "SHORT"):
            rs = [r for r in T if r["b"] == b and r["side"] == s]
            out[f"{b}_{s}"] = {"all": stats(rs), "H1": stats([r for r in rs if r["t"] < med]),
                               "H2": stats([r for r in rs if r["t"] >= med])}
    return out, med


def gate(tab, b, good, bad):
    g, x = tab[f"{b}_{good}"], tab[f"{b}_{bad}"]
    ok_n = g["all"]["n"] >= 20 and x["all"]["n"] >= 20
    halves = []
    for h in ("H1", "H2"):
        if g[h]["n"] < 5 or x[h]["n"] < 5:
            halves.append(None)
        else:
            halves.append(round(g[h]["pf"] - x[h]["pf"], 2))
    ok = ok_n and all(d is not None and d >= 0.5 for d in halves)
    return {"bucket": b, "good": good, "bad": bad, "n_ok": ok_n, "pf_diff_H1_H2": halves, "pass": ok}


def main(md, js):
    desk = json.load(open(os.path.join(ROOT, "web/whales_live.json")))["desk"]
    A = [{"t": int(c["opened_t"]), "side": c["side"].upper(), "pnl": float(c["pnl"]), "pct": c.get("pnl_pct"),
          "whale": c.get("whale"), "coin": c.get("coin")} for c in desk.get("closed", []) if c.get("opened_t") and c.get("pnl") is not None]
    seen, B = set(), []
    for f in sorted(glob.glob(os.path.join(ROOT, "data/whale_trades/*.jsonl"))):
        for l in open(f):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("kind") != "closed" or r.get("pnl") is None or not r.get("open_t"):
                continue
            k = (r.get("trader"), r.get("id"))
            if k in seen or float(r.get("notional") or 0) < 100:
                continue
            seen.add(k)
            B.append({"t": int(r["open_t"]), "side": str(r["side"]).upper(), "pnl": float(r["pnl"]), "pct": None,
                      "whale": r.get("trader"), "src": r.get("src")})
    t0 = min(r["t"] for r in A + B)
    C = btc_1h(t0)
    res = {"rules_fixed": "2026-12-23 07:35 UTC", "btc_bars": len(C)}
    for name, T in (("A", A), ("B", B)):
        kept = []
        for r in T:
            x = r24(C, r["t"])
            if x is None or r["side"] not in ("LONG", "SHORT"):
                continue
            r["r24"], r["b"] = x, bucket(x)
            kept.append(r)
        tab, med = table(kept)
        res[name] = {"n_in": len(T), "n": len(kept), "split_t": med, "from": min(r["t"] for r in kept), "to": max(r["t"] for r in kept),
                     "table": tab, "gate_up": gate(tab, "UP", "LONG", "SHORT"), "gate_down": gate(tab, "DOWN", "SHORT", "LONG")}
        if name == "A":
            pw = {}
            for r in kept:
                if r["b"] != "MID":
                    pw.setdefault(r["whale"], []).append(r)
            res["A"]["by_whale_extreme"] = sorted(
                [{"whale": w, "UP_SHORT": stats([r for r in v if r["b"] == "UP" and r["side"] == "SHORT"]),
                  "UP_LONG": stats([r for r in v if r["b"] == "UP" and r["side"] == "LONG"]),
                  "DOWN_LONG": stats([r for r in v if r["b"] == "DOWN" and r["side"] == "LONG"]),
                  "DOWN_SHORT": stats([r for r in v if r["b"] == "DOWN" and r["side"] == "SHORT"])} for w, v in pw.items()],
                key=lambda z: -sum(z[k]["n"] for k in ("UP_SHORT", "UP_LONG", "DOWN_LONG", "DOWN_SHORT")))[:12]
    json.dump(res, open(js, "w"), ensure_ascii=False, indent=1)

    def d(ms):
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%d.%m.%Y")

    L = ["# П. 410 — «Киты» (бумага): шорты против роста BTC ≥ +4 % за 24 ч", "",
         "Скрипт `scripts/research/whale_btc410.py`, правила записаны в нём до прогона (23.12 07:35 UTC). BTC 1ч — data.binance.vision "
         "(USDⓈ-M). A — закрытые сделки бумажного стола «Киты» (web/whales_live.json); B — собственные закрытые сделки трейдеров "
         "из архива data/whale_trades (справка). Реальные копии не трогаем.", ""]
    for name in ("A", "B"):
        R = res[name]
        L += [f"## Набор {name}: {R['n']} сделок из {R['n_in']} ({d(R['from'])} – {d(R['to'])}, половины по {d(R['split_t'])})", "",
              "| BTC 24 ч на входе | сторона | n | PF | средний $ | в плюсе | H1 n / PF | H2 n / PF |", "|---|---|---|---|---|---|---|---|"]
        for b in ("UP", "MID", "DOWN"):
            for s in ("LONG", "SHORT"):
                x = R["table"][f"{b}_{s}"]
                a = x["all"]
                if not a["n"]:
                    L.append(f"| {b} | {s} | 0 | | | | | |")
                    continue
                L.append(f"| {b} | {s} | {a['n']} | {a['pf']} | {a['mean_usd']} | {a['win']:.0%} | "
                         f"{x['H1']['n']} / {x['H1'].get('pf', '—')} | {x['H2']['n']} / {x['H2'].get('pf', '—')} |")
        for g in ("gate_up", "gate_down"):
            G = R[g]
            L.append(f"\nВорота {G['bucket']} ({G['good']} лучше {G['bad']}): n ≥ 20 — {'да' if G['n_ok'] else 'нет'}, "
                     f"разница PF H1/H2 {G['pf_diff_H1_H2']} → **{'ПРОШЛО' if G['pass'] else 'не прошло'}**"
                     + ("" if name == "A" else " (справка, не ворота)"))
        L.append("")
    open(md, "w").write("\n".join(L) + "\n")
    print(json.dumps({k: (res[k]["gate_up"], res[k]["gate_down"], res[k]["n"]) for k in ("A", "B")}, ensure_ascii=False))
    for name in ("A", "B"):
        print(f"::notice title=whale410 {name}::" + "; ".join(
            f"{k} n{v['all']['n']} PF{v['all'].get('pf')} H1 {v['H1'].get('pf')} H2 {v['H2'].get('pf')}"
            for k, v in res[name]["table"].items() if k.startswith(("UP", "DOWN"))))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
