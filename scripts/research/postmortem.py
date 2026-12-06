"""Daily miss post-mortem (cnq/agents/research_loop, owner 06.12.2026). For a window (default the last 24 h; «--from/--to» for a
replay such as 04–05.12): the big BTC / ETH / SOL moves (≥ 4 % within ≤ 4 h, OKX 15m candles), the real trades and stops
(web/public_real.json), the detectors' first sight (velocity hits and news shocks from the public /v2/diag pulse, chart patterns from
web/patterns.json); for each move: what the system did, what it should have done, who saw it first → up to 3 PRE-REGISTERED
hypotheses (research_loop.TEMPLATES, chosen by the template weights the weekly meta step learns) → the ledger (source «postmortem»),
docs/research/postmortem_<date>.md and one inbox block. Usage: postmortem.py [--from ISO --to ISO]"""
import datetime as dt
import json
import os
import random
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cnq.agents import research_loop as RL  # noqa: E402

M15, H = 900_000, 3_600_000
UA = {"User-Agent": "cnq-research/1.0"}
KYIV = dt.timezone(dt.timedelta(hours=2))


def get(url):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.loads(r.read().decode())
        except Exception:  # noqa: BLE001
            time.sleep(2)
    return {}


def candles15(coin, t0, t1):
    out, after = {}, t1 + M15
    for _ in range(40):
        d = get(f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar=15m&limit=100&after={after}").get("data") or []
        if not d:
            break
        for r in d:
            out[int(r[0])] = (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7] if len(r) > 7 else r[5]))
        after = min(int(r[0]) for r in d)
        if after <= t0 - 30 * 24 * H:
            break
        time.sleep(0.12)
    return [out[k] for k in sorted(out)]


def moves(rows, t0, t1, pct=0.04, max_bars=16):
    """non-overlapping moves ≥ pct within ≤ max_bars 15m bars that start inside [t0, t1]"""
    out, i = [], 0
    idx = [j for j, r in enumerate(rows) if t0 <= r[0] <= t1]
    if not idx:
        return out
    i = idx[0]
    while i < idx[-1]:
        best = None
        for j in range(i + 1, min(len(rows), i + max_bars + 1)):
            up = rows[j][2] / rows[i][1] - 1
            dn = rows[j][3] / rows[i][1] - 1
            if up >= pct and (best is None or up > abs(best[1])):
                best = (j, up)
            if dn <= -pct and (best is None or -dn > abs(best[1])):
                best = (j, dn)
        if best:
            out.append({"t0": rows[i][0], "t1": rows[best[0]][0] + M15, "pct": round(100 * best[1], 2), "dir": "up" if best[1] > 0 else "down",
                        "hours": round((rows[best[0]][0] + M15 - rows[i][0]) / H, 2), "px0": rows[i][1]})
            i = best[0] + 1
        else:
            i += 1
    return out


def first_sight(mv, pulse, patterns, hits=None):
    """the detectors that fired between 2 h before the move and its end, earliest first (the 30-day hit log /v2/diag/hits first,
    then the live pulse for anything newer than the log)"""
    lo, hi = mv["t0"] - 2 * H, mv["t1"]
    seen = []
    for x in hits or []:
        try:
            if lo <= int(x[0]) <= hi:
                seen.append((int(x[0]), f"{x[1]}: {x[2]}"[:140]))
        except (TypeError, ValueError, IndexError):
            pass
    for x in ((pulse.get("velocity") or {}).get("hits") or []):
        try:
            if lo <= int(x[0]) <= hi:
                seen.append((int(x[0]), f"скорость {x[1]} {x[2]}"))
        except (TypeError, ValueError, IndexError):
            pass
    for x in ((pulse.get("news_shock") or {}).get("shocks") or []):
        try:
            if lo <= int(x[1]) <= hi:
                seen.append((int(x[1]), f"новости ({x[0]}, сила {x[2]}, {x[3]})"))
        except (TypeError, ValueError, IndexError):
            pass
    for f in (patterns or {}).get("flags") or []:
        try:
            if lo <= int(f.get("t") or 0) <= hi:
                seen.append((int(f["t"]), f"фигура {f.get('coin')} {f.get('tf')} {f.get('kind')}"))
        except (TypeError, ValueError):
            pass
    out, keys = [], set()
    for t, txt in sorted(seen):
        if (t // 60_000, txt[:20]) not in keys:
            keys.add((t // 60_000, txt[:20]))
            out.append((t, txt))
    return out


def system_did(mv, coin, pr):
    acts = []
    for c in pr.get("closed") or []:
        if str(c.get("inst", "")).startswith(coin + "-") and mv["t0"] - 4 * H <= int(c.get("opened") or 0) <= mv["t1"]:
            acts.append(f"{c['side']} {c['inst']} {c.get('pnl_usd'):+} $")
    for a in pr.get("actions") or []:
        if a.get("sym") == coin and mv["t0"] <= int(a.get("t") or 0) <= mv["t1"] + 2 * H and "stop" in str(a.get("kind")):
            acts.append(f"{a['kind']} {coin} {a.get('px')}")
    return acts


def hypotheses(mv, coin, sight, weights, rnd):
    """≤ 3 pre-registered hypotheses from the move; the template order is sampled by the meta step's weights"""
    pct = max(2, int(abs(mv["pct"]) * 0.6))                 # an EARLY trigger: 60 % of the move, so the rule could have caught it
    win = max(1, min(4, int(round(mv["hours"] * 0.6)) or 1))
    side_follow = "шорт" if mv["dir"] == "down" else "лонг"
    side_fade = "лонг" if mv["dir"] == "down" else "шорт"
    cand = {"move_follow": {"dir": mv["dir"], "pct": pct, "win": win, "coin": coin, "hold": 24, "side": side_follow},
            "move_fade": {"dir": mv["dir"], "pct": max(3, int(abs(mv["pct"]))), "win": max(1, int(round(mv["hours"]))), "coin": coin, "hold": 24, "side": side_fade},
            "breakdown_follow": {"coin": coin, "days": 30, "hold": 24} if mv["dir"] == "down" else None,
            "volume_spike": {"coin": coin, "mult": 4, "dir": mv["dir"], "side": side_follow}}
    order = sorted((k for k, v in cand.items() if v), key=lambda k: -rnd.betavariate(weights.get(k, 0.5) * 10 + 1, (1 - weights.get(k, 0.5)) * 10 + 1))
    out = []
    for k in order[:3]:
        p = cand[k]
        title = RL.TEMPLATES[k].format(**{"dir": "вниз" if p.get("dir") == "down" else "вверх" if p.get("dir") == "up" else p.get("dir", ""),
                                          "pct": p.get("pct"), "win": p.get("win"), "side": p.get("side"), "coin": p["coin"], "hold": p.get("hold"),
                                          "days": p.get("days"), "mult": p.get("mult")})
        out.append({"template": k, "params": p, "title": title})
    return out


def main(args):
    now = int(time.time() * 1000)
    if "--from" in args:
        t0 = int(dt.datetime.fromisoformat(args[args.index("--from") + 1]).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
        t1 = int(dt.datetime.fromisoformat(args[args.index("--to") + 1]).replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
    else:
        t0, t1 = now - 24 * H, now
    pulse = (get("https://app.crypto-capital.app/v2/diag") or {}).get("paper_pulse") or {}
    hitlog = (get("https://app.crypto-capital.app/v2/diag/hits") or {}).get("hits") or []
    try:
        pr = json.load(open("web/public_real.json", encoding="utf-8"))
    except (OSError, ValueError):
        pr = {}
    try:
        pats = json.load(open("web/patterns.json", encoding="utf-8"))
    except (OSError, ValueError):
        pats = {}
    led = RL.load()
    weights = RL.template_weights(list(RL.latest(led).values()))
    rnd = random.Random(t1 // H)
    day = dt.datetime.fromtimestamp(t1 / 1000, KYIV).strftime("%Y-%m-%d")
    lines, new, n_moves = [], [], 0
    known = {RL.rule_key(h) for h in RL.latest(led).values() if h.get("template")}
    for coin in ("BTC", "ETH", "SOL"):
        rows = candles15(coin, t0, t1)
        for mv in moves(rows, t0, t1):
            n_moves += 1
            sight = first_sight(mv, pulse, pats, hitlog)
            did = system_did(mv, coin, pr)
            should = ("шорт" if mv["dir"] == "down" else "лонг") + f" по ходу или вне рынка; ход {mv['pct']:+.1f}% за {mv['hours']:g} ч"
            when = dt.datetime.fromtimestamp(mv["t0"] / 1000, KYIV).strftime("%d.%m %H:%M")
            first = f"{sight[0][1]} в {dt.datetime.fromtimestamp(sight[0][0] / 1000, KYIV):%H:%M}" if sight else "никто"
            hs = hypotheses(mv, coin, sight, weights, rnd)
            for k, hyp in enumerate(hs):
                if RL.rule_key(hyp) in known:            # the same rule from an earlier miss: one hypothesis, one test
                    hyp["title"] += " (уже в журнале)"
                    continue
                known.add(RL.rule_key(hyp))
                new.append({"id": f"pm{day.replace('-', '')}_{coin}_{mv['t0'] // M15}_{k}", "source": "postmortem", "family": RL.FAMILY_OF[hyp["template"]],
                            "template": hyp["template"], "params": hyp["params"], "title": hyp["title"], "date": day, "verdict": "не проверено",
                            "miss": {"coin": coin, "t0": mv["t0"], "pct": mv["pct"], "hours": mv["hours"], "first": first, "did": did}})
            lines.append(f"- **{coin} {when} Киев: {mv['pct']:+.1f}% за {mv['hours']:g} ч.** Система: {'; '.join(did) or 'ничего'}. Надо было: {should}. "
                         f"Первым увидел: {first}.\n" + "\n".join(f"  - гипотеза: {h['title']}" for h in hs))
    # a stop that filled inside the window is a miss of its own (the post-mortem says what happened around it)
    stops = [a for a in pr.get("actions") or [] if t0 <= int(a.get("t") or 0) <= t1 and "stop_fired" in str(a.get("kind"))]
    for a in stops:
        when = dt.datetime.fromtimestamp(int(a["t"]) / 1000, KYIV).strftime("%d.%m %H:%M")
        lines.append(f"- **Стоп {a.get('sym')} {when} Киев** по {a.get('px')}: защита сработала; разбор хода — в строках выше по этой монете.")
    RL.append(new)
    RL.append(RL.mark_dups(list(RL.latest(RL.load()).values())))
    doc = RL.publish(RL.load())
    md = [f"# Разбор промахов {day}", "", f"Окно: {dt.datetime.fromtimestamp(t0 / 1000, KYIV):%d.%m %H:%M} – {dt.datetime.fromtimestamp(t1 / 1000, KYIV):%d.%m %H:%M} Киев. "
          f"Больших ходов (≥ 4 % за ≤ 4 ч): {n_moves}. Сработавших стопов: {len(stops)}. Новых гипотез: {len(new)} (правила записаны до проверки; "
          f"повторы уже записанных правил не добавляются). Детекторы — из журнала срабатываний сервера за 30 дней (/v2/diag/hits, ведётся с 06.12; "
          f"в журнале сейчас {len(hitlog)} записей) и живого пульса.", ""] + lines + \
         ["", f"Журнал гипотез: {doc['line_ru']}"]
    os.makedirs("docs/research", exist_ok=True)
    with open(f"docs/research/postmortem_{day}.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(f"::notice title=postmortem::{n_moves} moves, {len(new)} hypotheses; {doc['line_ru']}", flush=True)
    print(json.dumps({"day": day, "moves": n_moves, "new": [h["title"] for h in new]}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
