"""After the weekly factor scorecard: config/factor_weights.json (the verdicts) and the weights / statuses / evidence of the matching
criteria in config/criteria.json (the board and «Ситуация сейчас» use them). The log of changes is kept in factor_weights «log».
Usage: factor_update.py OUT.json"""
import json, sys, time


def main(path):
    R = json.load(open(path, encoding="utf-8"))
    try:
        fw = json.load(open("config/factor_weights.json", encoding="utf-8"))
    except (OSError, ValueError):
        fw = {"about": "Weekly factor scorecard (scripts/research/factor_scorecard.py): OOS information coefficient per factor, its status and weight.", "log": []}
    day = time.strftime("%Y-%m-%d", time.gmtime(R["asof"] / 1000))
    old = fw.get("verdict") or {}
    fw["verdict"], fw["day"] = R["verdict"], day
    fw["log"] = (fw.get("log") or []) + [{"day": day, "changes": {k: [((old.get(k) or {}).get("weight")), v["weight"]] for k, v in R["verdict"].items()
                                                                  if (old.get(k) or {}).get("weight") != v["weight"]}}]
    fw["log"] = fw["log"][-60:]
    json.dump(fw, open("config/factor_weights.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    cr = json.load(open("config/criteria.json", encoding="utf-8"))
    by = {c["id"]: c for c in cr["criteria"]}
    st_map = {"works": "works", "unclear": "unclear", "dead": "dead"}
    for name, v in R["verdict"].items():
        c = by.get(v.get("criteria_id") or "")
        if not c:
            continue
        c["status"] = st_map.get(v["status"], c["status"])
        c["weight"] = v["weight"]
        c["evidence"] = {**(c.get("evidence") or {}), "scorecard": f"{day}: {v['best']} OOS IC {v['oos_ic']} (t {v['oos_t']}), 6м {v['ic_6m']}, 3м {v['ic_3m']}",
                         "by_regime": v["by_regime"]}
    json.dump(cr, open("config/criteria.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: [v["status"], v["weight"]] for k, v in R["verdict"].items()}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
