"""Backlog 414 (diary 23.12) — «Киты» paper desk: are the traders' SHORT copies opened within 60 min after a T2 «up» price-velocity
alarm worse than their other shorts?  (22.12: a ZEC short opened 22:05 Kyiv at the start of the quantum pump, −$185.68 at the −16 % stop;
4 shorts opened after the peak +$97.17.)  Research / paper only — real copies are not touched (fut_pause_1203), the engine is not changed.

PRE-REGISTERED (written into this file 24.12.2026 ~01:30 UTC, before the first run; nothing changed after seeing results):
  trades A (gate) : web/whales_live.json desk.closed — every closed paper copy (side, opened_t, pnl $, pnl_pct on margin, whale, coin)
  trades B (ref.) : data/whale_trades/*.jsonl kind=closed — the traders' own closed trades, dedup (trader, id), notional ≥ $100
  T2 «up»         : cnq/agents/velocity.py DEFAULT T2 rebuilt on data.binance.vision USDⓈ-M BTCUSDT 15m closes:
                    r60 = close/close 4 bars back − 1 ≥ +2.5 % OR r240 (16 bars) ≥ +3.5 %; cooldown 120 min per direction;
                    alarm time = close time of the bar. NOT modelled: the «level break» rule (needs 1m) → a subset of live alarms.
                    T2 «down» mirrored (for the mirror check: longs after T2-down).
  window          : opened_t in [alarm − 15 min, alarm + 60 min] (1 bar of mapping slack: live fires inside the bar) → IN; else OUT.
  news «ХОРОШО»   : the quantum/news feed labels live on the server only (not in the repo) → that half of the hypothesis is NOT tested
                    here; reported as a limitation.
  halves          : H1 / H2 split at the median opened_t of all A shorts.
  GATE (set A, shorts): n(IN) ≥ 15 AND mean$(IN) − mean$(OUT) ≤ −20 in BOTH halves (a half with < 3 IN shorts fails).
           PASS → only a CANDIDATE «no short copy 60 min after T2-up» (needs the owner's yes; real copies are paused anyway).
           Mirror (longs IN a T2-down window) checked with the same gate and reported. Also reported: a 120-min window, per-trader IN.
  Set B: description only (no gate). Trades overlap and cluster by trader — no p-values claimed.
usage: python scripts/research/whale_t2up414.py docs/research/whale_t2up414.md docs/research/whale_t2up414.json
"""
import glob, json, os, sys
from datetime import datetime, timedelta, timezone

os.environ.setdefault("MV_CACHE", "/tmp/w414cache")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import market_view_history as M  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
B15 = 900_000
MIN = 60_000


def btc_15m(t0):
    a = datetime.fromtimestamp(t0 / 1000, tz=timezone.utc).date() - timedelta(days=3)
    end = (datetime.now(timezone.utc) - timedelta(days=1)).date()
    urls = [f"{M.BASE}/monthly/klines/BTCUSDT/15m/BTCUSDT-15m-{y}-{m:02d}.zip" for y, m in M.months(a.replace(day=1), end)]
    urls += [f"{M.BASE}/daily/klines/BTCUSDT/15m/BTCUSDT-15m-{d:%Y-%m-%d}.zip" for d in M.days(end.replace(day=1), end)]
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


def alarms(C):
    ks = sorted(C)
    cl = [C[k] for k in ks]
    ev = {1: [], -1: []}
    last = {1: -10**15, -1: -10**15}
    for i in range(16, len(ks)):
        if ks[i] - ks[i - 16] != 16 * B15:
            continue
        r60 = cl[i] / cl[i - 4] - 1
        r240 = cl[i] / cl[i - 16] - 1
        t = ks[i] + B15
        for sg in (1, -1):
            if (sg * r60 >= 0.025 or sg * r240 >= 0.035) and t - last[sg] >= 120 * MIN:
                last[sg] = t
                ev[sg].append(t)
    return ev


def in_win(ts, t, after_min):
    import bisect
    j = bisect.bisect_right(ts, t + 15 * MIN) - 1
    return j >= 0 and t - ts[j] <= after_min * MIN


def stats(rows):
    if not rows:
        return {"n": 0}
    p = [r["pnl"] for r in rows]
    w = sum(x for x in p if x > 0)
    l = -sum(x for x in p if x < 0)
    o = {"n": len(rows), "pf": round(w / l, 2) if l > 0 else (99.0 if w > 0 else 0.0),
         "mean_usd": round(sum(p) / len(p), 2), "sum_usd": round(sum(p), 2), "win": round(sum(1 for x in p if x > 0) / len(p), 3)}
    pp = [r["pct"] for r in rows if r.get("pct") is not None]
    if pp:
        o["mean_pct"] = round(sum(pp) / len(pp), 2)
    return o


def compare(T, side, ev_ts, after):
    rs = [r for r in T if r["side"] == side]
    if not rs:
        return {"n": 0}
    ts = sorted(r["t"] for r in rs)
    med = ts[len(ts) // 2]
    for r in rs:
        r["in"] = in_win(ev_ts, r["t"], after)
    out = {"split_t": med}
    for h, f in (("all", lambda r: True), ("H1", lambda r: r["t"] < med), ("H2", lambda r: r["t"] >= med)):
        out[h] = {"IN": stats([r for r in rs if f(r) and r["in"]]), "OUT": stats([r for r in rs if f(r) and not r["in"]])}
    diffs = []
    for h in ("H1", "H2"):
        a, b = out[h]["IN"], out[h]["OUT"]
        diffs.append(None if a["n"] < 3 or b["n"] < 3 else round(a["mean_usd"] - b["mean_usd"], 2))
    out["gate"] = {"n_in": out["all"]["IN"]["n"], "diff_H1_H2": diffs,
                   "pass": out["all"]["IN"]["n"] >= 15 and all(d is not None and d <= -20 for d in diffs)}
    out["in_trades"] = [{"t": r["t"], "coin": r.get("coin"), "whale": r.get("whale"), "pnl": r["pnl"]} for r in rs if r["in"]][:60]
    return out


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
                      "whale": r.get("trader"), "coin": r.get("coin") or r.get("sym")})
    t0 = min(r["t"] for r in A + B)
    C = btc_15m(t0)
    ev = alarms(C)
    res = {"rules_fixed": "2026-12-24 01:30 UTC", "btc_bars": len(C), "t2_up": len(ev[1]), "t2_down": len(ev[-1]),
           "t2_up_list": ev[1][-40:]}
    for name, T in (("A", A), ("B", B)):
        res[name] = {"n": len(T), "from": min(r["t"] for r in T), "to": max(r["t"] for r in T),
                     "short_T2up_60": compare(T, "SHORT", ev[1], 60), "short_T2up_120": compare(T, "SHORT", ev[1], 120),
                     "long_T2down_60": compare(T, "LONG", ev[-1], 60)}
        if name == "B":
            for k in ("short_T2up_60", "short_T2up_120", "long_T2down_60"):
                res[name][k].pop("in_trades", None)
    pw = {}
    for r in res["A"]["short_T2up_60"]["in_trades"]:
        pw.setdefault(r["whale"], []).append(r)
    res["A"]["by_whale_in"] = sorted([{"whale": w, "n": len(v), "sum": round(sum(x["pnl"] for x in v), 2)} for w, v in pw.items()],
                                     key=lambda z: z["sum"])[:12]
    json.dump(res, open(js, "w"), ensure_ascii=False, indent=1)

    def d(ms):
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%d.%m.%Y")

    def kyiv(ms):
        return datetime.fromtimestamp(ms / 1000, tz=timezone(timedelta(hours=2))).strftime("%d.%m %H:%M")

    L = ["# П. 414 — «Киты» (бумага): шорты в первые 60 мин после T2 «рост»", "",
         "Скрипт `scripts/research/whale_t2up414.py`, правила записаны в нём до прогона (24.12 01:30 UTC). T2 восстановлен по 15м свечам "
         "BTCUSDT (data.binance.vision, USDⓈ-M): 1 ч ≥ +2,5 % или 4 ч ≥ +3,5 %, пауза 120 мин; правило «пробой уровня» не моделируется. "
         "A — закрытые сделки бумажного стола «Киты» (web/whales_live.json, ворота); B — собственные сделки трейдеров (справка). "
         "Метки новостей «ХОРОШО» живут только на сервере — эта половина гипотезы здесь не проверена. Реальные копии не трогаем.", "",
         f"T2 «рост» за период: {res['t2_up']}, T2 «падение»: {res['t2_down']}.", ""]
    names = {"short_T2up_60": "шорты, ≤ 60 мин после T2 «рост» (ворота)", "short_T2up_120": "шорты, ≤ 120 мин после T2 «рост»",
             "long_T2down_60": "лонги, ≤ 60 мин после T2 «падение» (зеркало)"}
    for name in ("A", "B"):
        R = res[name]
        L += [f"## Набор {name}: {R['n']} сделок ({d(R['from'])} – {d(R['to'])})", "",
              "| что | окно | n | PF | средний $ | в плюсе | H1 n / ср. $ | H2 n / ср. $ |", "|---|---|---|---|---|---|---|---|"]
        for k, title in names.items():
            X = R[k]
            if not X.get("all"):
                continue
            for w in ("IN", "OUT"):
                a = X["all"][w]
                if not a["n"]:
                    L.append(f"| {title} | {w} | 0 | | | | | |")
                    continue
                L.append(f"| {title} | {w} | {a['n']} | {a['pf']} | {a['mean_usd']} | {a['win']:.0%} | "
                         f"{X['H1'][w]['n']} / {X['H1'][w].get('mean_usd', '—')} | {X['H2'][w]['n']} / {X['H2'][w].get('mean_usd', '—')} |")
            G = X["gate"]
            L.append(f"| | ворота: n IN ≥ 15 — {'да' if G['n_in'] >= 15 else 'нет'} ({G['n_in']}), разница ср. $ H1/H2 {G['diff_H1_H2']} "
                     f"→ **{'ПРОШЛО' if G['pass'] else 'не прошло'}**{'' if name == 'A' else ' (справка)'} | | | | | | |")
        L.append("")
    L += ["## Шорты стола в окне 60 мин (набор A)", "", "| вход (Киев) | монета | трейдер | $ |", "|---|---|---|---|"]
    for r in res["A"]["short_T2up_60"]["in_trades"]:
        L.append(f"| {kyiv(r['t'])} | {r['coin']} | {str(r['whale'])[:14]} | {r['pnl']} |")
    open(md, "w").write("\n".join(L) + "\n")
    for name in ("A", "B"):
        X = res[name]["short_T2up_60"]
        print(f"::notice title=whale414 {name}::T2up {res['t2_up']} · short IN n{X['all']['IN']['n']} mean {X['all']['IN'].get('mean_usd')} "
              f"vs OUT n{X['all']['OUT']['n']} mean {X['all']['OUT'].get('mean_usd')} · diff H1/H2 {X['gate']['diff_H1_H2']} · pass {X['gate']['pass']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
