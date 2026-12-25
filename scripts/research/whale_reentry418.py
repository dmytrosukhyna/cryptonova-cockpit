"""Backlog 418 (diary 24.12) — «Киты» paper desk: is a trader's RE-ENTRY in the same coin and the same side within 24 h after
that trader's LOSING close better than the desk's average trade?  (Повод: XMR long −$30.99 → the repeat +$28.94.)
Research / paper only — real copies are paused (fut_pause_1203) and are not touched; the engine is not changed.
Repo files only (no exchange calls): web/whales_live.json desk.closed and data/whale_trades/*.jsonl.

PRE-REGISTERED (written into this file 25.12.2026 ~01:25 UTC, before the first run; nothing changed after seeing results):
  set A (gate) : web/whale_live desk.closed — each closed paper copy: whale, coin, side, opened_t, closed_t, pnl $.
  set B (check): data/whale_trades/*.jsonl kind=closed, dedup (trader, id), notional ≥ $100; the measure is pnl / notional (%),
                 because notionals differ by 1000×; $ reported for reference only.
  REPEAT       : a trade X for which there is an earlier closed trade P of the SAME trader, coin and side with
                 P.close_t ≤ X.open_t ≤ P.close_t + 24 h and P.pnl < 0 (the most recent such P counts).
  OTHER        : every other trade of the same set (including repeats after a winning close).
  reference    : RE_WIN = same definition but P.pnl > 0 (described, no gate).
  halves       : H1 / H2 split at the median open time of the set.
  GATE (A)     : n(REPEAT) ≥ 15 AND mean$(REPEAT) − mean$(OTHER) > 0 in BOTH halves (each half needs ≥ 3 repeats)
                 AND set B: mean%(REPEAT) − mean%(OTHER) > 0 in both halves (each half ≥ 10 repeats).
                 PASS → only a candidate for a paper factory variant «repeat after a loss ×1.5 size»; nothing real.
  No p-values claimed: trades overlap and cluster by trader.
usage: python3 scripts/research/whale_reentry418.py docs/research/whale_reentry418.md docs/research/whale_reentry418.json
"""
import bisect, glob, json, os, sys
from collections import defaultdict
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H24 = 24 * 3600 * 1000


def load_a():
    desk = json.load(open(os.path.join(ROOT, "web/whales_live.json")))["desk"]
    out = []
    for c in desk.get("closed", []):
        if c.get("opened_t") and c.get("closed_t") and c.get("pnl") is not None:
            out.append({"who": c.get("whale"), "coin": c.get("coin"), "side": str(c.get("side")).upper(),
                        "o": int(c["opened_t"]), "c": int(c["closed_t"]), "usd": float(c["pnl"]), "pct": c.get("pnl_pct")})
    return out


def load_b():
    seen, out = set(), []
    for f in sorted(glob.glob(os.path.join(ROOT, "data/whale_trades/*.jsonl"))):
        for l in open(f):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("kind") != "closed" or r.get("pnl") is None or not r.get("open_t") or not r.get("close_t"):
                continue
            n = float(r.get("notional") or 0)
            k = (r.get("trader"), r.get("id"))
            if k in seen or n < 100:
                continue
            seen.add(k)
            out.append({"who": r.get("trader"), "coin": r.get("coin") or r.get("sym"), "side": str(r.get("side")).upper(),
                        "o": int(r["open_t"]), "c": int(r["close_t"]), "usd": float(r["pnl"]), "pct": 100 * float(r["pnl"]) / n})
    return out


def label(T):
    g = defaultdict(list)
    for r in T:
        g[(r["who"], r["coin"], r["side"])].append(r)
    for k, rs in g.items():
        rs_c = sorted(rs, key=lambda r: r["c"])
        cs = [r["c"] for r in rs_c]
        for x in rs:
            x["cls"] = "OTHER"
            j = bisect.bisect_right(cs, x["o"]) - 1
            while j >= 0 and rs_c[j] is x:
                j -= 1
            if j >= 0 and x["o"] - cs[j] <= H24:
                p = rs_c[j]
                if p["usd"] < 0:
                    x["cls"] = "REPEAT"
                elif p["usd"] > 0:
                    x["cls"] = "RE_WIN"
    return T


def st(rs, key):
    if not rs:
        return {"n": 0}
    v = [r[key] for r in rs if r.get(key) is not None]
    w = sum(x for x in v if x > 0)
    l = -sum(x for x in v if x < 0)
    return {"n": len(v), "mean": round(sum(v) / len(v), 3), "sum": round(sum(v), 2), "win": round(sum(1 for x in v if x > 0) / len(v), 3),
            "pf": round(w / l, 2) if l > 0 else (99.0 if w > 0 else 0.0)}


def block(T, key, min_half):
    ts = sorted(r["o"] for r in T)
    med = ts[len(ts) // 2]
    out = {"split_t": med}
    diffs = []
    for h, f in (("all", lambda r: True), ("H1", lambda r: r["o"] < med), ("H2", lambda r: r["o"] >= med)):
        rs = [r for r in T if f(r)]
        rep = [r for r in rs if r["cls"] == "REPEAT"]
        oth = [r for r in rs if r["cls"] != "REPEAT"]
        out[h] = {"REPEAT": st(rep, key), "OTHER": st(oth, key), "RE_WIN": st([r for r in rs if r["cls"] == "RE_WIN"], key),
                  "REPEAT_usd": st(rep, "usd")}
        if h != "all":
            diffs.append(None if len(rep) < min_half or len(oth) < 3 else round(out[h]["REPEAT"]["mean"] - out[h]["OTHER"]["mean"], 3))
    out["diff_H1_H2"] = diffs
    out["same_sign_pos"] = all(d is not None and d > 0 for d in diffs)
    return out


def d(t):
    return datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime("%d.%m.%Y")


def main(md, js):
    A, B = label(load_a()), label(load_b())
    ra, rb = block(A, "usd", 3), block(B, "pct", 10)
    gate = ra["all"]["REPEAT"]["n"] >= 15 and ra["same_sign_pos"] and rb["same_sign_pos"]
    res = {"rules_fixed": "2026-12-25 01:25 UTC", "A": {"n": len(A), "from": d(min(r["o"] for r in A)), "to": d(max(r["o"] for r in A)), **ra},
           "B": {"n": len(B), "from": d(min(r["o"] for r in B)), "to": d(max(r["o"] for r in B)), **rb}, "gate_pass": gate,
           "A_repeats": [{"t": d(r["o"]), "who": r["who"], "coin": r["coin"], "side": r["side"], "usd": r["usd"]} for r in A if r["cls"] == "REPEAT"]}
    json.dump(res, open(js, "w"), ensure_ascii=False, indent=1)
    L = [f"# П. 418 — повтор кита после минуса (24 ч, та же монета и сторона)", "",
         f"Правила записаны до прогона: {res['rules_fixed']} (см. шапку `scripts/research/whale_reentry418.py`). Только файлы репозитория.", "",
         f"**Ворота: {'ПРОЙДЕНЫ' if gate else 'не пройдены'}.**", ""]
    for nm, r, unit in (("A — бумажный стол «Киты», $ на сделку", ra, "$"), ("B — сделки трейдеров, % от объёма", rb, "%")):
        L += [f"## {nm} ({res[nm[0]]['n']} сделок, {res[nm[0]]['from']}–{res[nm[0]]['to']})", "",
              "| окно | повтор после минуса: n / ср. / PF / в плюсе | прочие: n / ср. / PF | повтор после плюса: n / ср. |", "|---|---|---|---|"]
        for h in ("all", "H1", "H2"):
            a, o, w = r[h]["REPEAT"], r[h]["OTHER"], r[h]["RE_WIN"]
            f = lambda s: "—" if not s["n"] else f"{s['n']} / {s['mean']:+.2f}{unit} / {s['pf']} / {s['win']*100:.0f} %"
            L.append(f"| {h} | {f(a)} | {f(o)} | {w['n']} / {w.get('mean', 0):+.2f}{unit} |")
        L += ["", f"Разница «повтор − прочие» по половинам: {r['diff_H1_H2']}", ""]
    open(md, "w").write("\n".join(L) + "\n")
    print(json.dumps({"gate": gate, "A": {h: ra[h]["REPEAT"] for h in ("all", "H1", "H2")}, "A_oth": ra["all"]["OTHER"], "A_d": ra["diff_H1_H2"],
                      "B": {h: rb[h]["REPEAT"] for h in ("all", "H1", "H2")}, "B_oth": rb["all"]["OTHER"], "B_d": rb["diff_H1_H2"],
                      "Bwin": rb["all"]["RE_WIN"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
