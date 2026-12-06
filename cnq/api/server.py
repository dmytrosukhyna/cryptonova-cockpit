"""CRYPTO NOVA API v2 — the 2.0 app's own small backend, next to the engine on the server (stdlib HTTP + PyJWT).

nginx: app.crypto-capital.app/v2/ → http://127.0.0.1:8090/v2/  (deploy/api/README.md). The old Java backend stays as it is.

Public (no login):  GET /v2/health · GET /v2/agent/selftest (one real NOVA call per 10 min, see _selftest) · GET /v2/home (= app_home.json, fresh every minute) · GET /v2/feed/<name>
                    · POST /v2/tts {text, lang} → audio/mpeg, GET /v2/tts/<key>.mp3 (build 46: NOVA's male voice on the server,
                    /v2/home "report".audio_url — cnq/api/tts.py)
                    (/v2/home also carries "news": «Главные новости рынка» from web/decision.json in the request's language — cnq/api/home_news.py)
                    (/v2/feed/nova = web/nova.json: NOVA's greeting, starter questions and topics — see cnq/api/nova.py)
                    ?lang=en|ru|uk|el|es (20.10, the app's language): web/<name>.<lang>.json when it exists, else <name>.json
                    (Russian); missing / unknown lang → ru. POST /v2/agent takes "lang" in its body the same way.
With the Firebase ID token («Authorization: Bearer …»):
  POST /v2/me        profile + settings + piggy + lesson progress + AI-agent allowance (creates the user on first call)
  PUT  /v2/prefs     notification switches (trades, news, piggy, brief)
  PUT  /v2/piggy     the free demo piggy bank: amount, how often, goal, mode, start day
  PUT  /v2/progress  lessons done, quiz scores, XP
  POST /v2/push      the phone's FCM token
  POST /v2/agent     a question to NOVA (free: 5 a day, real account connected: 100) — {"q", "ctx"?, "lang"?}; always 200 with
                     an answer in that language, see Api._agent
  POST /v2/vip/check BingX UID → invited by our link and deposited → VIP
  POST /v2/portfolio/parse   build 45 «Разбор портфеля»: the raw file (≤ 10 MB: CSV / XLSX / PDF / screenshot) → the coins found
                             (cnq/api/pf_parse.py); POST /v2/portfolio/review {"holdings", "lang"} → the review by the system's
                             rules (cnq/api/pf_review.py). In memory only: no file, no row, no log line with the content.
                             GET /v2/portfolio/caps (public) → which inputs work (screenshots only with a vision model)
  GET  /v2/spot/top          build 45 «Топ-10 монет на заметку» (public): web/ideas.json's first 10 «можно брать / добрать / на
                             небольшую сумму», a reason each in ?lang=, held by «CRYPTO NOVA портфель», on OKX / BingX spot (cnq/api/spot_top.py)
  DELETE /v2/me      delete the account: every row on our server + the Firebase login (Apple 5.1.1(v))
The owner's admin panel (web/admin.html), its own token CNQ_ADMIN_TOKEN, not Firebase: /v2/admin/* — see cnq/api/console.py.
28.10 — the owner's ONE sign-in for the closed panel cryptonova.vip (cnq/api/owner_auth.py): /v2/auth/* (Firebase email + password /
Apple / Google → an owner session; passkeys = Face ID / Touch ID), and with that session (Authorization: Bearer cno_…):
  GET /v2/owner/overview     who is signed in + the headline of each private section (cnq/api/owner_data.py)
  GET /v2/owner/myspot       «Мой портфель · OKX» — decrypted on the server with MYSPOT_PASS from /etc/cnq.env (read-only)
  GET /v2/owner/ivan         «Иван тест» — decrypted on the server with IVAN_PASS (view-only: a strategy under test)
  /v2/admin/*                accepts the owner session as well as CNQ_ADMIN_TOKEN.
Demo only until 2.1; nothing here places orders or holds money."""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import shutil
import re
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.etree import ElementTree as ET
from urllib.parse import parse_qs, urlsplit

from cnq.agents.i18n import DEFAULT, LANGS, file_name, norm_lang, polish, polish_doc
from cnq.agents.llm import LLM, PROVIDERS

from . import access as access_codes, bingx, coin_verdict, console as admin_console, home_news, nova, owner_auth, owner_data, pf_parse, \
    pf_review, spot_top, tts
from . import my_calls as my_calls_api
from . import manual_desk as manual_desk_api
from . import ivan_tests as ivan_tests_api, peter as peter_desk, peter_cloud, reversal as reversal_api, listing_short as listing_short_api, smart_alts as smart_alts_api
from . import levels as levels_api
from . import qm as qm_api
from . import levels_lab as levels_lab_api
from . import improver as improver_api
from . import weekend as weekend_api
from . import dca as dca_api
from . import virtual as virtual_api
from . import crowd as crowd_api
from . import dca_safe as dca_safe_api
from . import breakdown as breakdown_api
from . import situation as situation_api
from . import news_shock as news_shock_api
from . import velocity as velocity_api
from . import experiments as experiments_api
from . import hacks as hacks_api
from .auth import AuthError, FirebaseVerifier
from .store import Store

VERSION = "2.0.0"
FEEDS = {"app_home", "app_btc", "academy", "app_portfolio", "app_signals", "markets", "nova"}
LIMIT = {"free": 5, "vip": 100}
MAX_BODY = 16 * 1024
# 28.10 (build 46, owner: «в закрытой системе AI не отвечает»): the panel's chat (POST /v2/admin/nova) sends the panel's context —
# 12.7 KB measured on 28.10 (nova-panel-probe), so a busier market (more news, events, positions) crossed the 16 KB cap: the API
# answered 413 with the portfolio-file sentence «Файл больше 10 МБ». Its own cap now, under nginx's 32 KB (above that nginx answers
# an HTML 413 without CORS and the browser reports «нет связи»); the panel also trims its context to fit (web/app.html ctxForAI).
PANEL_MAX_BODY = 30 * 1024
# NOVA's model call (20.10: «Сколько я заработал?» failed — the reasoning model spent 506 of max_tokens=600 on hidden thinking,
# the answer came back cut or empty → 503 → the app said «проверьте интернет»). Low reasoning effort + room for the answer, and a
# time budget that fits the app (60 s) and nginx (proxy_read_timeout 60 s): ≤ 20 s per call, ≤ 6 s pause before one 429 retry.
AGENT_LLM = {"max_tokens": 800, "timeout": 20.0, "max_wait_429": 6.0, "reasoning_effort": "low"}
AGENT_TEMPERATURE = 0.6
# a feed the engine rewrites every minute: its translation is served only while it is as fresh as the Russian file (a language
# file left behind by a stopped writer must not show old trades); static feeds (academy, nova) are served whatever their age
LIVE_FEEDS = {"app_home"}
LANG_STALE_S = 600


def agent_llm() -> LLM:
    """NOVA's model. CNQ_NOVA_LLM_KEY (+ optional CNQ_NOVA_LLM_PROVIDER, CNQ_NOVA_LLM_MODEL) gives NOVA its own key and quota, e.g.
    a paid plan; without it NOVA shares the engine's CNQ_LLM_* key (the free groq plan limits tokens per minute)."""
    key = os.environ.get("CNQ_NOVA_LLM_KEY")
    if not key:
        return LLM(**AGENT_LLM)
    prov = (os.environ.get("CNQ_NOVA_LLM_PROVIDER") or os.environ.get("CNQ_LLM_PROVIDER") or "groq").lower()
    prov = prov if prov in PROVIDERS else "groq"
    return LLM(api_key=key, provider=prov, model=os.environ.get("CNQ_NOVA_LLM_MODEL") or PROVIDERS[prov]["model"], **AGENT_LLM)


def vision_config(llm=None) -> dict | None:
    """build 45: the model that reads a screenshot. CNQ_VISION_LLM_KEY (+ CNQ_VISION_LLM_PROVIDER, default gemini, and
    CNQ_VISION_LLM_MODEL) gives it its own key; without it NOVA's own model is used when it can see images (Gemini, Claude,
    Llama 4 …). NOVA's model on 22.10 is openai/gpt-oss-120b — text only, so screenshots are off until a key is set."""
    key = os.environ.get("CNQ_VISION_LLM_KEY")
    if key:
        prov = (os.environ.get("CNQ_VISION_LLM_PROVIDER") or "gemini").lower()
        if prov not in PROVIDERS:
            return None
        model = os.environ.get("CNQ_VISION_LLM_MODEL") or PROVIDERS[prov]["model"]
    elif isinstance(llm, LLM) and llm.key:
        prov, model, key = llm.provider, llm.model, llm.key
    else:
        return None
    if not pf_parse.VISION_RE.search(model or ""):
        return None
    return {"provider": prov, "model": model, "key": key, "url": PROVIDERS[prov]["url"], "style": PROVIDERS[prov]["style"]}


def _day() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


REPORT_KEEP_S = 20 * 60      # build 50: how long the last report with a ready voice is served while a newer one is being made


class Api:
    def __init__(self, store: Store, verifier: FirebaseVerifier, web_dir: str, llm=None, bingx_fetch=None, admin=None,
                 knowledge: nova.Knowledge | None = None, console: admin_console.Console | None = None,
                 news: home_news.HomeNews | None = None):
        self.store, self.verifier, self.web, self.llm, self.bingx_fetch = store, verifier, web_dir, llm, bingx_fetch
        # build 44: «Главные новости рынка» on Home — the desk's top stories, translated once by NOVA's model and kept on disk
        # next to the API's other data (<run>/data/news_i18n.json, git-ignored)
        self.news = news or home_news.HomeNews(web_dir, os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "news_i18n.json"), llm)
        self.admin = admin                       # Firebase Admin (deletes the login with the account)
        self.console = console or admin_console.Console(store, web_dir)   # the owner's admin panel, /v2/admin/*
        self.access = access_codes.AccessCodes(store)          # 22.10: guest access codes, checked here (no public hash file)
        self.console.access = self.access
        # 28.10: the owner's one sign-in (Firebase → owner session, passkeys) and his private sections, decrypted on the server
        self.owner_auth = owner_auth.OwnerAuth(store, verifier)
        self.console.owner_auth = self.owner_auth            # /v2/admin/* accepts the owner session too
        self.owner_data = owner_data.OwnerData(web_dir)
        # 11.11: «Питер» — MT5 gold trader, observation only (cnq/api/peter.py); its data stays in <run>/data/peter, never in web/
        self.peter = peter_desk.Peter(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "peter"), web_dir=web_dir)
        # 11.11: the paper test desk «Разворот» — owner-only, kept in <run>/data/reversal, never in web/ (cnq/api/reversal.py)
        self.reversal = reversal_api.Reversal(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "reversal"), web_dir)
        # 12.11: the paper test desk «Шорт листингов» — owner-only, kept in <run>/data/listing_short (cnq/api/listing_short.py)
        self.listing_short = listing_short_api.ListingShort(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "listing_short"))
        # 13.11: the paper test desk «Альты от китов» — owner-only, kept in <run>/data/smart_alts (cnq/api/smart_alts.py)
        # 13.11: «Иван · тест-стратегии» — Ivan's Bybit demo accounts, read-only keys, observation + paper copy (cnq/api/ivan_tests.py)
        self.ivan_tests = ivan_tests_api.IvanTests(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "ivan_tests"), web_dir=web_dir)
        # 19.11: «Мои прогнозы (Дмитрий)» — the owner's paper calls, owner-only, <run>/data/my_calls (cnq/api/my_calls.py)
        self.my_calls = my_calls_api.MyCalls(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "my_calls"), web_dir)
        # 19.11: «Ручной стол (Дмитрий)» — the owner's semi-manual PAPER desk, <run>/data/manual_desk (cnq/api/manual_desk.py)
        self.manual = manual_desk_api.ManualDesk(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "manual_desk"), web_dir)
        from . import manual_market
        self.manual_market = manual_market.Market(self.manual, web_dir)
        self.manual_walls = manual_market.Walls(self.manual)
        self.manual.walls = self.manual_walls
        self.smart_alts = smart_alts_api.SmartAlts(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "smart_alts"), web_dir)
        # 19.11: the paper test desk «Торговля от уровней» — owner-only, kept in <run>/data/levels (cnq/api/levels.py)
        self.levels = levels_api.Levels(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "levels"))
        # 26.11 (owner «да»): the paper test desk «Квазимодо 4ч · лонг · 3R» — owner-only, kept in <run>/data/qm (cnq/api/qm.py)
        self.qm = qm_api.QM(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "qm"))
        # 27.11 (owner): «Уровни · лаборатория» — paper variants of the levels desk, owner-only, <run>/data/levels_lab
        self.levels_lab = levels_lab_api.LevelsLab(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "levels_lab"))
        # 27.11 (owner 09:38): the daily desk improver (diagnosis → logical fixes → tested children), paper only
        self.improver = improver_api.Improver(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data"))
        # 29.11 (owner): «Выходные → понедельник (тест)» — paper, owner-only, <run>/data/weekend
        self.weekend = weekend_api.Weekend(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "weekend"))
        # 01.12 (owner): DCA bot desks d1–d4 — paper, owner-only, <run>/data/dca; never the real account
        self.dca = dca_api.Dca(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "dca"))
        # 06.12 20:50 (owner): «толпа vs крупные» — the 5-minute crowd / large-trader logger (research only, never trades)
        self.crowd = crowd_api.Crowd(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "crowd"), web_dir)
        self.virtual = virtual_api.Virtual(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "virtual"), web_dir,
                                           os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "dca"))   # 04.12 18:57: demo only
        # 02.12 (owner): DCA desks with a safety system (minute kill switch) — paper, owner-only, <run>/data/dca_safe
        self.dca_safe = dca_safe_api.DcaSafe(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "dca_safe"))
        # 03.12 (owner): «Пробой вниз · шорт (тест)» — paper, owner-only
        self.breakdown = breakdown_api.Breakdown(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "breakdown"))
        # 03.12 (owner 12:36): «Ситуация сейчас (тест)» — an adaptive stance, paper, owner-only
        self.situation = situation_api.Situation(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "situation"), web_dir)
        # 03.12 (owner 13:51): the news-shock analytics unit — every 2 min; paper actions, a proposal for real, urgent posts
        self.news_shock = news_shock_api.NewsShock(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "news_shock"), web_dir)
        # 03.12 (owner 14:03): the price-velocity watchdog — every minute, independent of news (T1 «внимание» / T2 «тревога»)
        self.velocity = velocity_api.Velocity(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "velocity"), self.news_shock)
        # 22.11 (owner 16:18): the experiment program — paper variants of the whale stream + the daily strategy board, owner-only
        self.experiments = experiments_api.Experiments(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data"), web_dir)
        # 20.11: the paper test desk «Взломы → шорт» — owner-only, kept in <run>/data/hacks (cnq/api/hacks.py)
        self.hacks = hacks_api.Hacks(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "hacks"))
        self.peter_cloud = peter_cloud.Cloud(self.peter)     # 11.11 option B: read through MetaApi with the investor password
        try:                                     # 11.11: the owner has no shell — the server makes Peter's token itself (never logged)
            self.peter.ensure_token()
        except OSError:
            pass
        self.nova = knowledge or nova.Knowledge()
        self.agent_last: dict | None = None      # the last NOVA call: result + time, shown in /v2/health
        self.selftest: dict | None = None        # GET /v2/agent/selftest: the last real model call on a fixed question
        self.panel_last: dict | None = None      # the last closed-system NOVA call (POST /v2/admin/nova): result + time
        self._selftest_lock = threading.Lock()
        # build 45 «Разбор портфеля»: the system's data, per-user limits (memory only), the screenshot model, the last call's pulse
        self.pf_data = pf_review.Data(web_dir)
        self.pf_parse_limit = pf_review.Limiter(per_window=6, window_s=600, per_day=30)
        self.pf_review_limit = pf_review.Limiter(per_window=10, window_s=600, per_day=40)
        self.vision = vision_config(llm)
        self.vision_reader = pf_parse.vision_holdings    # tests put a fake here
        self.pf_last: dict | None = None         # counts and timing only — never a coin or an amount
        self.listings = spot_top.Listings()      # build 45 «Топ-10 монет на заметку»: OKX / BingX spot coins (background, 12 h)
        # build 46 #6: NOVA's voice on the server (the phone may have no male voice of its language) — cnq/api/tts.py
        self.tts = tts.Tts(os.path.join(os.path.dirname(os.path.abspath(web_dir)), "data", "tts_cache"))
        self._report_ready: dict[str, tuple[float, dict]] = {}       # build 50: language → (since when, the last report with its voice ready)

    # ---------------------------------------------------------------- helpers
    def _data_dir(self) -> str:
        return os.path.join(os.path.dirname(os.path.abspath(self.web)), "data")

    def _dca_real(self) -> dict | None:
        """02.12: the REAL DCA pilot's owner status — written by the autopilot service (WorkingDirectory /var/lib/cnq-okx, user cnq)"""
        for p in (os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "dca_real.json"),
                  os.path.join(os.path.dirname(os.path.abspath(self.web)), "data", "dca_real.json")):
            d = self._read(p)
            if d:
                return d
        return None

    def _read(self, path: str) -> dict | None:
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            return None

    def _feed(self, name: str, lang: str = DEFAULT) -> dict | None:
        """web/<name>.json, or web/<name>.<lang>.json for another language when it exists (else the Russian one)"""
        base = os.path.join(self.web, f"{name}.json")
        if lang != DEFAULT:
            p = os.path.join(self.web, file_name(name, lang))
            try:
                fresh = name not in LIVE_FEEDS or os.path.getmtime(p) >= os.path.getmtime(base) - LANG_STALE_S
            except OSError:
                fresh = os.path.exists(p)
            if fresh:
                d = self._read(p)
                if d is not None:
                    return d
        return self._read(base)

    def _reports(self) -> dict:
        """{key: (text, lang)} of the spoken reports the home feeds carry now (app_home "report")"""
        out = {}
        for lang in LANGS:
            r = (self._feed("app_home", lang) or {}).get("report") or {}
            if r.get("key") and r.get("text"):
                out[str(r["key"])] = (str(r["text"]), str(r.get("lang") or lang))
        return out

    def _with_report_audio(self, d: dict) -> dict:
        """/v2/home: the report's mp3 address (made in the background now, so the first play is instant); null while the server
        has no voice (the app then reads the text with the phone's voice)"""
        r = d.get("report")
        if not isinstance(r, dict) or not r.get("key") or not r.get("text"):
            return d
        ok = self.tts.available()
        if ok:
            # build 50: the report's words change with the live numbers about every minute, and the free voice service refuses now
            # and then — so the last report whose voice is ready is served, its own words with its own mp3, while the newest one is
            # made in the background (for up to REPORT_KEEP_S; after that the newest words go out and the app asks for them)
            lang = norm_lang(r.get("lang") or d.get("lang") or DEFAULT)
            now = time.time()
            if self.tts.has(str(r["key"])):
                last = self._report_ready.get(lang)
                if not last or last[1].get("key") != r["key"]:
                    self._report_ready[lang] = (now, r)
            else:
                self.tts.prewarm(r["text"], lang)
                last = self._report_ready.get(lang)
                if last and now - last[0] < REPORT_KEEP_S and self.tts.has(str(last[1].get("key"))):
                    r = last[1]
        base = (os.environ.get("CNQ_API_PUBLIC") or "https://app.crypto-capital.app").rstrip("/")
        return {**d, "report": {**r, "audio_url": f"{base}/v2/tts/{r['key']}.mp3" if ok else None}}

    def _llm_ready(self) -> bool:
        """cnq.agents.llm.LLM has `available` as a property; test fakes may have it as a method"""
        a = getattr(self.llm, "available", False) if self.llm is not None else False
        try:
            return bool(a() if callable(a) else a)
        except Exception:  # noqa: BLE001
            return False

    def _diag(self) -> dict:
        """20.10: the engine went quiet and nobody could see the server — a small public view of its pulse (no secrets): disk
        space, the age of the engine's status and of the app home, the steps that failed in the last cycle, the last git sync."""
        out: dict = {"now": int(time.time())}
        try:
            du = shutil.disk_usage(self.web)
            out["disk_free_gb"] = round(du.free / 1e9, 2)
            out["disk_used_pct"] = round(du.used / du.total * 100, 1)
        except OSError:
            pass
        try:                                        # the machine's memory and the engine service's own memory account (cgroup v2)
            mi = dict(ln.split(":", 1) for ln in open("/proc/meminfo", encoding="utf-8").read().splitlines() if ":" in ln)
            out["mem_total_mb"] = int(mi["MemTotal"].split()[0]) // 1024
            out["mem_avail_mb"] = int(mi["MemAvailable"].split()[0]) // 1024
        except Exception:  # noqa: BLE001
            pass
        cg = "/sys/fs/cgroup/system.slice/cnq-engine.service"
        for f, key in (("memory.current", "engine_mem_mb"), ("memory.peak", "engine_mem_peak_mb"), ("memory.max", "engine_mem_max_mb")):
            try:
                v = open(os.path.join(cg, f), encoding="utf-8").read().strip()
                out[key] = int(v) // (1024 * 1024) if v.isdigit() else v
            except OSError:
                pass
        try:                                        # every program in the engine service right now, with its memory
            procs = []
            for pid in open(os.path.join(cg, "cgroup.procs"), encoding="utf-8").read().split():
                try:
                    rss = next((int(ln.split()[1]) // 1024 for ln in open(f"/proc/{pid}/status", encoding="utf-8") if ln.startswith("VmRSS:")), 0)
                    cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
                    procs.append({"pid": int(pid), "rss_mb": rss, "cmd": cmd[-90:]})
                except OSError:
                    pass
            out["engine_procs"] = procs
        except Exception:  # noqa: BLE001
            pass
        try:                                        # what fills the account: programs (anon) or the file cache (file, dirty, writeback)
            st = dict(ln.split() for ln in open(os.path.join(cg, "memory.stat"), encoding="utf-8").read().splitlines() if ln.strip())
            out["engine_mem_stat_mb"] = {k: int(st[k]) // (1024 * 1024) for k in ("anon", "file", "file_dirty", "file_writeback", "shmem",
                                                                                  "kernel", "sock") if k in st}
        except Exception:  # noqa: BLE001
            pass
        try:
            ev = dict(ln.split() for ln in open(os.path.join(cg, "memory.events"), encoding="utf-8").read().splitlines() if ln.strip())
            out["engine_oom_kills"] = int(ev.get("oom_kill", 0))
            out["engine_mem_max_hits"] = int(ev.get("max", 0))
        except Exception:  # noqa: BLE001
            pass
        eng = self._read(os.path.join(self.web, "engine.json")) or {}
        if eng.get("asof"):
            out["engine_age_sec"] = round(time.time() - eng["asof"] / 1000)
        out["engine_cycle"] = eng.get("cycle")
        out["engine_cycle_sec"] = eng.get("cycle_sec")
        out["engine_errors"] = eng.get("errors")
        out["engine_err_tail"] = {k: str(v.get("err", ""))[-160:] for k, v in (eng.get("steps") or {}).items() if not v.get("ok")}
        ls = eng.get("last_sync") or {}
        out["last_sync"] = {k: ls.get(k) for k in ("t", "pulled", "pushed", "committed")}
        if ls.get("t"):
            out["last_sync_age_sec"] = round(time.time() - ls["t"] / 1000)
        now = self._read(os.path.join(self.web, "engine_now.json")) or {}
        if now.get("since"):
            out["engine_step"] = now.get("step")
            out["engine_step_sec"] = round(time.time() - now["since"] / 1000)
            out["engine_step_timeout"] = now.get("timeout")
            out["engine_started_age_sec"] = round(time.time() - (now.get("started") or 0) / 1000)
            out["engine_step_rss_mb"] = now.get("rss_mb")
            if now.get("phase"):
                out["engine_phase"] = now.get("phase")
                out["engine_phase_age_sec"] = round(time.time() - (now.get("phase_t") or 0) / 1000)
        crash = self._read(os.path.join(self.web, "engine_crash.json")) or {}
        if crash.get("t"):
            out["engine_crash_age_sec"] = round(time.time() - crash["t"] / 1000)
            out["engine_crash"] = str(crash.get("trace", ""))[-400:]
        for name in ("app_home.json", "paper.json"):
            try:
                out[name + "_age_sec"] = round(time.time() - os.path.getmtime(os.path.join(self.web, name)))
            except OSError:
                pass
        try:                                        # 27.11: is each paper test desk ticking? counts and ages only — no prices, no P&L
            out["paper_pulse"] = self._paper_pulse()
        except Exception:  # noqa: BLE001
            pass
        return out

    def _paper_pulse(self) -> dict:
        now = time.time()
        res = {}
        for key, obj in (("levels", getattr(self, "levels", None)), ("qm", getattr(self, "qm", None))):
            if obj is None:
                continue
            p = os.path.join(obj.dir, "state.json")
            st = self._read(p) or {}
            res[key] = {"age_sec": round(now - os.path.getmtime(p)) if os.path.exists(p) else None, "err": getattr(obj, "last_err", None),
                        "started": st.get("started"), "signals": len(st.get("seen") or []), "pending": len(st.get("pending") or []),
                        "open": len(st.get("open") or []), "closed": len(st.get("closed") or []),
                        "closed_fwd": sum(1 for c in st.get("closed") or [] if not c.get("replay")
                                          and int(c.get("opened_t") or 0) + 3_600_000 > int(st.get("started") or 0))}
            rc = self._read(os.path.join(obj.dir, "risk_copies.json"))
            if rc:
                res[key]["risk_copies"] = {k: {"trades": v.get("trades"), "open": v.get("open")} for k, v in rc.items()}
        ll = getattr(self, "levels_lab", None)
        if ll is not None:
            d = self._read(os.path.join(ll.dir, "levels_lab.json")) or {}
            res["levels_lab"] = {"age_sec": round(now - os.path.getmtime(os.path.join(ll.dir, "levels_lab.json")))
                                 if os.path.exists(os.path.join(ll.dir, "levels_lab.json")) else None, "err": ll.last_err,
                                 "desks": {k: {"trades": v.get("trades"), "open": v.get("open")} for k, v in (d.get("desks") or {}).items()}}
        dc = getattr(self, "dca", None)
        if dc is not None:
            res["dca"] = dc.pulse()
        try:                                          # 02.12: the REAL DCA pilot (cnq/execution/okx_dca.py) — owner-only status
            d_ = self._dca_real() or {}
            res["dca_real"] = {k: d_.get(k) for k in ("t", "mode", "equity", "realized", "upl", "killed", "line")} if d_ else None
            if d_:
                res["dca_real"]["bots"] = [[b.get("inst"), b.get("side"), b.get("filled"), b.get("upl")] for b in d_.get("bots") or []]
                res["dca_real"]["fit"] = {c: (v or {}).get("k") for c, v in (d_.get("fit") or {}).items()}
                res["dca_real"]["alerts"] = (d_.get("alerts") or [])[-3:]
                res["dca_real"]["skips"] = d_.get("skips")
                res["dca_real"]["lead"] = d_.get("lead")
                res["dca_real"]["followers"] = [d_.get("followers"), d_.get("followers_t"), d_.get("followers_pause"), d_.get("followers_raw")]
                res["dca_real"]["ladder_usd"] = {c: (v or {}).get("ladder_usd") for c, v in (d_.get("fit") or {}).items()}
        except Exception:  # noqa: BLE001
            pass
        bk = getattr(self, "breakdown", None)
        if bk is not None:
            d_ = self._read(os.path.join(bk.dir, "breakdown_desk.json")) or {}
            res["breakdown"] = {"err": bk.last_err, **{k: d_.get(k) for k in ("t", "equity", "trades", "win_pct", "sum_r")},
                                "open": len(d_.get("open") or [])}
        nsx = getattr(self, "news_shock", None)
        if nsx is not None:
            d_ = self._read(os.path.join(nsx.dir, "news_shock.json")) or {}
            res["news_shock"] = {"err": nsx.last_err, "t": d_.get("t"), "sources": d_.get("sources"), "latency": d_.get("latency"),
                                 "shocks": [[x.get("source"), x.get("seen_t"), x.get("severity"), x.get("direction"), x.get("confirmed"),
                                             x.get("btc_move"), (x.get("title") or "")[:80]] for x in (d_.get("shocks") or [])[-5:]],
                                 "posts": d_.get("posts"), "voices": d_.get("voices"),
                                 "voice_shocks": [[x.get("voice"), x.get("tone"), x.get("severity"), x.get("seen_t"), x.get("confirmed"), x.get("btc_move"),
                                                   x.get("taker_buy")] for x in (d_.get("voice_shocks") or [])[-5:]]}
        vw = getattr(self, "velocity", None)
        if vw is not None:
            d_ = self._read(os.path.join(vw.dir, "velocity.json")) or {}
            res["velocity"] = {"err": vw.last_err, "t": d_.get("t"), "btc": d_.get("btc"), "rets": d_.get("rets"), "breadth_n": d_.get("breadth_n"),
                               "levels": d_.get("levels"), "hits": [[h.get("t"), h.get("tier"), h.get("dir"), [r.get("rule") for r in h.get("rules") or []]]
                                                                    for h in (d_.get("hits") or [])[-5:]]}
            sp_ = self._read(vw.protect_path() or "") if vw.protect_path() else None
            if sp_:
                # the pulse is public (/v2/diag): no order ids — the trigger, how many orders and the quantity they cover
                cs = sp_.get("core_stops") or {}
                res["spot_protect"] = {"t": sp_.get("t"), "wanted": sp_.get("core_stops_wanted"),
                                       "on_okx": {c: {"px": v.get("px"), "orders": (1 if v.get("algoId") else 0) + len(v.get("lead") or {}),
                                                      "sz": v.get("sz")} for c, v in cs.items()},
                                       "qty": sp_.get("qty"), "missing": sp_.get("missing"),
                                       "fired": {c: {k: r.get(k) for k in ("fired_t", "stop_px")} for c, r in (sp_.get("protect") or {}).items()},
                                       "alerts_n": len(sp_.get("alerts") or []),
                                       "zec_legs": {k: {"status": L.get("status"), "free": L.get("free"),
                                                        "orders": [[o.get("mode"), o.get("state"), o.get("px"), o.get("usd"), o.get("filled"), o.get("avg_px"), o.get("why")]
                                                                   for o in L.get("orders") or []]} for k, L in (sp_.get("plan_legs") or {}).items()}}
            pt_ = self._read(os.path.join(vw.dir, "patterns.json")) or {}
            res["patterns"] = {"err": getattr(vw, "patterns_err", None), "t": pt_.get("t"),
                               "flags": [[f.get("coin"), f.get("tf"), f.get("kind"), f.get("status"), f.get("level"), f.get("target")] for f in pt_.get("flags") or []]}
            oe_ = self._read(os.path.join(os.environ.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "owner_entry.json"))
            if oe_:
                res["owner_entry"] = {"t": oe_.get("t"), "last_check": oe_.get("last_check"),
                                      "fills": {k: [[f.get("coin"), f.get("part"), f.get("filled"), f.get("avg_px"), f.get("stop"), f.get("tp"), f.get("lev"),
                                                     f.get("risk_usd"), f.get("state") or f.get("skip") or f.get("error")] for f in (v or {}).get("fills") or []]
                                                for k, v in (oe_.get("stages") or {}).items()},
                                      "runners": oe_.get("runners")}
            hc_ = self._read(os.path.join(os.path.dirname(os.path.abspath(self.web)), "data", "hacks", "hack_coin.json")) if hasattr(self, "web") else None
            if hc_:
                res["hack_coin"] = {"err": getattr(getattr(self, "hacks", None), "coin_err", None), "eq": hc_.get("equity"), "trades": hc_.get("trades"),
                                    "open": [[o.get("coin"), o.get("role")] for o in hc_.get("open") or []],
                                    "events": [[e.get("t"), e.get("coins"), e.get("opened")] for e in (hc_.get("events") or [])[:5]]}
            cr_ = self._read(os.path.join(vw.dir, "criteria.json")) or {}
            if cr_:
                # owner-only content (03.12 17:21): the public pulse shows that the board runs, not what it says
                fc_ = self._read(os.path.join(vw.dir, "forecast.json")) or {}
                res["criteria"] = {"t": cr_.get("t"), "n": cr_.get("n_criteria"), "active": len(cr_.get("pro") or []) + len(cr_.get("contra") or []),
                                   "err": getattr(vw, "criteria_err", None), "forecast_t": fc_.get("t"), "forecast_sane": not fc_.get("sanity"),
                                   "forecast_issues": [str(x)[:60] for x in (fc_.get("sanity") or [])][:4]}
            i_ = self._read(os.path.join(vw.dir, "impulse_desk.json")) or {}
            res["impulse"] = {"err": getattr(vw, "impulse_err", None), "t": i_.get("t"),
                              **{k: {"tr": x.get("trades"), "eq": x.get("equity"), "r": x.get("sum_r"), "open": [[p.get("coin"), p.get("side")] for p in x.get("open") or []]}
                                 for k, x in (i_.get("desks") or {}).items()}}
        si = getattr(self, "situation", None)
        if si is not None:
            d_ = self._read(os.path.join(si.dir, "situation_desk.json")) or {}
            rp = d_.get("replay") or {}
            b_ = self._read(os.path.join(si.dir, "btcalts_desk.json")) or {}
            res["btcalts"] = {k: {"tr": x.get("trades"), "eq": x.get("equity"), "open": [[p.get("coin"), p.get("side")] for p in x.get("open") or []]}
                              for k, x in (b_.get("desks") or {}).items()}
            res["situation"] = {"err": si.last_err, "last": d_.get("last"), "w": d_.get("weights"), "equity": d_.get("equity"),
                                "trades": d_.get("trades"), "open": len(d_.get("open") or []),
                                "replay": {"hours": [h[:3] for h in rp.get("hours") or []], "open": [[p.get("coin"), p.get("side"), round(p.get("entry") or 0, 4), round(p.get("stop") or 0, 4)] for p in rp.get("open") or []],
                                           "closed": [[c.get("coin"), c.get("side"), c.get("r"), c.get("why")] for c in rp.get("closed") or []], "equity": rp.get("equity")}}
        ds_ = getattr(self, "dca_safe", None)
        if ds_ is not None:
            res["dca_safe"] = ds_.pulse()
        wk = getattr(self, "weekend", None)
        if wk is not None:
            s_ = self._read(os.path.join(wk.dir, "state.json")) or {}
            res["weekend"] = {"err": wk.last_err, "t": s_.get("t"), "open": len(s_.get("open") or []), "closed": len(s_.get("closed") or []),
                              "shadow": len(s_.get("shadow") or []), "next": s_.get("next"), "weeks": {k: {c: (v.get("w_pct") if isinstance(v, dict) else None)
                              for c, v in w.items() if c != "done"} for k, w in list((s_.get("weeks") or {}).items())[-2:]}}
        im = getattr(self, "improver", None)
        if im is not None:
            s_ = self._read(os.path.join(im.root, "improver", "status.json")) or {}
            res["improver"] = {k: s_.get(k) for k in ("day", "desks_seen", "diagnosed", "symptoms", "fixes_tested", "spawned", "killed", "children_alive", "runs_today", "retry", "history")}
            res["improver"]["err"] = im.last_err
        ex = getattr(self, "experiments", None)
        if ex is not None:
            p = os.path.join(ex.dir, "state.json")
            st = self._read(p) or {}
            cnt: dict = {}
            for c in (st.get("open") or []) + (st.get("closed") or []):
                if isinstance(c, dict):
                    cnt[c.get("v")] = cnt.get(c.get("v"), 0) + 1
            res["exp_desks"] = {"age_sec": round(now - os.path.getmtime(p)) if os.path.exists(p) else None, "err": ex.last_err,
                                "trades": {k: cnt.get(k, 0) for k in ("base", "f_level", "f_qm")}}
            fp = os.path.join(ex.root, "exp_factory", "state.json")
            fs = self._read(fp) or {}
            res["factory"] = {"age_sec": round(now - os.path.getmtime(fp)) if os.path.exists(fp) else None,
                              "live_specs": sum(1 for x in fs.get("specs") or [] if x.get("alive")),
                              "trades_by_src": {k: sum(1 for c in (fs.get("open") or []) + (fs.get("closed") or []) if str(c.get("spec", "")).startswith(k + "|"))
                                                for k in ("tgf", "wsw", "hlw", "lvl2", "qmr")}}
        return res

    def _uid(self, headers: dict) -> dict:
        h = headers.get("authorization") or ""
        if not h.lower().startswith("bearer "):
            raise AuthError("no token")
        return self.verifier.verify(h[7:].strip())

    def _allowance(self, uid: str, tier: str) -> dict:
        lim = LIMIT.get(tier or "free", 5)
        used = self.store.used_today(uid, _day())
        return {"limit": lim, "left": max(0, lim - used)}

    @staticmethod
    def _is_owner(email: str | None, verified: bool | None = True) -> bool:
        """build 45 (owner 22.10): the signed-in user is the owner when their email equals CNQ_OWNER_EMAIL (/etc/cnq.env).
        Empty / unset = nobody is the owner. The email itself is never in the repo or the app.
        28.10: and Firebase must have VERIFIED that email — with Email/Password sign-in switched on, anybody could otherwise make an
        unverified password account with the owner's address. Several addresses may be listed, separated by commas."""
        return owner_auth.is_owner(email, verified)

    def _profile(self, uid: str, verified: bool | None = None) -> dict:
        u = self.store.user(uid)
        return {"user": {**{k: u.get(k) for k in ("uid", "email", "name", "tier", "vip_since", "bingx_uid", "created")},
                         "is_owner": self._is_owner(u.get("email"), verified)},
                "prefs": self.store.prefs(uid), "piggy": self.store.piggy(uid), "progress": self.store.progress(uid),
                "agent": self._allowance(uid, u.get("tier") or "free")}

    # ---------------------------------------------------------------- the router
    def handle(self, method: str, path: str, headers: dict, body: bytes) -> tuple[int, dict]:
        url = urlsplit(path)
        path = url.path.rstrip("/")
        lang = norm_lang((parse_qs(url.query).get("lang") or [""])[0])
        if method == "GET" and path == "/v2/health":
            home = self._feed("app_home") or {}
            age = None if not home.get("asof") else round(time.time() - home["asof"] / 1000)
            ready = {"llm": self._llm_ready(),
                     "firebase_admin": bool(getattr(self.admin, "ready", False)),
                     "bingx_partner": bool(os.environ.get("CNQ_BINGX_AGENT_KEY") and os.environ.get("CNQ_BINGX_AGENT_SECRET")),
                     "tts": self.tts.available()}
            return 200, {"ok": True, "version": VERSION, "home_age_sec": age, "ready": ready, "agent_last": self.agent_last,
                         "panel_last": self.panel_last, "news_last": self.news.last, "tts_last": self.tts.last,
                         "tts_install": self.tts.install_state(), "tts_rate": tts.RATE,
                         "portfolio": {"vision": bool(self.vision), "last": self.pf_last},
                         "peter": self.peter.status()}           # 11.11: timestamps only (the MT5 bridge's heartbeat)
        if method == "GET" and path == "/v2/diag":
            return 200, self._diag()
        if method == "GET" and path == "/v2/diag/crowd_hist":    # 06.12: the crowd log at 1 h (public market data) for the tester
            cw = getattr(self, "crowd", None)
            return 200, cw.hist_1h() if cw is not None else {"cols": [], "coins": {}}
        if method == "GET" and path == "/v2/diag/hits":          # 06.12: the 30-day detector hit log (cnq/api/hitlog.py), public like /v2/diag
            from cnq.api import hitlog as HL
            vw = getattr(self, "velocity", None)
            return 200, HL.public(os.path.join(vw.dir, "hitlog.jsonl")) if vw is not None else {"days": 30, "n": 0, "hits": []}
        if method == "GET" and path == "/v2/agent/selftest":
            return 200, self._selftest(lang)
        if method == "GET" and path == "/v2/home":
            d = self._feed("app_home", lang)
            if not d:
                return 503, {"error": "feed_unavailable"}
            # build 44: the caller's country when the proxy in front knows it (Cloudflare CF-IPCountry or nginx geoip → X-Country);
            # the app uses it only to choose which exchange to name (never a BingX link in the EU/EEA). Nothing is stored.
            cc = str(headers.get("cf-ipcountry") or headers.get("x-country") or "").strip().upper()
            if re.fullmatch(r"[A-Z]{2}", cc) and cc not in ("XX", "T1"):
                d = {**d, "geo": {"country": cc}}
            # build 44: «Главные новости рынка» (≤ 5 stories in this language); no stories → no key, the app hides the block
            try:
                news = self.news.feed(lang)
            except Exception as e:  # noqa: BLE001 — the home feed never fails because of the news
                print("home news error:", repr(e)[:200], file=sys.stderr, flush=True)
                news = []
            if news:
                d = {**d, "news": polish_doc(news, lang)}
            d = self._with_report_audio(d)
            return 200, d
        if method == "POST" and path == "/v2/tts":                       # build 46 #6: text → NOVA's male voice (public, per-IP limit)
            try:
                data = json.loads(body.decode() or "{}") if body else {}
            except ValueError:
                return 400, {"error": "bad_json"}
            if not isinstance(data, dict):
                return 400, {"error": "bad_json"}
            ip = str(headers.get("x-real-ip") or headers.get("x-forwarded-for") or "local").split(",")[0].strip()[:64]
            return self.tts.post(data, ip)
        m = re.fullmatch(r"/v2/tts/([0-9a-f]{24})\.mp3", path)
        if method == "GET" and m:
            return self.tts.get_route(m.group(1), self._reports())
        m = re.fullmatch(r"/v2/feed/([a-z_]+)", path)
        if method == "GET" and m:
            if m.group(1) not in FEEDS:
                return 404, {"error": "unknown_feed"}
            d = self._feed(m.group(1), lang)
            return (200, d) if d is not None else (503, {"error": "feed_unavailable"})
        if method == "GET" and path == "/v2/portfolio/caps":            # build 45: which files «Разбор портфеля» reads now
            return 200, {"image": bool(self.vision), "csv": True, "xlsx": True, "pdf": True,
                         "max_mb": pf_parse.MAX_FILE // (1024 * 1024), "exchanges": ["okx", "bingx", "binance"]}
        if method == "GET" and path == "/v2/spot/top":                  # build 45: «Топ-10 монет на заметку» (Spot tab)
            d = polish_doc(spot_top.top(self.pf_data, lang, self.listings.get()), lang)
            return (200, d) if d["rows"] or self.pf_data.get("ideas") else (503, {"error": "feed_unavailable"})
        if method == "POST" and path == "/v2/access/verify":             # 22.10: a guest's access code for cryptonova.vip
            try:
                data = json.loads(body.decode() or "{}") if body else {}
            except ValueError:
                return 400, {"error": "bad_json"}
            ip = str(headers.get("x-real-ip") or headers.get("x-forwarded-for") or "local").split(",")[0].strip()[:64]
            return self.access.verify(str((data or {}).get("code") or "")[:64], ip)
        if method == "POST" and path == "/v2/admin/nova":                # the closed system's NOVA chat through the server's key
            deny = self.console.check(headers)
            return deny if deny else self._panel_nova(body)
        if method == "GET" and path == "/v2/pubkey":                     # 11.11: the key the pipeline seals owner files to (public by nature)
            from cnq import sealed
            try:
                return 200, {"alg": "x25519", "key": sealed.public_key(self._data_dir())}
            except Exception as e:  # noqa: BLE001
                return 503, {"error": "unavailable", "detail": type(e).__name__}
        if method == "POST" and path == "/v2/peter/ingest":              # 11.11: the MT5 bridge (its own token; observation only)
            ip = str(headers.get("x-real-ip") or headers.get("x-forwarded-for") or "local").split(",")[0].strip()[:64]
            return self.peter.ingest(headers, body, ip)
        if path.startswith("/v2/auth/"):                                  # 28.10: the owner's sign-in (cnq/api/owner_auth.py)
            return self.owner_auth.handle(method, path, headers, body)
        if path == "/v2/owner" or path.startswith("/v2/owner/"):          # 28.10: the owner's private sections, owner session only
            return self._owner(method, path, headers, body)
        if path == "/v2/admin/ivan_tests" or path.startswith("/v2/admin/ivan_tests/"):
            # 18.11 (owner): «Иван Тест» lives in «Управление» (admin.html), which signs in with the owner session OR the owner's
            # CNQ_ADMIN_TOKEN — the same check as every other /v2/admin/* call (console.check: constant-time, rate-limited)
            deny = self.console.check(headers)
            return deny if deny else self._ivan_tests(method, path.replace("/v2/admin/", "/v2/owner/", 1), body)
        if path == "/v2/admin/manual" or path.startswith("/v2/admin/manual/"):
            deny = self.console.check(headers)                           # 19.11: «Ручной стол» — the same owner check as «Управление»
            return deny if deny else self._manual(method, path, body)
        if path == "/v2/admin/my_calls" or path.startswith("/v2/admin/my_calls/"):
            deny = self.console.check(headers)                           # 19.11: «Мои прогнозы» — the same owner check as «Управление»
            return deny if deny else self._my_calls(method, path, body)
        if path == "/v2/admin/hacks":                                    # 20.11: «Взломы → шорт (тест)» in «Управление»
            deny = self.console.check(headers)
            return deny if deny else ((405, {"error": "method"}) if method != "GET" else self.hacks.desk())
        if path == "/v2/admin/dca_safe":                                 # 02.12: DCA with a safety system (тест)
            deny = self.console.check(headers)
            return deny if deny else ((405, {"error": "method"}) if method != "GET" else self.dca_safe.desk())
        if path == "/v2/admin/dca":                                      # 01.12: DCA bot desks (тест)
            deny = self.console.check(headers)
            return deny if deny else ((405, {"error": "method"}) if method != "GET" else self.dca.desk())
        if path == "/v2/admin/weekend":                                  # 29.11: «Выходные → понедельник (тест)»
            deny = self.console.check(headers)
            return deny if deny else ((405, {"error": "method"}) if method != "GET" else self.weekend.desk())
        if path == "/v2/admin/levels_lab":                               # 27.11: «Уровни · лаборатория (тест)» in «Управление»
            deny = self.console.check(headers)
            return deny if deny else ((405, {"error": "method"}) if method != "GET" else self.levels_lab.desk())
        if path == "/v2/admin/qm":                                       # 26.11: «Квазимодо 4ч (тест)» in «Управление»
            deny = self.console.check(headers)
            return deny if deny else ((405, {"error": "method"}) if method != "GET" else self.qm.desk())
        if path == "/v2/admin/levels":                                   # 19.11: «Торговля от уровней (тест)» in «Управление»
            deny = self.console.check(headers)
            return deny if deny else ((405, {"error": "method"}) if method != "GET" else self.levels.desk())
        if path == "/v2/admin" or path.startswith("/v2/admin/"):          # the owner's admin panel: its own token, not Firebase
            return self.console.handle(method, path, url.query, headers, body)
        # ------------------------------------------------------------ signed-in user
        try:
            who = self._uid(headers)
        except AuthError as e:
            return 401, {"error": "unauthorized", "detail": str(e)[:120]}
        uid = who["uid"]
        if method == "POST" and path == "/v2/portfolio/parse":          # the raw file, not JSON
            return self._pf_guard("parse", lang, lambda: self._pf_parse(uid, body, lang))
        if method == "DELETE" and path == "/v2/me":
            rows = self.store.delete_user(uid)
            auth = self.admin.delete_user(uid) if self.admin is not None else "dry"
            print(f"account deleted: rows={rows} firebase={auth}", flush=True)
            return 200, {"deleted": True, "firebase": auth}
        try:
            data = json.loads(body.decode() or "{}") if body else {}
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return 400, {"error": "bad_json"}
        if method == "POST" and path == "/v2/me":
            self.store.upsert_user(uid, who.get("email"), who.get("name"), str(data.get("lang") or "")[:5] or None)
            return 200, self._profile(uid, who.get("email_verified"))
        if not self.store.user(uid):
            self.store.upsert_user(uid, who.get("email"), who.get("name"))
        if method == "PUT" and path == "/v2/prefs":
            return 200, {"prefs": self.store.set_prefs(uid, data)}
        if method == "PUT" and path == "/v2/piggy":
            try:
                amount = float(data.get("amount"))
            except (TypeError, ValueError):
                return 400, {"error": "bad_amount"}
            if not 1 <= amount <= 10000 or data.get("freq") not in ("week", "month"):
                return 400, {"error": "bad_piggy"}
            p = {"amount": amount, "freq": data["freq"], "goal": data.get("goal") if data.get("goal") in ("pension", "kids", "dream") else "dream",
                 "mode": "active" if data.get("mode") == "active" else "save",
                 "start_day": int(data.get("start_day") or time.time() // 86400), "on": bool(data.get("on", True)),
                 "years": max(0, min(40, int(data.get("years") or 0)))}
            return 200, {"piggy": self.store.set_piggy(uid, p)}
        if method == "PUT" and path == "/v2/progress":
            lessons = data.get("lessons") if isinstance(data.get("lessons"), dict) else {}
            clean = {str(k)[:40]: {"done": bool((v or {}).get("done")), "score": int((v or {}).get("score") or 0)}
                     for k, v in list(lessons.items())[:200]}
            return 200, {"progress": self.store.set_progress(uid, {"lessons": clean, "xp": int(data.get("xp") or 0)})}
        if method == "POST" and path == "/v2/push":
            tok = str(data.get("token") or "")
            if not 20 <= len(tok) <= 4096:
                return 400, {"error": "bad_token"}
            self.store.add_push(uid, tok, "ios" if data.get("platform") == "ios" else "android")
            return 200, {"ok": True}
        if method == "POST" and path == "/v2/agent":
            lang = norm_lang(data.get("lang") or lang)
            try:
                c_, d_ = self._agent(uid, data, lang)
                if isinstance(d_, dict) and isinstance(d_.get("answer"), str):
                    d_ = {**d_, "answer": polish(d_["answer"], lang, native=True)}   # build 46 QA: the language's numbers, «CRYPTO NOVA» whole
                return c_, d_
            except Exception as e:  # noqa: BLE001 — NOVA never answers with a bare 500
                print("agent error:", repr(e)[:300], file=sys.stderr, flush=True)
                self.agent_last = {"result": "server_error", "ms": None, "at": int(time.time()), "lang": lang}
                return 200, {"error": "busy", "answer": nova.busy(lang)}
        if method == "POST" and path == "/v2/vip/check":
            return self._vip(uid, str(data.get("bingx_uid") or "").strip(), who.get("email_verified"))
        if method == "POST" and path == "/v2/portfolio/review":
            lang = norm_lang(data.get("lang") or lang)
            return self._pf_guard("review", lang, lambda: self._pf_review(uid, data, lang))
        return 404, {"error": "not_found"}

    # ---------------------------------------------------------------- 28.10: the owner's private sections
    IVAN_TESTS_POST = ("/v2/owner/ivan_tests/add", "/v2/owner/ivan_tests/check", "/v2/owner/ivan_tests/remove", "/v2/owner/ivan_tests/copy_real")

    def _ivan_tests(self, method: str, path: str, body: bytes = b"") -> tuple[int, dict]:
        """«Иван Тест» — called ONLY after the caller was checked as the owner (_owner: the owner session; /v2/admin/ivan_tests*:
        console.check). GET = the view (secrets never returned — names, hosts, masked keys); POST add / check / remove / copy_real."""
        if method == "GET" and path == "/v2/owner/ivan_tests":
            return 200, self.ivan_tests.view()
        if method != "POST" or path not in self.IVAN_TESTS_POST:
            return (405, {"error": "method"}) if path == "/v2/owner/ivan_tests" or path in self.IVAN_TESTS_POST else (404, {"error": "not_found"})
        try:
            form = json.loads((body or b"{}").decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return 400, {"error": "bad_json"}
        form = form if isinstance(form, dict) else {}
        if path.endswith("/add"):
            return self.ivan_tests.add(form)
        if path.endswith("/copy_real"):                                     # 17.11: the per-account real-copy switch (default off)
            return self.ivan_tests.set_copy(str(form.get("id") or ""), form.get("on"))
        return (self.ivan_tests.check if path.endswith("/check") else self.ivan_tests.remove)(str(form.get("id") or ""))

    MANUAL_POST = ("resolve", "preview", "open", "close", "stop", "settings", "candles", "flow", "side", "level", "walls")

    def _manual(self, method: str, path: str, body: bytes = b"") -> tuple[int, dict]:
        """«Ручной стол (Дмитрий)» — called ONLY after console.check (the owner). PAPER: no exchange order anywhere."""
        if method == "GET" and path == "/v2/admin/manual":
            return 200, self.manual.view()
        act = path.rsplit("/", 1)[-1]
        if method != "POST" or path != f"/v2/admin/manual/{act}" or act not in self.MANUAL_POST:
            return 404, {"error": "not_found"}
        try:
            form = json.loads((body or b"{}").decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return 400, {"error": "bad_json"}
        form = form if isinstance(form, dict) else {}
        if act == "resolve":
            return self.manual.resolve(str(form.get("q") or ""))
        if act == "preview":
            return self.manual.preview(form)
        if act == "open":
            return self.manual.open(form)
        if act == "close":
            return self.manual.close(str(form.get("id") or ""))
        if act == "stop":
            return self.manual.move_stop(str(form.get("id") or ""), form.get("px"))
        if act in ("candles", "flow", "side"):                              # stage 2: OKX public data, cached on the server
            return getattr(self.manual_market, act)(form)
        if act == "level":
            return self.manual.level(form)
        if act == "walls":                                                  # 19.11 23:39: large limit orders and large trades
            return self.manual_walls.look(form)
        return self.manual.set_settings(form)

    def _my_calls(self, method: str, path: str, body: bytes = b"") -> tuple[int, dict]:
        """«Мои прогнозы (Дмитрий)» — called ONLY after console.check (the owner). GET = the desk (open calls are scored first);
        POST add {asset, dir, horizon, comment} · delete {id} (before the horizon only). Paper: no order anywhere."""
        if method == "GET" and path == "/v2/admin/my_calls":
            self.my_calls.settle()
            return 200, self.my_calls.view()
        if method != "POST" or path not in ("/v2/admin/my_calls/add", "/v2/admin/my_calls/delete"):
            return (405, {"error": "method"}) if path in ("/v2/admin/my_calls", "/v2/admin/my_calls/add", "/v2/admin/my_calls/delete") else (404, {"error": "not_found"})
        try:
            form = json.loads((body or b"{}").decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return 400, {"error": "bad_json"}
        form = form if isinstance(form, dict) else {}
        return self.my_calls.add(form) if path.endswith("/add") else self.my_calls.delete(str(form.get("id") or ""))

    def _owner(self, method: str, path: str, headers: dict, body: bytes = b"") -> tuple[int, dict]:
        """GET /v2/owner/overview · /v2/owner/myspot · /v2/owner/ivan — only with a valid owner session (checked here, on the
        server, on every call). Read-only: nothing here can change an account, a key or a trading setting."""
        s, deny = self.owner_auth.require(headers)
        if deny:
            return deny
        if method == "POST" and path == "/v2/owner/peter/token/rotate":     # 11.11: «Новый токен» for Peter's MT5 bridge
            return self.peter.token_view(rotate=True)
        if path == "/v2/owner/ivan_tests" or path.startswith("/v2/owner/ivan_tests/"):
            return self._ivan_tests(method, path, body)                     # 13.11: «Иван · тест-стратегии» (owner session only)
        if method == "POST" and path == "/v2/owner/peter/cloud":            # 11.11 option B: the form «Подключение через пароль инвестора»
            try:
                form = json.loads((body or b"{}").decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return 400, {"error": "bad_json"}
            return self.peter_cloud.connect(form if isinstance(form, dict) else {})
        if method == "POST" and path == "/v2/owner/influencers":            # 22.11 22:36: a watched Telegram channel (paper, owner-only)
            try:
                form = json.loads((body or b"{}").decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return 400, {"error": "bad_json"}
            form = form if isinstance(form, dict) else {}
            return self.experiments.set_channel(str(form.get("key") or ""), str(form.get("handle") or ""))
        if method == "POST" and path == "/v2/owner/peter/cloud/check":
            return self.peter_cloud.check()
        if method == "POST" and path == "/v2/owner/peter/cloud/disconnect":
            return self.peter_cloud.disconnect()
        if method != "GET":
            return 405, {"error": "method"}
        if path == "/v2/owner/overview":
            return 200, {"owner": {"email": s["email"], "method": s["method"]},
                         "session": self.owner_auth._pub(s, s["id"]),
                         "sections": self.owner_data.summary(),
                         "configured": {**self.owner_data.configured(),
                                        "admin_token": len((os.environ.get("CNQ_ADMIN_TOKEN") or "").strip()) >= admin_console.MIN_TOKEN},
                         "now": int(time.time() * 1000)}
        m = re.fullmatch(r"/v2/owner/sealed/([a-z_]+)", path)          # 11.11: owner files the pipeline publishes only encrypted
        if m:
            from cnq import sealed
            d = sealed.load(self.web, self._data_dir(), m.group(1)) if m.group(1) in sealed.NAMES else None
            if d is None:
                return 503, {"error": "no_data"}
            if m.group(1) == "owner_health":                         # 11.11: the missing spot stops' reasons — from this server only
                try:
                    from cnq.agents.owner_health import with_stop_reasons
                    from cnq.execution import okx_autopilot
                    d = with_stop_reasons(d, okx_autopilot.load_state())
                    from cnq.agents.owner_health import with_ladder      # 20.11: the owner's BTC ladder (owner-only)
                    d = with_ladder(d, okx_autopilot.load_state())
                    from cnq.agents.owner_health import with_probation   # 22.11: Ivan on probation (owner-only)
                    from cnq.execution import okx_futures
                    d = with_probation(d, okx_futures.load_state())
                    from cnq.agents.owner_health import with_risk_level  # 22.11 18:07: «Риск: X%» (owner-only)
                    d = with_risk_level(d, okx_futures.load_state())
                except Exception:  # noqa: BLE001
                    pass
            return 200, {"name": m.group(1), "asof": d.get("asof"), "data": d}
        if path == "/v2/owner/reversal":                               # 11.11: «Разворот (тест)», owner only
            return self.reversal.desk()
        if path == "/v2/owner/listing_short":                          # 12.11: «Шорт листингов (тест)», owner only
            return self.listing_short.desk()
        if path == "/v2/owner/smart_alts":                             # 13.11: «Альты от китов (тест)», owner only
            return self.smart_alts.desk()
        if path == "/v2/owner/levels":                                 # 19.11: «Торговля от уровней (тест)», owner only
            return self.levels.desk()
        if path == "/v2/owner/news_shock":                             # 03.12: the news-shock unit, owner only
            return self.news_shock.desk()
        if path == "/v2/owner/velocity":                               # 03.12: the price-velocity watchdog, owner only
            return self.velocity.desk()
        if path == "/v2/owner/impulse":                                # 03.12: «Импульс BTC → рынок (тест)», owner only
            return self.velocity.impulse()
        if path == "/v2/owner/criteria":                               # 03.12: the «за / против» criteria board, owner only
            return self.velocity.criteria()
        if path == "/v2/owner/forecast":                               # 03.12: the daily «прогноз» object, owner only
            return self.velocity.forecast()
        if path == "/v2/owner/btcalts":                                # 03.12: «Пробой BTC → альты (тест)», owner only
            return self.situation.btcalts()
        if path == "/v2/owner/situation":                              # 03.12: «Ситуация сейчас (тест)», owner only
            return self.situation.desk()
        if path == "/v2/owner/breakdown":                              # 03.12: «Пробой вниз · шорт (тест)», owner only
            return self.breakdown.desk()
        if path == "/v2/owner/dca_real":                               # 02.12: the REAL DCA pilot ($250), owner only
            d_ = self._dca_real()
            return (200, {"name": "dca_real", "data": d_}) if d_ else (503, {"error": "no_data"})
        if path == "/v2/owner/dca_safe":                               # 02.12: DCA with a safety system (тест), owner only
            return self.dca_safe.desk()
        if path == "/v2/owner/dca":                                    # 01.12: DCA bot desks (тест), owner only
            return self.dca.desk()
        if path == "/v2/owner/weekend":                                # 29.11: «Выходные → понедельник (тест)», owner only
            return self.weekend.desk()
        if path == "/v2/owner/levels_lab":                             # 27.11: «Уровни · лаборатория (тест)», owner only
            return self.levels_lab.desk()
        if path == "/v2/owner/qm":                                     # 26.11: «Квазимодо 4ч (тест)», owner only
            return self.qm.desk()
        if path == "/v2/owner/exp_desks":                              # 22.11: experiment desks (paper), owner only
            return self.experiments.desks()
        if path == "/v2/owner/strategy_board":                         # 22.11: the daily strategy board, owner only
            return self.experiments.board()
        if path == "/v2/owner/exp_factory":                            # 22.11 16:48: the experiment factory (paper), owner only
            return self.experiments.factory()
        if path == "/v2/owner/hacks":                                  # 20.11: «Взломы → шорт (тест)», owner only
            return self.hacks.desk()
        if path == "/v2/owner/hack_coin":                              # 03.12: «Взлом → шорт по монете (тест)», owner only
            d_ = self._read(os.path.join(self.hacks.dir, "hack_coin.json"))
            return (200, {"name": "hack_coin", "data": d_}) if d_ else (503, {"error": "no_data", "last_error": getattr(self.hacks, "coin_err", None)})
        if path == "/v2/owner/peter":                                  # 11.11: «Питер» (MT5), owner only
            return self.peter.desk()
        if path == "/v2/owner/peter/token":
            return self.peter.token_view()
        if path == "/v2/owner/peter/cloud":                            # flags and a masked login only — never a secret
            return 200, self.peter_cloud.view()
        m = re.fullmatch(r"/v2/owner/(myspot|ivan)", path)
        if m:
            return self.owner_data.get(m.group(1))
        return 404, {"error": "not_found"}

    # ---------------------------------------------------------------- build 45: «Разбор портфеля»
    def _pf_guard(self, what: str, lang: str, fn) -> tuple[int, dict]:
        """never a bare 500, and never the file's content in a log line: only the error's type is printed"""
        t0 = time.time()
        try:
            code, doc = fn()
            doc = polish_doc(doc, lang)                  # build 46 QA: the language's numbers, «CRYPTO NOVA» whole
        except Exception as e:  # noqa: BLE001
            print(f"portfolio {what}: {type(e).__name__}", file=sys.stderr, flush=True)
            code, doc = 200, {"error": "server", "message": pf_review.message("server", lang)}
        self.pf_last = {"what": what, "at": int(t0), "ms": round((time.time() - t0) * 1000), "code": code,
                        "result": doc.get("error") or "ok", "kind": doc.get("kind"), "coins": len(doc.get("holdings") or doc.get("rows") or [])}
        return code, doc

    def _pf_parse(self, uid: str, data: bytes, lang: str) -> tuple[int, dict]:
        """POST /v2/portfolio/parse?lang=… — the body is the file itself (≤ 10 MB). → 200 {"holdings": [{"sym", "amount",
        "value_usd"?}], "kind": csv|xlsx|pdf|image, "exchange", "mode", "note"} or {"error", "message"} (the sentence to show).
        413 too_large · 429 rate (per user: 6 in 10 min, 30 a day). The file lives only in this call's memory."""
        def err(code, http=200, **kw):
            return http, {"error": code, "message": pf_review.message(code, lang, **kw)}
        if len(data) > pf_parse.MAX_FILE:
            return err("too_large", 413)
        wait = self.pf_parse_limit.hit(uid)
        if wait:
            return err("rate", 429, m=wait)
        kind = pf_parse.sniff(data)
        if kind is None:
            return err("bad_type")
        if kind == "xls":
            return err("xls")
        known = self.pf_data.known()
        note = None
        try:
            if kind == "csv":
                res = pf_parse.parse_table(pf_parse.read_csv(data), known)
            elif kind == "xlsx":
                res = pf_parse.best_table(pf_parse.read_xlsx(data), known)
            elif kind == "pdf":
                text = pf_parse.pdf_text(data)
                res = pf_parse.parse_text(text, known)
                if not res["holdings"] and text.strip() and self._llm_ready():
                    llm = copy.copy(self.llm) if isinstance(self.llm, LLM) else self.llm
                    if isinstance(llm, LLM):
                        llm.max_tokens, llm.timeout, llm.max_wait_429 = 2000, 25.0, 3.0
                    res = {"holdings": pf_parse.llm_text_holdings(llm, text, known), "mode": "model", "exchange": res.get("exchange")}
                    note = "note_model"
                del text
            else:
                if not self.vision:
                    return err("image_unsupported")
                res = {"holdings": self.vision_reader(self.vision, data, known), "mode": "model", "exchange": None}
                note = "note_model"
        except pf_parse.ParseError as e:
            return err(str(e) if str(e) in pf_review.MSG else "read_failed")
        except (ET.ParseError, ValueError, KeyError, IndexError, zlib.error, EOFError):
            return err("read_failed")
        if not res["holdings"]:
            return err("no_rows")
        if note is None:
            note = "note_ledger" if res.get("mode") == "ledger" else "note_check"
        return 200, {"holdings": res["holdings"], "kind": kind, "exchange": res.get("exchange"), "mode": res.get("mode"),
                     "note": pf_review.message(note, lang), "max": pf_parse.MAX_HOLDINGS}

    def _pf_review(self, uid: str, data: dict, lang: str) -> tuple[int, dict]:
        """POST /v2/portfolio/review {"holdings": [{"sym", "amount", "value_usd"?}] (≤ 100, as the user confirmed them), "lang"}
        → the review (cnq/api/pf_review.review) or {"error", "message"}. 429 rate (10 in 10 min, 40 a day)."""
        hs = pf_review.clean_holdings(data.get("holdings"), pf_parse.MAX_HOLDINGS)
        if not hs:
            return 200, {"error": "bad_holdings", "message": pf_review.message("bad_holdings", lang)}
        wait = self.pf_review_limit.hit(uid)
        if wait:
            return 429, {"error": "rate", "message": pf_review.message("rate", lang, m=wait)}
        out = pf_review.review(hs, self.pf_data, lang)
        return 200, out

    def _agent(self, uid: str, data: dict, lang: str = DEFAULT) -> tuple[int, dict]:
        """NOVA. Request {"q": question (≤ 500 chars, longer is cut), "ctx": optional plain-text summary of the user's own demo
        account and piggy bank that the app builds (≤ 600 chars kept, control characters removed; given to the model as the user's
        data, never as instructions), "lang": the app's language — en / ru / uk / el / es, anything else → ru}.
        Response: ALWAYS HTTP 200 with "answer" (text to show as NOVA's message, in that language) and "agent" {"limit", "left"};
        "error" says why it is not a model answer. The question is counted only when there is no "error" and no "source".
          (no error)      the model answered; agent.left is the new allowance
          source: "faq"   the model failed, but the question matched a FAQ item (data/nova_faq[.<lang>].json) — its answer, not
                          counted
          source: "coin"  22.10: a question about a coin («что думаешь о монете Саи», «стоит ли брать биток») — the system's own
                          verdict built from its data (cnq/api/coin_verdict.py) without the model's words, not counted; when the
                          model phrased it (every number checked against the data) there is no "source" and it is counted
          source: "clarify"  two coins it could be — one short question back («Вы про WLD (Worldcoin) или про WLFI …?»), not counted
          error: "busy"   the model failed, timed out, answered empty or is not configured, or any server error — not counted
          error: "limit"  no questions left today (free 5, VIP 100) — not counted
          error: "bad_question"  empty or unreadable question — not counted
        Other codes of this route: 400 bad_json (the body is not a JSON object), 401 unauthorized (no or invalid Firebase token),
        413 too_large (body > 16 KB)."""
        u = self.store.user(uid) or {}
        tier = u.get("tier") or "free"
        al = self._allowance(uid, tier)
        q = nova.clean_text(data.get("q"), nova.Q_MAX)
        if len(q) < 2:
            return 200, {"error": "bad_question", "answer": nova.bad_question(lang), "agent": al}
        if al["left"] <= 0:
            # 28.10 (build 46 §11.4): after the limit the app's own ready-made questions still get their FAQ answer (not counted)
            nq = nova._norm(q)
            if any(self.nova._same(nq, it) for lg in LANGS for it in self.nova.faq(lg)):
                hit = self.nova.match(q, lang)
                if hit:
                    return 200, {"answer": hit["a"], "source": "faq", "agent": al}
            return 200, {"error": "limit", "answer": nova.limit(lang, vip=tier == "vip"), "agent": al}
        ctx = nova.clean_text(data.get("ctx"), nova.CTX_MAX)
        t0, answer, result = time.time(), "", "not_configured"
        llm = copy.copy(self.llm) if isinstance(self.llm, LLM) else self.llm   # its own last_finish per request (threads)
        cv = self._coin(q, lang, llm)          # 22.10: «что думаешь о монете Саи» → the system's own verdict on SUI
        if cv:
            self.agent_last = {"result": "coin_llm" if cv["llm"] else "coin_" + cv["source"], "ms": round((time.time() - t0) * 1000),
                               "at": int(time.time()), "lang": lang, "coins": cv["coins"]}
            if cv["llm"]:                      # the model phrased it: counted like any model answer
                self.store.use(uid, _day())
                return 200, {"answer": cv["answer"], "agent": self._allowance(uid, tier)}
            return 200, {"answer": cv["answer"], "source": cv["source"], "agent": al}
        if self._llm_ready():
            try:
                raw = llm.complete(self.nova.system(lang), self.nova.user_message(q, self._feed("app_home", lang) or {}, ctx, lang),
                                   temperature=AGENT_TEMPERATURE)
                cut = getattr(llm, "last_finish", None) == "length"
                answer = nova.tidy(raw if isinstance(raw, str) else "", cut=cut)
                result = "empty" if not answer else ("cut" if cut else "ok")
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                result = "timeout" if "timed out" in msg.lower() else "rate_limit" if "429" in msg else "llm_error"
                print(f"agent: {result}: {msg[:200]}", file=sys.stderr, flush=True)
        use = getattr(llm, "last_usage", None) or {}
        self.agent_last = {"result": result, "ms": round((time.time() - t0) * 1000), "at": int(time.time()), "lang": lang,
                           "finish": getattr(llm, "last_finish", None), "prompt_tokens": use.get("prompt_tokens"),
                           "reasoning_tokens": (use.get("completion_tokens_details") or {}).get("reasoning_tokens")}
        if answer:
            self.store.use(uid, _day())
            return 200, {"answer": answer, "agent": self._allowance(uid, tier)}
        hit = self.nova.match(q, lang)
        if hit:
            return 200, {"answer": hit["a"], "source": "faq", "agent": al}
        return 200, {"error": "busy", "answer": nova.busy(lang), "agent": al}

    def _coin(self, q: str, lang: str, llm) -> dict | None:
        """22.10 (owner: «что думаешь о монете Саи» — a vague answer): a question about a coin gets the system's own verdict
        (cnq/api/coin_verdict.py): {"answer", "source": coin | clarify, "llm": phrased by the model?, "coins"}; None — not a
        coin question. Never raises: a failure here leaves NOVA's normal answer."""
        try:
            nq = nova._norm(q)
            if any(self.nova._same(nq, it) for lg in LANGS for it in self.nova.faq(lg)):
                return None                                # the app's own chip («Не поздно ли покупать биткоин?»): its FAQ answer
            with self.listings._lock:
                lists = dict(self.listings.lists)          # the OKX / BingX lists already cached — never a fetch from here
            return coin_verdict.answer(q, lang, self.pf_data, self._feed("app_home", lang) or {}, lists,
                                       llm if self._llm_ready() else None)
        except Exception as e:  # noqa: BLE001
            print(f"agent coin: {type(e).__name__}: {str(e)[:200]}", file=sys.stderr, flush=True)
            return None

    PANEL_SYS_MAX, PANEL_USER_MAX = 4000, 40000
    PANEL_Q = re.compile(r"\n\nВопрос(?: зрителя)?:\s*(.+)\Z", re.S)

    def _panel_nova(self, body: bytes) -> tuple[int, dict]:
        """POST /v2/admin/nova (owner only, CNQ_ADMIN_TOKEN) — 21.10, owner: «в закрытой системе AI-помощник не отвечает».
        The panel's chat asked the model from the browser with a key kept in that browser; without one it only had rule-based
        answers. With the owner's admin token it now asks through the server's own NOVA key. Request {"system", "user",
        "max_tokens"}; answer always 200: {"answer", "ms", "finish"} or {"error": timeout / rate_limit / llm_error / empty /
        not_configured, "detail", "ms"}. Nothing is stored; the last result (no text) is in /v2/health as panel_last."""
        try:
            data = json.loads(body.decode() or "{}") if body else {}
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return 400, {"error": "bad_json"}
        system = str(data.get("system") or "")[: self.PANEL_SYS_MAX]
        user = str(data.get("user") or "")[: self.PANEL_USER_MAX]
        if len(user) < 2:
            return 400, {"error": "bad_question"}
        t0, out = time.time(), {}
        m = self.PANEL_Q.search(user)                   # the panel's chat: «Контекст панели (JSON): … Вопрос: <q>»
        cv = None
        if m:
            llm = copy.copy(self.llm) if isinstance(self.llm, LLM) else self.llm
            cv = self._coin(nova.clean_text(m.group(1), nova.Q_MAX), DEFAULT, llm)
        if cv:                                          # 22.10: a coin question → the system's own verdict, as in the app
            out = {"answer": cv["answer"], "source": cv["source"]}
        elif not self._llm_ready():
            out = {"error": "not_configured"}
        else:
            llm = copy.copy(self.llm) if isinstance(self.llm, LLM) else self.llm
            try:
                llm.max_tokens = max(200, min(1200, int(data.get("max_tokens") or 800)))
            except (TypeError, ValueError):
                pass
            try:
                raw = llm.complete(system, user, temperature=0.3)
                txt = (raw if isinstance(raw, str) else "").strip()
                out = {"answer": txt, "finish": getattr(llm, "last_finish", None)} if txt else {"error": "empty", "finish": getattr(llm, "last_finish", None)}
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                out = {"error": "timeout" if "timed out" in msg.lower() else "rate_limit" if "429" in msg else "llm_error", "detail": msg[:160]}
                print(f"panel nova: {out['error']}: {msg[:200]}", file=sys.stderr, flush=True)
        out["ms"] = round((time.time() - t0) * 1000)
        self.panel_last = {"result": out.get("error") or "ok", "ms": out["ms"], "at": int(time.time())}
        return 200, out

    SELFTEST_EVERY_S = 600
    SELFTEST_Q = {"ru": "Что такое CRYPTO NOVA и как он работает?", "en": "What is CRYPTO NOVA and how does it work?"}

    def _selftest(self, lang: str = DEFAULT) -> dict:
        """21.10 (owner: «проверить, работает ли AI»): the same model call as /v2/agent — NOVA's system prompt, the live home
        feed, the same limits — on one fixed question, without a login, so a health check (api-health workflow) proves the
        whole chain to the model and back. At most one real call per 10 minutes for everyone; in between the last result is
        returned with its age. Shows the result, the time and the first 200 characters — never a key."""
        now = time.time()
        with self._selftest_lock:
            last = self.selftest
            if last and now - last["at"] < self.SELFTEST_EVERY_S:
                return {**last, "cached": True, "age_sec": round(now - last["at"])}
            lang = lang if lang in self.SELFTEST_Q else DEFAULT
            out: dict = {"at": int(now), "lang": lang, "model": getattr(self.llm, "model", None),
                         "provider": getattr(self.llm, "provider", None), "timeout_s": AGENT_LLM["timeout"]}
            if not self._llm_ready():
                out.update(result="not_configured", ms=None)
            else:
                llm = copy.copy(self.llm) if isinstance(self.llm, LLM) else self.llm
                t0 = time.time()
                try:
                    raw = llm.complete(self.nova.system(lang), self.nova.user_message(self.SELFTEST_Q[lang], self._feed("app_home", lang) or {}, "", lang),
                                       temperature=AGENT_TEMPERATURE)
                    cut = getattr(llm, "last_finish", None) == "length"
                    answer = nova.tidy(raw if isinstance(raw, str) else "", cut=cut)
                    out.update(result="empty" if not answer else ("cut" if cut else "ok"), answer_head=answer[:200])
                except Exception as e:  # noqa: BLE001
                    msg = str(e)
                    out.update(result="timeout" if "timed out" in msg.lower() else "rate_limit" if "429" in msg else "llm_error",
                               error=msg[:200])
                    print(f"agent selftest: {out['result']}: {msg[:200]}", file=sys.stderr, flush=True)
                out.update(ms=round((time.time() - t0) * 1000), finish=getattr(llm, "last_finish", None))
            self.selftest = out
            return {**out, "cached": False, "age_sec": 0}

    def _vip(self, uid: str, bx: str, verified: bool | None = None) -> tuple[int, dict]:
        owner = self.store.bingx_owner(bx) if bx else None
        if owner and owner != uid:
            return 409, {"error": "uid_taken"}
        res = bingx.check_referral(bx, fetch=self.bingx_fetch)
        if res.get("reason") in ("not_configured", "exchange_error"):
            return 503, {"error": res["reason"]}
        self.store.set_vip(uid, bx, bool(res.get("ok")), res)
        return 200, {"vip": bool(res.get("ok")), "reason": res.get("reason"), "user": self._profile(uid, verified)["user"]}


def _body_lang(body: bytes) -> str:
    try:
        d = json.loads(body.decode() or "{}")
        return norm_lang(d.get("lang") if isinstance(d, dict) else None)
    except Exception:  # noqa: BLE001
        return DEFAULT


def make_handler(api: Api):
    class H(BaseHTTPRequestHandler):
        server_version = "cnq-api/2"

        def _go(self, method: str) -> None:
            n = int(self.headers.get("Content-Length") or 0)
            p = self.path.split("?", 1)[0].rstrip("/")
            limit = (pf_parse.MAX_FILE if p == "/v2/portfolio/parse" else          # build 45: a portfolio file ≤ 10 MB
                     PANEL_MAX_BODY if p == "/v2/admin/nova" else MAX_BODY)
            if n > limit:
                if p != "/v2/portfolio/parse":            # 28.10: the file sentence only for the file route
                    return self._send(413, {"error": "too_large", "limit_kb": limit // 1024})
                q = parse_qs(urlsplit(self.path).query)
                return self._send(413, {"error": "too_large", "message": pf_review.message("too_large", norm_lang((q.get("lang") or [""])[0]))})
            body = self.rfile.read(n) if n else b""
            hdrs = {k.lower(): v for k, v in self.headers.items()}
            try:
                code, doc = api.handle(method, self.path, hdrs, body)
            except Exception as e:  # noqa: BLE001
                print("api error:", repr(e), file=sys.stderr, flush=True)
                code, doc = 500, {"error": "server"}
                if self.path.split("?", 1)[0].rstrip("/") == "/v2/agent":      # NOVA: the app shows the answer, never «нет интернета»
                    code, doc = 200, {"error": "busy", "answer": nova.busy(_body_lang(body))}
            self._send(code, doc)

        def _is_admin(self) -> bool:          # the pages on cryptonova.vip call these from the browser → CORS for that origin only
            p = self.path.split("?", 1)[0].rstrip("/")
            return (p == "/v2/admin" or p.startswith("/v2/admin/") or p == "/v2/access/verify"
                    or p.startswith("/v2/auth/") or p == "/v2/owner" or p.startswith("/v2/owner/"))    # 28.10: the owner's sign-in

        def _cors(self) -> None:          # the admin page lives on cryptonova.vip and calls this API from the owner's browser
            self.send_header("Access-Control-Allow-Origin", admin_console.origin())
            self.send_header("Vary", "Origin")

        def _send(self, code: int, doc) -> None:
            if isinstance(doc, tts.Audio):               # build 46 #6: an mp3 — its address is its content, so it may be kept
                self.send_response(code)
                self.send_header("Content-Type", doc.ctype)
                self.send_header("Content-Length", str(len(doc.body)))
                self.send_header("Cache-Control", "public, max-age=31536000, immutable")
                self.send_header("X-TTS-Key", doc.key)
                self.end_headers()
                self.wfile.write(doc.body)
                return
            raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store" if code != 200 or "/v2/feed" not in self.path else "public, max-age=30")
            if self._is_admin():
                self._cors()
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self):  # noqa: N802 — CORS preflight, only for the admin panel
            if not self._is_admin():
                return self._send(404, {"error": "not_found"})
            self.send_response(204)
            self._cors()
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):  # noqa: N802
            self._go("GET")

        def do_POST(self):  # noqa: N802
            self._go("POST")

        def do_PUT(self):  # noqa: N802
            self._go("PUT")

        def do_DELETE(self):  # noqa: N802
            self._go("DELETE")

        def log_message(self, fmt, *args):  # quiet: nginx keeps the access log
            pass
    return H


def main() -> int:
    run = os.environ.get("CNQ_RUN_DIR", ".")
    os.makedirs(os.path.join(run, "data"), exist_ok=True)
    from .firebase_admin import FirebaseAdmin
    api = Api(Store(os.path.join(run, "data", "api.sqlite")), FirebaseVerifier(os.environ.get("CNQ_FIREBASE_PROJECT", "crypto-nova")),
              os.path.join(run, "web"), agent_llm(), admin=FirebaseAdmin())
    port = int(os.environ.get("CNQ_API_PORT", "8090"))
    # build 50: the server installs NOVA's voice (edge-tts) by itself when it is missing — once, in the background (cnq/api/tts.py)
    api.tts.attach_installer()
    api.reversal.start()                     # 11.11: «Разворот (тест)» — paper, every 10 minutes, owner-only output
    api.listing_short.start()                # 12.11: «Шорт листингов (тест)» — paper, every 10 minutes, owner-only output
    api.manual.start()                       # 19.11: «Ручной стол» — stops / take-profits every minute (paper)
    api.my_calls.start()                     # 19.11: «Мои прогнозы» — scores calls at their horizon, every minute
    api.ivan_tests.start()                   # 13.11: «Иван · тест-стратегии» — every 90 s while accounts are connected
    api.smart_alts.start()                   # 13.11: «Альты от китов (тест)» — paper, every 10 minutes, owner-only output
    api.experiments.start()                  # 22.11: experiment desks (paper, every 5 min) + the strategy board (hourly), owner-only
    api.levels.start()                       # 19.11: «Торговля от уровней (тест)» — paper, every 10 minutes, owner-only output
    api.qm.start()
    api.levels_lab.start()
    api.improver.start()
    api.news_shock.start()                   # 03.12: news shocks — every 2 minutes
    api.velocity.start()                     # 03.12: the price-velocity watchdog — every minute
    api.situation.start()                    # 03.12: «Ситуация сейчас (тест)» — paper, every 15 minutes
    api.breakdown.start()                    # 03.12: «Пробой вниз · шорт (тест)» — paper, every 10 minutes
    api.dca_safe.start()                     # 02.12: DCA with a safety system — paper, kill switch every minute
    api.dca.start()                          # 01.12: DCA bot desks d1–d4 — paper, every 10 minutes
    api.crowd.start()                        # 06.12 20:50 (owner): «толпа vs крупные» logger — every 5 minutes, research only
    api.virtual.start()                      # 04.12 18:57 (owner): the virtual account «CRYPTO NOVA AI» — demo, never real
    api.weekend.start()                      # 29.11: «Выходные → понедельник (тест)» — paper, every 10 minutes                     # 27.11: the desk improver — once a UTC day, a separate low-priority process                   # 27.11: «Уровни · лаборатория (тест)» — paper, every 10 minutes, owner-only output                           # 26.11: «Квазимодо 4ч · лонг · 3R (тест)» — paper, every 10 minutes, owner-only output
    api.hacks.start()                        # 20.11: «Взломы → шорт (тест)» — paper, every 5 minutes, owner-only output
    api.peter_cloud.start()                  # 11.11: «Питер» through MetaApi — polls only while the owner has connected it
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(api))
    print(f"cnq-api {VERSION} on 127.0.0.1:{port}", flush=True)

    def _watch() -> None:            # the engine's git pull updates the code → exit, systemd starts the new version
        here = os.path.dirname(os.path.realpath(__file__))
        agents = os.path.join(os.path.dirname(here), "agents")            # what the API imports from the engine's package
        files = lambda: [os.path.join(here, f) for f in os.listdir(here) if f.endswith(".py")] + \
            [os.path.join(agents, f) for f in ("i18n.py", "llm.py", "reversal_desk.py", "listing_short_desk.py", "smart_alts_desk.py", "ivan_study.py", "levels_desk.py", "qm_desk.py", "levels_lab_desk.py", "weekend_desk.py", "dca_desk.py", "dca_safe.py", "breakdown_desk.py", "situation_desk.py", "news_shock.py", "velocity.py", "impulse_desk.py", "patterns.py", "criteria_scorer.py", "forecast.py", "setups_long.py", "pump_desk.py", "quantum.py", "hack_coin.py", "hack_entities.py", "reentry.py", "hack_desk.py", "exp_desks.py", "strategy_board.py", "exp_factory.py", "influencer.py") if os.path.exists(os.path.join(agents, f))]
        stamp = lambda: max(os.path.getmtime(p) for p in files())
        first = stamp()
        while True:
            time.sleep(60)
            try:
                if stamp() != first:
                    print("api code updated — restarting", flush=True)
                    os._exit(0)
            except OSError:
                pass
    import threading
    threading.Thread(target=_watch, daemon=True).start()
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
