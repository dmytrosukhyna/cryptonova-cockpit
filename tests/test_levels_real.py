"""08.12: «Уровни» 1:1 on the real account (levels_real_1208) — prepared, OFF unless armed; paper rules, $50 margin, 1 open, kill."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import okx_fake as F  # noqa: E402
from cnq.execution import okx_autopilot as ap  # noqa: E402
from cnq.execution import okx_futures as FU  # noqa: E402
from cnq.execution import okx_levels_real as LV  # noqa: E402
from cnq.execution import okx_owner_entry as OE  # noqa: E402

NOW, H = F.NOW, 3_600_000


def ctx_(usdt=163.0):
    fk = F.FakeOkx(balances={"USDT": usdt})
    cl = ap.connect(F.env(), fk, {}, F.nosleep)
    return fk, FU.Ctx(cl, cl.config(), F.env())


def ov(**kw):
    return {LV.KEY: {"armed": True, "reason": "test", **kw}}


def P(coin, t, entry, stop, tgt, side="L"):
    return {"coin": coin, "side": side, "entry": entry, "opened_t": t, "stop": stop, "tgt": tgt}


def test_off_unless_armed_and_the_repo_key_is_not_armed():
    assert LV.step(None, FU, ap, {}, {}, NOW, F.nosleep, lambda *_: None, data={}) is None
    assert LV.step(None, FU, ap, {}, {LV.KEY: {"armed": False}}, NOW, F.nosleep, lambda *_: None, data={}) is None
    import json
    k = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "owner_overrides.json"))).get(LV.KEY)
    assert not (k or {}).get("armed")                                  # arming is the owner's step, never shipped armed


def test_mirror_entry_stop_and_target_on_okx_then_paper_close_closes(monkeypatch):
    monkeypatch.setattr(OE, "_cur_lev", lambda c, i, long=True: 5)
    fk, ctx = ctx_()
    st, logs = {}, []
    old = P("SOL", NOW - 5 * H, 200.0, 194.0, 212.0)
    data = {"levels": {"open": [old]}}
    LV.step(ctx, FU, ap, st, ov(), NOW, F.nosleep, logs.append, data=data)
    assert not [o for o in fk.orders if o.get("attachAlgoOrds")]                  # the first pass only learns
    new = P("SOL", NOW, 200.2, 194.0, 212.0)
    data["levels"]["open"] = [old, new]
    out = LV.step(ctx, FU, ap, st, ov(), NOW + 60_000, F.nosleep, logs.append, data=data)
    ent = [o for o in fk.orders if o.get("attachAlgoOrds")]
    assert len(ent) == 1 and ent[0]["side"] == "buy" and ent[0]["tdMode"] == "isolated"
    att = ent[0]["attachAlgoOrds"][0]
    assert float(att["slTriggerPx"]) == 194.0 and float(att["tpTriggerPx"]) == 212.0      # the paper stop and target, on the exchange
    r = out["opened"][0]
    assert r["margin_usd"] <= 50.0 + 1e-6 and r["lev"] <= 5 and r["risk_usd"] > 0
    # a second new paper trade while one is open → skipped (max 1)
    data["levels"]["open"] = [old, new, P("ETH", NOW + 60_000, 3000.0, 2900.0, 3200.0)]
    out = LV.step(ctx, FU, ap, st, ov(), NOW + 120_000, F.nosleep, logs.append, data=data)
    assert not out["opened"] and "ETH" in out["skipped"]
    # the paper desk closes the trade (time exit / trail) → the real one is closed at market
    data["levels"]["open"] = [old]
    out = LV.step(ctx, FU, ap, st, ov(), NOW + 180_000, F.nosleep, logs.append, data=data)
    assert out["closed"] and LV.open_trades(st) == [] and "SOL-USDT-SWAP" not in fk.pos


def test_exclusions_slippage_and_the_kill(monkeypatch):
    monkeypatch.setattr(OE, "_cur_lev", lambda c, i, long=True: 5)
    fk, ctx = ctx_()
    st = {"trades": {"W1": {"coin": "ETH", "inst": "ETH-USDT-SWAP"}}}
    data = {"levels": {"open": []}}
    LV.step(ctx, FU, ap, st, ov(), NOW, F.nosleep, lambda *_: None, data=data)
    data["levels"]["open"] = [P("BNB", NOW, 600.0, 580.0, 640.0), P("ETH", NOW, 3000.0, 2900.0, 3200.0), P("SOL", NOW, 210.0, 204.0, 222.0)]
    out = LV.step(ctx, FU, ap, st, ov(), NOW + 60_000, F.nosleep, lambda *_: None, data=data)
    assert not out["opened"] and set(out["skipped"]) == {"BNB", "ETH", "SOL"}     # BNB, a whale coin, price 5 % off the paper entry
    # the kill: free USDT below 60 → no new entries, one alert
    fk2, ctx2 = ctx_(usdt=55.0)
    st2 = {}
    LV.step(ctx2, FU, ap, st2, ov(), NOW, F.nosleep, lambda *_: None, data={"levels": {"open": []}})
    out = LV.step(ctx2, FU, ap, st2, ov(), NOW + 60_000, F.nosleep, lambda *_: None, data={"levels": {"open": [P("SOL", NOW, 200.0, 194.0, 212.0)]}})
    assert not out["opened"] and LV.led(st2)["killed"] and sum("СТОП РУКАВА" in a["text"] for a in LV.led(st2)["alerts"]) == 1
    # realized loss ≥ 25 → killed
    st3 = {"lvr": {"trades": [{"closed_t": NOW, "pnl": -25.5}], "seen": {}, "alerts": [], "init": NOW, "killed": None}}
    fk3, ctx3 = ctx_()
    LV.step(ctx3, FU, ap, st3, ov(), NOW, F.nosleep, lambda *_: None, data={"levels": {"open": []}})
    assert LV.led(st3)["killed"] and "убыток" in LV.led(st3)["killed"]["why"]
