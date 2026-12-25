"""п. 426 / 427 бэклога — стол «Киты» (бумага): сделки по истории web/whales_top.json (git).

426: корзины gap_pct (наш вход хуже входа кита, %) ≤0 / 0–0.5 / 0.5–1 / >1; ворота (заданы в бэклоге до прогона):
     корзина ≥0.5 хуже ≤0 минимум на 30 % по среднему $ при n ≥ 20 в каждой.
427: «разворот» — копия, открытая ≤ 1 ч после закрытия копии того же кита по той же монете в обратную сторону;
     ворота: хуже прочих минимум на 30 % по среднему при n ≥ 15.
Данные: снимок whales_top.json раз в 6 ч из истории репозитория (desk.closed — последние 20), без бирж.
Запуск: python3 scripts/research/whale_gap426.py <папка_снимков>   (снимки: gh api …/contents/web/whales_top.json?ref=<sha>)
"""
import glob, json, random, statistics as st, sys


def load(folder):
    allc = {}
    for f in glob.glob(f"{folder}/*.json"):
        try:
            w = json.load(open(f))
        except Exception:
            continue
        for c in (w.get("desk") or {}).get("closed") or []:
            allc[(c.get("whale"), c.get("coin"), c.get("side"), c.get("opened_t"))] = c
    return list(allc.values())


def summ(S):
    if not S:
        return {"n": 0}
    p = [c["pnl"] for c in S]
    return {"n": len(S), "mean": round(st.mean(p), 2), "mean_pct": round(st.mean(c["pnl_pct"] for c in S), 2),
            "win": round(sum(x > 0 for x in p) / len(p) * 100), "sum": round(sum(p), 1)}


def perm(a, b, n=20000, seed=1):
    random.seed(seed)
    obs = st.mean(a) - st.mean(b); pool = a + b; k = 0
    for _ in range(n):
        random.shuffle(pool)
        k += st.mean(pool[:len(a)]) - st.mean(pool[len(a):]) >= obs
    return round(obs, 2), round(k / n, 3)


def main(folder):
    L = load(folder)
    G = [c for c in L if c.get("gap_pct") is not None]
    bk = lambda g: "≤0" if g <= 0 else "0–0.5" if g < 0.5 else "0.5–1" if g < 1 else ">1"  # noqa: E731
    out = {"n_all": len(L), "n_gap": len(G), "buckets": {}, "join": {}, "new": {}}
    for k in ["≤0", "0–0.5", "0.5–1", ">1"]:
        out["buckets"][k] = summ([c for c in G if bk(c["gap_pct"]) == k])
        out["join"][k] = summ([c for c in G if c.get("join") and bk(c["gap_pct"]) == k])
        out["new"][k] = summ([c for c in G if not c.get("join") and bk(c["gap_pct"]) == k])
    lo = [c["pnl"] for c in G if c["gap_pct"] <= 0]; hi = [c["pnl"] for c in G if c["gap_pct"] >= 0.5]
    out["ge05"] = summ([c for c in G if c["gap_pct"] >= 0.5])
    out["perm_lo_minus_hi"] = perm(lo, hi)
    m_lo, m_hi = st.mean(lo), st.mean(hi)
    out["gate426"] = len(lo) >= 20 and len(hi) >= 20 and m_hi < m_lo - 0.3 * abs(m_lo)
    rev, oth = [], []
    for c in L:
        r = any(x is not c and x["whale"] == c["whale"] and x["coin"] == c["coin"] and x["side"] != c["side"]
                and 0 <= c["opened_t"] - x["closed_t"] <= 3_600_000 for x in L)
        (rev if r else oth).append(c)
    out["rev"], out["other"] = summ(rev), summ(oth)
    out["gate427"] = len(rev) >= 15 and out["rev"]["mean"] < out["other"]["mean"] - 0.3 * abs(out["other"]["mean"])
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "snaps")
