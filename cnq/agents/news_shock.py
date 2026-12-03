"""Real-time news shocks (owner 03.12.2026 13:51, after the NSA / CISA / ONCD cryptography statement that the 30-minute GitHub
news intake missed). Runs every 60 s on the server (cnq/api/news_shock.py thread).

Pipeline per tick:
  1. fetch the sources (RSS / JSON, in parallel, 8 s each): crypto press, US government (White House, NSA, CISA, NIST, SEC, Treasury),
     exchange announcements (Binance, OKX, Coinbase status) and hacks (DeFiLlama); dedupe by link / title;
  2. classify every NEW item: keywords first (category, direction, a base severity); an item that hits a keyword or comes from an
     official source is sent to the LLM (CNQ_LLM_KEY) for {category, direction, severity 1–5, coins, title_ru, summary_ru};
     critical = severity ≥ 4;
  3. confirm with price: BTC's move since the item was seen (OKX tickers, a minute ring) and the breadth of the 18 core coins —
     a critical bearish item followed by BTC ≤ −1.5 % within 15–60 min = «шок подтверждён» (mirror for bullish).
Actions (cnq/api/news_shock.py): an owner alert at once for a critical item; an urgent channel post («⚡ СРОЧНО») when the shock
is confirmed (or severity 5), ≤ 1 per story, ≤ 3 a day, ≥ 30 min apart, through the channel lint; the state file feeds «Ситуация
сейчас» (the news input) and the breakdown desk's news-confirmed variant; the real-account guard (owner key `news_guard_1203`)
reads active() — it is OFF until the owner arms it."""
from __future__ import annotations

import hashlib
import html
import json
import re
import time

FEEDS = {
    # crypto press
    "coindesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "cointelegraph": "https://cointelegraph.com/rss",
    "theblock": "https://www.theblock.co/rss.xml",
    "decrypt": "https://decrypt.co/feed",
    "bloomberg_crypto": "https://feeds.bloomberg.com/crypto/news.rss",
    # US government
    "whitehouse": "https://www.whitehouse.gov/news/feed/",
    "whitehouse_briefing": "https://www.whitehouse.gov/briefing-room/feed/",
    "nsa": "https://www.nsa.gov/DesktopModules/ArticleCS/RSS.ashx?ContentType=1&Site=920&max=20",
    "cisa_news": "https://www.cisa.gov/news.xml",
    "cisa_advisories": "https://www.cisa.gov/cybersecurity-advisories/all.xml",
    "nist": "https://www.nist.gov/news-events/news/rss.xml",
    "sec": "https://www.sec.gov/news/pressreleases.rss",
    "treasury": "https://home.treasury.gov/system/files/126/ofac.xml",
    # fast aggregators (03.12: the fastest sources matter most; latency measured per source)
    "treeofalpha": "https://news.treeofalpha.com/api/news?limit=50",
    # exchanges and hacks (JSON)
    "binance_ann": "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query?type=1&pageNo=1&pageSize=20",
    "okx_ann": "https://www.okx.com/api/v5/support/announcements",
    "coinbase_status": "https://status.coinbase.com/history.rss",
    "defillama_hacks": "https://api.llama.fi/hacks",
}
OFFICIAL = {"whitehouse", "whitehouse_briefing", "nsa", "cisa_news", "cisa_advisories", "nist", "sec", "treasury"}
KEYS = [  # (regex, category, direction, base severity)
    (r"quantum|post-quantum|cryptanaly|elliptic|ecdsa|secp256k1|sha-?256|private key|cryptograph|encryption (threat|break)",
     "security", "bear", 4),
    (r"hack|exploit|drain|stolen|breach|compromis|attack", "hack", "bear", 3),
    (r"vulnerab|zero.day|cve-\d|backdoor|supply.chain attack|security (flaw|bug|incident|advisory)", "security", "bear", 3),   # 03.12 17:18: default bearish
    (r"insolven|bankrupt|withdrawals? (halt|paus|suspend)|halts? withdraw", "exchange", "bear", 4),
    (r"depeg|de-peg|loses? (its )?peg|usdt.*(below|under) \$?0\.9|usdc.*(below|under) \$?0\.9", "depeg", "bear", 4),
    # 03.12 17:36 (owner: Binance / Iran): enforcement against an exchange — mapped to its token, a general crypto-bearish lean
    (r"(launder|money.laundering|sanction|ofac|\bdoj\b|department of justice|state department|indict|charged|subpoena|"
     r"terror(ist)? financ|\biran|north korea|lazarus|congress(ional)? probe).{0,120}(binance|okx|coinbase|bybit|bitget|kucoin|htx|huobi|kraken|tether)|"
     r"(binance|okx|coinbase|bybit|bitget|kucoin|htx|huobi|kraken|tether).{0,120}(launder|sanction|ofac|\bdoj\b|state department|indict|charged|"
     r"subpoena|terror(ist)? financ|\biran|probe|investigat)", "enforcement", "bear", 4),
    (r"\bban(s|ned)?\b|prohibit|crackdown|outlaw|lawsuit against|sues", "regulation", "bear", 3),
    (r"etf (approv|inflow)|approves? .*etf|strategic (bitcoin )?reserve|buys? bitcoin", "flows", "bull", 3),
    (r"etf (outflow|reject|den)", "flows", "bear", 2),
    (r"rate (cut|hike)|fomc|inflation|cpi|payrolls|tariff", "macro", "", 2),
]
SEVERE_USD = 50_000_000
# 03.12 16:44 (owner): key X accounts as «reassurance / warning» voices. Route today: TreeOfAlpha relays their posts as
# «Name (@handle): text»; an X API key (CNQ_X_BEARER, pay-per-use $0.005 a post read) or a working RSS bridge would add them directly.
VOICES = {  # handle (lower case) → (name, weight 1–3)
    "cz_binance": ("CZ", 3), "binance": ("Binance", 2), "benbybit": ("Ben Zhou (Bybit)", 2), "_richardteng": ("Richard Teng", 2),
    "richardteng": ("Richard Teng", 2), "brian_armstrong": ("Brian Armstrong", 3), "coinbase": ("Coinbase", 2), "saylor": ("Michael Saylor", 3),
    "vitalikbuterin": ("Vitalik Buterin", 2), "paoloardoino": ("Paolo Ardoino (Tether)", 3), "tether_to": ("Tether", 3), "circle": ("Circle", 2),
    "jerallaire": ("Jeremy Allaire (Circle)", 2), "realdonaldtrump": ("Trump", 3), "potus": ("POTUS", 3), "whitehouse": ("White House", 3),
    "davidsacks": ("David Sacks (crypto czar)", 3), "secgov": ("SEC", 3), "paulatkinssec": ("SEC chair", 3), "sechairman": ("SEC chair", 3),
    "tree_news": ("Tree News", 1), "deitaone": ("Walter Bloomberg", 1), "tier10k": ("DB", 1), "watcherguru": ("Watcher Guru", 1),
}
VOICE_RX = re.compile(r"^\s*(.{1,60}?)\s*\(@([A-Za-z0-9_]{1,20})\)\s*:\s*(.*)$", re.S)
CALM = r"don.?t panic|no need to panic|stay calm|calm|funds are safu|safu|withdrawals (are )?(normal|processing)|fully backed|1:1|bought|buying|we (are )?buying|reserves? (are )?(fine|full)|strong|resilien|long.term"
WARN = r"warn|halt|pause|suspend|scam|exploit|hack|insolven|investigat|ban|sell|risk|vulnerab|emergency"
VOICE_SYS = ("Ты классифицируешь пост ключевой фигуры крипторынка (биржа, эмитент стейблкоина, регулятор, политик). Верни JSON: "
             "{\"tone\": reassurance|warning|neutral, \"severity\": 1-5, \"coins\": [тикеры], \"title_ru\": суть по-русски одной строкой}. "
             "reassurance — успокаивает рынок, подтверждает резервы/вывод средств, сообщает о покупках; warning — предупреждает, "
             "останавливает, расследует, угрожает. severity 4–5 — только если пост может заметно двинуть BTC. Не выдумывай.")


def voice(it: dict) -> dict | None:
    """«Name (@handle): text» from a relay → {handle, name, weight, text} for a watched account, else None"""
    m = VOICE_RX.match(str(it.get("title") or ""))
    if not m:
        return None
    h = m.group(2).lower()
    if h not in VOICES:
        return None
    return {"handle": h, "name": VOICES[h][0], "weight": VOICES[h][1], "text": m.group(3)[:400]}
DIGEST = re.compile(r"starting block|newsletter|digest|daily briefing|week(ly)? (in )?review|recap|roundup|round-up|what happened|top stories|"
                    r"the daily\b|morning (brief|minute)|this week in", re.I)


def _id(link: str, title: str) -> str:
    return hashlib.sha1((link or title or "").strip().lower().encode()).hexdigest()[:16]


def _txt(s) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))).strip()


def parse(name: str, body: str) -> list[dict]:
    """→ [{source, title, summary, link, published (ms or None)}] from RSS / Atom / the JSON sources"""
    out = []
    if name == "defillama_hacks":
        try:
            for h in json.loads(body)[-30:]:
                amt = float(h.get("amount") or 0)
                out.append({"source": name, "title": f"{h.get('name')} hack: ${amt / 1e6:.0f}M ({h.get('technique') or ''})",
                            "summary": f"{h.get('classification') or ''} {h.get('chain') or ''}", "link": f"llama:{h.get('name')}:{h.get('date')}",
                            "published": int(h.get("date") or 0) * 1000, "amount": amt})
        except (ValueError, TypeError):
            pass
        return out
    if name == "treeofalpha":
        try:
            for a in json.loads(body)[:50]:
                out.append({"source": name, "title": a.get("title") or a.get("en") or "", "summary": a.get("body") or "",
                            "link": a.get("url") or a.get("link") or f"tree:{a.get('_id')}", "published": int(a.get("time") or 0) or None})
        except (ValueError, TypeError, AttributeError):
            pass
        return out
    if name == "cryptopanic":
        try:
            for a in json.loads(body).get("results") or []:
                import datetime as dt
                pub = a.get("published_at")
                out.append({"source": name, "title": a.get("title"), "summary": "", "link": a.get("url"),
                            "published": int(dt.datetime.fromisoformat(pub.replace("Z", "+00:00")).timestamp() * 1000) if pub else None})
        except (ValueError, TypeError, AttributeError):
            pass
        return out
    if name == "binance_ann":
        try:
            for c in (json.loads(body).get("data") or {}).get("catalogs") or []:
                for a in c.get("articles") or []:
                    out.append({"source": name, "title": a.get("title"), "summary": "", "link": f"binance:{a.get('code')}",
                                "published": int(a.get("releaseDate") or 0)})
        except (ValueError, AttributeError):
            pass
        return out
    if name == "okx_ann":
        try:
            for g in json.loads(body).get("data") or []:
                for a in g.get("details") or []:
                    out.append({"source": name, "title": a.get("title"), "summary": a.get("annType") or "", "link": a.get("url"),
                                "published": int(a.get("pTime") or 0)})
        except (ValueError, AttributeError):
            pass
        return out
    for blk in re.findall(r"<(?:item|entry)[\s>].*?</(?:item|entry)>", body, re.S):
        t = re.search(r"<title[^>]*>(.*?)</title>", blk, re.S)
        lk = re.search(r"<link[^>]*>(.*?)</link>", blk, re.S) or re.search(r'<link[^>]*href="([^"]+)"', blk)
        d = re.search(r"<(?:description|summary|content:encoded)[^>]*>(.*?)</(?:description|summary|content:encoded)>", blk, re.S)
        p = re.search(r"<(?:pubDate|published|updated|dc:date)[^>]*>(.*?)</", blk, re.S)
        title = _txt(re.sub(r"<!\[CDATA\[|\]\]>", "", t.group(1))) if t else ""
        if not title:
            continue
        pub = None
        if p:
            from email.utils import parsedate_to_datetime
            import datetime as dt
            raw = p.group(1).strip()
            try:
                pub = int(parsedate_to_datetime(raw).timestamp() * 1000)
            except (TypeError, ValueError):
                try:
                    pub = int(dt.datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp() * 1000)
                except ValueError:
                    pub = None
        out.append({"source": name, "title": title, "summary": _txt(re.sub(r"<!\[CDATA\[|\]\]>", "", d.group(1)))[:500] if d else "",
                    "link": _txt(lk.group(1)) if lk else "", "published": pub})
    return out


def keywords(it: dict) -> dict:
    """the keyword pre-classification → {category, direction, severity} (severity 0 = nothing)"""
    t = (it.get("title", "") + " " + it.get("summary", "")).lower()
    best = {"category": None, "direction": "", "severity": 0}
    for rx, cat, d, sev in KEYS:
        if re.search(rx, t):
            if cat == "hack" and float(it.get("amount") or 0) >= SEVERE_USD:
                sev = 4
            if sev > best["severity"]:
                best = {"category": cat, "direction": d, "severity": sev}
    if it.get("source") in OFFICIAL and best["category"] in ("security", "regulation"):
        best["severity"] = max(best["severity"], 4)
    return best


LLM_SYS = ("Ты классифицируешь новости для крипторынка. Верни JSON: {\"category\": security|hack|exchange|depeg|regulation|enforcement|flows|macro|other, "
           "\"direction\": bear|bull|neutral, \"severity\": 1-5, \"coins\": [тикеры], \"title_ru\": краткий заголовок по-русски, "
           "\"summary_ru\": одно предложение по-русски — что случилось}. Severity 4–5 только для угроз безопасности крипты (криптография, "
           "квантовые атаки, взлом биржи или моста > $50M, отвязка стейблкоина), запретов, банкротства крупной биржи и действий властей США "
           "(Минюст, Минфин/OFAC, Госдеп, SEC) против крупной биржи — это enforcement, bear. Не выдумывай фактов.")


def classify_voice(it: dict, v: dict, llm=None) -> dict:
    """a watched account's post → category «voice», direction bull (reassurance) / bear (warning), severity by tone × weight"""
    t = v["text"].lower()
    tone = "warning" if re.search(WARN, t) else "reassurance" if re.search(CALM, t) else "neutral"
    sev = (2 + (v["weight"] >= 3)) if tone != "neutral" else 1
    out = {"category": "voice", "direction": {"reassurance": "bull", "warning": "bear"}.get(tone, ""), "severity": sev, "coins": [],
           "title_ru": None, "summary_ru": None, "by": "keywords", "voice": v["handle"], "voice_name": v["name"], "tone": tone}
    if llm is not None:
        try:
            r = llm.json(VOICE_SYS, json.dumps({"account": v["name"], "post": v["text"]}, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            r = None
        if isinstance(r, dict) and r.get("tone") in ("reassurance", "warning", "neutral"):
            try:
                sv = max(1, min(5, int(r.get("severity") or 1)))
            except (TypeError, ValueError):
                sv = 1
            out.update({"tone": r["tone"], "direction": {"reassurance": "bull", "warning": "bear"}.get(r["tone"], ""),
                        "severity": min(sv, 2 + v["weight"]) if r["tone"] != "neutral" else 1, "title_ru": r.get("title_ru"),
                        "coins": [str(c).upper() for c in (r.get("coins") or [])][:6], "by": "llm"})
    return out


def classify(it: dict, llm=None) -> dict:
    v = voice(it)
    if v and v["weight"] >= 2:
        return classify_voice(it, v, llm)
    if v:                                           # a fast headline account (Tree News, Walter Bloomberg, DB, Watcher Guru): its text is news
        it = {**it, "title": v["text"], "via": v["handle"]}
    k = keywords(it)
    out = {**k, "coins": [], "title_ru": None, "summary_ru": None, "by": "keywords"}
    if llm is not None and (k["severity"] >= 2 or it.get("source") in OFFICIAL):
        try:
            r = llm.json(LLM_SYS, json.dumps({k_: it.get(k_) for k_ in ("source", "title", "summary")}, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            r = None
        if isinstance(r, dict) and r.get("severity"):
            try:
                sev = int(r["severity"])
            except (TypeError, ValueError):
                sev = k["severity"]
            out.update({"category": r.get("category") or k["category"], "direction": {"bear": "bear", "bull": "bull"}.get(r.get("direction"), ""),
                        "severity": max(1, min(5, sev)), "coins": [str(c).upper() for c in (r.get("coins") or [])][:8],
                        "title_ru": r.get("title_ru"), "summary_ru": r.get("summary_ru"), "by": "llm"})
            if k["category"] in ("security", "hack") and out["direction"] == "":
                out["direction"] = "bear"                         # 03.12 17:18 (owner): security / vulnerability headlines default bearish
            if k["severity"] >= 4 and k["category"] == "security" and out["direction"] == "bear":
                out["severity"] = max(out["severity"], 4)         # the keyword floor for a cryptography threat stays (bearish reading only)
    if DIGEST.search(f"{it.get('title') or ''}"):
        out["severity"] = min(out["severity"], 2)                 # 03.12: newsletters / digests / recaps are never a shock (a false alarm on day 1)
    return out


STOP = set("about after again amid among bitcoin crypto price prices market markets their there these those which while with would "
           "could should still under over from into than that this what when where will have been were more most says said report".split())


def story_key(title: str) -> set:
    return {w for w in re.findall(r"[a-zа-яё0-9]{5,}", (title or "").lower()) if w not in STOP}


def same_story(a: set, b: set) -> bool:
    return bool(a and b) and len(a & b) / max(1, min(len(a), len(b))) >= 0.5


def attach(st: dict, it: dict, now: int) -> bool:
    """an item about a story already tracked (within 12 h) is not a new event: record its source and lag, return True"""
    k = story_key(it.get("title"))
    for s in reversed(st.get("shocks") or []):
        if now - s["seen_t"] > 12 * 3_600_000:
            break
        if same_story(k, set(s.get("key") or [])):
            src = it.get("source")
            if src not in (s.get("also") or {}) and src != s.get("source"):
                s.setdefault("also", {})[src] = now
                st.setdefault("lat", {}).setdefault(src, []).append(round((now - s["seen_t"]) / 60_000, 1))
                st["lat"][src] = st["lat"][src][-50:]
            return True
    return False


def latency_table(st: dict) -> dict:
    """per source: how often it was FIRST on a story, and its median lag (minutes) when it was not"""
    import statistics
    first = {}
    for s in st.get("shocks") or []:
        first[s.get("source")] = first.get(s.get("source"), 0) + 1
    srcs = set(first) | set(st.get("lat") or {})
    return {k: {"first": first.get(k, 0), "median_lag_min": statistics.median(st["lat"][k]) if (st.get("lat") or {}).get(k) else None}
            for k in sorted(srcs)}


def new_items(st: dict, fetched: list[dict], now: int) -> list[dict]:
    seen = set(st.get("seen") or [])
    out = []
    for it in fetched:
        i = _id(it.get("link"), it.get("title"))
        if i in seen:
            continue
        seen.add(i)
        if it.get("published") and now - it["published"] > 48 * 3_600_000:
            continue                                             # an old item a feed shows again
        out.append({**it, "id": i, "seen_t": now})
    st["seen"] = list(seen)[-6000:]
    return out


def confirm(st: dict, ring: list, now: int) -> list[dict]:
    """update the critical items with the BTC move since they were seen and the breadth; mark «шок подтверждён»"""
    changed = []
    if not ring:
        return changed
    t_now, px_now = ring[-1]
    for s in st.get("shocks") or []:
        if s.get("confirmed") or now - s["seen_t"] > 60 * 60_000:
            continue
        p0 = next((p for t, p in ring if t >= s["seen_t"] - 60_000), None)
        if not p0 or not p0.get("BTC") or not px_now.get("BTC"):
            continue
        mv = px_now["BTC"] / p0["BTC"] - 1
        br = [px_now[c] / p0[c] - 1 for c in px_now if c in p0 and p0[c]]
        s["btc_move"] = round(mv * 100, 2)
        s["breadth_down"] = round(sum(1 for x in br if x < -0.01) / len(br), 2) if br else None
        s["breadth_up"] = round(sum(1 for x in br if x > 0.01) / len(br), 2) if br else None
        if (s["direction"] == "bear" and mv <= -0.015) or (s["direction"] == "bull" and mv >= 0.015):
            s["confirmed"] = now
            changed.append(s)
    return changed


def active(st: dict | None, now: int, hours: float = 6.0, direction: str = "bear", confirmed_only: bool = True) -> dict | None:
    """the latest critical shock of this direction within `hours` (confirmed only, by default) — for the desks and the guard"""
    for s in reversed((st or {}).get("shocks") or []):
        if s.get("direction") != direction or s.get("severity", 0) < 4:
            continue
        t = s.get("confirmed") if confirmed_only else s["seen_t"]
        if t and now - t <= hours * 3_600_000:
            return s
    return None


def news_score(st: dict | None, now: int) -> float | None:
    """the «Ситуация сейчас» news input: a confirmed critical shock in the last 4 h → ±1, an unconfirmed one → ±0.6, else 0"""
    for d, sign in (("bear", -1.0), ("bull", 1.0)):
        if active(st, now, 4.0, d, True):
            return sign
    for d, sign in (("bear", -0.6), ("bull", 0.6)):
        if active(st, now, 4.0, d, False):
            return sign
    return 0.0 if st else None


def _pct(x: float) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + f"{abs(x):.1f}".replace(".", ",") + "%"


def _usd(x: float) -> str:
    return "$" + f"{x:,.0f}".replace(",", " ")


CAT_RU = {"security": "угроза криптографии — официальное заявление", "hack": "крупный взлом", "exchange": "проблемы крупной биржи",
          "depeg": "стейблкоин потерял привязку к доллару", "regulation": "жёсткое регулирование", "flows": "крупный приток денег в крипту",
          "macro": "макро-новость"}


def urgent_post(s: dict, levels: tuple | None = None) -> str:
    """«⚡ СРОЧНО», 3–5 lines in Russian — what happened (with the source), the market's reaction, what the system does"""
    title = s.get("title_ru") or CAT_RU.get(s.get("category") or "", "важная новость для крипторынка")
    src = {"nsa": "АНБ США", "cisa_news": "CISA", "cisa_advisories": "CISA", "whitehouse": "Белый дом", "whitehouse_briefing": "Белый дом",
           "nist": "NIST", "sec": "SEC", "treasury": "Минфин США", "coindesk": "CoinDesk", "cointelegraph": "Cointelegraph",
           "theblock": "The Block", "decrypt": "Decrypt", "bloomberg_crypto": "Bloomberg", "defillama_hacks": "DeFiLlama",
           "binance_ann": "Binance", "okx_ann": "OKX", "coinbase_status": "Coinbase"}.get(s.get("source"), s.get("source"))
    mv = s.get("btc_move")
    lines = [f"<b>⚡ СРОЧНО: {title}</b>",
             (s.get("summary_ru") or "") + (f" Источник: {src}." if src else ""),
             f"Рынок: биткоин {_pct(mv)} с момента новости" + (f", падает большинство монет." if (s.get("breadth_down") or 0) >= 0.6 and s["direction"] == "bear"
                                                             else ".") if mv is not None else "Рынок: реакция ещё формируется."]
    if s.get("direction") == "bear":
        lines.append("Система CRYPTO NOVA AI снижает риск: новые лонги на паузе" + (f", следим за уровнями {_usd(levels[0])} / {_usd(levels[1])}." if levels else "."))
    else:
        lines.append("Система CRYPTO NOVA AI следит за подтверждением движения" + (f" у уровней {_usd(levels[0])} / {_usd(levels[1])}." if levels else "."))
    return "\n".join(x.strip() for x in lines if x and x.strip())


# ── the real-account guard (owner key «news_guard_1203»; OFF until the owner arms it) ──────────────────────────────────────────
GUARD_KEY = "news_guard_1203"


def guard(env=None, ov: dict | None = None, now: int | None = None) -> dict | None:
    """the active guard: a CONFIRMED critical bearish shock within 6 h AND the owner's key armed → {why, until}; else None.
    The state is the server's file (CNQ_NEWS_SHOCK or /opt/cnq/run/data/news_shock/state.json)."""
    import os
    e = os.environ if env is None else env
    if ov is None:
        try:
            from ..execution import owner_overrides as O
            ov = O.load(env=env)
        except Exception:  # noqa: BLE001
            ov = {}
    if not ((ov or {}).get(GUARD_KEY) or {}).get("armed"):
        return None
    try:
        with open(e.get("CNQ_NEWS_SHOCK") or "/opt/cnq/run/data/news_shock/state.json", encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return None
    now = int(now or time.time() * 1000)
    s = active(st, now, 6.0, "bear", True)
    if not s:
        return None
    return {"why": f"защитный режим: {s.get('title_ru') or s.get('title')}", "until": int(s["confirmed"]) + 6 * 3_600_000}
