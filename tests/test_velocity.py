"""03.12 (owner 14:03): the price-velocity watchdog — T1 at −1.2% in 15 min, T2 at −2.5% in 1 h, one alert per episode, the mirror up."""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T = 1_796_270_000_000


def _closes(path):
    """path: [(minute, price)] anchors → one close per minute, linear in between"""
    out = []
    for (m0, p0), (m1, p1) in zip(path, path[1:]):
        for m in range(m0, m1):
            out.append((T + m * 60_000, p0 + (p1 - p0) * (m - m0) / (m1 - m0)))
    out.append((T + path[-1][0] * 60_000, path[-1][1]))
    return out


def test_tiers_and_episodes():
    from cnq.agents import velocity as V
    flat = _closes([(0, 60000), (240, 60000)])
    assert V.evaluate(flat, None, None) == []
    c = _closes([(0, 60000), (225, 60000), (240, 59200)])                    # −1.33% in 15 min
    h = V.evaluate(c, None, None)
    assert {(x["tier"], x["rule"], x["dir"]) for x in h} == {("T1", "btc15", "down")}
    st = {}
    f = V.episodes(h, st, T)
    assert [(x["tier"], x["dir"]) for x in f] == [("T1", "down")]
    assert V.episodes(h, st, T + 5 * 60_000) == []                             # the same episode: no second alert
    c2 = _closes([(0, 60000), (180, 60000), (240, 58400)])                     # −2.67% in 1 h → T2
    h2 = V.evaluate(c2, None, None)
    assert any(x["tier"] == "T2" and x["rule"] == "btc60" for x in h2)
    f2 = V.episodes(h2, st, T + 6 * 60_000)
    assert [(x["tier"], x["dir"]) for x in f2] == [("T2", "down")]
    up = V.evaluate(_closes([(0, 60000), (225, 60000), (240, 60800)]), None, None)
    assert {(x["tier"], x["dir"]) for x in up} == {("T1", "up")}             # the mirror
    br = {f"C{i}": (-2.5 if i < 20 else 0.0) for i in range(30)}
    assert any(x["rule"] == "breadth" and x["dir"] == "down" for x in V.evaluate(flat, br, None))
    lv = V.evaluate(flat, None, {"low": 60000.0, "high": 61000.0, "close15": 59800.0})
    assert [(x["tier"], x["rule"]) for x in lv] == [("T2", "level")]
    post = V.urgent_move_post({"dir": "down"}, {"r60": -4.3, "r240": -3.0}, {"low": 56791.0})
    assert post.startswith("<b>⚡ СРОЧНО: биткоин резко падает — −4,3% за час") and "кит" not in post.lower()


def test_tick_T1_then_T2_runs_the_full_analysis(tmp_path, monkeypatch):
    from cnq.api import news_shock as NA
    from cnq.api import velocity as VA
    from cnq.agents import news_shock as NS
    ns = NA.NewsShock(str(tmp_path / "ns"), str(tmp_path), llm=False)
    monkeypatch.setattr(ns, "analysis", lambda px: {"btc": px.get("BTC"), "btc_low24": 58000.0, "btc_high24": 60500.0, "btc_atr1h": 400.0,
                                                     "real_positions": [{"inst": "SOL-USDT-SWAP", "side": "long", "kind": "DCA", "lev": 5, "upnl_usd": -3}]})
    monkeypatch.setattr(ns, "owner_chat", lambda: "1")
    monkeypatch.setattr(ns, "tick", lambda *a, **k: None)
    vw = VA.Velocity(str(tmp_path / "vel"), ns)
    sent, posts = [], []
    so = lambda txt, chat=None: sent.append(txt) or True
    sc = lambda txt, parse_mode=None: posts.append(txt) or True
    c = _closes([(0, 60000), (225, 60000), (240, 59200)])
    f = vw.tick(now=T + 240 * 60_000, data=(c, {"low": 58000.0, "high": 60500.0, "close15": 59300.0}, {"BTC": 59200.0}), send_owner=so, send_channel=sc)
    assert [(x["tier"], x["dir"]) for x in f] == [("T1", "down")] and sent[0].startswith("⚠️ T1 «внимание»") and "без заголовка" in sent[0]
    c2 = _closes([(0, 61000), (180, 60000), (225, 59200), (241, 57300)])        # −4.5% in 1 h, no news → T2 + the channel post
    f = vw.tick(now=T + 241 * 60_000, data=(c2, {"low": 58000.0, "high": 60500.0, "close15": 57400.0}, {"BTC": 57300.0}), send_owner=so, send_channel=sc)
    assert [(x["tier"], x["dir"]) for x in f] == [("T2", "down")]
    assert "🚨 T2" in sent[-1] and "SOL-USDT-SWAP long DCA" in sent[-1] and "pause_new_longs" in sent[-1]
    assert posts and posts[0].startswith("<b>⚡ СРОЧНО: биткоин резко падает")
    st = json.load(open(tmp_path / "ns" / "state.json"))
    assert NS.active(st, T + 242 * 60_000, 6.0, "bear", True)["source"] == "velocity"     # the guard / paper desks see it (guard needs armed)
    assert NS.guard({"CNQ_NEWS_SHOCK": str(tmp_path / "ns" / "state.json")}, {"news_guard_1203": {"armed": False}}, T + 242 * 60_000) is None
    assert NS.guard({"CNQ_NEWS_SHOCK": str(tmp_path / "ns" / "state.json")}, {"news_guard_1203": {"armed": True}}, T + 242 * 60_000)
    hits = [json.loads(x) for x in open(tmp_path / "vel" / "hits.jsonl")]
    assert [h["tier"] for h in hits] == ["T1", "T2"] and all("owner_alert" in h["steps"] for h in hits)


def test_impulse_desk_paper_short_on_a_btc_drop(tmp_path):
    from cnq.agents import impulse_desk as ID
    from cnq.api import velocity as VA
    import random
    random.seed(3)
    def bars(path, scale=1.0):
        c = [p for _, p in _closes(path)]
        out = []
        for i, x in enumerate(c):
            x = x * scale * (1 + random.uniform(-2e-4, 2e-4))
            out.append((T + i * 60_000, x, x * 1.0003, x * 0.9997, x))
        return out
    path = [(0, 60000), (200, 60000), (205, 59300), (300, 58500)]           # −1.17% in 5 min, then it keeps falling
    B = {"BTC": bars(path), "ETH": bars(path, 1 / 30), "SOL": bars(path, 1 / 800)}
    v = {"id": "t", "kind": "pct", "x": 1.0, "w": 5, "dir": "both", "inst": "BTC", "stop": "origin", "exit": "1h"}
    r = ID.replay(B, [v, {**v, "id": "e", "inst": "ETH"}], [], T + 190 * 60_000)
    assert r["t"]["trades"] == 1 and r["t"]["entries"][0][1] == "S" and r["t"]["last"][0]["pnl"] > 0
    assert r["e"]["entries"][0][0] == "ETH"
    json.dump({"variants": [v], "top5": [], "label": "не доказано"}, open(tmp_path / "c.json", "w"))
    vw = VA.Velocity(str(tmp_path / "vel"))
    cut = {c: rows[:206] for c, rows in B.items()}
    import cnq.api.velocity as mod
    orig = mod.os.path.join
    out = None
    try:
        mod.os.path.join = lambda *a: str(tmp_path / "c.json") if a and a[-1] == "impulse_desks.json" else orig(*a)
        out = vw.tick_impulse(now=T + 206 * 60_000, bars=cut)
    finally:
        mod.os.path.join = orig
    assert out and out["desks"]["t"]["open"][0]["side"] == "S"
