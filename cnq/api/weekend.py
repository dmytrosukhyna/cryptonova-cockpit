"""«Выходные → понедельник (тест)» on the server (owner 29.11.2026). PAPER ONLY, owner-only: every 10 minutes cnq/agents/weekend_desk.step
on OKX public candles; state in <run>/data/weekend (never in web/, never pushed); GET /v2/owner/weekend, /v2/admin/weekend."""
from __future__ import annotations

import json
import os
import threading
import time

EVERY_S = 600


class Weekend:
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

    def tick(self, now=None, hourly=None, daily=None, last=None):
        from cnq.agents import levels_desk as LD, weekend_desk as WD
        now = int(now or time.time() * 1000)
        cache = {}

        def hr(c):
            if ("h", c) not in cache:
                cache[("h", c)] = (hourly or (lambda x: LD.hourly(x, pages=1)))(c)
            return cache[("h", c)]

        def dy(c):
            if ("d", c) not in cache:
                if daily:
                    cache[("d", c)] = daily(c)
                else:
                    d = LD._http("/api/v5/market/candles", instId=f"{c}-USDT-SWAP", bar="1Dutc", limit=40) or []
                    cache[("d", c)] = [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in reversed(d)]
            return cache[("d", c)]

        def ls(c):
            if last:
                return last(c)
            d = LD._http("/api/v5/market/ticker", instId=f"{c}-USDT-SWAP") or [{}]
            return float(d[0].get("last") or 0)
        with self.lock:
            try:
                st = WD.step(self._load("state.json"), now, hr, dy, ls)
                self._save("state.json", st)
                self._save("weekend_desk.json", WD.public(st))
                self.last_err = None
                return st
            except Exception as e:  # noqa: BLE001
                self.last_err = type(e).__name__
                return None

    def desk(self):
        d = self._load("weekend_desk.json")
        if d is None:
            return 503, {"error": "no_data", "last_error": self.last_err}
        return 200, {"name": "weekend", "data": d}

    def start(self):
        def loop():
            while True:
                self.tick()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="weekend-desk").start()
