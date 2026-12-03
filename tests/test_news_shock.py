"""03.12 (owner 13:51): the news-shock unit — a dry run on today's cryptography story, the guard OFF by default."""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T = 1_796_270_000_000


def _items(t, extra=()):
    return [{"source": "nsa", "title": "NSA, CISA and ONCD urge urgent migration to post-quantum cryptography after AI advances in cryptanalysis",
             "summary": "Joint statement on elliptic curve cryptography risk", "link": "https://www.nsa.gov/x", "published": t - 60_000},
            {"source": "coindesk", "title": "Ethereum devs schedule next upgrade call", "summary": "", "link": "https://cd/1", "published": t}] + list(extra)


def test_dry_run_today_classify_confirm_decide_post_and_alert(tmp_path, monkeypatch):
    from cnq.agents import news_shock as NS
    from cnq.api import news_shock as NA
    q = NA.NewsShock(str(tmp_path / "ns"), str(tmp_path), llm=False)
    monkeypatch.setattr(q, "analysis", lambda px: {"btc": px.get("BTC"), "btc_low24": 58750.0, "btc_high24": 59620.0, "btc_atr1h": 600.0,
                                                    "real_positions": [{"inst": "SOL-USDT-SWAP", "side": "long", "kind": "DCA", "lev": 5, "upnl_usd": -2}]})
    monkeypatch.setattr(q, "owner_chat", lambda: "1")
    sent_o, sent_c = [], []
    q.tick(now=T - 120_000, fetched=([{"source": "coindesk", "title": "old story", "link": "https://cd/0", "published": T - 9e6}], {}),
           tickers={"BTC": 59400.0, "ETH": 1650.0})                                    # the first run only learns
    st = q.tick(now=T, fetched=(_items(T), {"nsa": 2}), tickers={"BTC": 59357.0, "ETH": 1648.0},
                send_owner=lambda txt, chat=None: sent_o.append(txt) or True, send_channel=lambda txt, parse_mode=None: sent_c.append(txt) or True)
    assert len(st["shocks"]) == 1 and st["shocks"][0]["category"] == "security" and st["shocks"][0]["severity"] >= 4
    assert sent_o and not sent_c                                                     # owner at once; the channel waits for the price
    st = q.tick(now=T + 40 * 60_000, fetched=(_items(T, [{"source": "cointelegraph", "title": "Bitcoin falls after NSA urges post-quantum cryptography migration",
                                                          "summary": "", "link": "https://ct/2", "published": T + 39 * 60_000}]), {}),
                tickers={"BTC": 58200.0, "ETH": 1600.0},
                send_owner=lambda txt, chat=None: sent_o.append(txt) or True, send_channel=lambda txt, parse_mode=None: sent_c.append(txt) or True)
    s = st["shocks"][0]
    assert s["confirmed"] and s["btc_move"] <= -1.5 and len(st["shocks"]) == 1 and "cointelegraph" in s["also"]   # one story, one action set
    assert sent_c and sent_c[0].startswith("<b>⚡ СРОЧНО") and "снижает риск" in sent_c[0] and "кит" not in sent_c[0].lower()
    D = st["decisions"][-1]
    assert [p["step"] for p in D["paper"]] == ["a", "b", "c"] and D["real_proposal"][0]["action"] == "pause_new_longs"
    assert NS.news_score(st, T + 41 * 60_000) == -1.0
    lines = [json.loads(x) for x in open(tmp_path / "ns" / "chain.jsonl")]
    assert [x["step"] for x in lines][:4] == ["classified", "analysed", "decided", "owner_alert"]
    # a second confirmation does not post again; the daily cap and cooldown hold
    assert q.post_channel(s, {}, st, T + 50 * 60_000, send=lambda *a, **k: True) == "already"


def test_no_chase_and_the_guard_is_off_unless_armed(tmp_path):
    from cnq.agents import news_shock as NS
    from cnq.api import news_shock as NA
    s = {"id": "x", "category": "security", "direction": "bear", "severity": 5, "confirmed": T, "btc_at": 59400.0}
    imap = json.load(open(os.path.join(NA.ROOT, "config", "news_impact_map.json")))
    D = NA.NewsShock.decide(s, {"btc": 56000.0, "btc_low24": 58750.0, "btc_high24": 59620.0, "btc_atr1h": 600.0, "real_positions": []}, imap)
    assert D["chase"]["too_late"] and D["paper"][-1]["action"] == "wait_retest"                # −3,400 > 1.5 × 600: no new short
    st = {"shocks": [{**s, "seen_t": T}]}
    p = tmp_path / "state.json"
    p.write_text(json.dumps(st))
    env = {"CNQ_NEWS_SHOCK": str(p)}
    assert NS.guard(env, {}, T + 60_000) is None                                             # not armed → nothing
    g = NS.guard(env, {"news_guard_1203": {"armed": True}}, T + 60_000)
    assert g and g["until"] == T + 6 * 3_600_000
    assert NS.guard(env, {"news_guard_1203": {"armed": True}}, T + 7 * 3_600_000) is None
    raw = json.load(open(os.path.join(NA.ROOT, "config", "owner_overrides.json")))
    assert raw["news_guard_1203"]["armed"] is False


def test_digest_and_bull_llm_reading_are_not_shocks():
    from cnq.agents import news_shock as NS
    class L:
        available = True
        def json(self, *a, **k):
            return {"category": "security", "direction": "bull", "severity": 2, "coins": []}
    it = {"source": "treeofalpha", "title": "The Block (@TheBlockCo): THE STARTING BLOCK: Fireblocks VP of Research on post-quantum cryptography", "summary": ""}
    assert NS.classify(it, L())["severity"] <= 2
    assert NS.classify(it, None)["severity"] <= 2
    it2 = {"source": "x", "title": "Researchers say quantum progress is good news for bitcoin's post-quantum upgrade", "summary": ""}
    assert NS.classify(it2, L())["severity"] == 2


def test_a_key_account_alerts_the_owner_and_acts_on_paper_only_after_price_and_flow(tmp_path, monkeypatch):
    from cnq.api import news_shock as NA
    q = NA.NewsShock(str(tmp_path / "ns"), str(tmp_path), llm=False)
    monkeypatch.setattr(q, "owner_chat", lambda: "1")
    monkeypatch.setattr(q, "analysis", lambda px: {"btc": px.get("BTC"), "btc_low24": 50000.0, "btc_high24": 54000.0, "btc_atr1h": 500.0, "real_positions": []})
    flow = {"taker_buy": 0.50, "oi_chg_1h_pct": 0.4}
    monkeypatch.setattr(q, "flow", lambda: dict(flow))
    sent, posts = [], []
    so = lambda txt, chat=None: sent.append(txt) or True
    sc = lambda txt, parse_mode=None: posts.append(txt) or True
    T0 = 1_796_310_000_000
    q.tick(now=T0 - 120_000, fetched=([{"source": "treeofalpha", "title": "old", "link": "x0", "published": T0 - 9e6}], {}), tickers={"BTC": 52000.0})
    it = [{"source": "treeofalpha", "title": "CZ (@cz_binance): Don't panic. Funds are SAFU.", "summary": "", "link": "tree:1", "published": T0 - 30_000}]
    st = q.tick(now=T0, fetched=(it, {}), tickers={"BTC": 52000.0}, send_owner=so, send_channel=sc)
    assert sent and "CZ" in sent[0] and "успокаивает" in sent[0] and not st.get("shocks") and st["voices"]["cz_binance"]["n"] == 1
    st = q.tick(now=T0 + 20 * 60_000, fetched=(it, {}), tickers={"BTC": 52700.0}, send_owner=so, send_channel=sc)
    assert not st.get("shocks")                                                       # +1.3% but the flow is neutral → no paper action
    flow["taker_buy"] = 0.58
    st = q.tick(now=T0 + 25 * 60_000, fetched=(it, {}), tickers={"BTC": 52700.0}, send_owner=so, send_channel=sc)
    assert st["shocks"] and st["shocks"][-1]["voice"] == "cz_binance" and st["shocks"][-1]["confirmed"] and not posts
    assert st["decisions"][-1]["direction"] == "bull"
