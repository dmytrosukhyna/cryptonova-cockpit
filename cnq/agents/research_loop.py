"""Recursive self-improvement loop (owner 06.12.2026 10:06: «Используй метод рекурсивного самосовершенствования»). Research and PAPER
only — nothing here touches an account; real money only after the owner's «да» on a «предложение владельцу».

  1. post-mortem (daily 06:30 Kyiv, scripts/research/postmortem.py): the big moves of the last 24 h, the real trades and stops →
     what the system did, what it should have done, which detector saw it first → ≤ 3 hypotheses per miss with PRE-REGISTERED rules
     (a template from TEMPLATES with its parameters) → the ledger, source «postmortem»;
  2. the ledger (data/research/ledger.jsonl → web/research_ledger.json): every test ever run (back-filled from docs/research/backlog.md
     items 1–368 as far as their «Итог» text parses), with source / family / n / avg R / t / verdict / date; the pass threshold is
     Benjamini–Hochberg over ALL tests of the family (not a per-item ×4); every test reports three windows: the 2 years, the last
     12 months, and a HOLDOUT of the last 90 days the author never sees (generate() only gets the data before it);
  3. promotion: pass → a paper desk (state «paper»); paper ≥ 30 trades, PF ≥ 1.2 and live avg R within 1 σ of the backtest →
     a «предложение владельцу» block; live avg R below the backtest − 2 σ → auto-kill with a note;
  4. meta (weekly, Sunday): pass rate and live result per SOURCE and family → next week's test budget by Thompson sampling over the
     sources (Beta(passes + 1, fails + 1)); the post-mortem template weights from which past hypotheses survived →
     docs/research/meta_weekly.md;
  5. the report line «петля: N гипотез, прошло K, на бумаге M, предложено P» + the best candidate."""
from __future__ import annotations

import json
import math
import os
import random
import re
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
LEDGER = os.path.join(ROOT, "data", "research", "ledger.jsonl")
WEB = os.path.join(ROOT, "web", "research_ledger.json")
ALPHA = 0.05
HOLDOUT_DAYS = 90

# pre-registered hypothesis templates: everything is computable from price / volume history (lab.npz) so it can be tested; a
# hypothesis = {template, params}; the rules below never change after a hypothesis is written
TEMPLATES = {
    "move_follow": "после хода BTC {dir} ≥ {pct}% за {win}ч — сделка {side} по {coin} на следующем часе, стоп 1,5 ATR(1ч), выход A, ≤ {hold}ч",
    "move_fade": "после хода BTC {dir} ≥ {pct}% за {win}ч — сделка против хода ({side}) по {coin}, стоп 1,5 ATR(1ч), выход A, ≤ {hold}ч",
    "breakdown_follow": "часовое закрытие {coin} ниже минимума {days} дней — шорт, стоп над свечой + 0,3 ATR, выход A, ≤ {hold}ч",
    # 06.12 20:50 (owner, «толпа»): crowd positioning — tested by scripts/research/crowd_test.py on the crowd history (Binance ≤ 30 days
    # + the server's own 5-minute log), re-tested weekly as the log fills
    "crowd_extreme": "доля лонгов толпы {coin} (Binance, все счета) в верхних {pct}% своих 30 дней — шорт; в нижних {pct}% — лонг; вход на следующем часе, стоп 1,5 ATR(1ч), выход A, ≤ {hold}ч",
    "crowd_surge": "доля лонгов толпы {coin} +{x} п.п. за 4ч, а цена за 4ч упала — шорт (по цене, против толпы); −{x} п.п. при росте цены — лонг; стоп 1,5 ATR(1ч), выход A, ≤ {hold}ч",
    "crowd_div": "толпа и крупные ({coin}: доли лонгов всех счетов и позиций топ-трейдеров) за 4ч в разные стороны на ≥ {y} п.п. — сделка в сторону крупных, стоп 1,5 ATR(1ч), выход A, ≤ {hold}ч",
    "volume_spike": "15м объём {coin} ≥ {mult}× медианы 96 свечей и свеча {dir} 2% — сделка {side}, стоп за свечой ± 0,2 ATR, выход A, ≤ 24ч",
}
FAMILY_OF = {"move_follow": "momentum", "move_fade": "reversal", "breakdown_follow": "breakdown", "volume_spike": "volume",
             "crowd_extreme": "crowd", "crowd_surge": "crowd", "crowd_div": "crowd"}


# ── the ledger ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def load(path: str | None = None) -> list:
    out = []
    try:
        with open(path or LEDGER, encoding="utf-8") as f:
            for ln in f:
                if ln.strip():
                    try:
                        out.append(json.loads(ln))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def append(recs: list, path: str | None = None) -> None:
    p = path or LEDGER
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def latest(L: list) -> dict:
    """id → the latest record of each hypothesis (the ledger is append-only: a status change is a new line)"""
    out = {}
    for r in L:
        out[r["id"]] = {**out.get(r["id"], {}), **r}
    return out


def p_from_t(t: float | None) -> float | None:
    """two-sided p from a t statistic (normal approximation, enough for a guard)"""
    if t is None:
        return None
    return math.erfc(abs(float(t)) / math.sqrt(2))


def rule_key(h: dict) -> str:
    """the same pre-registered rule → one key (a rule seen in two misses is ONE hypothesis, not two tests)"""
    return json.dumps([h.get("template"), h.get("params") or {}], sort_keys=True, ensure_ascii=False)


def mark_dups(rows: list) -> list:
    """updates that mark every later copy of an already-registered rule «дубль» (kept in the ledger, out of the BH family)"""
    first, out = {}, []
    for r in sorted((r for r in rows if r.get("template")), key=lambda r: (r.get("date") or "", r["id"])):
        k = rule_key(r)
        if k not in first:
            first[k] = r["id"]
        elif r.get("verdict") != "дубль":
            out.append({"id": r["id"], "verdict": "дубль", "dup_of": first[k]})
    return out


def bh_pass(rows: list, alpha: float = ALPHA) -> set:
    """Benjamini–Hochberg over every TESTED row of each family (rows with t) → the ids that pass the family's threshold; a positive
    effect is required too (avg R > 0)"""
    by = {}
    for r in rows:
        if r.get("t") is not None and r.get("verdict") != "дубль":
            by.setdefault(r.get("family") or "other", []).append(r)
    ok = set()
    for fam, xs in by.items():
        m = len(xs)
        ps = sorted(((p_from_t(x["t"]), x) for x in xs), key=lambda z: z[0])
        k_max = 0
        for k, (p, _x) in enumerate(ps, 1):
            if p <= alpha * k / m:
                k_max = k
        for p, x in ps[:k_max]:
            if (x.get("avg_r") or 0) > 0:
                ok.add(x["id"])
    return ok


def verdict(h: dict, passed: set) -> str:
    """pass needs: BH over the family (on the 2-year window), avg R > 0 in the last 12 months AND in the unseen 90-day holdout"""
    if h.get("t") is None:
        return h.get("verdict") or "не проверено"
    w = h.get("windows") or {}
    if h["id"] in passed and (w.get("12m", {}).get("avg_r") or -1) > 0 and (w.get("holdout", {}).get("avg_r") or -1) > 0:
        return "прошла"
    return "не прошла"


# ── back-fill from the research queue ───────────────────────────────────────────────────────────────────────────────────────
FAM_WORDS = [("whale", r"кит|whale|копи|трейдер|лид"), ("dca", r"\bdca\b|дка|страховоч"), ("levels", r"уров|level|гершик|квазимодо"),
             ("news", r"новост|news|шок|взлом|hack|регулят"), ("ta", r"rsi|macd|ema|паттерн|фигур|треуг|индикатор"),
             ("macro", r"фрс|cpi|nfp|fomc|макро"), ("factors", r"фандинг|funding|страх|f&g|oi\b|открыт"), ("momentum", r"пробой|импульс|скорост")]


def family_of(text: str) -> str:
    t = (text or "").lower()
    for fam, rx in FAM_WORDS:
        if re.search(rx, t):
            return fam
    return "other"


def source_of(text: str) -> str:
    t = text or ""
    if re.search(r"Просьба Дмитрия|владел|owner", t):
        return "owner"
    if re.search(r"Разведка", t):
        return "scout"
    if re.search(r"Итог п\.|Контроль к п\.|из п\.", t):
        return "followup"
    return "researcher"


def _num(rx, s):
    m = re.search(rx, s or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ".").replace("−", "-").replace("−", "-"))
    except ValueError:
        return None


def backfill(md: str) -> list:
    """docs/research/backlog.md table rows «| # | Идея | Статус | Итог |» → ledger rows (what parses; the rest «без чисел»)"""
    out = []
    for ln in md.splitlines():
        m = re.match(r"^\|\s*(\d+)\s*\|(.*?)\|(.*?)\|(.*)\|\s*$", ln)
        if not m:
            continue
        num, idea, status, res = m.group(1), m.group(2), m.group(3).strip(), m.group(4)
        txt = idea + " " + res
        n = _num(r"\bn\s*[=:]?\s*(\d[\d\s]*)", res.replace(" ", "").replace(" ", " "))
        avg = _num(r"([−\-+]?\d+[.,]\d+)\s*R\b", res)
        t = _num(r"\bt\s*[=:]?\s*([−\-+]?\d+[.,]?\d*)", res)
        st = status.lower()
        v = ("прошла" if re.search(r"прош[её]л|прошла|pass", st + res.lower()) and not re.search(r"не прош", st + res.lower())
             else "не прошла" if re.search(r"не прош|нет|минус|отклон|fail", st + res.lower()) else ("ждёт" if "жд" in st else "без чисел"))
        out.append({"id": f"bl{num}", "item": int(num), "source": source_of(idea), "family": family_of(txt), "title": re.sub(r"\*\*", "", idea).strip()[:200],
                    "n": int(n) if n else None, "avg_r": avg, "t": t, "verdict": v, "date": None, "kind": "backfill"})
    return out


# ── promotion ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def promotion(h: dict, live: list) -> tuple[str, str]:
    """a passed hypothesis on paper: live = its paper trades' R → (state, note): «paper», «предложение», «снята»"""
    n = len(live)
    if n < 2:
        return "paper", f"на бумаге {n} сделок"
    m = sum(live) / n
    sd = (sum((x - m) ** 2 for x in live) / (n - 1)) ** 0.5
    g, l_ = sum(x for x in live if x > 0), -sum(x for x in live if x < 0)
    pf = g / l_ if l_ else 99.0
    bt = float(h.get("avg_r") or 0)
    se = sd / math.sqrt(n) if sd else 0.0
    if se and m < bt - 2 * se:
        return "снята", f"бумага {n} сделок, {m:+.2f}R — хуже истории ({bt:+.2f}R) больше чем на 2σ: автоматически снята"
    if n >= 30 and pf >= 1.2 and (not se or abs(m - bt) <= se):
        return "предложение", f"бумага {n} сделок, PF {pf:.2f}, {m:+.2f}R (история {bt:+.2f}R) — предложение владельцу"
    return "paper", f"бумага {n} сделок, PF {pf:.2f}, {m:+.2f}R"


# ── meta: Thompson budget over the sources ──────────────────────────────────────────────────────────────────────────────────
def meta(rows: list, budget: int = 40, seed: int | None = None) -> dict:
    rnd = random.Random(seed)
    by = {}
    for r in rows:
        if r.get("verdict") in ("прошла", "не прошла"):
            s = by.setdefault(r.get("source") or "other", {"pass": 0, "fail": 0})
            s["pass" if r["verdict"] == "прошла" else "fail"] += 1
    if not by:
        return {"by_source": {}, "budget": {}}
    draws = {s: 0 for s in by}
    for _ in range(budget):
        best = max(by, key=lambda s: rnd.betavariate(by[s]["pass"] + 1, by[s]["fail"] + 1))
        draws[best] += 1
    return {"by_source": {s: {**v, "rate": round(v["pass"] / max(1, v["pass"] + v["fail"]), 3)} for s, v in by.items()}, "budget": draws}


def template_weights(rows: list) -> dict:
    """the post-mortem's template weights: (passes + 1) / (tests + 2) per template — the generator samples by these"""
    w = {}
    for k in TEMPLATES:
        xs = [r for r in rows if r.get("template") == k and r.get("verdict") in ("прошла", "не прошла")]
        w[k] = round((sum(1 for r in xs if r["verdict"] == "прошла") + 1) / (len(xs) + 2), 3)
    return w


def report_line(rows: list) -> str:
    """the loop's OWN hypotheses (pre-registered templates); the back-filled history is counted apart"""
    allL = list(latest(rows).values())
    L = [r for r in allL if r.get("template") and r.get("verdict") != "дубль"]
    hist = sum(1 for r in allL if r.get("kind") == "backfill")
    n = len(L)
    k = sum(1 for r in L if r.get("verdict") == "прошла")
    m = sum(1 for r in L if r.get("state") == "paper")
    p = sum(1 for r in L if r.get("state") == "предложение")
    best = max((r for r in L if r.get("verdict") == "прошла" and r.get("avg_r") is not None), key=lambda r: r["avg_r"], default=None)
    near = None
    if not best:                                   # nobody passed: the closest candidate by t, with what stopped it
        near = max((r for r in L if r.get("t") is not None and r.get("verdict") == "не прошла" and (r.get("avg_r") or 0) > 0),
                   key=lambda r: r["t"], default=None)
    if best:
        tail = f"; лучшая — {best.get('title')} ({best['avg_r']:+.2f}R" + (f", бумага {best['paper_n']} сделок {best['paper_avg_r']:+.2f}R"
                                                                              if best.get("paper_n") else "") + ")"
    elif near:
        ho = ((near.get("windows") or {}).get("holdout") or {}).get("avg_r")
        tail = (f"; ближе всех — {near.get('title')} (2 года {near['avg_r']:+.2f}R, t {near['t']}"
                + (f", отложенные 90 дней {ho:+.2f}R" if ho is not None else "") + ")")
    else:
        tail = "; лучшей пока нет"
    return f"петля: {n} гипотез, прошло {k}, на бумаге {m}, предложено {p}" + tail + f" (в журнале ещё {hist} пунктов истории)"


def publish(rows: list, path: str | None = None) -> dict:
    L = list(latest(rows).values())
    doc = {"asof": int(time.time() * 1000), "line_ru": report_line(rows), "n": len(L), "rows": sorted(L, key=lambda r: str(r.get("id")))[-2000:],
           "template_weights": template_weights(L), "meta": meta(L, seed=0)}
    with open(path or WEB, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    return doc
