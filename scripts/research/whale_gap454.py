#!/usr/bin/env python3
"""п. 454 — стол «Киты» (бумага): вредны ли копии с разрывом входа gap_pct <= -1.5 %?

Правила заданы ДО прогона (02.01.2027 03:20 Киев, исследователь):
  Данные: web/whales_live.json -> desk.closed (текущая версия, 300 последних) + все версии файла из git,
          взятые каждые 200-й коммит (история стола), объединение по ключу whale|coin|side|opened_t
          (берётся последняя запись с closed_t). gap_pct: + хуже цены кита, − лучше (кит в минусе).
  Корзины gap: <=-1.5 | (-1.5,-0.5] | (-0.5,+0.5) | >=+0.5 | нет.
  Правило R: не копировать при gap_pct <= -1.5 (сейчас предел JOIN_BETTER 3 %). Чувствительность (не ворота): -1.0.
  Метрика: $ pnl стола (маржа фиксирована), сумма и на сделку, win %.
  Ворота (все): 1) R лучше базы в ОБЕИХ половинах (по медиане opened_t) — т.е. сумма вырезанных < 0 в каждой;
               2) режет <= 30 % сделок; 3) плацебо: средняя вырезанных ниже, чем у 95 % случайных наборов того же
               размера (10 000 перестановок), p <= 0.05; 4) вырезанных >= 20.
  Вариантов: 2 (порог -1.5 — ворота, -1.0 — справка). Итог — только бумага.
"""
import json, subprocess, random, statistics as st, sys

PATH = "web/whales_live.json"

def load(blob):
    try:
        return json.loads(blob).get("desk", {}).get("closed", []) or []
    except Exception:
        return []

def main():
    rows = {}
    shas = subprocess.run(["git", "log", "--format=%H", "--", PATH], capture_output=True, text=True).stdout.split()
    pick = shas[::200]
    blobs = [open(PATH).read()]
    for s in pick:
        r = subprocess.run(["git", "show", f"{s}:{PATH}"], capture_output=True, text=True)
        if r.returncode == 0:
            blobs.append(r.stdout)
    for b in blobs:
        for c in load(b):
            if c.get("closed_t") is None or c.get("pnl") is None:
                continue
            k = f"{c.get('whale')}|{c.get('coin')}|{c.get('side')}|{c.get('opened_t')}"
            rows.setdefault(k, c)
    T = sorted(rows.values(), key=lambda c: c["opened_t"])
    n = len(T)
    print(f"версий файла {len(blobs)}, сделок {n}, с {T[0]['opened_t']} по {T[-1]['opened_t']}")
    def bucket(g):
        if g is None: return "нет"
        if g <= -1.5: return "<=-1.5"
        if g <= -0.5: return "(-1.5,-0.5]"
        if g < 0.5: return "(-0.5,0.5)"
        return ">=0.5"
    out = {"n": n, "buckets": {}}
    for b in ["<=-1.5", "(-1.5,-0.5]", "(-0.5,0.5)", ">=0.5", "нет"]:
        xs = [c for c in T if bucket(c.get("gap_pct")) == b]
        if xs:
            p = [c["pnl"] for c in xs]
            out["buckets"][b] = {"n": len(xs), "sum": round(sum(p), 2), "avg": round(st.mean(p), 2),
                                 "win": round(100 * sum(x > 0 for x in p) / len(p), 1)}
            print(b, out["buckets"][b])
    med = T[n // 2]["opened_t"]
    halves = [[c for c in T if c["opened_t"] < med], [c for c in T if c["opened_t"] >= med]]
    random.seed(454)
    allp = [c["pnl"] for c in T]
    for thr in (-1.5, -1.0):
        cut = [c for c in T if c.get("gap_pct") is not None and c["gap_pct"] <= thr]
        cp = [c["pnl"] for c in cut]
        hs = [round(sum(c["pnl"] for c in h if c.get("gap_pct") is not None and c["gap_pct"] <= thr), 2) for h in halves]
        share = len(cut) / n
        if cp:
            m = st.mean(cp); k = len(cp)
            lower = sum(st.mean(random.sample(allp, k)) <= m for _ in range(10000)) / 10000
        else:
            m = None; lower = None
        g = {"cut_n": len(cut), "cut_share": round(share, 3), "cut_sum": round(sum(cp), 2),
             "cut_avg": round(m, 2) if m is not None else None, "halves_cut_sum": hs, "placebo_p": lower,
             "base_sum": round(sum(allp), 2), "rule_sum": round(sum(allp) - sum(cp), 2)}
        g["pass"] = bool(cp) and all(h < 0 for h in hs) and share <= 0.30 and lower is not None and lower <= 0.05 and len(cut) >= 20
        out[f"thr{thr}"] = g
        print("порог", thr, g)
    json.dump(out, open("docs/research/whale_gap454.json", "w"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
