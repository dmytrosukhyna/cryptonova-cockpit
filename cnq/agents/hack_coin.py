"""«Взлом → шорт по монете» (owner 03.12.2026 17:15). PAPER — every detected incident trades. An incident (the news-shock unit's
hack / security shocks, and the hack desk's own sources) is mapped to coins by cnq/agents/hack_entities (the named protocol /
exchange token / bridge, the chain's native and ecosystem tokens; quantum / ECDSA → the ECDSA majors). Each coin with an OKX USDT
swap and no paper short in the last 24 h → a paper SHORT at the OKX last price: $2 000 the first (named) coin, $1 000 each related
coin (≤ 6 coins); a trailing take-profit (TRAIL from the best low, armed once the short is in profit), a stop STOP above the entry,
≤ 72 h. Costs 0.10 % a side + slippage 0.05 % (alts 0.10 %). Parameters: config/hack_short.json (the calibration sets them)."""
from __future__ import annotations

import json
import os

H = 3_600_000
START = 10_000.0
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")


def params() -> dict:
    try:
        with open(os.path.join(ROOT, "config", "hack_short.json"), encoding="utf-8") as f:
            p = json.load(f)
    except (OSError, ValueError):
        p = {}
    pp = p.get("paper") or {}
    return {"trail": float(pp.get("trail", 0.05)), "stop": float(pp.get("stop", 0.15)), "hold_h": float(pp.get("hold_h", 72)),
            "size_first": float(pp.get("size_first", 2000)), "size_rel": float(pp.get("size_rel", 1000)), "max_coins": int(pp.get("max_coins", 6))}


def protos_from(idx: dict) -> dict:
    """the hack desk's protocol index → hack_entities' {name: (SYMBOL, chains)}"""
    return {n: (s, []) for n, s in (idx or {}).get("names", [])}


def step(st: dict | None, now: int, incidents: list, protos: dict, swap_set: set, px, bars) -> dict:
    """incidents: [{key, text, source, t_seen, chain}] new since the last run. px(inst) → last; bars(inst, since) → [(t, h, l, c)]"""
    from . import hack_entities as E
    P = params()
    st = st or {"start": START, "cash": START, "open": [], "closed": [], "events": [], "seen": [], "started": now}
    seen = set(st.get("seen") or [])
    for inc in incidents:
        if inc["key"] in seen:
            continue
        seen.add(inc["key"])
        ents = [(c, r) for c, r in E.extract(inc.get("text") or "", protos, chain_hint=[inc["chain"]] if inc.get("chain") else None)
                if f"{c}-USDT-SWAP" in swap_set and (not inc.get("roles") or r in inc["roles"])][:P["max_coins"]]
        ev = {"key": inc["key"], "t": now, "source": inc.get("source"), "text": str(inc.get("text") or "")[:200], "coins": [c for c, _ in ents], "opened": [],
              "kind": inc.get("kind") or "hack"}
        for k, (coin, role) in enumerate(ents):
            inst = f"{coin}-USDT-SWAP"
            if any(o["inst"] == inst and now - o["opened_t"] < 24 * H for o in st["open"] + st["closed"][-200:]):
                continue
            try:
                p = px(inst)
            except Exception:  # noqa: BLE001
                p = None
            if not p:
                continue
            st["open"].append({"inst": inst, "coin": coin, "role": role, "kind": inc.get("kind") or "hack", "entry": p, "best": p, "stop": p * (1 + P["stop"]),
                               "size": P["size_first"] if k == 0 else P["size_rel"], "opened_t": now, "last_chk": now, "event": inc["key"]})
            ev["opened"].append(coin)
        st["events"] = (st.get("events") or []) + [ev]
    for o in list(st["open"]):
        try:
            rows = [r for r in bars(o["inst"], o["last_chk"]) if r[0] + 300_000 > o["last_chk"]]
        except Exception:  # noqa: BLE001
            continue
        why, ex = None, None
        for (t, hi, lo, c) in rows:
            if hi >= o["stop"]:
                why, ex = "стоп", o["stop"]
                break
            if o["best"] < o["entry"] and hi >= o["best"] * (1 + P["trail"]):
                why, ex = "трейлинг", o["best"] * (1 + P["trail"])
                break
            o["best"] = min(o["best"], lo)
        if not why and now - o["opened_t"] >= P["hold_h"] * H:
            why, ex = "время", rows[-1][3] if rows else o["entry"]
        o["last_chk"] = now
        if why:
            cost = 0.2 + (0.1 if o["coin"] in ("BTC", "ETH") else 0.2)
            pct = (o["entry"] - ex) / o["entry"] * 100 - cost
            usd = round(o["size"] * pct / 100, 2)
            st["cash"] += usd
            st["open"].remove(o)
            st["closed"].append({**o, "exit": ex, "closed_t": now, "pct": round(pct, 3), "usd": usd, "why": why})
    st["seen"] = sorted(seen)[-5000:]
    st["events"] = st["events"][-300:]
    st["closed"] = st["closed"][-500:]
    st["t"] = now
    return st


def public(st: dict) -> dict:
    cl = st.get("closed") or []
    return {"name": "Взлом → шорт по монете (тест)", "equity": round(st.get("cash", START), 2), "trades": len(cl),
            "wins": sum(1 for c in cl if c["usd"] > 0), "pnl_usd": round(sum(c["usd"] for c in cl), 2), "open": st.get("open") or [],
            "closed": list(reversed(cl[-30:])), "events": list(reversed((st.get("events") or [])[-30:])), "params": params()}
