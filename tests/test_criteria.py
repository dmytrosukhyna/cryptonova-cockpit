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
