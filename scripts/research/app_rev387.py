"""Backlog #387 (owner 08.12): why the «reversal» of the app signals shows +105–116 % while the signals themselves lose −75 %.

Rebuilds the demo accounts of cnq/agents/app_signals.py (same rows, same sims, same margin rules) for the policies
as_is (ladder), rev (rev:ladder_be), rev_long (rev_long:ladder_be) and smart (smart:last), keeps every trade, and splits the
CLOSED trades by the BTC regime at entry: M7 (BTC 7-day change) > 0 and day (24 h change) > 0 = «BTC растёт», both < 0 =
«BTC падает», else «смешано». Also by side, by halves of time, and by the side-signed BTC move during the holding.
Open positions are reported separately («в работе»), never mixed into the plus/minus.

Gate (backlog #387): the reversal is positive on BTC-rising entries too (n ≥ 10, mean > 0, PF > 1.3) → the app signals are
anti-predictive; otherwise the reversal is just a short of the market.

Read-only. BTC 1h closes: Binance public klines (Actions only), fallback app_signal_candles / ws_candles from the DB.
Usage: python scripts/research/app_rev387.py [out.md] [out.json]
"""
from __future__ import annotations

import json
import os
import sqlite3
import statistics
import sys
import urllib.request
from bisect import bisect_right
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from cnq.agents import app_signals as A  # noqa: E402

H = 3_600_000
KYIV = timezone(timedelta(hours=2))


def btc_closes(conn, start: int, now: int) -> tuple[list[int], list[float], str]:
    rows: dict[int, float] = {}
    src = []
    if os.environ.get("NO_NET") != "1":
        t = start - 9 * 24 * H
        try:
            while t < now:
                url = f"https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1h&startTime={t}&limit=1000"
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research"}), timeout=20) as r:
                    ks = json.loads(r.read().decode())
                if not ks:
                    break
                for k in ks:
                    rows[int(k[0]) + H] = float(k[4])          # keyed by close time
                t = int(ks[-1][0]) + H
            src.append(f"Binance 1h ({len(rows)})")
        except Exception as e:  # noqa: BLE001
            src.append(f"Binance недоступен: {e}")
    if len(rows) < 100:
        n0 = len(rows)
        for iv, step in (("1h", H), ("4h", 4 * H)):
            for t, c in conn.execute("SELECT t, c FROM app_signal_candles WHERE symbol='BTC-USDT' AND interval=?", (iv,)):
                rows.setdefault(int(t) + step, float(c))
        for t, c in conn.execute("SELECT t, c FROM ws_candles WHERE coin='BTC'"):
            rows.setdefault(int(t) + 15 * 60_000, float(c))
        src.append(f"БД ({len(rows) - n0})")
    ts = sorted(rows)
    return ts, [rows[t] for t in ts], ", ".join(src)


class Btc:
    def __init__(self, ts, cs):
        self.ts, self.cs = ts, cs

    def px(self, t):
        i = bisect_right(self.ts, t) - 1
        if i < 0 or t - self.ts[i] > 6 * H:
            return None
        return self.cs[i]

    def chg(self, t, back):
        a, b = self.px(t - back), self.px(t)
        return (b / a - 1) * 100 if a and b else None


def collect(rows, policy: str, start_t: int):
    """Same selection as app_signals.run_account, but returns every trade with its raw fields."""
    out = []
    for r in rows:
        sim = r["sim"]
        if not r["t"] or r["t"] < start_t or sim.get("fill") is None or sim.get("state") not in ("open", "closed"):
            continue
        lev = min(float(r["leverage"] or 1.0), A.ACCOUNT_LEV_CAP)
        if policy.startswith("smart:"):
            mv = (r.get("feat") or {}).get("btc_move4h_pct")
            if not mv:
                continue
            if (r["side"] == "LONG") == (mv > 0):
                p = A._pol(r, "last")
                out.append({"r": r, "flip": False, "open_t": sim["fill_t"], "close_t": p["t"] if p else None,
                            "net": p["net"] if p else None, "lev": lev, "fill": sim["fill"]})
                continue
            wi = (sim.get("whatif") or {}).get("rev")
            if not wi or wi.get("fill_t") is None:
                continue
            c_ = wi.get("t_last") if wi.get("state") == "closed" else None
            rr = {**r, "side": "SHORT" if r["side"] == "LONG" else "LONG", "sim": {**sim, "first": wi.get("first"), "risk_pct": wi.get("risk_pct")}}
            out.append({"r": rr, "flip": True, "open_t": wi["fill_t"], "close_t": c_, "net": wi.get("last") if c_ else None,
                        "lev": lev, "fill": wi.get("fill") or sim["fill"]})
            continue
        if policy.startswith("rev_long:") and r["side"] != "LONG":
            continue
        if policy.startswith("rev:") or policy.startswith("rev_long:"):
            wi = (sim.get("whatif") or {}).get("rev")
            if not wi or wi.get("fill_t") is None:
                continue
            c_ = wi.get("t_be") if wi.get("state") == "closed" else None
            rr = {**r, "side": "SHORT" if r["side"] == "LONG" else "LONG", "sim": {**sim, "first": wi.get("first"), "risk_pct": wi.get("risk_pct")}}
            out.append({"r": rr, "flip": True, "open_t": wi["fill_t"], "close_t": c_, "net": wi.get("be") if c_ else None,
                        "lev": lev, "fill": wi.get("fill") or sim["fill"]})
            continue
        p = A._pol(r, policy)
        out.append({"r": r, "flip": False, "open_t": sim["fill_t"], "close_t": p["t"] if p else None,
                    "net": p["net"] if p else None, "lev": lev, "fill": sim["fill"]})
    return out


def stats(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0}
    pos, neg = sum(x for x in xs if x > 0), -sum(x for x in xs if x < 0)
    return {"n": len(xs), "mean": round(statistics.fmean(xs), 2), "med": round(statistics.median(xs), 2),
            "win": round(sum(1 for x in xs if x > 0) / len(xs), 2), "pf": round(pos / neg, 2) if neg else None,
            "sum": round(sum(xs), 1)}


def fmt(s: dict) -> str:
    if not s.get("n"):
        return "n 0"
    pf = "∞" if s["pf"] is None else f"{s['pf']:.2f}"
    return f"n {s['n']}, средн. {s['mean']:+.2f} % маржи (мед. {s['med']:+.2f}), плюс {s['win']*100:.0f} %, PF {pf}"


def regime(m7, d1):
    if m7 is None or d1 is None:
        return "нет данных"
    if m7 > 0 and d1 > 0:
        return "BTC растёт (M7>0, день>0)"
    if m7 < 0 and d1 < 0:
        return "BTC падает (M7<0, день<0)"
    return "смешано"


def analyse(rows, btc: Btc, policy: str, start_t: int, now: int) -> dict:
    trades = collect(rows, policy, start_t)
    closed, opened = [], []
    for tr in trades:
        r = tr["r"]
        t0 = tr["open_t"]
        m7, d1 = btc.chg(t0, 7 * 24 * H), btc.chg(t0, 24 * H)
        s_ = 1 if r["side"] == "LONG" else -1
        if tr["close_t"]:
            m = A._margin_return(r, tr["net"], tr["lev"])
            b0, b1 = btc.px(t0), btc.px(tr["close_t"])
            bh = s_ * (b1 / b0 - 1) * 100 if b0 and b1 else None
            closed.append({"id": r["id"], "coin": r["coin"], "side": r["side"], "flip": tr["flip"], "open_t": t0, "close_t": tr["close_t"],
                           "m": round(m, 2), "net": round(tr["net"], 3), "m7": m7, "d1": d1, "reg": regime(m7, d1),
                           "btc_hold_signed": bh, "hold_h": round((tr["close_t"] - t0) / H, 1)})
        else:
            px = r["sim"].get("last_price")
            u = max(s_ * (px - tr["fill"]) / tr["fill"] * 100 * tr["lev"], -100.0) if px else None
            opened.append({"id": r["id"], "coin": r["coin"], "side": r["side"], "open_t": t0, "u": u, "reg": regime(m7, d1),
                           "age_d": round((now - t0) / 86_400_000, 1)})
    res = {"policy": policy, "closed_all": stats([c["m"] for c in closed]), "by_regime": {}, "by_side": {}, "by_half": {},
           "by_btc_hold": {}, "open": {"n": len(opened), "shorts": sum(1 for o in opened if o["side"] == "SHORT"),
                                         "mean_u": round(statistics.fmean([o["u"] for o in opened if o["u"] is not None]), 1) if opened else None,
                                         "median_age_d": round(statistics.median([o["age_d"] for o in opened]), 1) if opened else None,
                                         "by_regime": {}}}
    for c in closed:
        res["by_regime"].setdefault(c["reg"], []).append(c["m"])
        res["by_side"].setdefault(c["side"], []).append(c["m"])
        if c["btc_hold_signed"] is not None:
            k = "BTC за время сделки шёл ЗА сделкой" if c["btc_hold_signed"] > 0 else "BTC за время сделки шёл ПРОТИВ сделки"
            res["by_btc_hold"].setdefault(k, []).append(c["m"])
    for o in opened:
        res["open"]["by_regime"][o["reg"]] = res["open"]["by_regime"].get(o["reg"], 0) + 1
    if closed:
        ts = sorted(c["open_t"] for c in closed)
        mid = ts[len(ts) // 2]
        for c in closed:
            res["by_half"].setdefault("1-я половина" if c["open_t"] < mid else "2-я половина", []).append(c["m"])
        # regime × side
        res["by_regime_side"] = {}
        for c in closed:
            res["by_regime_side"].setdefault(f"{c['reg']} · {c['side']}", []).append(c["m"])
        res["by_regime_side"] = {k: stats(v) for k, v in sorted(res["by_regime_side"].items())}
    for k in ("by_regime", "by_side", "by_half", "by_btc_hold"):
        res[k] = {kk: stats(v) for kk, v in sorted(res[k].items())}
    res["closed_list"] = closed
    return res


def main():
    out_md = sys.argv[1] if len(sys.argv) > 1 else None
    out_js = sys.argv[2] if len(sys.argv) > 2 else None
    conn = sqlite3.connect("data/agents.sqlite")
    conn.row_factory = None
    rows = A._load(conn)
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    first = min(r["t"] for r in rows if r["t"])
    global SRC
    ts, cs, SRC = btc_closes(conn, first, now)
    btc = Btc(ts, cs)
    last_sig = max(r["t"] for r in rows if r["t"])
    lines = [f"# П. 387 — почему «разворот» сигналов приложения в плюсе ({datetime.now(KYIV):%d.%m.%Y %H:%M} Киев)", "",
             f"Сигналов в БД: {len(rows)}, с {datetime.fromtimestamp(first/1000, KYIV):%d.%m} по {datetime.fromtimestamp(last_sig/1000, KYIV):%d.%m.%Y}. "
             f"BTC: {len(ts)} закрытий. Счёт как в app_signals: маржа 5 % капитала, плечо сигнала ≤ 20×, издержки {A.COST_PCT:.2f} %; "
             f"цифры — % маржи на сделку.", ""]
    out = {"n_signals": len(rows), "btc_points": len(ts), "views": {}}
    pols = [("as_is", "ladder", "Как приходят"), ("reverse", "rev:ladder_be", "Разворот"),
            ("reverse_long", "rev_long:ladder_be", "Разворот только их лонгов"), ("smart", "smart:last", "Умный разворот")]
    for view, start_t, label in (("live", A.LIVE_START_MS, "Живой тест с 18.10"), ("all", first, "Вся история сигналов")):
        lines += [f"## {label}", ""]
        out["views"][view] = {}
        for key, pol, name in pols:
            a = analyse(rows, btc, pol, start_t, now)
            out["views"][view][key] = {k: v for k, v in a.items() if k != "closed_list"}
            if view == "live":
                out["views"][view][key]["closed_list"] = a["closed_list"]
            lines.append(f"### {name} (`{pol}`)")
            lines.append(f"- закрытые: {fmt(a['closed_all'])}")
            for grp, title in (("by_regime", "режим BTC при входе"), ("by_side", "сторона нашей сделки"), ("by_half", "половины"),
                               ("by_btc_hold", "BTC во время сделки"), ("by_regime_side", "режим × сторона")):
                for k, s in (a.get(grp) or {}).items():
                    lines.append(f"- {title} · {k}: {fmt(s)}")
            o = a["open"]
            lines.append(f"- в работе: {o['n']} позиций (шортов {o['shorts']}), средн. {o['mean_u']} % маржи, медианный возраст {o['median_age_d']} д, "
                         f"режим при входе {o['by_regime']}")
            lines.append("")
    lines.append(f"BTC-источник: {SRC}")
    txt = "\n".join(lines)
    print(txt)
    if out_md:
        open(out_md, "w", encoding="utf-8").write(txt + "\n")
    if out_js:
        json.dump(out, open(out_js, "w", encoding="utf-8"), ensure_ascii=False, default=str)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8").write(txt + "\n")


SRC = ""
if __name__ == "__main__":
    main()
