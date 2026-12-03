"""Backlog 348 (03.12.2026 09:30 Athens): when a followed trader HIDES his positions (or leaves the list blind), is closing
our copy at once (today's close_unfollowed rule) better than holding it blind to the −16 % stop or a time cap?
Research only; real rules and the desk are not touched.

Real «hid positions» moments are too rare and unrecorded in book T, so the hide is simulated (pre-registered before any
result was seen):
 Book T (Binance lead traders, ws_trips + data/whale_trades, known leverage, closed >= 10 min ago), only copies where the
   trader passes the bar AT the moment of entry (pit(), as backlog 334/341/346), trader trip >= 1 h.
 Copy: in at the first 5m bar >= open + 2 min (bar open), stop −16 % from our entry. Hide moment th = t_in + u * (t_out − t_in),
   u in [0.1, 0.9] from a fixed hash of the trip id (the trader still holds at th); copies stopped before th are dropped.
 At th: «close now» = 0 from the price at th (the round-trip cost 0.20 % is paid either way). «Hold blind» = return from the
   price at th to the −16 % stop or th + 24 h (variant H24) / th + 72 h (variant H72), whichever first; candles must cover
   th + 72 h for both. Information only: «oracle» = hold to the trader's real exit (+2 min) or the stop — what his exit
   signal was worth.
 Unit = cluster trader x coin x day (mean of its copies). PASS for a variant = mean > 0 in BOTH halves (median th, each half
   >= 15 clusters) AND t >= 2.24 on all (2 variants, Bonferroni) AND mean > 0 without the trader with the most clusters.
   Only then is «hold a hidden trader's copy blind to stop / time cap» proposed (owner decision: it touches real exits).
 Info: each side; real desk «скрыл позиции» closes found in the state files (ws_kv).
Usage: bn_whale_hide348.py DB OUT.json"""
import glob, hashlib, json, math, os, sqlite3, sys, time
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bn_whale_liq271 as L
from bn_whale_disp334 import pit, DAY
from bn_whale_stop337 import stop_px

H = 3_600_000
CAPS = {"H24": 24 * H, "H72": 72 * H}


def u_of(key):
    return 0.1 + 0.8 * (int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF)


def walk(S, side, i, j, stop):
    """from bar i (exit at bar j open) unless the stop is hit first -> exit price, hit?"""
    s = 1 if side == "LONG" else -1
    for q in range(i, j):
        o, h, l, c = S["k"][S["t"][q]]
        if (s > 0 and l <= stop) or (s < 0 and h >= stop):
            px = o if q > i and ((s > 0 and o < stop) or (s < 0 and o > stop)) else stop
            return px, True
    return S["k"][S["t"][j]][0], False


def tstat(xs):
    n = len(xs)
    if n < 3:
        return {"n": n}
    m = sum(xs) / n
    v = sum((x - m) ** 2 for x in xs) / (n - 1)
    return {"n": n, "mean": round(m, 3), "t": round(m / math.sqrt(v / n), 2) if v else None,
            "pos": round(sum(x > 0 for x in xs) / n, 3)}


def clusters(rows, key):
    g = defaultdict(list)
    for r in rows:
        g[(r["tr"], r["coin"], r["day"])].append(r)
    return [{"tr": k[0], "t": min(x["th"] for x in v), "x": sum(x[key] for x in v) / len(v)} for k, v in g.items()]


def test(rows, key):
    cl = sorted(clusters(rows, key), key=lambda c: c["t"])
    if len(cl) < 20:
        return {"n": len(cl)}
    mid = cl[len(cl) // 2]["t"]
    top = Counter(c["tr"] for c in cl).most_common(1)[0]
    O = {"all": tstat([c["x"] for c in cl]), "h1": tstat([c["x"] for c in cl if c["t"] < mid]),
         "h2": tstat([c["x"] for c in cl if c["t"] >= mid]),
         "drop_top": {"trader": top[0], "clusters": top[1], **tstat([c["x"] for c in cl if c["tr"] != top[0]])},
         "mid": time.strftime("%Y-%m-%d", time.gmtime(mid / 1000))}
    O["pass"] = bool(O["h1"].get("n", 0) >= 15 and O["h2"].get("n", 0) >= 15 and O["h1"]["mean"] > 0
                     and O["h2"]["mean"] > 0 and (O["all"].get("t") or 0) >= 2.24 and (O["drop_top"].get("mean") or 0) > 0)
    return O


def real_cases():
    out = []
    for db in ("data/agents.sqlite", "data/whales_ext.sqlite", "data/cnq.sqlite"):
        try:
            c = sqlite3.connect(db)
            for k, v in c.execute("SELECT k, v FROM ws_kv"):
                if isinstance(v, str) and "скрыл позиции" in v:
                    try:
                        d = json.loads(v)
                    except Exception:  # noqa: BLE001
                        continue
                    stack = [d]
                    while stack:
                        x = stack.pop()
                        if isinstance(x, dict):
                            if "скрыл" in str(x.get("exit_kind") or x.get("why") or "") and x.get("net_usd") is not None:
                                out.append({"db": db, "k": k, "sym": x.get("symbol"), "side": x.get("side"),
                                            "closed": x.get("closed"), "net_usd": x.get("net_usd"), "whale": str(x.get("whale"))[:20]})
                            stack.extend(x.values())
                        elif isinstance(x, list):
                            stack.extend(x)
        except Exception as e:  # noqa: BLE001
            print(f"::warning::{db}: {str(e)[:80]}")
    seen, uniq = set(), []
    for r in out:
        kk = (r["sym"], r["side"], r["closed"])
        if kk not in seen:
            seen.add(kk); uniq.append(r)
    return uniq


def main():
    db, out = sys.argv[1], sys.argv[2]
    now = time.time() * 1000
    rows = [r for r in L.lev_trips(db) if r[6] <= now - 10 * L.MIN and r[8]]
    by = defaultdict(list)
    for r in rows:
        by[r[1]].append(r)
    okk = {}
    for tr, lst in by.items():
        lst.sort(key=lambda r: r[5])
        for r, x in zip(lst, pit(lst)):
            okk[(r[0], r[1], r[2])] = x[0]
    pop = [r for r in rows if okk[(r[0], r[1], r[2])] and r[6] - r[5] >= H]
    print(f"book T trips {len(rows)}, bar-at-entry & >=1h {len(pop)}", flush=True)
    for r in pop:
        L.want(r[3], r[5] - H, max(r[6], r[5] + int(0.9 * (r[6] - r[5])) + 73 * H) + H)
    res, drop = [], Counter()
    for r in sorted(pop, key=lambda r: r[3]):
        S = L.ser(r[3])
        if not S:
            drop["no candles"] += 1; continue
        t_in, t_out = r[5] + L.DELAY, r[6] + L.DELAY
        th = int(t_in + u_of(f"{r[0]}|{r[1]}|{r[2]}") * (t_out - t_in))
        i, ih, jo = L.B.bar_at(S, t_in), L.B.bar_at(S, th), L.B.bar_at(S, t_out)
        j72 = L.B.bar_at(S, th + CAPS["H72"])
        if None in (i, ih, jo, j72) or not (i < ih < jo):
            drop["window"] += 1; continue
        side = r[4]; s = 1 if side == "LONG" else -1
        e = S["k"][S["t"][i]][0]
        sp = stop_px(e, side, 16.0)
        _, hit = walk(S, side, i, ih, sp)
        if hit:
            drop["stopped before hide"] += 1; continue
        ph = S["k"][S["t"][ih]][0]
        rec = {"tr": r[1], "coin": r[3], "side": side, "day": int(th // DAY), "th": th}
        for name, cap in CAPS.items():
            px, h_ = walk(S, side, ih, L.B.bar_at(S, th + cap), sp)
            rec[name] = s * (px / ph - 1) * 100; rec[name + "_stop"] = h_
        px, _ = walk(S, side, ih, jo, sp)
        rec["oracle"] = s * (px / ph - 1) * 100
        res.append(rec)
    print(f"simulated hides {len(res)}; dropped {dict(drop)}", flush=True)
    O = {"hides": len(res), "dropped": dict(drop), "real": real_cases()}
    for v in ("H24", "H72", "oracle"):
        O[v] = test(res, v)
        for side in ("LONG", "SHORT"):
            O[f"{v}_{side}"] = test([x for x in res if x["side"] == side], v)
    O["stop_share"] = {v: round(sum(x[v + "_stop"] for x in res) / max(1, len(res)), 3) for v in CAPS}
    O["pass"] = {v: O[v].get("pass", False) for v in CAPS}

    def f(o):
        if "all" not in o:
            return f"n {o.get('n')}"
        return (f"all {o['all']} | h1 {o['h1']} | h2 {o['h2']} | drop top {o['drop_top'].get('mean')} "
                f"t {o['drop_top'].get('t')} (mid {o['mid']})")
    print(f"::notice title=hide348 SUMMARY::pass {O['pass']} | hides {len(res)} | H24 hold-vs-close %: {f(O['H24'])} "
          f"|| H72: {f(O['H72'])} | stop share {O['stop_share']}")
    for v in ("H24", "H72", "oracle"):
        print(f"::notice title=hide348 {v} sides::LONG {f(O[v + '_LONG'])} || SHORT {f(O[v + '_SHORT'])}")
    print(f"::notice title=hide348 ORACLE (trader exit)::{f(O['oracle'])}")
    print(f"::notice title=hide348 REAL desk hides::{len(O['real'])}: " +
          "; ".join(f"{x['sym']} {x['side']} {x['net_usd']}" for x in O["real"][:12]))
    json.dump(O, open(out, "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
