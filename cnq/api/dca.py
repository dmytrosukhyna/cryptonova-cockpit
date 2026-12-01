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
    return DD.regime([r[3] for r in rows("4H", 300)], [r[1:] for r in rows("1Dutc", 300)], [r[3] for r in rows("15m", 40)])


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
