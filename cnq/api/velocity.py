"""The price-velocity watchdog thread (owner 03.12.2026 14:03): every 60 s, independent of the news. Catches the move at 1–2%,
not at 4%. On T1: a short owner alert, the paper desks informed (data/velocity/velocity.json), and a check for news in the last
60 min (plus an immediate news tick). On T2: the owner alert with the full real positions, the news unit's full analysis even
without a headline, the «защитный режим» proposal (or the guard acting by itself once `news_guard_1203` is armed — the move is
written as a confirmed price shock the guard and the paper desks read), and a channel post only with news or a move ≥ 4%.
Every hit is logged with its timestamps (data/velocity/hits.jsonl). GET /v2/owner/velocity."""
from __future__ import annotations

import json
import os
import threading
import time

EVERY_S = 60
STABLE = {"USDC", "USDT", "DAI", "FDUSD", "TUSD", "USDE"}


def okx(path, **q):
    from cnq.agents import levels_desk as LD
    return LD._http(path, **q)


class Velocity:
    def __init__(self, data_dir: str, news=None):
        self.dir, self.news = data_dir, news
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()
        self.last_err = None

    def _load(self):
        try:
            with open(os.path.join(self.dir, "state.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save(self, name, doc):
        p = os.path.join(self.dir, name)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)

    def log(self, ev: dict):
        with open(os.path.join(self.dir, "hits.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"t_log": int(time.time() * 1000), **ev}, ensure_ascii=False) + "\n")

    # ── market data ─────────────────────────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def fetch():
        c1 = sorted([(int(r[0]), float(r[4])) for r in okx("/api/v5/market/candles", instId="BTC-USDT-SWAP", bar="1m", limit=241) or []])
        h1 = sorted([[int(r[0]), float(r[2]), float(r[3])] for r in okx("/api/v5/market/candles", instId="BTC-USDT-SWAP", bar="1H", limit=26) or []])
        m15 = sorted([[int(r[0]), float(r[4]), str(r[8]) if len(r) > 8 else "1"] for r in okx("/api/v5/market/candles", instId="BTC-USDT-SWAP", bar="15m", limit=3) or []])
        closed = [r for r in m15 if r[2] == "1"]
        levels = {"low": min(r[2] for r in h1[-25:-1]), "high": max(r[1] for r in h1[-25:-1]),
                  "close15": closed[-1][1] if closed else None} if len(h1) >= 6 else None
        tk = okx("/api/v5/market/tickers", instType="SWAP") or []
        rows = [r for r in tk if r["instId"].endswith("-USDT-SWAP") and r["instId"].split("-")[0] not in STABLE]
        rows.sort(key=lambda r: -float(r.get("volCcy24h") or 0) * float(r.get("last") or 0))
        px = {r["instId"].split("-")[0]: float(r["last"]) for r in rows[:30]}
        return c1, levels, px

    # ── the tick ────────────────────────────────────────────────────────────────────────────────────────────────────────
    def tick(self, now=None, data=None, send_owner=None, send_channel=None):
        from cnq.agents import velocity as V
        now = int(now or time.time() * 1000)
        with self.lock:
            try:
                cfg = V.load_cfg()
                st = self._load()
                t0 = int(time.time() * 1000)
                c1, levels, px = data if data is not None else self.fetch()
                t_data = int(time.time() * 1000)
                ring = [r for r in (st.get("ring") or []) if now - r[0] <= 70 * 60_000]
                if px:
                    ring.append([now, px])
                st["ring"] = ring
                old = next((p for t, p in ring if now - t <= 62 * 60_000 and now - t >= 55 * 60_000), None)
                breadth = {c: (px[c] / old[c] - 1) * 100 for c in px if old and old.get(c)} if old else None
                rets = {"r15": V.ret(c1, 15), "r60": V.ret(c1, 60), "r240": V.ret(c1, 240)}
                hits = V.evaluate(c1, breadth, levels, cfg)
                fire = V.episodes(hits, st, now, cfg)
                btc = c1[-1][1] if c1 else None
                for ev in fire:
                    ev.update({"btc": btc, "rets": {k: (round(v, 2) if v is not None else None) for k, v in rets.items()},
                               "t_data_ms": t_data - t0, "bar_t": c1[-1][0] if c1 else None})
                    self.act(ev, st, now, levels, rets, cfg, send_owner, send_channel)
                st["t"], st["btc"], st["rets"] = now, btc, ev_r(rets)
                st["breadth_n"] = len(breadth or {})
                st["hits"] = ((st.get("hits") or []) + [{k: e.get(k) for k in ("t", "tier", "dir", "rules", "btc", "rets", "news", "steps")} for e in fire])[-50:]
                self._save("state.json", st)
                self._save("velocity.json", {"t": now, "btc": btc, "rets": ev_r(rets), "levels": levels, "breadth_n": len(breadth or {}),
                                             "live": [h for h in hits], "hits": st["hits"][-20:], "cfg": cfg})
                self.last_err = None
                return fire
            except Exception as e:  # noqa: BLE001
                self.last_err = f"{type(e).__name__}: {str(e)[:80]}"
                return None

    def recent_news(self, now) -> list:
        """titles the news unit saw in the last 60 min (critical shocks first) — after an immediate news tick"""
        ns = self.news
        if not ns:
            return []
        try:
            ns.tick()
        except Exception:  # noqa: BLE001
            pass
        d = ns._load("state.json") or {}
        out = [s.get("title_ru") or s.get("title") for s in d.get("shocks") or [] if now - int(s.get("seen_t") or 0) <= 60 * 60_000]
        return [x for x in out if x]

    def act(self, ev, st, now, levels, rets, cfg, send_owner=None, send_channel=None):
        from cnq.agents import velocity as V
        steps = {"hit": now}
        ev["news"] = self.recent_news(now)
        steps["news_checked"] = int(time.time() * 1000)
        A, D = {}, None
        if ev["tier"] == "T2" and self.news:
            # the news unit's full analysis without a headline: the move itself becomes a confirmed «price shock» — the paper desks
            # and the guard read it (the guard acts only once news_guard_1203 is armed)
            s = {"id": f"vel-{ev['dir']}-{now}", "source": "velocity", "title": f"BTC {ev['dir']} {ev['rules'][0]['rule']} {ev['rules'][0]['value']}",
                 "title_ru": ("резкое падение" if ev["dir"] == "down" else "резкий рост") + " биткоина без новости",
                 "category": "price_move", "direction": "bear" if ev["dir"] == "down" else "bull", "severity": 4,
                 "seen_t": now, "confirmed": now, "btc_at": (levels or {}).get("close15") or ev.get("btc"),
                 "btc_move": ev["rets"].get("r60"), "published": None, "link": None}
            try:
                A = self.news.analysis({"BTC": ev.get("btc")})
                imap = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "news_impact_map.json"), encoding="utf-8"))
                D = self.news.decide(s, A, imap)
                with self.news.lock:
                    ns = self.news._load("state.json") or {"seen": [], "shocks": [], "ring": [], "posts": []}
                    ns["shocks"] = (ns.get("shocks") or []) + [s]
                    ns["decisions"] = ((ns.get("decisions") or []) + [D])[-50:]
                    self.news._save("state.json", ns)
                self.news.chain({"step": "velocity_T2", "id": s["id"], "paper": D["paper"], "real_proposal": D["real_proposal"]})
            except Exception as e:  # noqa: BLE001
                ev["analysis_err"] = type(e).__name__
            steps["analysed"] = int(time.time() * 1000)
        txt = V.owner_text(ev, ev.get("btc"), rets, A.get("real_positions") if ev["tier"] == "T2" else None, ev["news"],
                           (D or {}).get("real_proposal"))
        ok = False
        chat = self.news.owner_chat() if self.news else os.environ.get("CNQ_TG_OWNER_CHAT")
        if chat:
            try:
                from cnq.terminal import notify
                ok = bool((send_owner or notify.send)(txt, chat=str(chat)))
            except Exception:  # noqa: BLE001
                ok = False
        steps["owner_alert"] = int(time.time() * 1000)
        ev["owner_ok"] = ok
        big = max(abs(rets.get("r60") or 0), abs(rets.get("r240") or 0))
        if ev["tier"] == "T2" and not ev["news"] and big >= cfg.get("post_move", 4.0):
            ev["channel"] = self.post(ev, rets, levels, st, now, send_channel)
            steps["channel_post"] = int(time.time() * 1000)
        elif ev["tier"] == "T2":
            ev["channel"] = "news unit posts" if ev["news"] else f"no post (move {big:.1f}% < {cfg.get('post_move', 4.0)}%)"
        ev["steps"] = steps
        self.log({k: ev.get(k) for k in ("t", "tier", "dir", "rules", "btc", "rets", "news", "owner_ok", "channel", "steps", "t_data_ms", "analysis_err")})

    def post(self, ev, rets, levels, st, now, send=None) -> str:
        """the news unit's channel limits are shared: ≤ 3 a day, ≥ 30 min apart"""
        from cnq.agents import velocity as V
        from cnq.agents.channel import Channel, latin_heavy
        import re
        ns = (self.news._load("state.json") if self.news else None) or {}
        day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
        posts = [p for p in ns.get("posts") or [] if p.get("day") == day]
        if len(posts) >= 3 or (posts and now - posts[-1]["t"] < 30 * 60_000):
            return "limit"
        txt = V.urgent_move_post(ev, rets, levels)
        probs = Channel.lint(Channel.__new__(Channel), txt, {})
        if probs or any(latin_heavy(x) for x in txt.splitlines()) or re.search(r"\bкит|копиров|трейдер", txt, re.I):
            return "lint: " + "; ".join(probs)[:120]
        if send is False:
            return "dry: " + txt
        from cnq.terminal import notify
        ok = (send or notify.send)(txt, parse_mode="HTML")
        if ok and self.news:
            with self.news.lock:
                ns = self.news._load("state.json") or {}
                ns.setdefault("posts", []).append({"id": f"vel-{now}", "t": now, "day": day})
                self.news._save("state.json", ns)
        return "sent" if ok else "send failed"

    # ── «Импульс BTC → рынок (тест)»: paper, the same minute ─────────────────────────────────────────────────────────────
    def tick_impulse(self, now=None, bars=None):
        from cnq.agents import impulse_desk as ID
        now = int(now or time.time() * 1000)
        try:
            cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "impulse_desks.json"), encoding="utf-8"))
        except (OSError, ValueError):
            return None
        vs, top5 = cfg.get("variants") or [], cfg.get("top5") or []
        if not vs:
            return None
        try:
            if bars is None:
                need = {"BTC"} | {c for v in vs for c in ({"BTC": ["BTC"], "ETH": ["ETH"], "SOL": ["SOL"], "top5": top5}[v["inst"]])}
                bars = {}
                for c in sorted(need):
                    d = okx("/api/v5/market/candles", instId=f"{c}-USDT-SWAP", bar="1m", limit=300) or []
                    bars[c] = sorted((int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in d if len(r) < 9 or str(r[8]) == "1")
            S = {}
            try:
                with open(os.path.join(self.dir, "impulse_state.json"), encoding="utf-8") as f:
                    S = json.load(f)
            except (OSError, ValueError):
                pass
            out = {"t": now, "label": cfg.get("label"), "about": cfg.get("about_ru"), "desks": {}}
            marks = {c: r[-1][4] for c, r in bars.items() if r}
            for v in vs:
                st = ID.step(S.get(v["id"]), now, v, bars, top5)
                S[v["id"]] = st
                out["desks"][v["id"]] = ID.summary(st, v, marks)
            self._save("impulse_state.json", S)
            self._save("impulse_desk.json", out)
            self.impulse_err = None
            return out
        except Exception as e:  # noqa: BLE001
            self.impulse_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    def impulse(self):
        try:
            with open(os.path.join(self.dir, "impulse_desk.json"), encoding="utf-8") as f:
                return 200, {"name": "impulse", "data": json.load(f)}
        except (OSError, ValueError):
            return 503, {"error": "no_data", "last_error": getattr(self, "impulse_err", None)}

    # ── 03.12 14:12: the autopilot's core-protection alerts (stop fired / buy-back set / filled) → the owner, each once ───────
    @staticmethod
    def protect_path():
        for p in (os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "spot_protect.json"),):
            if os.path.exists(p):
                return p
        return None

    def relay(self, path=None, send=None):
        n = 0
        for p in ([path] if path else [self.protect_path(), os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "owner_entry.json"),
                                               os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "hack_short.json"),
                                               os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "cn_system.json"),
                                               os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "real_snapshot.json"),
                                               os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "close_alerts.json")]):
            if p and os.path.exists(p):
                n += self._relay_one(p, send)
        return n

    def _relay_one(self, p, send=None):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return 0
        st = self._load()
        sent = set(st.get("relayed") or [])
        boxed = set(st.get("inboxed") or [])
        src = {"spot_protect.json": "стопы спота", "owner_entry.json": "сделки системы", "hack_short.json": "шорт на взломах", "cn_system.json": "система CRYPTO NOVA AI", "real_snapshot.json": "снимок реального счёта", "close_alerts.json": "закрытие позиции"}.get(os.path.basename(p), "система")
        n = 0
        for a in d.get("alerts") or []:
            k = f"{a.get('t')}:" + __import__("hashlib").sha1(str(a.get("text")).encode()).hexdigest()[:10]
            if k not in boxed:                     # 03.12: the lead manager's inbox (docs/inbox, appended by the engine's data commit)
                try:
                    q = os.path.join(os.path.dirname(self.dir), "inbox_queue.jsonl")
                    with open(q, "a", encoding="utf-8") as f:
                        f.write(json.dumps({"id": k, "t": int(a.get("t") or time.time() * 1000), "source": src, "level": "СРОЧНО",
                                            "text": str(a.get("inbox_text") or a.get("text") or "")}, ensure_ascii=False) + "\n")
                    boxed.add(k)
                except OSError:
                    pass
            if k in sent:
                continue
            chat = self.news.owner_chat() if self.news else os.environ.get("CNQ_TG_OWNER_CHAT")
            ok = False
            if chat:
                try:
                    from cnq.terminal import notify
                    ok = bool((send or notify.send)(a.get("text"), chat=str(chat)))
                except Exception:  # noqa: BLE001
                    ok = False
            if ok:
                sent.add(k)
                n += 1
        if n or boxed != set(st.get("inboxed") or []):
            with self.lock:
                st = self._load()
                st["relayed"] = sorted(sent)[-200:]
                st["inboxed"] = sorted(boxed)[-200:]
                self._save("state.json", st)
        return n

    # ── 03.12 14:19: the re-entry watch after the owner stopped trading — alerts and a proposal, never an order ─────────────────
    def reentry(self, now=None, data=None, send=None):
        from cnq.agents import reentry as RE
        now = int(now or time.time() * 1000)
        st = self._load()
        if data is None and now - int((st.get("reentry") or {}).get("t") or 0) < 15 * 60_000:
            return None
        try:
            ov = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "config", "owner_overrides.json"), encoding="utf-8"))
            paused = bool((ov.get("fut_pause_1203") or {}).get("on")) or bool((ov.get("dca_real_1202") or {}).get("pause"))
            cfg = ((ov.get("spot_protect_1203") or {}).get("reentry")) or {}
            if not paused and not cfg:
                return None
            if data is None:
                def c4(c):
                    d = okx("/api/v5/market/candles", instId=f"{c}-USDT-SWAP", bar="4H", limit=60) or []
                    return sorted((int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in d if len(r) < 9 or str(r[8]) == "1")
                bars = {c: c4(c) for c in RE.COINS}
                oi = sorted((int(r[0]), float(r[1])) for r in okx("/api/v5/rubik/stat/contracts/open-interest-volume", ccy="BTC", period="1H") or [])
                fr = okx("/api/v5/public/funding-rate", instId="BTC-USDT-SWAP") or []
                funding = float(fr[0]["fundingRate"]) if fr else None
            else:
                bars, oi, funding = data
            sg = RE.signals(bars.get("BTC") or [], oi, funding, cfg)
            prev = st.get("reentry") or {}
            msgs = []
            names = {"reclaim": "BTC закрыл 4ч выше $52 200", "oi_reset": "сброс открытого интереса (≥10% от 3-дневного максимума)",
                     "funding_negative": "фандинг BTC отрицательный", "higher_low": "первый более высокий минимум на 4ч"}
            for k, nm in names.items():
                if sg.get(k) and not (prev.get("sig") or {}).get(k):
                    msgs.append(f"Сигнал возврата: {nm}.")
            props = []
            if sg["confirmed"] and now - int(prev.get("proposed") or 0) > 12 * 3_600_000:
                props = RE.proposal(bars)
                msgs.append(RE.text(sg, props))
                prev["proposed"] = now
            chat = self.news.owner_chat() if self.news else os.environ.get("CNQ_TG_OWNER_CHAT")
            if msgs and chat:
                from cnq.terminal import notify
                (send or notify.send)("\n".join(msgs), chat=str(chat))
            with self.lock:
                st = self._load()
                st["reentry"] = {"t": now, "sig": sg, "proposed": prev.get("proposed"), "last_props": props or prev.get("last_props")}
                self._save("state.json", st)
            return {"sig": sg, "msgs": msgs, "props": props}
        except Exception as e:  # noqa: BLE001
            self.reentry_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    # ── 03.12 15:34: chart-pattern risk flags (4h / 1d, BTC / ETH / SOL), hourly ──────────────────────────────────────────────
    def tick_patterns(self, now=None, bars=None, send=None):
        from cnq.agents import patterns as PT
        now = int(now or time.time() * 1000)
        st = self._load()
        ps = st.get("patterns") or {}
        if bars is None and now - int(ps.get("t") or 0) < 60 * 60_000:
            return None
        try:
            if bars is None:
                bars = {}
                for c in ("BTC", "ETH", "SOL"):
                    for tf, bar, lim in (("4h", "4H", 150), ("1d", "1Dutc", 120)):
                        d = okx("/api/v5/market/candles", instId=f"{c}-USDT-SWAP", bar=bar, limit=lim) or []
                        bars[(c, tf)] = sorted((int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])) for r in d if len(r) < 9 or str(r[8]) == "1")
            found = []
            for (c, tf), rows in bars.items():
                found += PT.detect(rows, tf, c, 120 if tf == "4h" else 90)
            seen = ps.get("seen") or {}
            msgs = []
            for p in found:
                k = p["id"]
                prev = seen.get(k) or {}
                if p["status"] != prev.get("status") and (p["status"] in ("near", "broken_down", "broken_up") or not prev):
                    msgs.append(PT.text(p))
                    if p["status"] in ("broken_down", "broken_up") and p["coin"] == "BTC" and self.news:
                        self._feed_break(p, now)
                seen[k] = {"status": p["status"], "t": now}
            seen = {k: v for k, v in seen.items() if now - int(v.get("t") or 0) < 30 * 86_400_000}
            chat = self.news.owner_chat() if self.news else os.environ.get("CNQ_TG_OWNER_CHAT")
            if msgs and chat:
                from cnq.terminal import notify
                (send or notify.send)("\n".join(msgs[:6]), chat=str(chat))
            b4 = {c: [list(r) for r in rows[-60:]] for (c, tf), rows in bars.items() if tf == "4h"}
            b1 = {}
            for c in ("BTC", "ETH", "SOL"):                  # 03.12: the 1h structure (the rebound shows here first)
                try:
                    d = okx("/api/v5/market/candles", instId=f"{c}-USDT-SWAP", bar="1H", limit=72) or []
                    b1[c] = sorted([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in d if len(r) < 9 or str(r[8]) == "1")
                except Exception:  # noqa: BLE001
                    pass
            with self.lock:
                st = self._load()
                st["patterns"] = {"t": now, "seen": seen, "flags": found}
                st["bars4h"] = b4
                st["bars1h"] = b1
                self._save("state.json", st)
            self._save("patterns.json", {"t": now, "flags": found})
            self.patterns_err = None
            return {"flags": found, "msgs": msgs}
        except Exception as e:  # noqa: BLE001
            self.patterns_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    def _feed_break(self, p, now):
        """a confirmed 4h / 1d close beyond the level → a confirmed «pattern break» shock the paper desks read (Ситуация сейчас,
        the breakdown desk's news variant); the real guard acts on it only if news_guard_1203 is armed"""
        bear = p["status"] == "broken_down"
        s = {"id": f"pat-{p['id']}", "source": "patterns", "title": f"BTC {p['tf']} {p['kind']} {p['status']} {p['level']}",
             "title_ru": f"пробой фигуры на BTC {p['tf']}: {p['kind']}", "category": "pattern_break",
             "direction": "bear" if bear else "bull", "severity": 4, "seen_t": now, "confirmed": now, "btc_at": p["close"],
             "btc_move": None, "published": None, "link": None, "levels": {"level": p["level"], "target": p["target"]}}
        with self.news.lock:
            ns = self.news._load("state.json") or {"seen": [], "shocks": [], "ring": [], "posts": []}
            if any(x.get("id") == s["id"] for x in ns.get("shocks") or []):
                return
            ns["shocks"] = (ns.get("shocks") or []) + [s]
            self.news._save("state.json", ns)
        self.news.chain({"step": "pattern_break", "id": s["id"], "level": p["level"], "target": p["target"]})

    # ── 03.12 17:21: the «за / против» criteria board (config/criteria.json), every 15 min, owner-only ─────────────────────────
    def tick_criteria(self, now=None, inputs=None):
        from cnq.agents import criteria_scorer as CS
        now = int(now or time.time() * 1000)
        st = self._load()
        if inputs is None and now - int((st.get("criteria") or {}).get("t") or 0) < 15 * 60_000:
            return None
        try:
            if inputs is None:
                I = {}
                ns = (self.news._load("state.json") if self.news else None) or {}
                I["shocks"], I["voice_shocks"] = ns.get("shocks") or [], ns.get("voice_shocks") or []
                I["vel_hits"] = [[h.get("t"), h.get("tier"), h.get("dir")] for h in st.get("hits") or []]
                I["patterns"] = (st.get("patterns") or {}).get("flags") or []
                I["bars4h"] = st.get("bars4h") or {}
                I["bars1h"] = {}
                for c in ("BTC", "ETH", "SOL"):                  # the 1h bars fresh every 15 min (the structure moves fast)
                    try:
                        d = okx("/api/v5/market/candles", instId=f"{c}-USDT-SWAP", bar="1H", limit=72) or []
                        I["bars1h"][c] = sorted([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in d
                                                if len(r) < 9 or str(r[8]) == "1")
                    except Exception:  # noqa: BLE001
                        pass
                    if not I["bars1h"].get(c) and (st.get("bars1h") or {}).get(c):     # the fetch failed → the hourly pass's bars
                        I["bars1h"][c] = st["bars1h"][c]
                if not I["bars4h"]:                       # before the first hourly pattern pass: fetch the 4h bars here
                    for c in ("BTC", "ETH", "SOL"):
                        try:
                            d = okx("/api/v5/market/candles", instId=f"{c}-USDT-SWAP", bar="4H", limit=60) or []
                            I["bars4h"][c] = sorted([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in d
                                                    if len(r) < 9 or str(r[8]) == "1")
                        except Exception:  # noqa: BLE001
                            pass
                I["btc"] = st.get("btc")
                for p in (os.path.join(os.path.dirname(os.path.dirname(self.dir)), "web", "factors.json"),
                          os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "web", "factors.json")):
                    try:
                        with open(p, encoding="utf-8") as f:
                            I["factors"] = json.load(f)
                        break
                    except (OSError, ValueError):
                        continue
            else:
                I = inputs
            b = CS.evaluate(I, now)
            b["short_ru"] = CS.short_ru(b)
            others = {c: CS.evaluate(I, now, None, c) for c in ("ETH", "SOL")}     # 03.12: the ETH / SOL boards
            for c, x in others.items():
                x["short_ru"] = CS.short_ru(x)
            b["others"] = others
            self._save("criteria.json", b)
            try:                                       # 03.12: the «прогноз» object (every 15 min; once a day into the inbox)
                from cnq.agents import forecast as FC
                fc = FC.build(b, now, I.get("btc"), st.get("levels") or (self._load_json("velocity.json") or {}).get("levels"),
                              I.get("patterns"), I.get("factors"), others, (I.get("bars4h") or {}).get("BTC"), (I.get("bars1h") or {}).get("BTC"))
                try:                                   # 06.12 (owner): the «толпа vs крупные» line (cnq/agents/crowd), information only
                    cw = self._load_json(os.path.join("..", "crowd", "crowd.json")) or {}
                    cl_ = (((cw.get("doc") or {}).get("coins") or {}).get("BTC") or {}).get("line_ru")
                    if cl_ and now - int(cw.get("t") or 0) < 30 * 60_000:
                        fc["crowd_ru"] = cl_
                        fc["text_ru"] = (fc.get("text_ru") or "") + "\n" + cl_
                except Exception:  # noqa: BLE001
                    pass
                fc["sanity"] = FC.sanity(fc)
                self._save("forecast.json", fc)
                if fc["sanity"]:                       # 03.12 (coordinator): an insane forecast never reaches the inbox
                    raise ValueError("forecast sanity: " + "; ".join(fc["sanity"])[:120])
                day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000 + 2 * 3600))
                q = os.path.join(os.path.dirname(self.dir), "inbox_queue.jsonl")
                posts = []
                if st.get("forecast_ver") != FC.VERSION:       # the forecast logic changed → one recomputed block
                    posts.append({"id": f"forecast-ver:{FC.VERSION}", "source": "прогноз пересчитан", "text": fc["text_ru"]})
                    st["forecast_ver"] = FC.VERSION
                # 04.12: hysteresis — the reported side changes only past ±0.3 held for 2 runs (no bear ↔ neutral flapping)
                lean_prev = st.get("forecast_lean")
                side, st["forecast_pending"], changed = FC.stable_side(lean_prev, st.get("forecast_pending"), float(fc.get("score") or 0))
                st["forecast_lean"] = side
                change = f"Сторона сменилась: {lean_prev} → {side}. " if changed else ""
                daily = time.gmtime(now / 1000 + 2 * 3600).tm_hour >= 7 and (st.get("forecast_inbox") or "") != day
                if daily:                                      # the daily block carries the change line too — never two identical blocks
                    posts.append({"id": f"forecast:{day}", "source": "прогноз дня", "text": change + fc["text_ru"]})
                    st["forecast_inbox"] = day
                elif changed:
                    posts.append({"id": f"forecast-change:{lean_prev}>{side}:{now // 900_000}", "source": "прогноз изменился",
                                  "text": change + fc["text_ru"]})
                import hashlib
                for x in posts:
                    h = hashlib.sha1(x["text"].encode()).hexdigest()[:12]
                    if x["source"] != "прогноз дня" and h == st.get("forecast_last_h"):
                        continue                                 # the same text as the last block → not again
                    st["forecast_last_h"] = h
                    with open(q, "a", encoding="utf-8") as f:
                        f.write(json.dumps({**x, "t": now, "level": "обычно"}, ensure_ascii=False) + "\n")
            except Exception as e:  # noqa: BLE001
                self.criteria_err = f"forecast {type(e).__name__}: {str(e)[:60]}"
            keep = {k: st.get(k) for k in ("forecast_inbox", "forecast_lean", "forecast_ver", "forecast_pending", "forecast_last_h")}
            with self.lock:
                st = self._load()
                st["criteria"] = {"t": now, "score": b["score"]}
                for k_, v_ in keep.items():
                    if v_ is not None or k_ == "forecast_pending":
                        st[k_] = v_
                self._save("state.json", st)
            self.criteria_err = None
            return b
        except Exception as e:  # noqa: BLE001
            self.criteria_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    def tick_criteria_gen(self, now=None, llm=None):
        """once a week: the LLM brainstorms new candidate criteria from the week's shocks / hits and the library → candidates.json
        (status untested; merged into config/criteria.json and queued for the TA / factor tests by the research sessions)"""
        now = int(now or time.time() * 1000)
        st = self._load()
        if llm is None and now - int((st.get("crit_gen") or {}).get("t") or 0) < 7 * 86_400_000:
            return None
        try:
            if llm is None:
                from cnq.agents.llm import LLM
                llm = LLM(max_tokens=1200, timeout=60)
                if not getattr(llm, "available", False):
                    return None
            from cnq.agents import criteria_scorer as CS
            lib = CS.library()
            ns = (self.news._load("state.json") if self.news else None) or {}
            ctx = {"existing": [c["name_ru"] for c in lib["criteria"]],
                   "week_shocks": [str(s.get("title_ru") or s.get("title"))[:100] for s in (ns.get("shocks") or [])[-20:]],
                   "week_hits": [[h.get("tier"), h.get("dir")] for h in (st.get("hits") or [])[-20:]]}
            sysm = ("Ты исследователь крипторынка. Предложи до 8 НОВЫХ проверяемых критериев (не повторяя существующие): JSON "
                    "{\"criteria\": [{\"id\": латиница_snake, \"name_ru\", \"category\": news|on-chain|derivatives|flows|macro|sentiment|TA|pattern|velocity, "
                    "\"how\": формула и порог на бесплатных данных, \"direction\": bull|bear|context, \"horizon\": 15m|4h|24h|72h, \"why_ru\"}]}. "
                    "Только то, что можно проверить на 2 годах истории. Без выдумок о фактах.")
            r = llm.json(sysm, json.dumps(ctx, ensure_ascii=False)) or {}
            cands = [{**c, "status": "untested", "weight": 0.0, "t": now, "by": "llm"} for c in (r.get("criteria") or []) if isinstance(c, dict) and c.get("id")]
            old = []
            try:
                with open(os.path.join(self.dir, "criteria_candidates.json"), encoding="utf-8") as f:
                    old = json.load(f)
            except (OSError, ValueError):
                pass
            have = {c.get("id") for c in old} | {c["id"] for c in lib["criteria"]}
            old += [c for c in cands if c["id"] not in have]
            self._save("criteria_candidates.json", old[-200:])
            with self.lock:
                st = self._load()
                st["crit_gen"] = {"t": now, "added": len([c for c in cands if c["id"] not in have])}
                self._save("state.json", st)
            return cands
        except Exception as e:  # noqa: BLE001
            self.criteria_err = f"gen {type(e).__name__}: {str(e)[:60]}"
            return None

    # ── 03.12 20:21: hourly re-entry points while the owner's longs are flat (a proposal in the inbox, never an order) ───────────
    def tick_setups(self, now=None, bars1h=None, flat=None):
        from cnq.agents import setups_long as SL
        now = int(now or time.time() * 1000)
        st = self._load()
        if bars1h is None and now - int((st.get("setups") or {}).get("t") or 0) < 55 * 60_000:
            return None
        try:
            if flat is None:
                oe = {}
                try:
                    with open(os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "owner_entry.json"), encoding="utf-8") as f:
                        oe = json.load(f)
                except (OSError, ValueError):
                    pass
                rn = oe.get("runners") or {}
                flat = bool(rn) and all(v.get("closed") for v in rn.values())
            out = []
            if flat:
                for c in ("BTC", "ETH", "SOL"):
                    rows = (bars1h or {}).get(c)
                    if rows is None:
                        d = okx("/api/v5/market/candles", instId=f"{c}-USDT-SWAP", bar="1H", limit=96) or []
                        rows = sorted([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in d if len(r) < 9 or str(r[8]) == "1")
                    s_ = SL.find(c, rows, (st.get("bars4h") or {}).get(c), (st.get("patterns") or {}).get("flags"))
                    if s_:
                        out.append(s_)
            if out and SL.allowed():                   # 03.12 (lead): only a setup with a positive 2-year expectancy reaches the owner
                q = os.path.join(os.path.dirname(self.dir), "inbox_queue.jsonl")
                with open(q, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"id": f"setups:{now // 3_600_000}", "t": now, "source": "точки входа", "level": "обычно",
                                        "text": "Лонги владельца сейчас закрыты. Предложения (не авто-вход): " + " ".join(SL.text(x) for x in out) + " " + SL.EVIDENCE_RU},
                                       ensure_ascii=False) + "\n")
            with self.lock:
                st = self._load()
                st["setups"] = {"t": now, "n": len(out), "flat": flat}
                self._save("state.json", st)
            return out
        except Exception as e:  # noqa: BLE001
            self.setups_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    def _load_json(self, name):
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def forecast(self):
        d = self._load_json("forecast.json")
        return (200, {"name": "forecast", "data": d}) if d else (503, {"error": "no_data", "last_error": getattr(self, "criteria_err", None)})

    def criteria(self):
        try:
            with open(os.path.join(self.dir, "criteria.json"), encoding="utf-8") as f:
                return 200, {"name": "criteria", "data": json.load(f)}
        except (OSError, ValueError):
            return 503, {"error": "no_data", "last_error": getattr(self, "criteria_err", None)}

    def desk(self):
        try:
            with open(os.path.join(self.dir, "velocity.json"), encoding="utf-8") as f:
                return 200, {"name": "velocity", "data": json.load(f)}
        except (OSError, ValueError):
            return 503, {"error": "no_data", "last_error": self.last_err}

    def tick_pump(self, now=None, tickers=None, candles=None):
        """04.12: the «новостной импульс» PAPER desk (cnq/agents/pump_desk), every 15 min; entries / exits → the inbox"""
        from cnq.agents import pump_desk as PD
        now = int(now or time.time() * 1000)
        p = os.path.join(self.dir, "pump_desk.json")
        try:
            with open(p, encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError):
            st = {}
        if tickers is None and now - int(st.get("t") or 0) < 15 * 60_000:
            return None
        try:
            tk = tickers if tickers is not None else (okx("/api/v5/market/tickers", instType="SWAP") or [])

            def cnd(coin):
                if candles is not None:
                    return candles(coin)
                d = okx("/api/v5/market/candles", instId=f"{coin}-USDT-SWAP", bar="1H", limit=100) or []
                return sorted([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in d if len(r) < 9 or str(r[8]) == "1")
            q = os.path.join(os.path.dirname(self.dir), "inbox_queue.jsonl")

            def inbox(text):
                import hashlib
                with open(q, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"id": "pump:" + hashlib.sha1(text.encode()).hexdigest()[:12], "t": now, "source": "новостной импульс",
                                        "level": "обычно", "text": text}, ensure_ascii=False) + "\n")
            out = PD.step(st, now, tk, cnd, inbox)
            st["t"] = now
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False)
            os.replace(p + ".tmp", p)
            self.pump_err = None
            return out
        except Exception as e:  # noqa: BLE001
            self.pump_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    def tick_wallets(self, now=None, post=None, send=None, wallets=None):
        """24.12 (owner «Да, следи»): the owner's watched Hyperliquid wallets (cnq/agents/wallet_watch), every 10 min — info only"""
        from cnq.agents import wallet_watch as WW
        now = int(now or time.time() * 1000)
        p = os.path.join(self.dir, "wallet_watch.json")
        try:
            with open(p, encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError):
            st = {}
        if now - int(st.get("t") or 0) < WW.WATCH_MS:
            return None
        chat = self.news.owner_chat() if self.news else os.environ.get("CNQ_TG_OWNER_CHAT")

        def owner(txt):
            if send is not None:
                return send(txt)
            if not chat:
                return False
            from cnq.terminal import notify
            return notify.send(txt, chat=str(chat))
        try:
            out = WW.tick(st, now, wallets, post or WW._post, owner)
            st["t"] = now
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False)
            os.replace(p + ".tmp", p)
            return out
        except Exception as e:  # noqa: BLE001
            self.wallets_err = f"{type(e).__name__}"
            return None

    def tick_hitlog(self, now=None):
        """06.12: the 30-day detector hit log for the research loop's post-mortem (cnq/api/hitlog.py); read-only towards the detectors"""
        from cnq.api import hitlog as HL
        try:
            nd = self.news.dir if self.news else None
            rd = lambda d, n: (json.load(open(os.path.join(d, n), encoding="utf-8")) if d and os.path.exists(os.path.join(d, n)) else {})  # noqa: E731
            ent = HL.collect(rd(self.dir, "velocity.json"), rd(nd, "news_shock.json"), rd(nd, "state.json"), rd(self.dir, "patterns.json"),
                             int(now or time.time() * 1000), rd(os.path.join(os.path.dirname(self.dir), "crowd"), "crowd.json"))
            return HL.merge(os.path.join(self.dir, "hitlog.jsonl"), ent, now)
        except Exception as e:  # noqa: BLE001
            self.hitlog_err = f"{type(e).__name__}"
            return None

    def tick_quantum(self, now=None, news=None, px=None, candles=None):
        """04.12 (owner 17:42): the «квантовая тема» PAPER desk (cnq/agents/quantum), every 15 min"""
        from cnq.agents import quantum as QT
        now = int(now or time.time() * 1000)
        p = os.path.join(self.dir, "quantum_desk.json")
        try:
            with open(p, encoding="utf-8") as f:
                st = json.load(f)
        except (OSError, ValueError):
            st = {}
        if news is None and now - int(st.get("t") or 0) < 15 * 60_000:
            return None
        try:
            bq = QT.basket()
            if news is None:
                ns = (self.news._load("state.json") if self.news else None) or {}
                news = ns.get("quantum") or []
            if px is None:
                px = {r["instId"].split("-")[0]: float(r["last"]) for r in okx("/api/v5/market/tickers", instType="SWAP") or []
                      if r["instId"].endswith("-USDT-SWAP")}

            def cnd(coin):
                if candles is not None:
                    return candles(coin)
                d = okx("/api/v5/market/candles", instId=f"{coin}-USDT-SWAP", bar="1H", limit=100) or []
                return sorted([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in d if len(r) < 9 or str(r[8]) == "1")
            q = os.path.join(os.path.dirname(self.dir), "inbox_queue.jsonl")

            def inbox(text):
                import hashlib
                with open(q, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"id": "qd:" + hashlib.sha1(text.encode()).hexdigest()[:12], "t": now, "source": "квант-стол",
                                        "level": "обычно", "text": text}, ensure_ascii=False) + "\n")
            out = QT.step(st, now, news, px, cnd, inbox, bq)

            def cnd15(coin):                          # 04.12 17:53: the volume-spike trigger needs the 15m bars with the quote volume
                d = okx("/api/v5/market/candles", instId=f"{coin}-USDT-SWAP", bar="15m", limit=100) or []
                return sorted([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7] if len(r) > 7 else r[5])]
                              for r in d if len(r) < 9 or str(r[8]) == "1")

            def inbox_v(text):
                import hashlib
                with open(q, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"id": "qv:" + hashlib.sha1(text.encode()).hexdigest()[:12], "t": now, "source": "квант-объём",
                                        "level": "обычно", "text": text}, ensure_ascii=False) + "\n")
            if candles is None:
                out["vol"] = QT.vol_step(st, now, cnd15, inbox_v, bq)
            st["t"] = now
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False)
            os.replace(p + ".tmp", p)
            return out
        except Exception as e:  # noqa: BLE001
            self.quantum_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    def start(self):
        def loop():
            while True:
                self.tick()
                self.tick_impulse()
                self.relay()
                self.reentry()
                self.tick_patterns()
                self.tick_criteria()
                self.tick_criteria_gen()
                self.tick_setups()
                self.tick_pump()
                self.tick_quantum()
                self.tick_hitlog()
                self.tick_wallets()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="velocity").start()


def ev_r(rets):
    return {k: (round(v, 2) if v is not None else None) for k, v in rets.items()}
