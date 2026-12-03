"""03.12 16:42 (owner, real money): the staged re-entry — stage 1 only when BTC and its last 15m close are above the level; each
stage once; exchange stop + first target attached; the copy pause stays. Made-up prices (the fake OKX: BTC 100 000)."""
import okx_fake as F
from cnq.execution import okx_autopilot as ap
from cnq.execution import okx_futures as FU
from cnq.execution import okx_owner_entry as OE

NOW = F.NOW
K = {"owner_entries_1203": {"on": True, "btc_min": 90000, "risk_pct": 0.005, "lev_max": 3, "tp_btc": 103000,
                            "stage1": {"stops": {"BTC": 97000, "ETH": 2900, "SOL": 194}},
                            "stage2": {"bar_from_ms": NOW - 4 * 3_600_000, "dca_resume_long_only": True},
                            "stage3": {"btc_4h_close": 200000, "coins": ["DOT"]}},
     "fut_pause_1203": {"on": True, "set": NOW - 1}}


def ctx_with(monkeypatch, c15, c4h):
    fk = F.FakeOkx(balances={"USDT": 10000.0})
    cl = ap.connect(F.env(), fk, {}, F.nosleep)
    ctx = FU.Ctx(cl, cl.config(), F.env())
    monkeypatch.setattr(OE, "_closed", lambda c, i, bar, n: [(NOW - 3_600_000, 1, 1, 1, c15)] if bar == "15m" else [(NOW - 4 * 3_600_000, 1, 1, 1, c4h)])
    return fk, ctx


def test_stage1_waits_for_the_15m_close_then_opens_once_with_stops_and_targets(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 89000, 89000)
    st, logs = {}, []
    r = OE.step(ctx, FU, ap, st, K, 2000.0, NOW, F.nosleep, logs.append)
    assert not fk.orders and "ждёт" in r["why"]
    fk, ctx = ctx_with(monkeypatch, 91000, 89000)
    r = OE.step(ctx, FU, ap, st, K, 2000.0, NOW + 60_000, F.nosleep, logs.append)
    ent = [o for o in fk.orders if o.get("attachAlgoOrds")]
    assert {o["instId"] for o in ent} == {"BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"} and all(o["side"] == "buy" for o in ent)
    btc = next(o for o in ent if o["instId"] == "BTC-USDT-SWAP")
    assert float(btc["attachAlgoOrds"][0]["slTriggerPx"]) == 97000 and float(btc["attachAlgoOrds"][0]["tpTriggerPx"]) == 103000
    assert all(float(x["lever"]) <= 3 for x in fk.levers)
    fills = st["own"]["stages"]["1"]["fills"]
    assert all(f.get("risk_usd", 0) <= 2000 * 0.005 * 1.01 for f in fills)       # 0.5% of the budget per coin at most
    n = len(fk.orders)
    OE.step(ctx, FU, ap, st, K, 2000.0, NOW + 120_000, F.nosleep, logs.append)
    assert len(fk.orders) == n                                                    # stage 2 waits for its 4h close; stage 1 never twice
    fk2, ctx2 = ctx_with(monkeypatch, 91000, 91000)
    OE.step(ctx2, FU, ap, st, K, 2000.0, NOW + 180_000, F.nosleep, logs.append)
    assert "2" in st["own"]["stages"] and len([o for o in fk2.orders if o.get("attachAlgoOrds")]) == 3


def test_copies_stay_paused_for_the_real_sleeve():
    from cnq.execution import owner_overrides as O
    import json
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    assert ov["fut_pause_1203"]["on"] is True and ov["owner_entries_1203"]["on"] is True
    oe = ov["owner_entries_1203"]
    assert oe["now"]["stops"] == {"BTC": 50700, "ETH": 1475, "SOL": 62.2} and oe["lev_max"] == 3 and oe["risk_pct"] == 0.005
    assert ov["dca_real_1202"]["pause"] is False and ov["dca_real_1202"]["long_only"] is True
    a = O.active(ov, 1_796_320_000_000, real=True)
    assert O.blocked(a, "ETH", "LONG", 1_796_320_000_000)


def test_now_mode_opens_every_coin_once_in_two_halves(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    monkeypatch.setattr(OE, "_atr_stop", lambda c, coin, mult=1.5: F.PX[coin] * 0.95)
    k = {"owner_entries_1203": {"on": True, "risk_pct": 0.005, "lev_max": 3, "tp_btc": 104000,
                                "now": {"stops": {"BTC": 97000, "ETH": 2900}, "atr_coins": ["DOT"]}}}
    st, logs = {}, []
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW, F.nosleep, logs.append)
    ent = [o for o in fk.orders if o.get("attachAlgoOrds")]
    assert len(ent) == 6 and {o["instId"] for o in ent} == {"BTC-USDT-SWAP", "ETH-USDT-SWAP", "DOT-USDT-SWAP"}
    with_tp = [o for o in ent if o["attachAlgoOrds"][0].get("tpTriggerPx")]
    assert len(with_tp) == 3 and all(o["attachAlgoOrds"][0]["slTriggerPx"] for o in ent)
    risk = sum(f.get("risk_usd", 0) for f in st["own"]["stages"]["now"]["fills"])
    assert risk <= 2000 * 0.005 * 3 * 1.02
    n = len(fk.orders)
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW + 60_000, F.nosleep, logs.append)
    assert len(fk.orders) == n


def test_runner_stop_goes_to_break_even_then_trails(monkeypatch):
    """03.12 (owner's 16:55 plan «then trail»): after the target half closes, the runner's stop → break-even + fees, then 1.5 × ATR 1h
    under the highest close; never lower; amended on OKX"""
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    k = {"owner_entries_1203": {"on": True, "risk_pct": 0.005, "lev_max": 3, "tp_btc": 104000, "now": {"stops": {"BTC": 97000}}}}
    st, logs = {}, []
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW, F.nosleep, logs.append)
    fills = st["own"]["stages"]["now"]["fills"]
    run = next(f for f in fills if f["part"] == "остаток")
    entry = run["avg_px"]
    fk.pos["BTC-USDT-SWAP"] = run["filled"]                       # the target half has closed on OKX
    F.PX["BTC"] = 104500.0
    rows = [(NOW + i * 3_600_000, 1, 1, 1, 100600.0 + 200 * i) for i in range(20)]       # rising closes to 104 400; ATR from the rows
    monkeypatch.setattr(OE, "_closed", lambda c, i, bar, n: [(t, o, c_ + 300, c_ - 300, c_) for t, o, h, l, c_ in rows])
    ctx.forget("BTC-USDT-SWAP")
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW + 20 * 3_600_000, F.nosleep, logs.append)
    r = st["own"]["runners"]["BTC"]
    a = 600.0                                                       # the rows' 1h ATR (h − l = 600)
    assert abs(r["stop"] - (104400 - 1.5 * a)) < 50 and r["stop"] < 104500 and any(e.get("ev") == "owner_runner_stop" for e in logs)
    prev = r["stop"]
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW + 21 * 3_600_000, F.nosleep, logs.append)
    assert st["own"]["runners"]["BTC"]["stop"] >= prev
    F.PX["BTC"] = 100000.0


def test_owner_sizing_is_half_a_percent_of_the_whole_equity_and_keys_are_not_armed():
    import json
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    s = ov["owner_sizing_1203"]
    assert s["risk_pct_of_equity"] == 0.5 and s["max_total_risk_pct"] == 3 and "20:21" in s["approved"]
    base = OE.risk_base(ov, {"usd": 250.0, "total": 10_000.0})
    assert abs(base * 0.005 - 50.0) < 1e-6                                        # $50 at risk per coin at $10k equity
    assert OE.risk_base({}, {"usd": 250.0, "total": 10_000.0}) == 250.0             # without the key: the futures budget as before
    assert ov["whale_resume_1203"]["armed"] is False and ov["reentry_auto_1203"]["armed"] is False
    assert ov["fut_pause_1203"]["on"] is True and ov["spot_plan_1121"]["usdt_floor_pct"] == 0.07



def test_after_the_target_half_the_runner_trails_1_5_atr_without_a_break_even_jump(monkeypatch):
    """03.12 (lead decision, the break-even test): the trail decides, not break-even — a low trail keeps the original stop"""
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    k = {"owner_entries_1203": {"on": True, "risk_pct": 0.005, "lev_max": 3, "tp_btc": 104000, "now": {"stops": {"BTC": 97000}}}}
    st, logs = {}, []
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW, F.nosleep, logs.append)
    run = next(f for f in st["own"]["stages"]["now"]["fills"] if f["part"] == "остаток")
    fk.pos["BTC-USDT-SWAP"] = run["filled"]
    F.PX["BTC"] = 101000.0
    rows = [(NOW + i * 3_600_000, 1, 1, 1, 100400.0 + 20 * i) for i in range(20)]          # highest close ~100 780, ATR 1 000
    monkeypatch.setattr(OE, "_closed", lambda c, i, bar, n: [(t, o, c_ + 500, c_ - 500, c_) for t, o, h, l, c_ in rows])
    ctx.forget("BTC-USDT-SWAP")
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW + 20 * 3_600_000, F.nosleep, logs.append)
    r = (st["own"].get("runners") or {}).get("BTC") or {}
    assert r.get("stop", 97000.0) < run["avg_px"]                                          # no jump to break-even
    assert r.get("stop", 97000.0) >= 97000.0
    F.PX["BTC"] = 100000.0
