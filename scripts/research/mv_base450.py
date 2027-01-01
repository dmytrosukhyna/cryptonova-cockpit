"""Backlog 450 (researcher deep run 01.01.2027 09:00 Kyiv) — does the market analyst's 24 h lean beat two naive baselines?

Source idea: Wołyniak, Ślepaczuk «From Forecast Error to Trading Outcomes» (arXiv 2612.03609): every frozen BTC 1h forecast lost
to «no change», and cash beat all selection procedures. Our forecast cards show a hit rate (≈46–47 % a day) with no baseline.

RULES — fixed in this file BEFORE the first run (01.01.2027 07:25 UTC), no tuning afterwards:
  data    : data/market_view/*.jsonl (the analyst's own log, repo only; no exchange calls). Each record: ts, prices.BTC,
            view.24h.lean ∈ {long, short, neutral}.
  outcome : p1 = BTC price of the record whose ts is closest to ts+24 h, accepted only within ±90 min; r24 = p1/p0 − 1.
  past    : pm = BTC price of the record closest to ts−24 h (±90 min); rp = p0/pm − 1.
  sample  : records that have both p1 and pm (so every rule is scored on the SAME moments).
  rules   : A  analyst  — sign(lean)·r24, neutral = flat (0), cost 0.10 % round trip on every non-flat call
            C  cash     — always 0
            R  reversal — −sign(rp)·r24 − cost (against the last 24 h)
            M  momentum — +sign(rp)·r24 − cost (description only)
            S  always short — −r24 − cost (description only: the period fell)
  overlap : records come every ~4 h with a 24 h horizon, so ~6 overlap; every t-stat is divided by √6.
  tests   : 2 one-sided tests, Bonferroni ×2: (1) mean A > C (= mean A > 0); (2) paired mean (A − R) > 0.
            PASS (the analyst has an edge worth showing as such): both p·2 < 0.05 AND A − R > 0 in both halves of the
            sample (split by time at the middle record). Else the forecast card should carry the baselines and say
            «преимущества нет».
  also    : hit rates on the non-neutral calls — analyst vs reversal vs momentum on the same records (description).
Repo files only, no keys, no trading. A pass changes no money rule; it only decides the wording of the forecast card.
usage: python3 scripts/research/mv_base450.py docs/research/mv_base450_2027-01-01.md docs/research/mv_base450_2027-01-01.json
"""
import glob, json, math, sys

COST, TOL, H, NOV, NT = 0.0010, 90 * 60 * 1000, 24 * 3600 * 1000, 6, 2


def load():
    out = []
    for f in sorted(glob.glob("data/market_view/*.jsonl")):
        for line in open(f):
            try:
                r = json.loads(line)
                px = float(r["prices"]["BTC"])
                lean = ((r.get("view") or {}).get("24h") or {}).get("lean")
                out.append((int(r["ts"]), px, lean, r.get("time")))
            except (ValueError, KeyError, TypeError):
                pass
    out.sort()
    return out


def near(rows, t):
    best = min(rows, key=lambda x: abs(x[0] - t))
    return best[1] if abs(best[0] - t) <= TOL else None


def sgn(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def stat(x):
    n = len(x)
    if n < 3:
        return {"n": n}
    m = sum(x) / n
    sd = math.sqrt(sum((a - m) ** 2 for a in x) / (n - 1)) or 1e-12
    t = m / (sd / math.sqrt(n)) / math.sqrt(NOV)
    p1 = 0.5 * math.erfc(t / math.sqrt(2))  # one-sided, H1: mean > 0
    return {"n": n, "mean_pct": round(100 * m, 3), "t_adj": round(t, 2), "p1": round(p1, 4), "p1x2": round(min(1, p1 * NT), 4)}


def main(md, js):
    rows = load()
    S = []
    for ts, p0, lean, tm in rows:
        p1, pm = near(rows, ts + H), near(rows, ts - H)
        if p1 is None or pm is None or lean not in ("long", "short", "neutral"):
            continue
        r, rp = p1 / p0 - 1, p0 / pm - 1
        d = {"long": 1, "short": -1, "neutral": 0}[lean]
        A = d * r - (COST if d else 0)
        R = -sgn(rp) * r - COST
        M = sgn(rp) * r - COST
        Sh = -r - COST
        S.append({"t": tm, "lean": lean, "r": r, "rp": rp, "A": A, "R": R, "M": M, "S": Sh})
    n = len(S)
    half = n // 2
    res = {"n_records": len(rows), "n_sample": n, "first": S[0]["t"] if S else None, "last": S[-1]["t"] if S else None}
    for k in "ARMS":
        res[k] = stat([s[k] for s in S])
    res["A_minus_R"] = stat([s["A"] - s["R"] for s in S])
    res["halves_A_minus_R_pct"] = [round(100 * sum(s["A"] - s["R"] for s in part) / max(1, len(part)), 3) for part in (S[:half], S[half:])]
    res["halves_A_pct"] = [round(100 * sum(s["A"] for s in part) / max(1, len(part)), 3) for part in (S[:half], S[half:])]
    nn = [s for s in S if s["lean"] != "neutral"]
    hit = lambda key: round(sum(1 for s in nn if s[key] + COST > 0) / max(1, len(nn)), 3)
    res["calls"] = {"n": len(nn), "long": sum(1 for s in nn if s["lean"] == "long"), "short": sum(1 for s in nn if s["lean"] == "short"),
                    "hit_analyst": hit("A"), "hit_reversal": hit("R"), "hit_momentum": hit("M"), "hit_short": hit("S"),
                    "A_on_calls": stat([s["A"] for s in nn]), "R_on_calls": stat([s["R"] for s in nn]),
                    "AmR_on_calls": stat([s["A"] - s["R"] for s in nn])}
    ok = (res["A"].get("p1x2", 1) < 0.05 and res["A_minus_R"].get("p1x2", 1) < 0.05 and min(res["halves_A_minus_R_pct"]) > 0)
    res["verdict"] = "PASS" if ok else "FAIL"
    json.dump(res, open(js, "w"), ensure_ascii=False, indent=1)
    c = res["calls"]
    L = [f"# 450 · аналитик рынка против «кеша» и «разворота» (01.01.2027)", "",
         "Скрипт `scripts/research/mv_base450.py`, правила записаны в нём до прогона (01.01 07:25 UTC). Данные — только журнал аналитика "
         "`data/market_view/*.jsonl` (цена BTC в момент каждого взгляда; исход — цена взгляда через 24 ч ± 90 мин). Издержки 0,10 % на сделку, "
         "t поделено на √6 из-за перекрытия.", "",
         f"Записей {res['n_records']}, в выборке {n} ({res['first']} … {res['last']}); ненейтральных взглядов {c['n']} (лонг {c['long']}, шорт {c['short']}).", "",
         "| правило | n | средняя за 24 ч, % | t (попр.) | p·2 |", "|---|---|---|---|---|"]
    names = {"A": "аналитик (нейтрально = кеш)", "R": "разворот (против прошлых 24 ч)", "M": "импульс (описание)", "S": "всегда шорт (описание)"}
    for k in "ARMS":
        s = res[k]
        L.append(f"| {names[k]} | {s.get('n')} | {s.get('mean_pct')} | {s.get('t_adj')} | {s.get('p1x2')} |")
    s = res["A_minus_R"]
    L.append(f"| аналитик − разворот | {s.get('n')} | {s.get('mean_pct')} | {s.get('t_adj')} | {s.get('p1x2')} |")
    L += ["", f"Половины (аналитик − разворот): {res['halves_A_minus_R_pct'][0]} % / {res['halves_A_minus_R_pct'][1]} %; аналитик: "
          f"{res['halves_A_pct'][0]} % / {res['halves_A_pct'][1]} %.", "",
          f"Попадания на ненейтральных взглядах: аналитик {c['hit_analyst']:.0%}, разворот {c['hit_reversal']:.0%}, импульс {c['hit_momentum']:.0%}, "
          f"всегда шорт {c['hit_short']:.0%}.", "", f"**Итог: {'прошло' if ok else 'не прошло'}** (нужно: аналитик > кеша и > разворота, p·2 < 0,05, обе половины).", ""]
    open(md, "w").write("\n".join(L))
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
