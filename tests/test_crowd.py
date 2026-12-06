"""06.12 20:50 (owner): «толпа vs крупные» — the indicator, the 5-minute logger on a fake exchange, the hit-log signals, the tester."""
import json, os, sys, tempfile, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

M5, H, DAY = 300_000, 3_600_000, 86_400_000
NOW = 1_800_000_000_000 // M5 * M5


def _fake(now=NOW, days=2, crowd=lambda t: 60.0, top=lambda t: 50.0):
    def http(url):
        u = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        if "binance" in u.netloc:
            step = {"5m": M5, "1h": H, "4h": 4 * H}[q["period"]]
            end = int(q.get("endTime") or now)
            lo = now - days * DAY
            ts = [t for t in range(end // step * step - (int(q["limit"]) - 1) * step, end + 1, step) if t >= lo]
            out = []
            for t in ts:
                if "global" in u.path:
                    out.append({"timestamp": t, "longAccount": crowd(t) / 100})
                elif "Position" in u.path or "topLongShortAccount" in u.path:
                    out.append({"timestamp": t, "longAccount": top(t) / 100})
                elif "openInterest" in u.path:
                    out.append({"timestamp": t, "sumOpenInterestValue": "1000000"})
                else:
                    out.append({"timestamp": t, "buySellRatio": "1.1"})
            return out
        if "rubik" in u.path:
            return {"data": [[str(now - H), "1.5"]]}
        return {"data": [[str(t), "100", "101", "99", str(100 + (t - now) / H), "1"] for t in range(now - 299 * M5, now + 1, M5)][::-1]}
    return http


def test_indicator_changes_divergence_and_line():
    from cnq.agents import crowd as C
    rows = [{"t": NOW - k * M5, "crowd": 60.0 + (5.0 if k == 0 else 0.0), "top_pos": 52.0 - (4.0 if k == 0 else 0.0), "px": 100.0} for k in range(400)]
    ind = C.indicator(rows)
    assert ind["d_crowd_4h"] == 5.0 and ind["d_top_4h"] == -4.0 and ind["divergence_ru"].startswith("толпа набирает лонги")
    assert ind["pctile_30d"] is None                                  # < 7 days logged: no percentile yet
    assert "Толпа BTC: 65% счетов в лонге" in C.line_ru(ind) and "не сигнал" in C.line_ru(ind)
    assert any("набирает" in s for _, s in C.signals(ind, "BTC"))


def test_logger_backfills_then_appends_and_feeds_the_hit_log():
    from cnq.api import crowd as CA, hitlog as HL
    tmp = tempfile.mkdtemp()
    web = os.path.join(tmp, "web"); os.makedirs(web)
    cw = CA.Crowd(os.path.join(tmp, "data", "crowd"), web, env={}, http=_fake(crowd=lambda t: 60.0 + (6.0 if t >= NOW - 2 * H else 0.0)))
    st = cw.tick(NOW)
    assert st and st["rows_logged"] > 500 and not cw.last_err                # ~2 days × 288 × 3 coins back-filled
    doc = json.load(open(os.path.join(web, "crowd.json")))
    b = doc["coins"]["BTC"]
    assert b["now"]["crowd"] == 66.0 and b["now"]["okx_crowd"] == 60.0 and b["hist_1h"] and "Толпа BTC" in b["line_ru"]
    n0 = sum(1 for _ in open(cw.log_path))
    cw.http = _fake(now=NOW + M5, crowd=lambda t: 66.0)
    cw.tick(NOW + M5)
    assert sum(1 for _ in open(cw.log_path)) == n0 + 3                     # one new 5m row per coin
    h = cw.hist_1h()
    assert set(h["coins"]) == {"BTC", "ETH", "SOL"} and h["cols"][1] == "crowd"
    crowd_state = json.load(open(os.path.join(cw.dir, "crowd.json")))
    ent = HL.collect({}, {}, {}, {}, NOW, crowd_state)
    assert all(e["kind"] == "толпа" for e in ent)


def test_crowd_rules_trade_on_hourly_bars():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "research"))
    import crowd_test as CT
    n = 400
    t0 = NOW - n * H
    bars = [(t0 + i * H, 100.0 - (i >= 200) * 0.5 * (i - 200), 100.5 - (i >= 200) * 0.5 * (i - 200), 99.5 - (i >= 200) * 0.5 * (i - 200),
             100.0 - (i >= 200) * 0.5 * (i - 199)) for i in range(n)]
    S = {b[0] + H: {"crowd": 55.0 + (8.0 if i >= 199 else 0.0), "top_pos": 50.0 - (5.0 if i >= 199 else 0.0)} for i, b in enumerate(bars)}
    surge = CT.trades({"template": "crowd_surge", "params": {"coin": "BTC", "x": 3, "hold": 24}}, S, bars)
    div = CT.trades({"template": "crowd_div", "params": {"coin": "BTC", "y": 3, "hold": 24}}, S, bars)
    ext = CT.trades({"template": "crowd_extreme", "params": {"coin": "BTC", "pct": 10, "hold": 24}}, S, bars)
    assert surge and surge[0][1] > 0                  # crowd buys the fall → the short with the price wins
    assert div and div[0][1] > 0                      # large traders cut → follow them (short) in the slide
    assert ext and ext[0][0] > bars[199][0]           # the crowd at its 30-day top → short


def test_the_nine_owner_rows_are_registered_once(tmp_path, monkeypatch):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "research"))
    import crowd_test as CT
    from cnq.agents import research_loop as RL
    monkeypatch.setattr(RL, "LEDGER", str(tmp_path / "l.jsonl")); monkeypatch.setattr(RL, "WEB", str(tmp_path / "w.json"))
    CT.register(); CT.register()
    rows = RL.load()
    assert len(rows) == 15 and {r["source"] for r in rows} == {"owner"} and {r["family"] for r in rows} == {"crowd"}
    assert all("{" not in r["title"] for r in rows)
