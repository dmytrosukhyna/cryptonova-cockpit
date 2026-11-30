"""Item 322 (30.11): fast exits from A recomputed over copies whose entry was inside the join window −3…+1 % of the trader's entry.
Pre-registered: a fast exit «would not have happened» if the window-only desk loss at the exit is above −10 % of the share AND the
real-account trigger (if it was the trigger) did not fire; ≥ 2 such exits and «hold» better in both → propose to Dmytro; 0–1 → a one-off
trace of the 28.11 first-sight bug (fixed 33d3909), change nothing. Reads web/whales_live.json, web/whales_top.json, data/whale_trades.
Read-only."""
import json, collections as C, datetime as D, glob, sys
LOCK_LOSS, LOCK_N = 0.10, 7
w = json.load(open("web/whales_live.json"))["desk"]
top = json.load(open("web/whales_top.json"))
moves = top["rotation"]["moves"]
fmt = lambda t: D.datetime.fromtimestamp(t / 1000, D.UTC).strftime("%d.%m %H:%M")
inwin = lambda c: c.get("gap_pct") is None or -3.0 <= c["gap_pct"] <= 1.0
ev = C.defaultdict(list)                                  # (whale, close minute) -> copies closed by the fast-exit rule
for c in w["closed"]:
    if "быстрый выход" in (c.get("why") or ""):
        ev[(c["whale"], c["closed_t"] // 3_600_000)].append(c)
fast_moves = [m for m in moves if m["to"] == "B" and "быстрый выход" in m["why_ru"]]
print("fast-exit closures on the desk:", len(ev), "| fast-exit moves in rotation log (from 15.11):", len(fast_moves))
changed = []
for (a, _), cs in sorted(ev.items(), key=lambda kv: kv[1][0]["closed_t"]):
    t = cs[0]["closed_t"]
    m = min((m for m in fast_moves if m["addr"] == a and abs(m["t"] - t) < 3 * 3_600_000), key=lambda m: abs(m["t"] - t), default=None)
    trig = (m or {}).get("why_ru", "нет в журнале (до 15.11)")
    joined = max([mm["t"] for mm in moves if mm["addr"] == a and mm["to"] == "A" and mm["t"] < t] or [0])
    since = joined or min(c["opened_t"] for c in cs)
    mine = [c for c in w["closed"] if c["whale"] == a and c["closed_t"] >= since and c["closed_t"] <= t + 60_000]
    tot = sum(c["pnl"] for c in mine); win = sum(c["pnl"] for c in mine if inwin(c))
    share = None
    import re
    s = re.search(r"доли \$([\d  ]+)", trig)
    share = float(s.group(1).replace(" ", "").replace(" ", "")) if s else None
    desk_trig = "на столе" in trig
    still = (not desk_trig and abs(win - tot) < 0.01) or (not desk_trig and m is not None) or (share is not None and win <= -LOCK_LOSS * share)
    print(f"{fmt(t)} {cs[0]['whale'][:22]:22} trigger={'desk' if desk_trig else ('real' if m else 'unknown')} share={share} loss all={tot:.1f} window-only={win:.1f}"
          f" out-of-window copies={sum(not inwin(c) for c in mine)} -> exit {'stays' if still else 'WOULD NOT HAPPEN'}")
    if not still:
        changed.append((a, t, [c for c in cs if inwin(c)]))
print("exits that change:", len(changed))
for a, t, cs in changed:                                 # what the in-window copies did after the (non-)exit, from his daily snapshots
    for f in sorted(glob.glob("data/whale_trades/*.jsonl")):
        for ln in open(f):
            r = json.loads(ln)
            if r.get("trader") == a and r.get("asof", 0) > t:
                for c in cs:
                    if r["coin"] == c["coin"] and r["side"] == c["side"]:
                        px = r["entry"] * (1 + (r["upnl"] / r["notional"]) * (1 if r["side"] == "LONG" else -1)) if r.get("notional") else None
                        mv = (px / c["exit"] - 1) * (1 if c["side"] == "LONG" else -1) * 100 if px else None
                        print(f"  {fmt(r['asof'])} {c['coin']} {c['side']} still open at trader; our cut {c['exit']} -> ~{px:.4g} ({mv:+.2f}% vs cut,"
                              f" ≈${mv / 100 * c['notional']:+.1f} on desk notional {c['notional']:.0f})")
