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
    assert set(st["desks"]) == {"d1", "d2", "d3", "d4", "d7", "d8"} and not st["desks"]["d1"]["open"]   # first tick: only marks where to start
    state["n"] = 61
    st = q.tick(now=t0 + 62 * M15, candles=candles)
    d1 = st["desks"]["d1"]
    assert len(d1["open"]) == 20 and {b["side"] for b in d1["open"]} == {"L"}     # 30 coins signal, only 20 slots
    assert not st["desks"]["d4"]["open"]                                           # d4 needs a volume spike
    assert not st["desks"]["d7"]["open"] and not st["desks"]["d8"]["open"]         # no trend read (test candles) → closed
    code, d = q.desk()
    r = d["data"]["desks"]["d1"]
    assert code == 200 and r["advertised"]["trades"] == 0 and r["honest"]["open_bots"] == 20 and "честно" in d["data"]["note"]
    p = q.pulse()
    assert p["desks"]["d1"]["open"] == 20 and p["err"] is None
    import inspect
    src = inspect.getsource(DD) + inspect.getsource(DA)
    assert "okx_trade" not in src and "place_order" not in src and "whales:" not in src   # paper only, never the real account


def test_dca_d5_d6_regime_cap_and_desk_stop():
    from cnq.agents import dca_desk as DD
    d5, d6 = DD.VARIANTS["d5"], DD.VARIANTS["d6"]
    assert "d5" not in DD.LIVE and "d6" not in DD.LIVE                              # backtest first
    up = [100 + i * 0.5 for i in range(80)]
    days = [[101, 99, 100]] * 120
    ctx = DD.regime(up, days, [100] * 16 + [96.0])
    assert ctx["trend"] == 1 and ctx["btc4h"] < -0.03 and not ctx["atr_hi"]
    st = DD.new_desk(d5, 0)
    assert not DD.entry_ok(st, d5, "S", 0, ctx) and DD.entry_ok(st, d5, "L", 0, ctx)
    assert DD.so_blocked(d5, "L", ctx) and not DD.so_blocked(d5, "S", ctx) and not DD.so_blocked(DD.VARIANTS["d1"], "L", ctx)
    b = DD.open_bot(d5, "SOL", "L", 100.0, 0)
    DD.step_bot(b, d5, (100, 100, 96.9, 97), 900_000, ctx)                        # storm: both crossed levels are skipped for good
    assert b["filled"] == 1 and b["skipped"] == 2
    DD.step_bot(b, d5, (97, 97, 95.4, 95.5), 1_800_000, {"trend": 1, "btc4h": 0.0, "atr_hi": False})
    assert b["filled"] == 2 and b["nxt"] == 4
    b = DD.open_bot(d6, "SOL", "L", 100.0, 0)
    DD.step_bot(b, d6, (100, 100, 91, 91.5), 900_000, {"trend": 1, "btc4h": 0.0, "atr_hi": False})
    assert b["filled"] == 4                                                        # base + at most 3 safety orders
    st = DD.new_desk(d6, 0)
    st["open"].append(b)
    assert not DD.eq_stop(st, d6, {"SOL": 90.0}, 3_600_000)                       # one bot down ~$60 of $5,000: no desk stop
    st["cash"] = 1000.0
    assert DD.eq_stop(st, d6, {"SOL": 70.0}, 3_600_000) and not st["open"] and st["closed"][0]["why"] == "стоп стола"
    assert st["pause_until"] == 3_600_000 + 86_400_000 and not DD.entry_ok(st, d6, "L", 4_000_000, ctx)


def test_dca_d7_d8_pilot_stand_trend_and_noa30_fail_closed():
    """31.12 backlog 448: d7 = d3 20 × $50 on the pilot's coins + trend filter; d8 also skips «fast» coins (NOA30); no data → no bot"""
    from cnq.agents import dca_desk as DD
    from cnq.execution import okx_dca as OD
    assert DD.PILOT == OD.COINS and {"d7", "d8"} <= set(DD.LIVE)
    d7, d8 = DD.VARIANTS["d7"], DD.VARIANTS["d8"]
    assert (d7["n"], d7["budget"], d7["tp"], d7["k"]) == (20, 50.0, DD.VARIANTS["d3"]["tp"], DD.VARIANTS["d3"]["k"])
    st = DD.new_desk(d8, 0)
    ok = {"btc_tr": 0, "coins": {"SOL": {"tr": 0, "fast": False}, "DOGE": {"tr": 0, "fast": True}, "LTC": {"tr": None, "fast": False}}}
    assert DD.entry_ok(st, d7, "L", 1, ok, "SOL") and DD.entry_ok(st, d8, "S", 1, ok, "SOL")
    assert DD.entry_ok(st, d7, "L", 1, ok, "DOGE") and not DD.entry_ok(st, d8, "L", 1, ok, "DOGE")   # fast coin: d8 skips
    assert not DD.entry_ok(st, d7, "L", 1, ok, "LTC") and not DD.entry_ok(st, d7, "L", 1, None, "SOL")  # missing → closed
    dn = {"btc_tr": -1, "coins": {"SOL": {"tr": 0, "fast": False}}}
    assert not DD.entry_ok(st, d7, "L", 1, dn, "SOL") and DD.entry_ok(st, d7, "S", 1, dn, "SOL")
    up = {"btc_tr": 0, "coins": {"SOL": {"tr": 1, "fast": False}}}
    assert DD.entry_ok(st, d7, "L", 1, up, "SOL") and not DD.entry_ok(st, d7, "S", 1, up, "SOL")
    f = DD.noa30({"A": 0.01, "B": 0.02, "C": 0.03, "D": 0.04, "E": None})
    assert f == {"A": False, "B": False, "C": False, "D": True, "E": None}
    assert DD.noa30({"A": 0.01, "B": None}) == {"A": None, "B": None}
    a = DD.wilder_atr_pct([[101, 99, 100]] * 30)
    assert abs(a[0] - 0.02) < 1e-12 and abs(a[-1] - 0.02) < 1e-12 and DD.median([3, 1, float("nan"), 2]) == 2


def test_dca_coin_ctx_reads_once_per_4h_bar(monkeypatch):
    from cnq.api import dca as DA
    from cnq.agents import dca_desk as DD
    monkeypatch.setattr(DA.time, "sleep", lambda s: None)
    DA._CC.clear()
    calls = []

    def http(path, instId, bar, limit, after=None):
        calls.append((instId, bar, after))
        if after is not None:
            return []
        step = 14_400_000 if bar == "4H" else 3_600_000
        up = instId.startswith("BTC")
        return [[str(i * step), "1", str(100 + i + 1), str(100 + i - 1), str(100 + (i if up else -i / 10)), "1", "1", "1", "1"]
                for i in range(300)]
    now = 1_798_700_000_000
    v = DA.coin_ctx(http, now)
    assert v["btc_tr"] == 1 and set(v["coins"]) == set(DD.PILOT) and all(c["fast"] is not None for c in v["coins"].values())
    n = len(calls)
    assert DA.coin_ctx(http, now + 60_000) is v and len(calls) == n                # cached within the same 4h bar
