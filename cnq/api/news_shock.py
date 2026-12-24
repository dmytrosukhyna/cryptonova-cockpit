"""The news-shock «analytics unit» on the server (owner 03.12.2026 13:51 / 13:53). Every 120 s, in a thread of the API process:
news → classification → a full analysis (BTC levels and structure, breadth, derivatives, the analyst's lean, the real positions) →
a decision object (open / close / tighten / hedge / no action, coins, sides, stops, levels) → execution on PAPER (the state file the
paper desks read) and a PROPOSAL for the real account (the owner's single yes; the auto-act key `news_guard_1203` is off) → an
urgent channel post → the owner alert. Every step is logged with its timestamp (data/news_shock/chain.jsonl) to audit latency.
GET /v2/owner/news_shock."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

EVERY_S = 120
CHASE_X = 1.5          # «не догонять»: beyond 1.5 × the 1h ATR since the headline → protection only (calibrated by news_impact_calib)
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
UA = {"User-Agent": "Mozilla/5.0 (cnq-news)"}
COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]


def _get(url, timeout=8):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def fetch_all(feeds) -> tuple:
    from cnq.agents import news_shock as NS
    items, ok = [], {}

    def one(kv):
        name, url = kv
        try:
            return name, NS.parse(name, _get(url)), None
        except Exception as e:  # noqa: BLE001
            return name, [], type(e).__name__
    with ThreadPoolExecutor(8) as ex:
        for name, its, err in ex.map(one, feeds.items()):
            ok[name] = err or len(its)
            items += its
    return items, ok


def okx(path, **q):
    from cnq.agents import levels_desk as LD
    return LD._http(path, **q)


class NewsShock:
    def __init__(self, data_dir: str, web_dir: str, db_path: str | None = None, llm=None):
        self.dir, self.web = data_dir, web_dir
        self.db = db_path or os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "agents.sqlite")
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()
        self.last_err = None
        self._llm = llm

    def llm(self):
        if self._llm is None:
            try:
                from cnq.agents.llm import LLM
                self._llm = LLM(max_tokens=400, timeout=30)
            except Exception:  # noqa: BLE001
                self._llm = False
        return self._llm if (self._llm and getattr(self._llm, "available", False)) else None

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

    def chain(self, ev: dict):
        with open(os.path.join(self.dir, "chain.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time() * 1000), **ev}, ensure_ascii=False) + "\n")

    # ── the analysis and the decision ─────────────────────────────────────────────────────────────────────────────────
    def analysis(self, px: dict) -> dict:
        A = {}
        try:
            d = okx("/api/v5/market/candles", instId="BTC-USDT-SWAP", bar="1H", limit=48) or []
            rows = sorted([[int(r[0]), float(r[2]), float(r[3]), float(r[4])] for r in d])
            A["btc_low24"], A["btc_high24"] = min(r[2] for r in rows[-24:]), max(r[1] for r in rows[-24:])
            A["btc_ret4h"] = round((rows[-1][3] / rows[-5][3] - 1) * 100, 2)
            trs = [max(rows[i][1] - rows[i][2], abs(rows[i][1] - rows[i - 1][3]), abs(rows[i][2] - rows[i - 1][3])) for i in range(1, len(rows))]
            A["btc_atr1h"] = sum(trs[-14:]) / 14
        except Exception:  # noqa: BLE001
            pass
        try:
            mv = json.load(open(os.path.join(self.web, "market_view.json"), encoding="utf-8"))
            a = next((x for x in mv.get("assets") or [] if x.get("asset") == "BTC"), {})
            A["analyst"] = {"lean24": a.get("direction"), "lean72": a.get("direction_72h")}
        except (OSError, ValueError):
            pass
        try:
            oi = sorted(okx("/api/v5/rubik/stat/contracts/open-interest-volume", ccy="BTC", period="1H") or [], key=lambda r: int(r[0]))
            A["oi_chg4h_pct"] = round((float(oi[-1][1]) / float(oi[-5][1]) - 1) * 100, 2)
        except Exception:  # noqa: BLE001
            pass
        try:
            from cnq.execution import public_real as PRL                 # 24.12: the owner sees the real $
            pr = PRL.load_full(self.web)
            A["real_positions"] = [{"inst": f.get("inst"), "side": f.get("side"), "entry": f.get("entry"), "mark": f.get("mark"),
                                    "upnl_usd": f.get("upnl_usd"), "stop": f.get("stop"), "kind": "копия" if f.get("sig") else "DCA",
                                    "lev": f.get("lev")} for f in pr.get("futures") or []]
        except (OSError, ValueError):
            A["real_positions"] = []
        A["btc"] = px.get("BTC")
        return A

    @staticmethod
    def decide(s: dict, A: dict, imap: dict) -> dict:
        cat = (imap.get("categories") or {}).get(s.get("category") or "other") or {}
        bear = s.get("direction") == "bear"
        lv = (A.get("btc_low24"), A.get("btc_high24"))
        longs = [p for p in A.get("real_positions") or [] if p.get("side") == "long"]
        D = {"t": int(time.time() * 1000), "shock": s["id"], "category": s.get("category"), "direction": s.get("direction"),
             "severity": s.get("severity"), "confirmed": bool(s.get("confirmed")), "levels": lv, "response": cat.get("response"),
             "paper": [], "real_proposal": []}
        # 03.12: protect first (a) no new longs / no DCA long safety orders, (b) tighten the open longs, (c) only then a short on
        # confirmation — and never chase: a move already beyond CHASE_X × the 1h ATR since the headline → protection only, wait
        # for a retest of the broken level
        moved = abs(float(A.get("btc") or 0) - float(s.get("btc_at") or A.get("btc") or 0))
        chase = bool(A.get("btc_atr1h")) and moved > CHASE_X * A["btc_atr1h"]
        D["chase"] = {"moved": round(moved, 1), "atr1h": round(A.get("btc_atr1h") or 0, 1), "x": CHASE_X, "too_late": chase}
        if bear:
            D["paper"].append({"step": "a", "action": "pause_longs", "hours": 6})
            D["paper"].append({"step": "b", "action": "tighten_longs"})
            if s.get("confirmed") and lv[0] and not chase:
                D["paper"].append({"step": "c", "action": "open_short_on_break", "coins": ["BTC", "ETH", "SOL"], "level": lv[0],
                                   "stop": "the break bar's high + 0.5 ATR"})
            elif chase:
                D["paper"].append({"step": "c", "action": "wait_retest", "level": lv[0], "why": "движение уже прошло — без нового шорта"})
            D["real_proposal"].append({"step": "a", "action": "pause_new_longs", "hours": 6, "why": cat.get("response")})
            D["real_proposal"].append({"step": "a", "action": "no_dca_safety_orders_on_longs",
                                       "coins": [p["inst"] for p in longs if p["kind"] == "DCA"]})
            if longs:
                D["real_proposal"].append({"step": "b", "action": "tighten_or_close",
                                           "positions": [f"{p['inst']} {p['side']} ×{p.get('lev')}" for p in longs]})
        else:
            D["paper"].append({"action": "pause_shorts", "hours": 6})
            if s.get("confirmed") and lv[1]:
                D["paper"].append({"action": "open_long_on_break", "coins": ["BTC", "ETH", "SOL"], "level": lv[1]})
        if not D["paper"] and not D["real_proposal"]:
            D["action"] = "no_action"
        return D

    # ── outputs ─────────────────────────────────────────────────────────────────────────────────────────────────────────
    def owner_chat(self):
        v = os.environ.get("CNQ_TG_OWNER_CHAT")
        if v:
            return v
        try:
            c = sqlite3.connect(self.db, timeout=5)
            r = c.execute("SELECT v FROM bot_meta WHERE k='owner_chat'").fetchone()
            c.close()
            return r[0] if r else None
        except sqlite3.Error:
            return None

    def alert_owner(self, s, A, D, send=None) -> bool:
        from cnq.terminal import notify
        pos = "; ".join(f"{p['inst']} {p['side']} {p.get('kind')} {p.get('upnl_usd')}$" for p in A.get("real_positions") or []) or "нет"
        txt = (f"⚡ Шок-новость ({s.get('category')}, сила {s.get('severity')}, {'подтверждён ценой' if s.get('confirmed') else 'ждём подтверждения'}): "
               f"{s.get('title_ru') or s.get('title')}\nИсточник: {s.get('source')} {s.get('link') or ''}\n"
               f"BTC {A.get('btc')} ({s.get('btc_move')}% с момента новости); уровни 24ч {A.get('btc_low24')} / {A.get('btc_high24')}\n"
               f"Реальные позиции: {pos}\nПредложение для реального счёта: " + "; ".join(p["action"] for p in D["real_proposal"]) +
               " — ответьте «да», чтобы включить защитный режим (ключ news_guard_1203).")
        chat = self.owner_chat()
        if not chat:
            return False
        try:
            return (send or notify.send)(txt, chat=str(chat))
        except Exception:  # noqa: BLE001
            return False

    def post_channel(self, s, A, st, now, send=None) -> str:
        """⚡ СРОЧНО: ≤ 1 per story, ≤ 3 a day, ≥ 30 min apart; the channel lint must pass"""
        from cnq.agents import news_shock as NS
        from cnq.agents.channel import Channel, latin_heavy
        day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
        posts = [p for p in st.get("posts") or [] if p.get("day") == day]
        if s["id"] in {p.get("id") for p in st.get("posts") or []}:
            return "already"
        if len(posts) >= 3 or (posts and now - posts[-1]["t"] < 30 * 60_000):
            return "limit"
        txt = NS.urgent_post(s, (A.get("btc_low24"), A.get("btc_high24")) if A.get("btc_low24") else None)
        ch = Channel.__new__(Channel)
        probs = Channel.lint(ch, txt, {})
        if probs or any(latin_heavy(x) for x in txt.splitlines()) or __import__("re").search(r"\bкит|копиров|трейдер", txt, __import__("re").I):
            return "lint: " + "; ".join(probs)[:120]
        if send is False:
            return "dry: " + txt
        from cnq.terminal import notify
        ok = (send or notify.send)(txt, parse_mode="HTML")
        if ok:
            st.setdefault("posts", []).append({"id": s["id"], "t": now, "day": day})
        return "sent" if ok else "send failed"

    # ── the tick ────────────────────────────────────────────────────────────────────────────────────────────────────────
    def tick(self, now=None, fetched=None, tickers=None, send_owner=None, send_channel=None):
        from cnq.agents import news_shock as NS
        now = int(now or time.time() * 1000)
        with self.lock:
            try:
                st = self._load("state.json") or {"seen": [], "shocks": [], "ring": [], "posts": []}
                first = not st.get("seen")
                t0 = int(time.time() * 1000)
                feeds = dict(NS.FEEDS)
                if os.environ.get("CNQ_CRYPTOPANIC_KEY"):
                    feeds["cryptopanic"] = f"https://cryptopanic.com/api/v1/posts/?auth_token={os.environ['CNQ_CRYPTOPANIC_KEY']}&public=true"
                items, ok = fetched if fetched is not None else fetch_all(feeds)
                st["sources"] = ok
                try:
                    tk = tickers if tickers is not None else {r["instId"].split("-")[0]: float(r["last"]) for r in okx("/api/v5/market/tickers", instType="SWAP") or []
                                                              if r["instId"].endswith("-USDT-SWAP") and r["instId"].split("-")[0] in COINS}
                except Exception:  # noqa: BLE001
                    tk = {}
                if tk:
                    st["ring"] = (st.get("ring") or []) + [[now, tk]]
                    st["ring"] = st["ring"][-40:]
                new = NS.new_items(st, items, now)
                imap = json.load(open(os.path.join(ROOT, "config", "news_impact_map.json"), encoding="utf-8"))
                if first and items:                          # the first run only learns what is already out there (no alerts on old news)
                    st["learned_at"] = now
                    new = []
                try:                                            # 04.12 (owner 17:42): «квант-новость» — every quantum item, classed
                    from cnq.agents import quantum as QT
                    bq = QT.basket()
                    for it in new:
                        q_ = QT.classify(it.get("title"), it.get("summary"), bq)
                        if not q_:
                            continue
                        rec = {"id": it.get("id"), "t": now, "cls": q_["cls"], "coins": q_["coins"], "title": str(it.get("title") or "")[:200],
                               "source": it.get("source"), "link": it.get("link")}
                        st["quantum"] = ((st.get("quantum") or []) + [rec])[-300:]
                        with open(os.path.join(os.path.dirname(self.dir), "inbox_queue.jsonl"), "a", encoding="utf-8") as f:
                            f.write(json.dumps({"id": f"q:{it.get('id')}", "t": now, "source": "квант-новость", "level": "обычно",
                                                "text": QT.text_ru(it, q_)}, ensure_ascii=False) + "\n")
                except Exception:  # noqa: BLE001
                    pass
                for it in new:
                    if NS.attach(st, it, now):                  # the same story from another source: its lag, no new event
                        continue
                    c = NS.classify(it, self.llm())
                    if c.get("category") == "voice":          # 03.12 16:44: a key account — owner alert now, paper only after price + flow confirm
                        self.on_voice(it, c, st, now, tk, send_owner)
                        continue
                    if c["severity"] >= int(((imap.get("categories") or {}).get(c["category"] or "other") or {}).get("critical_from", 4)):
                        s = {**{k: it.get(k) for k in ("id", "source", "title", "link", "published", "seen_t")}, **c, "btc_at": tk.get("BTC"),
                             "key": sorted(NS.story_key(it.get("title")))}
                        st["shocks"] = (st.get("shocks") or []) + [s]
                        self.chain({"step": "classified", "id": s["id"], "src": s["source"], "pub": s.get("published"), "seen": now,
                                    "fetch_ms": now - t0, "sev": s["severity"], "cat": s["category"], "dir": s["direction"], "title": s["title"][:120]})
                        self.act(s, st, now, imap, tk, send_owner, send_channel)
                for s in self.confirm_voices(st, now, tk):
                    self.chain({"step": "voice_confirmed", "id": s["id"], "btc_move": s.get("btc_move"), "taker_buy": s.get("taker_buy")})
                    self.act(s, st, now, imap, tk, send_owner, send_channel)
                for s in NS.confirm(st, st.get("ring") or [], now):
                    self.chain({"step": "confirmed", "id": s["id"], "btc_move": s.get("btc_move")})
                    self.act(s, st, now, imap, tk, send_owner, send_channel)
                st["shocks"] = st["shocks"][-200:]
                st["t"] = now
                self._save("state.json", st)
                self._save("news_shock.json", {"t": now, "sources": ok, "latency": NS.latency_table(st),
                                               "voices": {h: {"n": v.get("n"), "last_t": v.get("last_t"),
                                                              "lag_med_min": sorted(v.get("lags") or [0])[len(v.get("lags") or [0]) // 2] if v.get("lags") else None}
                                                          for h, v in (st.get("voices") or {}).items()},
                                               "voice_shocks": (st.get("voice_shocks") or [])[-10:], "shocks": st["shocks"][-20:], "posts": st.get("posts", [])[-10:],
                                               "decisions": (st.get("decisions") or [])[-10:]})
                self.last_err = None
                return st
            except Exception as e:  # noqa: BLE001
                self.last_err = f"{type(e).__name__}: {str(e)[:80]}"
                return None

    def act(self, s, st, now, imap, tk, send_owner=None, send_channel=None):
        A = self.analysis(tk)
        self.chain({"step": "analysed", "id": s["id"], "btc": A.get("btc"), "lv": [A.get("btc_low24"), A.get("btc_high24")]})
        D = self.decide(s, A, imap)
        st["decisions"] = (st.get("decisions") or []) + [D]
        st["decisions"] = st["decisions"][-50:]
        self.chain({"step": "decided", "id": s["id"], "paper": D["paper"], "real_proposal": D["real_proposal"]})
        if not s.get("alerted") or (s.get("confirmed") and not s.get("alerted_confirmed")):
            ok = self.alert_owner(s, A, D, send_owner)
            s["alerted"] = s.get("alerted") or now
            if s.get("confirmed"):
                s["alerted_confirmed"] = now
            self.chain({"step": "owner_alert", "id": s["id"], "ok": ok})
        if (s.get("confirmed") or s.get("severity", 0) >= 5) and s.get("category") != "voice":
            r = self.post_channel(s, A, st, now, send_channel)
            self.chain({"step": "channel_post", "id": s["id"], "result": r[:200]})

    # ── 03.12 16:44: key X accounts («reassurance / warning») ───────────────────────────────────────────────────────────
    def flow(self) -> dict:
        """BTC taker-buy share over the last 30 min and the OI change over the last hour (OKX rubik, 5m)"""
        out = {}
        try:
            tv = sorted(okx("/api/v5/rubik/stat/taker-volume", ccy="BTC", instType="CONTRACTS", period="5m") or [], key=lambda r: int(r[0]))[-6:]
            sell, buy = sum(float(r[1]) for r in tv), sum(float(r[2]) for r in tv)
            out["taker_buy"] = round(buy / (buy + sell), 3) if buy + sell else None
        except Exception:  # noqa: BLE001
            pass
        try:
            oi = sorted(okx("/api/v5/rubik/stat/contracts/open-interest-volume", ccy="BTC", period="5m") or [], key=lambda r: int(r[0]))
            out["oi_chg_1h_pct"] = round((float(oi[-1][1]) / float(oi[-13][1]) - 1) * 100, 2) if len(oi) >= 13 else None
        except Exception:  # noqa: BLE001
            pass
        return out

    def on_voice(self, it, c, st, now, tk, send_owner=None):
        h = c["voice"]
        pub = int(it.get("published") or 0)
        vs = st.setdefault("voices", {}).setdefault(h, {"n": 0, "lags": []})
        vs["n"] += 1
        vs["last_t"] = now
        if pub:
            vs["lags"] = (vs["lags"] + [round((now - pub) / 60_000, 1)])[-20:]
        self.chain({"step": "voice", "id": it.get("id"), "handle": h, "tone": c.get("tone"), "sev": c.get("severity"),
                    "pub": pub, "seen": now, "title": str(it.get("title"))[:140]})
        if c.get("severity", 0) < 3:
            return
        F = self.flow()
        s = {**{k: it.get(k) for k in ("id", "source", "title", "link", "published", "seen_t")}, **c, "seen_t": now,
             "btc_at": tk.get("BTC"), "flow_at": F}
        st["voice_shocks"] = ((st.get("voice_shocks") or []) + [s])[-50:]
        chat = self.owner_chat()
        if chat:
            from cnq.terminal import notify
            txt = (f"🗣 {c['voice_name']}: {'успокаивает рынок' if c['tone'] == 'reassurance' else 'предупреждение' if c['tone'] == 'warning' else 'пост'} "
                   f"(сила {c['severity']}). «{(c.get('title_ru') or str(it.get('title')))[:200]}»\nBTC {tk.get('BTC')}, покупки тейкеров 30 мин "
                   f"{F.get('taker_buy')}, OI за час {F.get('oi_chg_1h_pct')}%. Бумажные столы реагируют только после подтверждения ценой "
                   f"(±1% за час) и потоком (тейкеры ≥ 55% / ≤ 45%).")
            try:
                (send_owner or notify.send)(txt, chat=str(chat))
            except Exception:  # noqa: BLE001
                pass

    def confirm_voices(self, st, now, tk) -> list:
        out = []
        px = tk.get("BTC")
        for s in st.get("voice_shocks") or []:
            if s.get("confirmed") or s.get("dead") or not px or not s.get("btc_at"):
                continue
            if now - s["seen_t"] > 60 * 60_000:
                s["dead"] = now
                continue
            mv = px / s["btc_at"] - 1
            if abs(mv) < 0.01 or (mv > 0) != (s["direction"] == "bull"):
                continue
            F = self.flow()
            tb = F.get("taker_buy")
            if tb is None or (s["direction"] == "bull" and tb < 0.55) or (s["direction"] == "bear" and tb > 0.45):
                continue
            s.update({"confirmed": now, "btc_move": round(mv * 100, 2), "taker_buy": tb, "oi_chg_1h_pct": F.get("oi_chg_1h_pct"),
                      "severity": max(4, int(s.get("severity") or 0))})
            st["shocks"] = (st.get("shocks") or []) + [s]
            out.append(s)
        return out

    def desk(self):
        d = self._load("news_shock.json")
        return (200, {"name": "news_shock", "data": d}) if d else (503, {"error": "no_data", "last_error": self.last_err})

    def start(self):
        def loop():
            while True:
                self.tick()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="news-shock").start()
