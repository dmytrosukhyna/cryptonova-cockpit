"""Backlog 409 — spot buy of the core (BTC/ETH/SOL) close above its exchange stop: how often is it stopped out, and what is a round worth.

Why (19.12 diary): SOL stop 59.40 with price ≈ 60 — the engine bought, the stop sold on the first pullback, 3 rounds in one night
(≈ +$14 / −$1.5 / −$1.5). The owner then moved the stop to 55.0 (19.12 13:51). Question: is «buy ≤ 1 % above the stop» a loser in general?

RULES — fixed in this file BEFORE the first run (19.12.2026 14:25 UTC), no tuning afterwards:
  data   : data.binance.vision SPOT 15m klines BTCUSDT / ETHUSDT / SOLUSDT, the last 730 days to END (= today − 2 d)
  entries: every hour (each 4th 15m bar close), long spot at that close
  A fixed: stop = entry × (1 − d), d ∈ {0.5 %, 2 %, 4 %} (representing the bands 0–1 / 1–3 / 3–5 %)
  B support (how stops are really set): stop = lowest low of the previous 72 h × (1 − 0.5 %); the entry falls in a band by its
           distance close/stop − 1: 0–1 %, 1–3 %, 3–5 % (other distances are not used)
  outcome over 24 h (96 bars): stopped = some low ≤ stop → sold at stop × (1 − 0.05 % slippage); round = sell/entry − 1 − 0.20 %
           (0.10 % per side); not stopped → mark at the 24 h close: close24/entry − 1 − 0.10 % (buy fee only, position stays)
           baseline = the same entry with no stop: close24/entry − 1 − 0.10 %.  Also the stop-out share within 72 h.
  halves : H1 = first 365 d, H2 = last 365 d
  GATE (both A at d = 0.5 % and B band 0–1 %, on each coin): stopped share in 24 h ≥ 50 % AND mean outcome < 0 in BOTH halves
           AND (outcome − baseline) < 0 in both halves AND the near variant's mean is below the far one (A 4 % / B 3–5 %)
           → propose to the owner the rule «ядро не докупать ближе 3 % к стопу» (or move the stop); money only with his «да».
  Reported, not a gate: outcome minus baseline (what the near stop costs versus holding with no stop), median, the 1–3 / 3–5 % bands.
Overlapping hourly entries are not independent — no t-tests are claimed; the shares and the sign in both halves decide.
usage: python scripts/research/stop409.py docs/research/stop409.md docs/research/stop409.json
"""
import json, os, statistics as st, sys
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/s409cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402

SPOT = "https://data.binance.vision/data/spot"
END = (datetime.now(timezone.utc) - timedelta(days=2)).date()
W0 = END - timedelta(days=730)
COINS = ("BTC", "ETH", "SOL")
FEE, SLIP = 0.0010, 0.0005
H24, H72, LB = 96, 288, 288
DS = (0.005, 0.02, 0.04)
BANDS = ((0.0, 0.01, "0–1 %"), (0.01, 0.03, "1–3 %"), (0.03, 0.05, "3–5 %"))


def bars(sym):
    urls = [f"{SPOT}/monthly/klines/{sym}/15m/{sym}-15m-{y}-{m:02d}.zip" for y, m in M.months(W0.replace(day=1), END)]
    urls += [f"{SPOT}/daily/klines/{sym}/15m/{sym}-15m-{d:%Y-%m-%d}.zip" for d in M.days(END.replace(day=1), END)]
    B = {}
    for p in M.pool(urls):
        for r in M.rows(p):
            r = list(r.values()) if isinstance(r, dict) else r
            try:
                t = int(float(r[0]))
                t = t // 1000 if t >= 10**14 else t        # spot files since 2025 are in microseconds
                B[t] = (float(r[2]), float(r[3]), float(r[4]))
            except (ValueError, IndexError, TypeError):
                pass
    t0 = int(datetime(W0.year, W0.month, W0.day, tzinfo=timezone.utc).timestamp() * 1000)
    ks = sorted(k for k in B if k >= t0)
    return ks, [B[k][0] for k in ks], [B[k][1] for k in ks], [B[k][2] for k in ks]


def outcome(H, L, C, i, stop):
    e = C[i]
    hit24 = any(L[j] <= stop for j in range(i + 1, i + 1 + H24))
    hit72 = hit24 or any(L[j] <= stop for j in range(i + 1 + H24, i + 1 + H72))
    base = C[i + H24] / e - 1 - FEE
    res = (stop * (1 - SLIP) / e - 1 - 2 * FEE) if hit24 else base
    return hit24, hit72, res, base


def summ(rows):
    if not rows:
        return {"n": 0}
    r = [x[2] for x in rows]
    b = [x[3] for x in rows]
    return {"n": len(rows), "stop24": sum(x[0] for x in rows) / len(rows), "stop72": sum(x[1] for x in rows) / len(rows),
            "mean": st.mean(r), "median": st.median(r), "base": st.mean(b), "vs_base": st.mean(r) - st.mean(b)}


def study(ks, H, L, C):
    n = len(C)
    half = ks[0] + 365 * 86400000
    out = {}
    for i in range(LB, n - H72 - 1, 4):
        h = "H1" if ks[i] < half else "H2"
        for d in DS:
            out.setdefault(f"A {d * 100:g} %", {}).setdefault(h, []).append(outcome(H, L, C, i, C[i] * (1 - d)))
        stop = min(L[i - LB + 1:i + 1]) * (1 - 0.005)
        dist = C[i] / stop - 1
        for lo, hi, name in BANDS:
            if lo <= dist < hi:
                out.setdefault(f"B {name}", {}).setdefault(h, []).append(outcome(H, L, C, i, stop))
    res = {}
    for k, v in out.items():
        res[k] = {"all": summ(v.get("H1", []) + v.get("H2", [])), "H1": summ(v.get("H1", [])), "H2": summ(v.get("H2", []))}
    return res


def gate(r):
    ok = True
    for key in ("A 0.5 %", "B 0–1 %"):
        x = r.get(key) or {}
        a, h1, h2 = x.get("all", {}), x.get("H1", {}), x.get("H2", {})
        far = ((r.get("A 4 %") if key.startswith("A") else r.get("B 3–5 %")) or {}).get("all") or {}
        if not a.get("n") or a["stop24"] < 0.5 or not h1.get("n") or not h2.get("n") or h1["mean"] >= 0 or h2["mean"] >= 0:
            ok = False
        elif h1["vs_base"] >= 0 or h2["vs_base"] >= 0 or not far.get("n") or a["mean"] >= far["mean"]:
            ok = False
    return ok


def main(md, js):
    R, G = {}, {}
    for c in COINS:
        ks, H, L, C = bars(f"{c}USDT")
        R[c] = study(ks, H, L, C)
        R[c]["_bars"] = len(C)
        R[c]["_from"] = datetime.fromtimestamp(ks[0] / 1000, timezone.utc).strftime("%Y-%m-%d")
        R[c]["_to"] = datetime.fromtimestamp(ks[-1] / 1000, timezone.utc).strftime("%Y-%m-%d")
        G[c] = gate(R[c])
    passed = all(G.values())
    json.dump({"rules_fixed": "2026-12-19T14:25Z", "end": str(END), "gate": G, "passed": passed, "res": R}, open(js, "w"),
              ensure_ascii=False, indent=1, default=str)
    gtxt = ", ".join(c + (" да" if g else " нет") for c, g in G.items())
    p = lambda x: f"{x * 100:+.2f} %"   # noqa: E731
    s = lambda x: f"{x * 100:.0f} %"     # noqa: E731
    L_ = [f"# Стоп у цены ядра (п. 409) — {date.today():%d.%m.%Y}", "",
          "Спот Binance 15м, последние 2 года, вход каждый час. A — стоп на фиксированном расстоянии; B — стоп под минимумом 72 ч −0,5 %"
          " (как ставим на деле), вход в полосе по расстоянию до стопа. Итог 24 ч: вынос → продажа по стопу −0,05 %, комиссии 0,1 % на"
          " сторону; без выноса — по цене через 24 ч минус 0,1 %. «база» — тот же вход без стопа.", "",
          f"Ворота (до прогона): A 0,5 % и B 0–1 % — вынос за 24 ч ≥ 50 % и средний итог < 0 в обеих половинах, хуже входа без стопа в обеих половинах и хуже дальнего варианта (A 4 % / B 3–5 %), на каждой монете."
          f" Итог: **{'прошло' if passed else 'не прошло'}** ({gtxt}).", ""]
    for c in COINS:
        L_ += [f"## {c} ({R[c]['_from']} … {R[c]['_to']}, {R[c]['_bars']} баров)", "",
               "| вариант | n | вынос 24 ч | вынос 72 ч | итог 24 ч | медиана | база | итог − база | H1 итог | H2 итог |", "|---|---|---|---|---|---|---|---|---|---|"]
        for k in [f"A {d * 100:g} %" for d in DS] + [f"B {b[2]}" for b in BANDS]:
            x = R[c].get(k)
            if not x or not x["all"].get("n"):
                L_.append(f"| {k} | 0 | | | | | | | | |")
                continue
            a = x["all"]
            L_.append(f"| {k} | {a['n']} | {s(a['stop24'])} | {s(a['stop72'])} | {p(a['mean'])} | {p(a['median'])} | {p(a['base'])} |"
                      f" {p(a['vs_base'])} | {p(x['H1']['mean']) if x['H1'].get('n') else '—'} | {p(x['H2']['mean']) if x['H2'].get('n') else '—'} |")
        L_.append("")
    L_ += ["Часовые входы перекрываются — t-тестов не заявляем; решают доли и знак в обеих половинах. Исследование, без сделок."]
    open(md, "w").write("\n".join(L_) + "\n")
    print(json.dumps({"gate": G, "passed": passed}, ensure_ascii=False))
    for c in COINS:
        for k in ("A 0.5 %", "B 0–1 %", "B 1–3 %"):
            a = (R[c].get(k) or {}).get("all") or {}
            if a.get("n"):
                print(f"::notice title={c} {k}::n {a['n']} stop24 {a['stop24']:.2f} mean {a['mean'] * 100:+.2f}% base {a['base'] * 100:+.2f}%")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
