"""01.12 (owner): DCA bot desks d1–d4 (paper) — safety orders, TP from the average, liquidation at ×5 isolated, honest equity."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
M15 = 900_000


def test_dca_bot_averages_takes_profit_and_liquidates():
    from cnq.agents import dca_desk as DD
    cfg = DD.VARIANTS["d1"]
    w = DD.weights(5, 1.5)
    assert abs(sum(w) - 1) < 1e-9 and abs(w[1] / w[0] - 1.5) < 1e-9
    b = DD.open_bot(cfg, "BTC", "L", 100.0, 0)
    assert b["filled"] == 1 and abs(b["margin"] - 250 * w[0]) < 1e-9
    assert DD.step_bot(b, cfg, (100, 100.2, 96.9, 97), M15) is None            # −3.1 %: safety orders 1 and 2 fill, no TP
    assert b["filled"] == 3 and DD.avg(b) < 98.5
    tp = DD.avg(b) * 1.006
    usd, why = DD.step_bot(b, cfg, (97, tp + 0.01, 96.95, tp), 2 * M15)
    assert why == "тейк" and 0 < usd < 0.006 * b["cost"]                           # a small winner after fees
    b = DD.open_bot(cfg, "BTC", "L", 100.0, 0)
    usd, why = DD.step_bot(b, cfg, (100, 100, 70, 72), M15)                    # a −30 % wick: every order fills, then liquidation
    assert why == "ликвидация" and b["filled"] == 6 and usd < -250
    b = DD.open_bot(DD.VARIANTS["d2"], "ETH", "S", 100.0, 0)
    usd, why = DD.step_bot(b, DD.VARIANTS["d2"], (100, 110, 99, 109), M15)     # d2: the emergency stop at −15 % of the budget
    assert why == "аварийный стоп" and -45 < usd < -37


def test_dca_live_desk_ticks_and_reports_both_numbers(tmp_path):
    from cnq.agents import dca_desk as DD
    from cnq.api import dca as DA
    import math
    t0 = 1_764_000_000_000 // M15 * M15
    state = {"n": 60}

    def candles(coin):
        rows = []
        for i in range(state["n"]):
            p = 100 + math.sin(i / 3)
            if i == state["n"] - 1 and state["n"] > 60:
                p = 90.0                                                           # a sharp drop on the newest bar → oversold
            rows.append([t0 + i * M15, p, p + 0.1, p - 0.1, p, 1000.0])
        return rows
    q = DA.Dca(str(tmp_path / "dca"))
    st = q.tick(now=t0 + 61 * M15, candles=candles)
    assert set(st["desks"]) == {"d1", "d2", "d3", "d4"} and not st["desks"]["d1"]["open"]   # first tick: only marks where to start
    state["n"] = 61
    st = q.tick(now=t0 + 62 * M15, candles=candles)
    d1 = st["desks"]["d1"]
    assert len(d1["open"]) == 20 and {b["side"] for b in d1["open"]} == {"L"}     # 30 coins signal, only 20 slots
    assert not st["desks"]["d4"]["open"]                                           # d4 needs a volume spike
    code, d = q.desk()
    r = d["data"]["desks"]["d1"]
    assert code == 200 and r["advertised"]["trades"] == 0 and r["honest"]["open_bots"] == 20 and "честно" in d["data"]["note"]
    p = q.pulse()
    assert p["desks"]["d1"]["open"] == 20 and p["err"] is None
    import inspect
    src = inspect.getsource(DD) + inspect.getsource(DA)
    assert "okx_trade" not in src and "place_order" not in src and "whales:" not in src   # paper only, never the real account
