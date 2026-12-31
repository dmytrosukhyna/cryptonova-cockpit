"""DCA bot desks d1–d4 (owner 01.12.2026). PAPER ONLY, owner-only, TEST — never routed to the real account: every 10 minutes
cnq/agents/dca_desk.step on OKX public 15m candles of 30 coins; state in <run>/data/dca (never in web/, never pushed);
GET /v2/owner/dca, /v2/admin/dca."""
from __future__ import annotations

import json
import os
import threading
import time

EVERY_S = 600


def okx_15m(coin, http=None):
    from cnq.agents import levels_desk as LD
    d = (http or LD._http)("/api/v5/market/candles", instId=f"{coin}-USDT-SWAP", bar="15m", limit=100) or []
    rows = [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7] if len(r) > 7 else r[5])]
            for r in d if str(r[8] if len(r) > 8 else "1") == "1"]
    time.sleep(0.15)
    return sorted(rows)


def btc_ctx(http=None):
    """the BTC regime for d5/d6 from OKX: closed 4h closes, closed daily [h, l, c], the last 15m closes"""
    from cnq.agents import dca_desk as DD, levels_desk as LD
    h = http or LD._http

    def rows(bar, limit):
        d = h("/api/v5/market/candles", instId="BTC-USDT-SWAP", bar=bar, limit=limit) or []
        return sorted([[int(r[0]), float(r[2]), float(r[3]), float(r[4])] for r in d if str(r[8] if len(r) > 8 else "1") == "1"])
    out = DD.regime([r[3] for r in rows("4H", 300)], [r[1:] for r in rows("1Dutc", 300)], [r[3] for r in rows("15m", 40)])
    try:
        out.update(coin_ctx(h))
    except Exception:  # noqa: BLE001
        pass                                                              # d7 / d8 then open no new bot (fail closed)
    return out


_CC: dict = {}
H4 = 14_400_000


def _closed(h, inst, bar, pages):
    """closed candles of a swap, oldest first: «candles» (300) + up to `pages` of «history-candles» (100 each) → [[t, h, l, c], …]"""
    d = h("/api/v5/market/candles", instId=inst, bar=bar, limit=300) or []
    rows = {int(r[0]): [int(r[0]), float(r[2]), float(r[3]), float(r[4])] for r in d if str(r[8] if len(r) > 8 else "1") == "1"}
    for _ in range(pages):
        if not rows:
            break
        time.sleep(0.15)
        try:
            g = h("/api/v5/market/history-candles", instId=inst, bar=bar, limit=100, after=str(min(rows))) or []
        except Exception:  # noqa: BLE001
            break
        got = {int(r[0]): [int(r[0]), float(r[2]), float(r[3]), float(r[4])] for r in g
               if str(r[8] if len(r) > 8 else "1") == "1" and int(r[0]) not in rows}
        if not got:
            break
        rows.update(got)
    time.sleep(0.15)
    return [rows[t] for t in sorted(rows)]


def coin_ctx(http=None, now=None):
    """d7 / d8 (backlog 448): per pilot coin the 4h trend (the pilot's btc_coin_ema200_4h, okx_dca.trend_from_closes) and the NOA30
    flag (trailing 30-day median ATR%(14) 1h, top quartile across the pilot's coins = «fast»). Recomputed once per closed 4h bar
    (≈ 18 × 10 public calls), cached in the process; a coin whose data fails is None → its new bots wait (fail closed)."""
    from cnq.agents import dca_desk as DD, levels_desk as LD
    from cnq.execution import okx_dca as OD
    h = http or LD._http
    now = int(now or time.time() * 1000)
    bar = now // H4 * H4
    if _CC.get("bar") == bar:
        return _CC["v"]
    tr, meds = {}, {}
    for c in DD.PILOT:
        inst = f"{c}-USDT-SWAP"
        try:
            tr[c] = OD.trend_from_closes([r[3] for r in _closed(h, inst, "4H", 3)])
        except Exception:  # noqa: BLE001
            tr[c] = None
        try:
            r1 = _closed(h, inst, "1H", 5)
            a = DD.wilder_atr_pct([x[1:] for x in r1])[-720:]
            meds[c] = DD.median(a) if len(a) >= 240 else None
        except Exception:  # noqa: BLE001
            meds[c] = None
    fast = DD.noa30(meds)
    v = {"btc_tr": tr.get("BTC"), "coins": {c: {"tr": tr[c], "fast": fast[c], "atr30": meds[c]} for c in DD.PILOT}}
    if sum(x is None for x in tr.values()) + sum(x is None for x in meds.values()) <= len(DD.PILOT):
        _CC.update({"bar": bar, "v": v})                                  # a mostly failed read is retried on the next tick
    return v


class Dca:
    def __init__(self, data_dir: str):
        self.dir = data_dir
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()
        self.last_err: str | None = None

    def _load(self, name):
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _save(self, name, doc):
        p = os.path.join(self.dir, name)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)

    def tick(self, now=None, candles=None):
        from cnq.agents import dca_desk as DD
        now = int(now or time.time() * 1000)
        with self.lock:
            try:
                st = DD.step(self._load("state.json"), now, candles or okx_15m, btc_ctx if candles is None else None)
                self._save("state.json", st)
                self._save("dca_desk.json", DD.public(st))
                self.last_err = None
                return st
            except Exception as e:  # noqa: BLE001
                self.last_err = type(e).__name__
                return None

    def desk(self):
        d = self._load("dca_desk.json")
        if d is None:
            return 503, {"error": "no_data", "last_error": self.last_err}
        return 200, {"name": "dca", "data": d}

    def pulse(self):
        d = self._load("dca_desk.json") or {}
        return {"err": self.last_err, "t": d.get("t"), "errs": (d.get("errs") or [])[:3],
                "desks": {k: {"tr": v["advertised"]["trades"], "win": v["advertised"]["win_pct"], "closed": v["advertised"]["closed_usd"],
                              "eq": v["honest"]["equity"], "open": v["honest"]["open_bots"], "dd": v["honest"]["max_dd_pct"],
                              "liq": v["honest"]["liquidations"]} for k, v in (d.get("desks") or {}).items()}}

    def start(self):
        def loop():
            while True:
                self.tick()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="dca-desk").start()
