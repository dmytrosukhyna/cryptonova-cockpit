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


def test_reentry_watch_signals_then_a_proposal_never_an_order(tmp_path):
    from cnq.api import velocity as VA
    H4 = 4 * 3_600_000
    def b4(path, scale=1.0):
        return [(T + i * H4, p * scale, p * scale * 1.01, p * scale * 0.99, p * scale) for i, p in enumerate(path)]
    down = [60000 - 400 * i for i in range(20)] + [52000, 51000, 50500, 51500, 52500, 51800, 51200, 52000, 53000, 52600]
    bars = {c: b4(down, k) for c, k in (("BTC", 1), ("ETH", 0.03), ("SOL", 0.0012), ("DOT", 0.00005), ("DOGE", 0.000003), ("LTC", 0.0012))}
    oi = [(T + i * 3_600_000, 100.0 - (15 if i > 60 else 0)) for i in range(80)]
    vw = VA.Velocity(str(tmp_path / "vel"))
    sent = []
    r = vw.reentry(now=T, data=(bars, oi, -0.0001), send=lambda txt, chat=None: sent.append(txt) or True)
    assert r["sig"]["reclaim"] and r["sig"]["oi_reset"] and r["sig"]["funding_negative"] and r["sig"]["confirmed"]
    assert r["props"] and {p["coin"] for p in r["props"]} <= {"BTC", "ETH", "SOL", "DOT", "DOGE", "LTC"}
    assert all(p["stop"] < p["zone"][0] and p["risk_pct"] == 0.5 for p in r["props"])
    r2 = vw.reentry(now=T + 60_000, data=(bars, oi, -0.0001))
    assert not r2["props"] and not r2["msgs"]                                     # once, not every minute


def test_alerts_go_to_telegram_and_the_lead_manager_inbox(tmp_path, monkeypatch):
    """03.12 (coordinator): every hack-short / owner-stop / spot-stop alert → Telegram once AND a СРОЧНО block in docs/inbox via the
    engine's data commit (queued in <run>/data/inbox_queue.jsonl, appended after the pull, marked done only after the push)"""
    from cnq.api import velocity as VA
    from cnq import engine as EN
    run = tmp_path / "run"
    (run / "data").mkdir(parents=True)
    vw = VA.Velocity(str(run / "data" / "velocity"))
    f = tmp_path / "hack_short.json"
    json.dump({"alerts": [{"t": T, "text": "Взлом → шорт: открыт шорт CETUS"}]}, open(f, "w"))
    monkeypatch.setenv("CNQ_TG_OWNER_CHAT", "1")
    sent = []
    vw.relay(str(f), send=lambda txt, chat=None: sent.append(txt) or True)
    vw.relay(str(f), send=lambda txt, chat=None: sent.append(txt) or True)
    assert sent == ["Взлом → шорт: открыт шорт CETUS"]
    q = [json.loads(x) for x in open(run / "data" / "inbox_queue.jsonl")]
    assert len(q) == 1 and q[0]["source"] == "шорт на взломах" and q[0]["level"] == "СРОЧНО"
    repo = tmp_path / "repo"
    monkeypatch.setattr(EN, "RUN", str(run))
    monkeypatch.setattr(EN, "REPO", str(repo))
    items = EN.inbox_pending()
    paths = EN.inbox_append(items)
    md = open(repo / paths[0], encoding="utf-8").read()
    assert paths[0].startswith("docs/inbox/") and "· шорт на взломах · СРОЧНО" in md and "CETUS" in md
    assert EN.inbox_append(items) == [] and open(repo / paths[0], encoding="utf-8").read() == md   # retry after a landed push → no repeat
    EN.inbox_mark(items)
    assert EN.inbox_pending() == []


def test_hourly_long_setups_only_when_flat_and_concrete(tmp_path):
    from cnq.api import velocity as VA
    H = 3_600_000
    path = [54000, 53500, 53000, 52500, 52000, 51500, 51000, 50810, 51300, 51800, 52300, 52800, 53300, 53800, 54300, 54800, 55030, 54700, 54300,
            53900, 53500, 53100, 52800, 52600, 52900, 53200, 53000, 52800, 52700, 52900, 53100, 53300, 53200, 53000, 53100, 53200]
    rows = [[T + i * H, p, p * 1.002, p * 0.998, p] for i, p in enumerate(path)]
    (tmp_path / "vel").mkdir()
    vw = VA.Velocity(str(tmp_path / "vel"))
    assert vw.tick_setups(now=T, bars1h={"BTC": rows, "ETH": [], "SOL": []}, flat=False) == []      # longs open → nothing
    out = vw.tick_setups(now=T + H, bars1h={"BTC": rows, "ETH": [], "SOL": []}, flat=True)
    assert out and out[0]["coin"] == "BTC" and out[0]["R"] >= 1.5 and out[0]["stop"] < out[0]["level"] < out[0]["target"]
    from cnq.agents import setups_long as SL
    assert SL.allowed() is False and not (tmp_path / "inbox_queue.jsonl").exists()      # negative expectancy → never proposed
