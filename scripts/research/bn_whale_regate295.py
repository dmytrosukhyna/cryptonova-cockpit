"""Backlog 295 (02.12.2026): re-gate check 270 (closer stop for Q1 only) with the day measures fixed in backlog 291.

270 tested a paired difference R(S) - R(16) on the Q1 copies of the second half with t over days of the EQUAL-WEIGHT day
mean (bn_whale_q1tail270.tday).  291 fixed for all future whale checks: the main measure is t over days of the DAY SUM;
the equal-weight day mean is reference only.  This script reruns 270 unchanged (same rows, same S chosen on the first
half) and adds to every paired result two measures, fixed before any result:
  t_sum  = t over days of the day sum of the paired differences (what a desk of equal-size copies gains per day);
  t_m10  = t over days of the equal-weight day mean, days with >= 10 copies only.
Verdict rule for each measure as in 270: mean > 0 and t >= 2.0.  A change of verdict is only noted; rules are not touched.
Usage: bn_whale_regate295.py DB OUT.json"""
import json, math, os, statistics as st, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_q1tail270 as Q

_orig = Q.tday


def _t(ds):
    if len(ds) < 3 or not st.pstdev(ds):
        return None
    return round(st.mean(ds) / (st.pstdev(ds) / math.sqrt(len(ds))), 2)


def tday3(diffs):
    o = _orig(diffs)
    by = defaultdict(list)
    for t, x in diffs:
        by[t // Q.D].append(x)
    o["t_sum"] = _t([sum(v) for v in by.values()])
    m10 = [st.mean(v) for v in by.values() if len(v) >= 10]
    o["t_m10"], o["days_m10"] = _t(m10), len(m10)
    m = o.get("mean") or 0
    o["verdict_eq"] = "pass" if m > 0 and (o.get("t_day") or 0) >= 2.0 else "no"
    o["verdict_sum"] = "pass" if m > 0 and (o["t_sum"] or 0) >= 2.0 else "no"
    o["verdict_m10"] = "pass" if m > 0 and (o["t_m10"] or 0) >= 2.0 else "no"
    return o


Q.tday = tday3

if __name__ == "__main__":
    Q.main()
    O = json.load(open(sys.argv[2]))
    t = O["test_h2_Q1"]
    print(f"::notice title=regate295 TEST::stop {O['choice_h1']['chosen']} n {t['n']} days {t['days']} mean {t['mean']} | "
          f"EQ t {t['t_day']} {t['verdict_eq']} | SUM t {t['t_sum']} {t['verdict_sum']} | M10 t {t['t_m10']} "
          f"({t['days_m10']} d) {t['verdict_m10']}")
    r = O["info_h2_REST"]
    print(f"::notice title=regate295 REST::mean {r['mean']} EQ {r['t_day']} SUM {r['t_sum']} M10 {r['t_m10']} ({r['days_m10']} d)")
    for s, v in O["info_all_stops_h2_Q1"].items():
        print(f"::notice title=regate295 Q1 stop {s}::mean {v['mean']} EQ {v['t_day']} SUM {v['t_sum']} M10 {v['t_m10']} ({v['days_m10']} d)")
