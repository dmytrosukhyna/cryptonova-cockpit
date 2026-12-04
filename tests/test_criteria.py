"""03.12 (owner 17:21): the criteria library and the «за / против» board."""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T = 1_796_300_000_000


def test_library_and_board():
    from cnq.agents import criteria_scorer as CS
    lib = CS.library()
    ids = {c["id"] for c in lib["criteria"]}
    assert {"news_security", "news_voice_calm", "vel_t2_down", "pat_desc_tri", "realized_price", "wy_sow_utad", "speed_volume_sell"} <= ids
    assert all(c["status"] in lib["statuses"] and c["direction"] in ("bull", "bear", "context") for c in lib["criteria"])
    I = {"shocks": [{"category": "security", "severity": 4, "seen_t": T - 3_600_000, "confirmed": T - 3_000_000, "direction": "bear", "title": "NSA quantum"}],
         "vel_hits": [[T - 1_800_000, "T2", "down"]], "patterns": [{"coin": "BTC", "kind": "descending_triangle", "status": "broken_down", "tf": "4h", "level": 58000}],
         "factors": {"factors": {"sentiment": {"lean": "bull"}}}, "btc": 52800}
    b = CS.evaluate(I, T, lib)
    assert b["lean"] == "bear" and b["score"] < 0 and len(b["drivers"]) == 3 and b["pro"] and b["contra"]
    assert "за падение" in CS.short_ru(b)
    assert CS.evaluate({}, T, lib)["lean"] == "neutral"


def test_weekly_generator_adds_untested_candidates(tmp_path):
    from cnq.api import velocity as VA
    class L:
        available = True
        def json(self, *a, **k):
            return {"criteria": [{"id": "oi_spike_down", "name_ru": "Скачок OI в падении", "category": "derivatives", "how": "x", "direction": "bear", "horizon": "4h"},
                                 {"id": "news_security", "name_ru": "дубль"}]}
    vw = VA.Velocity(str(tmp_path / "vel"))
    out = vw.tick_criteria_gen(now=T, llm=L())
    saved = json.load(open(tmp_path / "vel" / "criteria_candidates.json"))
    assert [c["id"] for c in saved] == ["oi_spike_down"] and saved[0]["status"] == "untested" and out


def test_eth_sol_boards_and_the_forecast(tmp_path):
    from cnq.agents import criteria_scorer as CS, forecast as FC
    I = {"patterns": [{"coin": "ETH", "kind": "descending_triangle", "status": "near", "tf": "4h", "level": 1500, "line_now": 1650, "target": 1300},
                      {"coin": "BTC", "kind": "descending_triangle", "status": "broken_down", "tf": "4h", "level": 58000, "line_now": 60500, "target": 52000}],
         "factors": {"factors": {"eth_btc": {"lean": "bull"}, "onchain": {"btc_realized_price": 52900}}}, "btc": 54300}
    e = CS.evaluate(I, T, None, "ETH")
    assert e["coin"] == "ETH" and any(r["id"] == "eth_btc_trend" for r in e["pro"]) and any(r["id"] == "pat_desc_tri" for r in e["contra"])
    b = CS.evaluate(I, T)
    fc = FC.build(b, T, 54300, {"low": 50810, "high": 60180}, I["patterns"], I["factors"], {"ETH": e})
    assert fc["support"][0]["px"] < 54300 < fc["resistance"][0]["px"] and "Отмена взгляда" in fc["text_ru"] and "ETH" in fc["text_ru"]
    assert any(s["name"] == "реализованная цена" for s in fc["support"])


def test_speed_hits_decay_and_cancel_and_the_4h_structure_counts():
    from cnq.agents import criteria_scorer as CS, forecast as FC
    H = 3_600_000
    I = {"vel_hits": [[T - 7 * H, "T2", "down"], [T - 30 * 60_000, "T1", "down"]]}
    b = CS.evaluate(I, T)
    ids = {r["id"] for r in b["contra"]}
    assert "vel_t2_down" not in ids and "vel_t1_down" in ids                    # T2 older than 6 h → gone
    I["vel_hits"].append([T - 10 * 60_000, "T1", "up"])
    assert "vel_t1_down" not in {r["id"] for r in CS.evaluate(I, T)["contra"]}  # a later hit the other way cancels
    # a rebound: lows 50 810 → 51 305 → 51 410 and a close above the last pivot high
    path = [53000, 54000, 55100, 54000, 52000, 50810, 52500, 53200, 51305, 52800, 53600, 52900, 51410, 52600, 53900, 54400, 54300]
    rows = [[T + i * 4 * H, p, p * 1.003, p * 0.997, p] for i, p in enumerate(path)]
    b2 = CS.evaluate({"bars4h": {"BTC": rows}}, T)
    assert any(r["id"] == "structure_4h" for r in b2["pro"]) and b2["lean"] == "bull"
    fc = FC.build(b2, T, 54300, {"low": 50810, "high": 59829}, [], {}, None, rows)
    assert fc["resistance"] and fc["resistance"][0]["px"] < 59829 and "пик 4ч" in fc["resistance"][0]["name"]


def test_the_1h_structure_sees_the_rebound_and_the_levels_are_near():
    from cnq.agents import criteria_scorer as CS, forecast as FC
    H = 3_600_000
    path = [55000, 54000, 53000, 52000, 51000, 50810, 51500, 52200, 52600, 52300, 51900, 51600, 51305, 51700, 52300, 52900, 53300, 53000, 52500,
            52000, 51700, 51410, 51900, 52500, 53200, 53800, 54400, 54600, 54300, 54100, 53900, 53700, 53500, 53300, 53200, 53100]
    rows = [[T + i * H, p, p * 1.002, p * 0.998, p] for i, p in enumerate(path)]
    b = CS.evaluate({"bars1h": {"BTC": rows}}, T)
    assert any(r["id"] == "structure_1h" and r["side"] == 1 for r in b["pro"])
    fc = FC.build(b, T, 53100, {"low": 50810, "high": 59829}, [], {}, None, None, rows)
    assert fc["support"] and fc["support"][0]["px"] < 53100 and fc["resistance"][0]["px"] < 56000


def test_forecast_sanity_names_signs_and_levels():
    from cnq.agents import criteria_scorer as CS, forecast as FC
    H = 3_600_000
    # (1) a T2 down 7 h old is gone; a fresh one counts — decay by the hit's own time
    assert "vel_t2_down" not in {r["id"] for r in CS.evaluate({"vel_hits": [[T - 7 * H, "T2", "down"]]}, T)["contra"]}
    assert "vel_t2_down" in {r["id"] for r in CS.evaluate({"vel_hits": [[T - 10 * 60_000, "T2", "down"]]}, T)["contra"]}
    # (2) a bearish 4h structure is named for what it is, never «higher low»
    down = [61000, 60500, 61400, 59000, 57800, 59500, 60700, 58500, 56000, 54000, 52000, 51000, 52500, 53000]
    rows = [[T + i * 4 * H, p, p * 1.003, p * 0.997, p] for i, p in enumerate(down)]
    b = CS.evaluate({"bars4h": {"BTC": rows}}, T)
    st = [d for d in b["drivers"] if d["name"].startswith("Структура 4ч")]
    assert st and st[0]["side"] == "за падение" and "минимум выше" not in st[0]["name"]
    # (3) levels near the price only; empty supports / bad signs fail the sanity check
    p1 = [55000, 54000, 53000, 52000, 51000, 50810, 51500, 52200, 52600, 52300, 51900, 51600, 51305, 51700, 52300, 52900, 53300, 53000, 52500,
          52000, 51700, 51410, 51900, 52500, 53200, 53800, 54400, 54600, 54300, 54100, 53900, 53700, 53500, 53300, 53200, 53000]
    r1 = [[T + i * H, p, p * 1.002, p * 0.998, p] for i, p in enumerate(p1)]
    fc = FC.build(b, T, 53000, {"low": 50810, "high": 59829}, [], {}, None, rows, r1)
    assert all(abs(x["px"] / 53000 - 1) <= 0.10 for x in fc["support"] + fc["resistance"]) and fc["support"] and fc["resistance"]
    assert fc["resistance"][0]["px"] < 55000 and FC.sanity(fc) == []
    assert "нет сопротивлений" in FC.sanity(FC.build(b, T, 53000, {"low": 50810, "high": 59829}, [], {}, None, rows))   # far levels only → refused
    bad = dict(fc, support=[], drivers=[{"name": "Резкое падение BTC (T2)", "side": "за рост"}])
    assert len(FC.sanity(bad)) == 2



def test_a_fresh_bounce_top_counts_as_resistance():
    from cnq.agents import criteria_scorer as CS, forecast as FC
    H = 3_600_000
    p1 = [56000 - 300 * i for i in range(20)] + [50810, 51500, 52300, 53200, 54100, 55030, 54500, 53900, 53400, 53100]
    r1 = [[T + i * H, p, p * 1.001, p * 0.999, p] for i, p in enumerate(p1)]
    fc = FC.build(CS.evaluate({}, T), T, 53100, {"low": 50810, "high": 59829}, [], {}, None, None, r1)
    assert fc["resistance"] and abs(fc["resistance"][0]["px"] - 55030 * 1.001) < 60 and FC.sanity(fc) == []


def test_the_24h_range_fills_in_when_the_pivots_are_far():
    """03.12 19:00: the 4h pivots above were all > +10 % and the 1h fetch failed → the 24 h high must stand in"""
    from cnq.agents import criteria_scorer as CS, forecast as FC
    H = 3_600_000
    down = [61000, 60500, 61400, 59000, 57800, 59500, 60700, 58500, 56000, 54000, 52000, 51000, 52500, 53000]
    rows = [[T + i * 4 * H, p, p * 1.003, p * 0.997, p] for i, p in enumerate(down)]
    fc = FC.build(CS.evaluate({}, T), T, 53000, {"low": 50810, "high": 55030}, [], {}, None, rows, None)
    assert [x["name"] for x in fc["resistance"]] == ["максимум 24 ч"] and fc["support"] and FC.sanity(fc) == []


def test_forecast_side_hysteresis():
    """04.12 (coordinator): bear ↔ neutral flapped 6+ times overnight — the side changes only past ±0.3 held for 2 runs"""
    from cnq.agents import forecast as FC
    side, pend = "bear", None
    seq = [-0.37, 0.08, -0.62, 0.08, -0.37, 0.05, -1.8]          # the overnight scores: one-run blips → no change
    changes = 0
    for sc in seq:
        side, pend, ch = FC.stable_side(side, pend, sc)
        changes += ch
    assert changes == 0 and side == "bear"
    side, pend, ch = FC.stable_side("bear", None, -0.2)           # −0.2 is inside ±0.3 → neutral candidate, run 1
    assert side == "bear" and not ch and pend == {"side": "neutral", "n": 1}
    side, pend, ch = FC.stable_side(side, pend, 0.1)              # run 2 → changes
    assert side == "neutral" and ch and pend is None
    side, pend, ch = FC.stable_side("neutral", None, 0.29)        # not past +0.3 → stays
    assert side == "neutral" and not ch


def test_forecast_inbox_once_no_duplicates(tmp_path, monkeypatch):
    """the change block and the daily block are never two identical blocks; the same text is not queued twice"""
    import json, time
    from cnq.api import velocity as V
    vw = V.Velocity(str(tmp_path / "velocity"))
    q = tmp_path / "inbox_queue.jsonl"
    scores = iter([-0.5, 0.1, 0.1, 0.1, 0.1])
    from cnq.agents import criteria_scorer as CS
    real = CS.evaluate

    def ev(I, now, *a):
        b = real(I, now, *a)
        if not a:
            b["score"] = next(scores)
        return b
    monkeypatch.setattr(CS, "evaluate", ev)
    from cnq.agents import forecast as FC
    monkeypatch.setattr(FC, "sanity", lambda fc: [])
    base = 1_796_360_000_000 - 1_796_360_000_000 % 86_400_000 + 3 * 3_600_000      # 05:00 Kyiv: before the daily block
    for i in range(4):
        vw.tick_criteria(now=base + i * 900_000)
    lines = [json.loads(x) for x in open(q, encoding="utf-8")] if q.exists() else []
    ch = [x for x in lines if x["source"] == "прогноз изменился"]
    assert len(ch) == 1 and len({x["id"] for x in lines}) == len(lines)
    vw.tick_criteria(now=base + 3 * 3_600_000)                     # 08:00 Kyiv: the daily block, no second change block
    lines = [json.loads(x) for x in open(q, encoding="utf-8")]
    assert [x["source"] for x in lines].count("прогноз дня") == 1 and len([x for x in lines if x["source"] == "прогноз изменился"]) == 1
