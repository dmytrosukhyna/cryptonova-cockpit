"""«Квантовая тема» (owner 04.12.2026 17:42) — PAPER ONLY, nothing armed; a real version needs a separate «Да» from the owner.
  • the basket: ZEC, STRK, ALGO + the coins marketed as quantum-resistant IF listed as OKX USDT perps (web/okx_swaps.json, written by
    scripts/ci_candles.py from OKX's public instrument list — never guessed);
  • the news monitor: every new item of the news-shock pipeline is matched against the quantum keywords (EN + RU) and classed GOOD
    (a coin adds / announces quantum resistance, a listing, an upgrade) or THREAT (a breakthrough claim, a quantum-attributed
    vulnerability or hack, a warning about ECDSA / BTC) → the inbox as «квант-новость» with the coin and the class;
  • the paper rules: GOOD on a basket coin → within 72 h the first 4h close above the previous 4h high → a paper LONG, stop below that
    4h bar's low − 0.3 ATR(1h), exit A (half at 2R, the rest trails 1.5 ATR, floored at entry + fees once 2R is hit), ≤ 72 h;
    THREAT → a paper pair: long the basket (equal weights) / short BTC for 3 days."""
from __future__ import annotations

import json
import os
import re

H = 3_600_000
CORE = ["ZEC", "STRK", "ALGO"]
CANDIDATES = {"QRL": "quantum resistant ledger|\\bqrl\\b", "IOTA": "\\biota\\b", "QANX": "qanplatform|\\bqanx\\b", "ABEL": "abelian|\\babel\\b",
              "CELL": "cellframe", "XX": "xx network"}
NAMES = {"ZEC": "zcash|\\bzec\\b", "STRK": "starknet|\\bstrk\\b|starkware", "ALGO": "algorand|\\balgo\\b", **CANDIDATES}
KEY = re.compile(r"quantum|post-quantum|\bpqc\b|\bshor'?s?\b|nist pqc|q-day|квант|постквант", re.I)
GOOD = re.compile(r"resistan|post-quantum|prepare|protect|vault|\bpqc\b|upgrade|migrat|adds?\b|launch|implement|integrat|list(s|ing|ed)\b|falcon|dilithium|sphincs|"
                  r"ml-dsa|ml-kem|quantum-safe|quantum safe|устойчив|защит|обновлен|внедр|листинг", re.I)
THREAT = re.compile(r"break|crack|threat|vulnerab|warn|risk|q-day|\bshor|attack|hack|ecdsa|secp256k1|steal|угроз|угрож|взлом|уязвим|предупрежд|риск", re.I)
STRONG = re.compile(r"breaks?\b|broke|cracks?|cracked|q-day|\bshor'?s? algorithm|attack|hack|steal|stolen|drain|взлом|украл", re.I)
COST = 0.002
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")


def basket(listed: list | None = None) -> list:
    if listed is None:
        try:
            listed = json.load(open(os.path.join(ROOT, "web", "okx_swaps.json"), encoding="utf-8")).get("coins") or []
        except (OSError, ValueError):
            listed = []
    ls = set(listed)
    return CORE + [c for c in CANDIDATES if c in ls]


def classify(title: str, summary: str = "", bask: list | None = None) -> dict | None:
    """→ {"cls": "GOOD" | "THREAT", "coins": [...]} for a quantum item, else None"""
    txt = f"{title or ''} {summary or ''}"
    if not KEY.search(txt):
        return None
    b = bask or basket()
    coins = [c for c in b if re.search(NAMES.get(c, re.escape(c.lower())), txt, re.I)]
    g, t = bool(GOOD.search(txt)), bool(THREAT.search(txt))
    if not g and not t:                                         # 31.12: «BTC tops $51k on quantum-security consensus» / «rally on cryptography
        return None                                             # hopes» have neither protection nor threat words → neutral, not a THREAT pair
    # 04.12 19:13: «… prepares for quantum computers» / «post-quantum cryptography for X» are GOOD (a project adds protection); a THREAT
    # needs a strong claim (broken, cracked, Q-Day, an attack) or only threat words with no protection words at all
    cls = "GOOD" if g and (coins or not STRONG.search(txt)) else "THREAT"
    return {"cls": cls, "coins": coins}


def text_ru(it: dict, q: dict) -> str:
    cl = {"GOOD": "ХОРОШО (защита / апгрейд / листинг)", "THREAT": "УГРОЗА (квантовый риск)"}[q["cls"]]
    return (f"{cl}; монеты: {', '.join(q['coins']) or '—'}. «{str(it.get('title') or '')[:160]}» — {it.get('source') or ''}"
            + (f" {it.get('link')}" if it.get("link") else ""))


# ── the paper desk ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def atr(rows: list, n: int = 14) -> float:
    tr = [max(r[2] - r[3], abs(r[2] - p[4]), abs(r[3] - p[4])) for p, r in zip(rows, rows[1:])][-n:]
    return sum(tr) / len(tr) if tr else 0.0


def breakout_4h(rows1h: list, t0: int) -> dict | None:
    b4 = {}
    for r in sorted(rows1h):
        k = r[0] // (4 * H)
        x = b4.setdefault(k, [k * 4 * H, r[1], r[2], r[3], r[4], 0])
        x[2], x[3], x[4], x[5] = max(x[2], r[2]), min(x[3], r[3]), r[4], x[5] + 1
    ks = [k for k in sorted(b4) if b4[k][5] == 4]
    for p, q in zip(ks, ks[1:]):
        P, Q = b4[p], b4[q]
        if q == p + 1 and Q[0] + 4 * H > t0 and Q[0] <= t0 + 72 * H and Q[4] > P[2]:
            return {"t4": Q[0], "close": Q[4], "low": Q[3]}
    return None


def step(st: dict, now: int, news: list, px: dict, candles, inbox, bask: list) -> dict:
    """news = the classified quantum items [{id, t, cls, coins, title}]; px = {coin: last}; candles(coin) → closed 1h bars"""
    st.setdefault("seen", [])
    st.setdefault("longs", [])
    st.setdefault("pairs", [])
    st.setdefault("closed", [])
    out = {"opened": [], "closed": []}
    order = list(st["seen"])                                    # 16.12: keep arrival order — the old `list(set)[-500:]` dropped RANDOM ids once
    seen = set(order)                                           # past 500 (from 11.12), so a 72 h-old THREAT reopened a pair every 15 min
    for n in news:
        if n["id"] in seen or now - int(n["t"]) > 72 * H:
            continue
        seen.add(n["id"])
        order.append(n["id"])
        if n["cls"] == "GOOD":
            for c in [c for c in n["coins"] if c in bask]:
                st.setdefault("watch", []).append({"coin": c, "t": int(n["t"]), "id": n["id"]})
        elif all(px.get(c) for c in bask + ["BTC"]):
            p = {"t": now, "id": n["id"], "basket": {c: px[c] for c in bask}, "btc": px["BTC"]}
            st["pairs"].append(p)
            out["opened"].append(p)
            inbox(f"Квант-стол (бумага): УГРОЗА → пара лонг корзина ({', '.join(bask)}) / шорт BTC {px['BTC']:g} на 3 дня. Только бумага.")
    st["seen"] = order[-500:]
    for w in list(st.get("watch") or []):                       # GOOD → the 4h breakout long
        if now - w["t"] > 72 * H:
            st["watch"].remove(w)
            continue
        if any(x["coin"] == w["coin"] for x in st["longs"]):
            continue
        try:
            rows = candles(w["coin"])
        except Exception:  # noqa: BLE001
            continue
        sg = breakout_4h(rows, w["t"])
        if not sg:
            continue
        st["watch"].remove(w)
        e = px.get(w["coin"]) or sg["close"]
        stop = sg["low"] - 0.3 * atr(rows)
        if stop >= e:
            continue
        x = {"coin": w["coin"], "t": now, "entry": e, "stop": stop, "tp": e + 2 * (e - stop), "best": e, "half": False, "a": atr(rows)}
        st["longs"].append(x)
        out["opened"].append(x)
        inbox(f"Квант-стол (бумага): лонг {w['coin']} по {e:g} после 4ч закрытия выше прошлого максимума; стоп {stop:.6g}, "
              f"половина на {x['tp']:.6g}, остаток — трейлинг 1,5 ATR. Только бумага.")
    for x in list(st["longs"]):                                 # exits, exit A, on the latest closed 1h bar
        try:
            rows = [r for r in candles(x["coin"]) if r[0] >= max(x["t"], int(x.get("last_t") or 0) + H)]   # each bar once
        except Exception:  # noqa: BLE001
            rows = []
        risk = x["entry"] - x["stop"]
        res, why = None, None
        for r in rows:
            x["last_t"] = r[0]
            if r[3] <= x["stop"]:
                res = (0.5 if x["half"] else 1.0) * (x["stop"] - x["entry"]) / risk + (x.get("r_half") or 0.0)
                why = "стоп"
                break
            if not x["half"] and r[2] >= x["tp"]:
                x["half"], x["r_half"] = True, 1.0
            x["best"] = max(x["best"], r[4])
            if x["half"]:
                x["stop"] = max(x["stop"], x["entry"] * 1.0012, x["best"] - 1.5 * x["a"])
        if res is None and now - x["t"] >= 72 * H and px.get(x["coin"]):
            res = (0.5 if x["half"] else 1.0) * (px[x["coin"]] - x["entry"]) / risk + (x.get("r_half") or 0.0)
            why = "72 ч"
        if res is not None:
            res -= COST * x["entry"] / risk
            st["longs"].remove(x)
            st["closed"].append({**x, "R": round(res, 3), "why": why, "closed_t": now, "kind": "long"})
            out["closed"].append(x)
            inbox(f"Квант-стол (бумага): лонг {x['coin']} закрыт ({why}) → {res:+.2f}R.")
    for p in list(st["pairs"]):                                  # THREAT pairs: 3 days
        if now - p["t"] < 72 * H or not all(px.get(c) for c in list(p["basket"]) + ["BTC"]):
            continue
        lb = sum(px[c] / v - 1 for c, v in p["basket"].items()) / len(p["basket"])
        sb = -(px["BTC"] / p["btc"] - 1)
        r = (lb + sb) / 2 - COST
        st["pairs"].remove(p)
        st["closed"].append({**p, "ret_pct": round(100 * r, 2), "closed_t": now, "kind": "pair"})
        out["closed"].append(p)
        inbox(f"Квант-стол (бумага): пара корзина / шорт BTC закрыта через 3 дня → {100 * r:+.2f}% (корзина {100 * lb:+.2f}%, BTC {-100 * sb:+.2f}%).")
    st["closed"] = st["closed"][-300:]
    return out


# ── 04.12 (owner 17:53): the volume-spike trigger on the basket, PAPER ONLY ──────────────────────────────────────────────────
def spike(rows15: list, mult: float = 4.0) -> dict | None:
    """closed 15m bars [t, o, h, l, c, quote volume] → the LAST bar as a spike: volume ≥ mult × the median of the previous 96 bars,
    the bar ≥ +2 % (close in the upper third) → LONG, or ≤ −2 % (close in the lower third) → SHORT"""
    import statistics
    if len(rows15) < 97:
        return None
    r = rows15[-1]
    med = statistics.median(x[5] for x in rows15[-97:-1])
    if not med or r[5] < mult * med or r[1] <= 0:
        return None
    rng = r[2] - r[3]
    chg = r[4] / r[1] - 1
    if rng <= 0:
        return None
    if chg >= 0.02 and r[4] >= r[3] + 2 / 3 * rng:
        side = "LONG"
    elif chg <= -0.02 and r[4] <= r[3] + 1 / 3 * rng:
        side = "SHORT"
    else:
        return None
    return {"t": r[0], "side": side, "x": round(r[5] / med, 1), "chg": chg, "close": r[4], "low": r[3], "high": r[2]}


def vol_step(st: dict, now: int, candles15, inbox, bask: list, mult: float = 4.0) -> dict:
    """every pass: a spike on the latest closed 15m bar → «квант-объём» to the inbox at once + a paper trade at the next 15m open
    (stop beyond the spike bar ± 0.2 ATR(15m), half at 2R, the rest trails 1.5 ATR(15m) with the break-even floor, out after 24 h)"""
    v = st.setdefault("vol", {"open": [], "closed": [], "seen": {}})
    out = {"spikes": [], "opened": [], "closed": []}
    for c in bask:
        try:
            rows = candles15(c)
        except Exception:  # noqa: BLE001
            continue
        if len(rows) < 98:
            continue
        a = atr([r[:5] for r in rows[-15:]])
        # exits on the bars after the entry (each bar once)
        for p in [p for p in v["open"] if p["coin"] == c]:
            lg = p["side"] == "LONG"
            risk = abs(p["entry"] - p["stop0"])
            for r in [r for r in rows if r[0] > int(p.get("last_t") or p["t"] - 1)]:
                p["last_t"] = r[0]
                if r[0] < p["t"]:
                    continue
                hit = r[3] <= p["stop"] if lg else r[2] >= p["stop"]
                if hit:
                    res = (0.5 if p["half"] else 1.0) * ((p["stop"] - p["entry"]) if lg else (p["entry"] - p["stop"])) / risk + (1.0 if p["half"] else 0.0)
                    p["R"], p["why"] = res - COST * p["entry"] / risk, "стоп"
                    break
                tp = p["entry"] + 2 * risk if lg else p["entry"] - 2 * risk
                if not p["half"] and ((lg and r[2] >= tp) or (not lg and r[3] <= tp)):
                    p["half"] = True
                p["best"] = max(p["best"], r[4]) if lg else min(p["best"], r[4])
                if p["half"]:
                    p["stop"] = max(p["stop"], p["entry"] * 1.0012, p["best"] - 1.5 * a) if lg else min(p["stop"], p["entry"] * 0.9988, p["best"] + 1.5 * a)
                if r[0] + 900_000 - p["t"] >= 24 * H:
                    res = (0.5 if p["half"] else 1.0) * ((r[4] - p["entry"]) if lg else (p["entry"] - r[4])) / risk + (1.0 if p["half"] else 0.0)
                    p["R"], p["why"] = res - COST * p["entry"] / risk, "24 ч"
                    break
            if p.get("why"):
                v["open"].remove(p)
                v["closed"].append({**p, "closed_t": now})
                out["closed"].append(p)
                inbox(f"Квант-объём (бумага): {'лонг' if lg else 'шорт'} {c} закрыт ({p['why']}) → {p['R']:+.2f}R.")
        sg = spike(rows, mult)
        if not sg or v["seen"].get(c) == sg["t"]:
            continue
        v["seen"][c] = sg["t"]
        out["spikes"].append({**sg, "coin": c})
        lg = sg["side"] == "LONG"
        inbox(f"Квант-объём: {c} — всплеск объёма ×{sg['x']:g}, свеча {sg['chg'] * 100:+.1f}%, цена {sg['close']:g} → "
              f"{'бумажный лонг' if lg else 'кандидат в бумажный шорт'} на открытии следующей 15м.")
        if any(p["coin"] == c for p in v["open"]):
            continue
        e = sg["close"]                                          # ≈ the next 15m open
        stop = sg["low"] - 0.2 * a if lg else sg["high"] + 0.2 * a
        if (lg and stop >= e) or (not lg and stop <= e):
            continue
        p = {"coin": c, "side": sg["side"], "t": sg["t"] + 900_000, "entry": e, "stop": stop, "stop0": stop, "half": False, "best": e}
        v["open"].append(p)
        out["opened"].append(p)
    v["closed"] = v["closed"][-300:]
    return out
