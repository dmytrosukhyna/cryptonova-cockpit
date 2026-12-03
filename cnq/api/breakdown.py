"""«Пробой вниз · шорт (тест)» on the server (owner 03.12.2026). PAPER ONLY, owner-only: every 10 minutes cnq/agents/breakdown_desk.step
on OKX public data (1H candles, BTC open interest and taker volume); state in <run>/data/breakdown; GET /v2/owner/breakdown."""
from __future__ import annotations

import json
import os
import threading
import time

EVERY_S = 600


def _okx(path, **q):
    from cnq.agents import levels_desk as LD
    return LD._http(path, **q)


def candles(coin):
    d = _okx("/api/v5/market/candles", instId=f"{coin}-USDT-SWAP", bar="1H", limit=60) or []
    return sorted([[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in d if str(r[8] if len(r) > 8 else "1") == "1"])


def flow():
    out = {"oi_up": False, "sell_share": None}
    try:
        oi = sorted(_okx("/api/v5/rubik/stat/contracts/open-interest-volume", ccy="BTC", period="1H") or [], key=lambda r: int(r[0]))
        if len(oi) >= 5:
            out["oi_up"] = float(oi[-1][1]) > float(oi[-5][1])
    except Exception:  # noqa: BLE001
        pass
    try:
        tk = sorted(_okx("/api/v5/rubik/stat/taker-volume", ccy="BTC", instType="CONTRACTS", period="1H") or [], key=lambda r: int(r[0]))[-4:]
        s, b = sum(float(r[1]) for r in tk), sum(float(r[2]) for r in tk)
        out["sell_share"] = s / (s + b) if s + b else None
    except Exception:  # noqa: BLE001
        pass
    return out


class Breakdown:
    def __init__(self, data_dir: str):
        self.dir = data_dir
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()
        self.last_err = None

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

    def tick(self, now=None, candles_fn=None, flow_doc=None):
        from cnq.agents import breakdown_desk as BD
        now = int(now or time.time() * 1000)
        with self.lock:
            try:
                cache = {}

                def cf(c):
                    if c not in cache:
                        cache[c] = (candles_fn or candles)(c)
                    return cache[c]
                fd = flow_doc if flow_doc is not None else flow()
                st = BD.step(self._load("state.json"), now, cf, fd)
                self._save("state.json", st)
                pub = BD.public(st, {c: cf(c)[-1][4] for c in BD.COINS if cf(c)})
                # 03.12: the news-confirmed variant — the same rule, only while a confirmed critical bearish shock is < 6 h old
                try:
                    from cnq.agents import news_shock as NS
                    ns = json.load(open(os.path.join(os.path.dirname(self.dir), "news_shock", "state.json"), encoding="utf-8"))
                    on = bool(NS.active(ns, now, 6.0, "bear", True))
                except (OSError, ValueError):
                    on = False
                stn = self._load("state_news.json")
                if on or (stn and stn.get("open")):
                    if not on:                                   # the shock is over: manage the open ones only, no new entries
                        stn["last_t"] = {c: (cf(c) or [[0]])[-1][0] for c in BD.COINS}
                    stn = BD.step(stn, now, cf, fd)
                    self._save("state_news.json", stn)
                if stn:
                    pub["news_variant"] = BD.public(stn, {c: cf(c)[-1][4] for c in BD.COINS if cf(c)})
                pub["news_active"] = on
                self._save("breakdown_desk.json", pub)
                self.last_err = None
                return st
            except Exception as e:  # noqa: BLE001
                self.last_err = type(e).__name__
                return None

    def desk(self):
        d = self._load("breakdown_desk.json")
        return (200, {"name": "breakdown", "data": d}) if d else (503, {"error": "no_data", "last_error": self.last_err})

    def start(self):
        def loop():
            while True:
                self.tick()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="breakdown-desk").start()
