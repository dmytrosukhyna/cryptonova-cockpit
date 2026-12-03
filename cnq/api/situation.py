"""«Ситуация сейчас (тест)» on the server (owner 03.12.2026 12:36). PAPER ONLY, owner-only: every 15 minutes
cnq/agents/situation_desk.step on OKX public data + web/market_view.json + FNG; state in <run>/data/situation; GET /v2/owner/situation.
On its first run it also replays today from 06:00 UTC hour by hour (the inputs that have history: trend, breadth, OI; the analyst's
lean, funding and the long/short ratio have no history here and are left out of the replay)."""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request

EVERY_S = 900
H = 3_600_000
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]


def _okx(path, **q):
    from cnq.agents import levels_desk as LD
    return LD._http(path, **q)


def rows(coin, bar, limit):
    d = _okx("/api/v5/market/candles", instId=f"{coin}-USDT-SWAP", bar=bar, limit=limit) or []
    time.sleep(0.1)
    return sorted([[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in d if str(r[8] if len(r) > 8 else "1") == "1"])


def fng():
    try:
        with urllib.request.urlopen(urllib.request.Request("https://api.alternative.me/fng/?limit=3&format=json",
                                                           headers={"User-Agent": "cnq/1.0"}), timeout=15) as r:
            d = json.loads(r.read().decode()).get("data") or []
        v = [float(x["value"]) for x in d]
        return v[0], (v[0] - v[1]) if len(v) > 1 else 0.0
    except Exception:  # noqa: BLE001
        return None, None


class Situation:
    def __init__(self, data_dir: str, web_dir: str):
        self.dir, self.web = data_dir, web_dir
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

    def inputs(self):
        F = {"coins1h": {}}
        for c in COINS:
            try:
                F["coins1h"][c] = rows(c, "1H", 300)
            except Exception:  # noqa: BLE001
                pass
        F["btc1h"] = F["coins1h"].get("BTC") or []
        F["btc4h"] = rows("BTC", "4H", 100)
        try:
            oi = sorted(_okx("/api/v5/rubik/stat/contracts/open-interest-volume", ccy="BTC", period="1H") or [], key=lambda r: int(r[0]))
            F["oi_series"] = [[int(r[0]), float(r[1])] for r in oi]
            F["oi_chg4h"] = F["oi_series"][-1][1] / F["oi_series"][-5][1] - 1 if len(F["oi_series"]) >= 5 else None
        except Exception:  # noqa: BLE001
            F["oi_chg4h"] = None
        try:
            fr = _okx("/api/v5/public/funding-rate", instId="BTC-USDT-SWAP") or []
            F["fund"] = float(fr[0]["fundingRate"]) if fr else None
        except Exception:  # noqa: BLE001
            F["fund"] = None
        try:
            ls = sorted(_okx("/api/v5/rubik/stat/contracts/long-short-account-ratio", ccy="BTC", period="1H") or [], key=lambda r: int(r[0]))
            F["lsr"] = float(ls[-1][1]) if ls else None
        except Exception:  # noqa: BLE001
            F["lsr"] = None
        try:
            mv = json.load(open(os.path.join(self.web, "market_view.json"), encoding="utf-8"))
            a = next((x for x in mv.get("assets") or [] if x.get("asset") == "BTC"), {})
            F["lean"] = a.get("direction")
        except (OSError, ValueError):
            F["lean"] = None
        F["fng"], F["fng_d"] = fng()
        try:                                       # 03.12: the news-shock input
            from cnq.agents import news_shock as NS
            ns = json.load(open(os.path.join(os.path.dirname(self.dir), "news_shock", "state.json"), encoding="utf-8"))
            F["news"] = NS.news_score(ns, int(time.time() * 1000))
        except (OSError, ValueError):
            F["news"] = None
        try:                                       # 03.12 17:21: the criteria board (fresh ≤ 30 min)
            cb = json.load(open(os.path.join(os.path.dirname(self.dir), "velocity", "criteria.json"), encoding="utf-8"))
            F["criteria"] = cb.get("score") if int(time.time() * 1000) - int(cb.get("t") or 0) <= 30 * 60_000 else None
        except (OSError, ValueError):
            F["criteria"] = None
        return F

    def replay(self, F, now):
        """today from 06:00 UTC, hour by hour, on a fresh paper state (only the inputs with history)"""
        from cnq.agents import situation_desk as SD
        day0 = now // (24 * H) * (24 * H) + 6 * H
        st, hours = None, []
        for t in range(day0, now, H):
            cut = {c: [r for r in rs if r[0] + H <= t] for c, rs in F["coins1h"].items()}
            oi = [x for x in F.get("oi_series") or [] if x[0] + H <= t]
            G = {"coins1h": cut, "btc1h": cut.get("BTC") or [], "btc4h": [r for r in F["btc4h"] if r[0] + 4 * H <= t],
                 "oi_chg4h": oi[-1][1] / oi[-5][1] - 1 if len(oi) >= 5 else None, "fng": F.get("fng"), "fng_d": F.get("fng_d")}
            st = SD.step(st, t, G)
            hours.append([time.strftime("%H:%M", time.gmtime(t / 1000)), st["last"]["stance"], st["last"]["x"],
                          {k: round(v, 2) for k, v in st["last"]["scores"].items()}])
        if st is None:
            return None
        px = {c: rs[-1][4] for c, rs in F["coins1h"].items() if rs}
        pub = SD.public(st, px)
        return {"hours": hours, "open": pub["open"], "closed": pub["last_closed"], "equity": pub["equity"],
                "note_ru": "повтор дня с 06:00 UTC: тренд, ширина рынка, OI и страх/жадность; без мнения аналитика, фандинга и long/short"}

    def tick(self, now=None, F=None):
        from cnq.agents import situation_desk as SD
        now = int(now or time.time() * 1000)
        with self.lock:
            try:
                F = F if F is not None else self.inputs()
                st = self._load("state.json")
                day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
                if (st or {}).get("replay_day") != day:
                    rp = self.replay(F, now)
                    st = st or None
                    st = SD.step(st, now, F)
                    st["replay"], st["replay_day"] = rp, day
                else:
                    st = SD.step(st, now, F)
                self._save("state.json", st)
                px = {c: rs[-1][4] for c, rs in F["coins1h"].items() if rs}
                self._save("situation_desk.json", SD.public(st, px))
                self.tick_btcalts(now, F, px)
                self.last_err = None
                return st
            except Exception as e:  # noqa: BLE001
                self.last_err = type(e).__name__
                return None

    def tick_btcalts(self, now, F, px):
        """«Пробой BTC → альты (тест)» on the same inputs: the variants of config/btcalts_desks.json"""
        from cnq.agents import btcalts_desk as BA
        try:
            cfg = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "config",
                                              "btcalts_desks.json"), encoding="utf-8"))          # the repository's config (not the run dir)
        except (OSError, ValueError):
            cfg = {}
        S = self._load("btcalts_state.json") or {}
        out = {"name": "Пробой BTC → альты (тест)", "label_ru": cfg.get("label_ru") or "наблюдение — не доказано", "t": now, "desks": {}}
        for k, v in (cfg.get("desks") or {}).items():
            S[k] = BA.step(S.get(k), now, v, F)
            out["desks"][k] = BA.public(S[k], v, px)
        self._save("btcalts_state.json", S)
        self._save("btcalts_desk.json", out)

    def btcalts(self):
        d = self._load("btcalts_desk.json")
        return (200, {"name": "btcalts", "data": d}) if d else (503, {"error": "no_data", "last_error": self.last_err})

    def desk(self):
        d = self._load("situation_desk.json")
        return (200, {"name": "situation", "data": d}) if d else (503, {"error": "no_data", "last_error": self.last_err})

    def start(self):
        def loop():
            while True:
                self.tick()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="situation-desk").start()
