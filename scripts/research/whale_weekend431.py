"""Backlog 431 (diary 26.12) — «Киты» paper desk: are copies OPENED on a weekend (Sat/Sun UTC) or a US market holiday
worse than copies opened on regular weekdays?  (Повод: 26.12 open book −$117 over the holiday, closed +$73.82.)
Research / paper only — real copies are paused (fut_pause_1203) and are not touched; the engine is not changed.
Repo files only (no exchange calls): web/whales_live.json desk.closed and data/whale_trades/*.jsonl.

PRE-REGISTERED (written into this file 27.12.2026 ~01:20 UTC, before the first run; nothing changed after seeing results):
  OFF day      : open time (UTC date) is Saturday or Sunday, or an NYSE full-close holiday:
                 2025: 01.01, 20.01, 17.02, 18.04, 26.05, 19.06, 04.07, 01.09, 27.11, 25.12;
                 2026: 01.01, 19.01, 16.02, 03.04, 25.05, 19.06, 03.07, 07.09, 26.11, 25.12.
  ON day       : every other open.
  set A (gate) : web/whales_live.json desk.closed — $ pnl per copy (primary) and pnl_pct of margin (reported).
  set B (check): data/whale_trades/*.jsonl kind=closed, dedup (trader, id), notional ≥ $100; measure pnl / notional (%).
  halves       : H1 / H2 split at the median open time of the set.
  GATE         : n(OFF) ≥ 20 AND n(ON) ≥ 20 in set A AND mean$(OFF) ≤ mean$(ON) − 0.30·|mean$(ON)| (all A)
                 AND mean$(OFF) < mean$(ON) in BOTH halves of A (each half ≥ 5 OFF)
                 AND set B: mean%(OFF) < mean%(ON) in both halves (each half ≥ 20 OFF).
                 PASS → only a candidate for a paper variant «weekend/holiday copies at half size»; nothing real.
  No p-values claimed (trades overlap, cluster by trader); a Welch t for set A all is printed for reference only.
usage: python3 scripts/research/whale_weekend431.py docs/research/whale_weekend431.md docs/research/whale_weekend431.json
"""
import glob, json, math, os, sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOL = {"2025-01-01", "2025-01-20", "2025-02-17", "2025-04-18", "2025-05-26", "2025-06-19", "2025-07-04", "2025-09-01",
       "2025-11-27", "2025-12-25", "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
       "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25"}


def off(t):
    x = datetime.fromtimestamp(t / 1000, tz=timezone.utc)
    return x.weekday() >= 5 or x.strftime("%Y-%m-%d") in HOL


def load_a():
    desk = json.load(open(os.path.join(ROOT, "web/whales_live.json")))["desk"]
    out = []
    for c in desk.get("closed", []):
        if c.get("opened_t") and c.get("pnl") is not None:
            out.append({"o": int(c["opened_t"]), "usd": float(c["pnl"]), "pct": c.get("pnl_pct"), "coin": c.get("coin")})
    return out


def load_b():
    seen, out = set(), []
    for f in sorted(glob.glob(os.path.join(ROOT, "data/whale_trades/*.jsonl"))):
        for l in open(f):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("kind") != "closed" or r.get("pnl") is None or not r.get("open_t"):
                continue
            n = float(r.get("notional") or 0)
            k = (r.get("trader"), r.get("id"))
            if k in seen or n < 100:
                continue
            seen.add(k)
            out.append({"o": int(r["open_t"]), "usd": float(r["pnl"]), "pct": 100 * float(r["pnl"]) / n})
    return out


def st(rs, key):
    v = [r[key] for r in rs if r.get(key) is not None]
    if not v:
        return {"n": 0, "mean": None}
    w = sum(x for x in v if x > 0)
    l = -sum(x for x in v if x < 0)
    m = sum(v) / len(v)
    sd = math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1)) if len(v) > 1 else 0.0
    return {"n": len(v), "mean": round(m, 3), "sd": round(sd, 3), "sum": round(sum(v), 2),
            "win": round(sum(1 for x in v if x > 0) / len(v), 3), "pf": round(w / l, 2) if l > 0 else (99.0 if w > 0 else 0.0)}


def block(T, key):
    ts = sorted(r["o"] for r in T)
    med = ts[len(ts) // 2]
    out = {}
    for h, f in (("all", lambda r: True), ("H1", lambda r: r["o"] < med), ("H2", lambda r: r["o"] >= med)):
        rs = [r for r in T if f(r)]
        out[h] = {"OFF": st([r for r in rs if off(r["o"])], key), "ON": st([r for r in rs if not off(r["o"])], key)}
    return out


def welch(a, b):
    if a["n"] < 2 or b["n"] < 2:
        return None
    se = math.sqrt(a["sd"] ** 2 / a["n"] + b["sd"] ** 2 / b["n"])
    return round((a["mean"] - b["mean"]) / se, 2) if se > 0 else None


def d(t):
    return datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime("%d.%m.%Y")


def main(md, js):
    A, B = load_a(), load_b()
    ra, rau, rb = block(A, "usd"), block(A, "pct"), block(B, "pct")
    a_all = ra["all"]
    g1 = a_all["OFF"]["n"] >= 20 and a_all["ON"]["n"] >= 20
    g2 = g1 and a_all["OFF"]["mean"] <= a_all["ON"]["mean"] - 0.30 * abs(a_all["ON"]["mean"])
    g3 = all(ra[h]["OFF"]["n"] >= 5 and ra[h]["OFF"]["mean"] < ra[h]["ON"]["mean"] for h in ("H1", "H2"))
    g4 = all(rb[h]["OFF"]["n"] >= 20 and rb[h]["OFF"]["mean"] < rb[h]["ON"]["mean"] for h in ("H1", "H2"))
    gate = g1 and g2 and g3 and g4
    res = {"rules_fixed": "2026-12-27 01:20 UTC", "gate_pass": gate, "gates": {"n": g1, "30pct": g2, "A_halves": g3, "B_halves": g4},
           "welch_t_A_all": welch(a_all["OFF"], a_all["ON"]),
           "A": {"n": len(A), "from": d(min(r["o"] for r in A)), "to": d(max(r["o"] for r in A)), "usd": ra, "margin_pct": rau},
           "B": {"n": len(B), "from": d(min(r["o"] for r in B)), "to": d(max(r["o"] for r in B)), "pct": rb}}
    json.dump(res, open(js, "w"), ensure_ascii=False, indent=1)
    f = lambda s, u: "—" if not s["n"] else f"{s['n']} / {s['mean']:+.2f}{u} / PF {s['pf']} / {s['win']*100:.0f} %"
    L = ["# П. 431 — копии, открытые в выходные и праздники США, против будних", "",
         f"Правила записаны до прогона: {res['rules_fixed']} (шапка `scripts/research/whale_weekend431.py`). Только файлы репозитория, без бирж.", "",
         f"**Ворота: {'ПРОЙДЕНЫ' if gate else 'не пройдены'}** — {res['gates']}. Welch t (A, $, справочно): {res['welch_t_A_all']}.", ""]
    for nm, r, u, src in (("A — бумажный стол «Киты», $ на копию", ra, "$", "A"), ("A — то же, % от маржи", rau, "%", "A"),
                          ("B — сделки трейдеров, % от объёма", rb, "%", "B")):
        L += [f"## {nm} ({res[src]['n']} сделок, {res[src]['from']}–{res[src]['to']})", "",
              "| окно | выходные/праздники: n / ср. / PF / в плюсе | будни: n / ср. / PF / в плюсе |", "|---|---|---|"]
        for h in ("all", "H1", "H2"):
            L.append(f"| {h} | {f(r[h]['OFF'], u)} | {f(r[h]['ON'], u)} |")
        L.append("")
    open(md, "w").write("\n".join(L) + "\n")
    print(json.dumps({k: res[k] for k in ("gate_pass", "gates", "welch_t_A_all")}, ensure_ascii=False))
    print(json.dumps({"A": ra, "Amargin": rau["all"], "B": rb}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
