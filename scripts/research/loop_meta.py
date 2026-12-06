"""The loop's ledger upkeep (cnq/agents/research_loop). «backfill»: docs/research/backlog.md items → the ledger once (kind «backfill»,
the numbers that parse). «meta» (weekly, Sunday): pass rate and live paper result per SOURCE and family, next week's test budget by
Thompson sampling over the sources, the post-mortem template weights → docs/research/meta_weekly.md. «inbox»: the report line + the
newest post-mortem hypotheses → docs/inbox/<Kyiv date>.md. Usage: loop_meta.py backfill|meta|inbox"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cnq.agents import research_loop as RL  # noqa: E402

KYIV = dt.timezone(dt.timedelta(hours=2))


def backfill():
    have = {r["id"] for r in RL.load()}
    rows = [r for r in RL.backfill(open("docs/research/backlog.md", encoding="utf-8").read()) if r["id"] not in have]
    RL.append(rows)
    print(f"::notice title=ledger backfill::{len(rows)} items added; {RL.publish(RL.load())['line_ru']}")


def meta():
    rows = list(RL.latest(RL.load()).values())
    m = RL.meta(rows, budget=40)
    w = RL.template_weights(rows)
    fam = {}
    for r in rows:
        if r.get("verdict") in ("прошла", "не прошла"):
            f = fam.setdefault(r.get("family") or "other", [0, 0])
            f[0 if r["verdict"] == "прошла" else 1] += 1
    day = dt.datetime.now(KYIV).strftime("%Y-%m-%d")
    md = [f"# Мета-неделя {day}: чему петля научилась о том, как искать", "",
          f"{RL.report_line(rows)}.", "",
          "## Источники идей: доля прошедших и бюджет на следующую неделю (Томпсон, 40 проверок)", "",
          "| Источник | Прошло | Не прошло | Доля | Проверок на неделю |", "|---|---|---|---|---|"]
    for s, v in sorted(m["by_source"].items(), key=lambda kv: -kv[1]["rate"]):
        md.append(f"| {s} | {v['pass']} | {v['fail']} | {v['rate']:.1%} | {m['budget'].get(s, 0)} |")
    md += ["", "## Семейства", "", "| Семейство | Прошло | Не прошло |", "|---|---|---|"]
    for f, (p, q) in sorted(fam.items(), key=lambda kv: -kv[1][0]):
        md.append(f"| {f} | {p} | {q} |")
    md += ["", "## Шаблоны разбора промахов (веса = (прошло + 1) / (проверено + 2))", ""] + [f"- {k}: {v}" for k, v in w.items()] + \
          ["", "Порог прохода — Бенджамини–Хохберг по всем проверкам семейства (не ×4 на пункт); обязательны окна 2 года, 12 месяцев и отложенные 90 дней."]
    with open("docs/research/meta_weekly.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    RL.publish(RL.load())
    print("::notice title=meta weekly::" + json.dumps(m, ensure_ascii=False)[:900])


def inbox():
    rows = RL.load()
    cur = RL.latest(rows)
    day = dt.datetime.now(KYIV).strftime("%Y-%m-%d")
    new = [r for r in cur.values() if r.get("source") == "postmortem" and r.get("date") == day]
    txt = [RL.report_line(rows) + "."] + [f"- {r['title']} — {r.get('verdict')}" + (f" (2 года n {r['n']}, {r['avg_r']:+.2f}R, t {r['t']})" if r.get("t") is not None else "")
                                         for r in new[:9]]
    p = f"docs/inbox/{day}.md"
    with open(p, "a", encoding="utf-8") as f:
        f.write(f"\n## {dt.datetime.now(KYIV):%H:%M} Киев · петля исследований · обычно\n\n" + "\n".join(txt) + "\n")
    print(p)


if __name__ == "__main__":
    {"backfill": backfill, "meta": meta, "inbox": inbox}[sys.argv[1]]()
