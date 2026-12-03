"""After a TA-lab batch (scripts/research/ta_lab.py): the catalog statuses (config/ta_catalog.json) are updated from the batch, and
web/research_ta.json gets the owner-report block «что проверили / что работает / что умерло» (the day and the last 7 days, from
web/research_ta_history.json), the wild batch's survivors with their lineage (the paper queue) and the archived losers with a reason.
Usage: ta_update.py OUT.json"""
import datetime as dt
import json, sys

RU = {"works": "работает", "works-in-regime": "работает в режиме", "fails": "умер", "tested": "неясно", "untested": "не проверен"}


def main(res_path):
    R = json.load(open(res_path, encoding="utf-8"))
    cat = json.load(open("config/ta_catalog.json", encoding="utf-8"))
    day = dt.datetime.utcfromtimestamp(R["asof"] / 1000).strftime("%Y-%m-%d")
    by = {m["id"]: m for m in cat["methods"]}
    rows = []
    for mid, s in R["status"].items():
        m = by.get(mid)
        if not m:
            continue
        m["status"] = s["status"]
        m["result"] = {"day": day, "best": s.get("best"), "best_t": s.get("best_t"), "best_meanR": s.get("best_meanR"),
                       "wf_oos": s.get("wf_oos"), "regime_pass": s.get("regime_pass"), "regime_best": s.get("regime_best")}
        rows.append({"id": mid, "name": m["name"], "status": s["status"], "status_ru": RU[s["status"]], "best": s.get("best"),
                     "t": s.get("best_t"), "R": s.get("best_meanR"), "wf_R": (s.get("wf_oos") or {}).get("meanR"), "regime_pass": s.get("regime_pass")})
    json.dump(cat, open("config/ta_catalog.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    w = R.get("wild") or {}
    surv = [{"spec": x["spec"], "lineage": x["spec"]["id"], "n": x.get("n"), "R": x.get("meanR"), "t": x.get("t"), "m6": x.get("m6"), "m3": x.get("m3")}
            for x in w.get("survivors") or []]
    sid = {x["lineage"] for x in surv}
    dead = [{"lineage": x["spec"]["id"], "why": "мало сделок" if (x.get("n") or 0) < 20 else f"t {x.get('t')} < {w.get('t')}"
             if (x.get("t") or 0) < (w.get("t") or 9) else "последние 6/3 месяца в минусе"} for x in w.get("results") or [] if x["spec"]["id"] not in sid]
    try:
        hist = json.load(open("web/research_ta_history.json", encoding="utf-8"))
    except (OSError, ValueError):
        hist = []
    hist = [h for h in hist if h.get("day") != day] + [{"day": day, "methods": rows, "wild_seed": w.get("seed"), "wild_n": len(w.get("specs") or []),
                                                        "survivors": [x["lineage"] for x in surv]}]
    hist = hist[-60:]
    week = [h for h in hist if h["day"] >= (dt.date.fromisoformat(day) - dt.timedelta(days=6)).isoformat()]
    def summ(hs):
        last = {}
        for h in hs:
            for r in h["methods"]:
                last[r["id"]] = r
        return {"checked": sorted(last), "works": [r["name"] for r in last.values() if r["status"] in ("works", "works-in-regime")],
                "died": [r["name"] for r in last.values() if r["status"] == "fails"],
                "wild_checked": sum(h.get("wild_n") or 0 for h in hs), "wild_survivors": sum(len(h.get("survivors") or []) for h in hs)}
    doc = {"asof": R["asof"], "day": day, "data_to": R.get("data_to"), "variants": R.get("variants"), "bonferroni_t": R.get("bonferroni_t"),
           "methods": rows, "today": summ([hist[-1]]), "week": summ(week), "paper_queue": surv, "archived": dead[:200],
           "replay_btc": R.get("today"),
           "note_ru": "Исследование ТА (только бумага): каждый метод проверен на 2 годах с честными издержками, walk-forward 6→3 мес, "
                      "поправка на множественные проверки; «работает в режиме» — только в одном из режимов BTC (рост / падение / боковик / "
                      "высокая волатильность). Выжившие дикие комбинации — в очередь на бумажный стол с родословной."}
    json.dump(doc, open("web/research_ta.json", "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(hist, open("web/research_ta_history.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(json.dumps(doc["today"], ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
