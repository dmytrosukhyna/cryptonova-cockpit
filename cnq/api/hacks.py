"""«Взломы → шорт (тест)» on the server (owner 20.11.2026). PAPER ONLY, owner-only, TEST. Every 5 minutes the API runs
cnq/agents/hack_desk on free public sources and OKX public prices (no keys); state and file in <run>/data/hacks (never in web/);
served only to the owner: GET /v2/owner/hacks (owner session) and GET /v2/admin/hacks («Управление»). No order can be placed here."""
from __future__ import annotations

import json
import os
import threading
import time

EVERY_S = 300
PROTO_TTL_S = 6 * 3600


class Hacks:
    def __init__(self, data_dir: str):
        self.dir = data_dir
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()
        self.last_err: str | None = None
        self._ref: dict = {}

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

    def _refs(self, now_s, hd):
        """the DefiLlama protocol index and the OKX swap list, refreshed every 6 h"""
        if not self._ref or now_s - self._ref.get("t", 0) > PROTO_TTL_S:
            try:
                self._ref = {"t": now_s, "idx": hd.protocol_index(hd._get("https://api.llama.fi/protocols")), "swaps": hd.swaps()}
            except Exception:  # noqa: BLE001
                if not self._ref:
                    raise
        return self._ref["idx"], self._ref["swaps"]

    def tick(self, now: int | None = None, sources=None, idx=None, swap_set=None, **kw) -> dict | None:
        from cnq.agents import hack_desk as HD
        now = int(now or time.time() * 1000)
        with self.lock:
            try:
                if idx is None or swap_set is None:
                    idx, swap_set = self._refs(now // 1000, HD)
                src = sources if sources is not None else HD.collect()
                st = HD.step(self._load("state.json"), now, src, idx, swap_set, **kw)
                self._save("state.json", st)
                doc = HD.public(st, now)
                self._save("hacks_desk.json", doc)
                try:                                          # 03.12 17:15: «Взлом → шорт по монете» (paper) on the same incidents + the news unit
                    self.tick_coin(now, st, idx, swap_set, HD)
                except Exception as e:  # noqa: BLE001
                    self.coin_err = f"{type(e).__name__}: {str(e)[:80]}"
                self.last_err = None
                return doc
            except Exception as e:  # noqa: BLE001
                self.last_err = type(e).__name__
                return None

    def tick_coin(self, now, hd_state, idx, swap_set, HD, news_path=None, px=None, bars=None):
        from cnq.agents import hack_coin as HC
        incs = [{"key": f"hd:{i.get('source')}:{i.get('t_seen')}:{i.get('name')}", "text": f"{i.get('name') or ''}", "source": i.get("source"),
                 "t_seen": i.get("t_seen")} for i in (hd_state.get("incidents") or []) if now - int(i.get("t_seen") or 0) < 15 * 60_000]
        np_ = news_path or os.path.join(os.path.dirname(self.dir), "news_shock", "state.json")
        try:
            with open(np_, encoding="utf-8") as f:
                ns = json.load(f)
        except (OSError, ValueError):
            ns = {}
        for s in ns.get("shocks") or []:
            if s.get("category") in ("hack", "security") and int(s.get("severity") or 0) >= 3 and now - int(s.get("seen_t") or 0) < 15 * 60_000:
                incs.append({"key": f"ns:{s.get('id')}", "text": f"{s.get('title') or ''} {s.get('title_ru') or ''}", "source": s.get("source"),
                             "t_seen": s.get("seen_t")})
        # 03.12 17:36 (owner: Binance / Iran): «Регуляторный удар → шорт» — an enforcement shock against an exchange, confirmed by
        # price: its token −2% vs BTC within 60 min of our first sight → a paper short on the exchange token only
        from cnq.agents import hack_entities as E
        for s in ns.get("shocks") or []:
            if s.get("category") != "enforcement" or not (0 <= now - int(s.get("seen_t") or 0) <= 60 * 60_000):
                continue
            text = f"{s.get('title') or ''} {s.get('title_ru') or ''}"
            toks = [c for c, r in E.extract(text, {}) if r == "exchange"]
            if not toks:
                continue
            try:
                def ret(inst):
                    d = sorted(HD.okx("/api/v5/market/candles", instId=inst, bar="5m", limit=20), key=lambda r: int(r[0]))
                    base = next((float(r[1]) for r in d if int(r[0]) + 300_000 > int(s["seen_t"])), None)
                    return (float(d[-1][4]) / base - 1) if base else None
                rt, rb = ret(f"{toks[0]}-USDT-SWAP"), ret("BTC-USDT-SWAP")
            except Exception:  # noqa: BLE001
                continue
            if rt is not None and rb is not None and rt - rb <= -0.02:
                incs.append({"key": f"enf:{s.get('id')}", "text": text, "source": s.get("source"), "t_seen": s.get("seen_t"),
                             "roles": ["exchange"], "kind": "enforcement"})
        def _bars(inst, since):
            d = HD.okx("/api/v5/market/candles", instId=inst, bar="5m", limit=100)
            return sorted((int(r[0]), float(r[2]), float(r[3]), float(r[4])) for r in d if int(r[0]) + 300_000 > since)
        st = HC.step(self._load("coin_state.json"), now, incs, HC.protos_from(idx), swap_set, px or HD.last_px, bars or _bars)
        self._save("coin_state.json", st)
        self._save("hack_coin.json", HC.public(st))
        self.coin_err = None
        return st

    def desk(self):
        d = self._load("hacks_desk.json")
        if d is None:
            return 503, {"error": "no_data", "detail": "the desk has not run on the server yet", "last_error": self.last_err}
        return 200, {"name": "hacks", "title": d.get("name"), "asof": d.get("asof"), "data": d}

    def start(self):
        def loop():
            while True:
                self.tick()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="hacks-desk").start()
