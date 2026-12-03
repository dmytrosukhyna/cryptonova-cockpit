"""03.12 (owner): «Пробой вниз · шорт (тест)» — paper only."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H = 3_600_000


def test_breakdown_short_opens_on_a_24h_low_break_and_hits_target_or_stop(tmp_path):
    from cnq.agents import breakdown_desk as BD
    from cnq.api import breakdown as BA
    t0 = 1_796_000_000_000 // H * H
    rows = [[t0 + i * H, 100, 101, 99, 100] for i in range(40)]
    rows[-1] = [t0 + 39 * H, 100, 100.2, 97.5, 98.0]                                 # closes below the 24h low (99)
    q = BA.Breakdown(str(tmp_path / "bd"))
    st = q.tick(now=t0 + 40 * H, candles_fn=lambda c: rows if c == "BTC" else rows[:10], flow_doc={})
    p = st["open"][0]
    assert p["coin"] == "BTC" and p["rule"] == "A" and p["stop"] > 100.2 and abs(p["risk_usd"] - 100.0) < 1e-6
    tgt = p["tgt"]
    rows2 = rows + [[t0 + 40 * H, 98, 98.1, tgt - 0.1, tgt]]
    st = q.tick(now=t0 + 41 * H, candles_fn=lambda c: rows2 if c == "BTC" else rows[:10], flow_doc={})
    assert st["closed"][0]["why"] == "цель 2R" and abs(st["closed"][0]["r"] - 2.0) < 0.2
    assert BD.signal(rows[:-1] + [[t0, 100, 100, 96, 96.5]], {"oi_up": True, "sell_share": 0.6}) in ("A", "B")
    code, d = q.desk()
    assert code == 200 and d["data"]["trades"] == 1 and d["data"]["label_ru"] == "наблюдение — не доказано"
    import inspect
    assert "place_order" not in inspect.getsource(BD) + inspect.getsource(BA)
