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
    assert ov["fut_pause_1203"]["on"] is True and ov["owner_entries_1203"]["on"] is False       # 04.12 18:57: demo only
    oe = ov["owner_entries_1203"]
    assert oe["now"]["stops"] == {"BTC": 50700, "ETH": 1475, "SOL": 62.2} and oe["lev_max"] == 3 and oe["risk_pct"] == 0.005
    d_ = ov["dca_real_1202"]                    # 06.12 10:40 (owner «Да»): new DCA entries again, $100, 2 bots, long only, corridor 40 700
    assert d_["no_new_buys"] is False and d_["long_only"] is False and d_["pause_longs"] is False and d_["working_usd"] == 1000 and d_["range_floor"] == 40700 and "10:40" in d_["reason_1206"]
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


def test_total_owner_risk_is_capped_at_3_percent_of_equity(monkeypatch):
    """03.12 20:21 (owner_sizing_1203 «общий открытый риск ≤ 3 %»): the cap is enforced, not only written in the key"""
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    monkeypatch.setattr(OE, "_atr_stop", lambda c, coin, mult=1.5: F.PX[coin] * 0.95)
    k = {"owner_entries_1203": {"on": True, "risk_pct": 0.005, "lev_max": 3, "tp_btc": 104000,
                                "now": {"stops": {"BTC": 97000, "ETH": 2900}, "atr_coins": ["DOT"]}},
         "owner_sizing_1203": {"risk_pct_of_equity": 0.5, "max_total_risk_pct": 3}}
    monkeypatch.setattr(OE, "open_risk", lambda ctx, st: 2000 * 0.03 - 5.0)      # $55 of the $60 cap already at risk
    st = {}
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW, F.nosleep, lambda *_: None)
    fills = st["own"]["stages"]["now"]["fills"]
    assert all(f.get("risk_usd", 0) <= 5.0 * 1.02 for f in fills)
    monkeypatch.setattr(OE, "open_risk", lambda ctx, st: 2000 * 0.03)
    st2 = {}
    OE.step(ctx, FU, ap, st2, k, 2000.0, NOW, F.nosleep, lambda *_: None)
    assert all("общий риск у предела" in (f.get("skip") or "") for f in st2["own"]["stages"]["now"]["fills"])


def _iso(ms):
    import datetime as _dt
    return _dt.datetime.fromtimestamp(ms / 1000, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


H_ = 3_600_000


def _k1204(lvl=99000.0):
    return {"owner_entries_1204": {"armed": True, "approved": "owner 03.12 22:37 «Да»", "coins": ["BTC", "ETH", "SOL"], "lev_max": 3, "risk_pct": 0.005,
                                   "condition": {"btc_close_above": lvl, "bar_from_utc": _iso(NOW - 4 * H_), "last_1h_bar_utc": _iso(NOW - H_)},
                                   "expires_utc": _iso(NOW + 15 * 60_000), "tp": {"BTC": 104000}, "peak_from_utc": _iso(NOW - 20 * H_),
                                   "max_stop_pct": 8, "stop_buffer_atr": 0.2, "trail_atr": 1.5,
                                   "pre_nfp": {"t_utc": _iso(NOW + 15 * H_), "atr_mult": 1.0}},
            "owner_sizing_1203": {"risk_pct_of_equity": 0.5, "max_total_risk_pct": 3}}


def _bars1h(monkeypatch, btc_close):
    def closed(ctx, inst, bar, n):
        coin = inst.split("-")[0]
        p = F.PX[coin]
        rows = [(NOW - (30 - i) * H_, p, p * 1.004, p * 0.996, p) for i in range(30)]
        rows = [(t, o, (p * 1.03 if t == NOW - 10 * H_ else h), (p * 0.98 if t == NOW - 3 * H_ else l), c) for t, o, h, l, c in rows]
        if coin == "BTC":
            rows[-1] = (rows[-1][0], p, p * 1.004, p * 0.996, btc_close)
        return rows[-n:] if bar == "1H" and n < 30 else rows
    monkeypatch.setattr(OE, "_closed", closed)


def test_1204_condition_fails_no_entry_and_an_alert(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _bars1h(monkeypatch, 98500.0)
    st = {}
    r = OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 60_000, F.nosleep, lambda *_: None)
    assert not [o for o in fk.orders if o.get("attachAlgoOrds")] and r["1204"]["skip"].startswith("закрытие")
    assert "условие не выполнено" in st["own"]["alerts"][-1]["text"]
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 120_000, F.nosleep, lambda *_: None)
    assert not [o for o in fk.orders if o.get("attachAlgoOrds")]                 # never later


def test_1204_condition_met_opens_two_halves_per_coin_at_50_usd_risk(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _bars1h(monkeypatch, 99500.0)
    st = {}
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 60_000, F.nosleep, lambda *_: None)
    ent = [o for o in fk.orders if o.get("attachAlgoOrds")]
    assert len(ent) == 6 and {o["instId"] for o in ent} == {"BTC-USDT-SWAP", "ETH-USDT-SWAP", "SOL-USDT-SWAP"}
    fills = st["own"]["stages"]["1204"]["fills"]
    btc = [f for f in fills if f["coin"] == "BTC"]
    assert all(f["stop"] < 100000 * 0.98 for f in btc)                           # under the 1h swing low since the bar start, minus a buffer
    assert next(f for f in btc if f["part"] == "цель")["tp"] == 104000
    eth_tp = next(f for f in fills if f["coin"] == "ETH" and f["part"] == "цель")["tp"]
    assert abs(eth_tp - 3000 * 1.03) < 1                                          # ETH: its own bounce peak
    for c in ("BTC", "ETH", "SOL"):
        assert sum(f.get("risk_usd", 0) for f in fills if f["coin"] == c) <= 50 * 1.03   # ≈ $50 a coin (0.5 % of $10k)
    assert all(float(x["lever"]) <= 3 for x in fk.levers)
    assert "Сделки системы 04.12 открыты" in st["own"]["alerts"][-1]["text"]
    n = len(fk.orders)
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 120_000, F.nosleep, lambda *_: None)
    assert len([o for o in fk.orders[n:] if o.get("attachAlgoOrds")]) == 0       # once


def test_1204_waits_then_expires_without_the_bar(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    monkeypatch.setattr(OE, "_closed", lambda c, i, bar, n: [])
    st = {}
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW, F.nosleep, lambda *_: None)
    assert "1204" not in st["own"]["stages"]
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 16 * 60_000, F.nosleep, lambda *_: None)
    assert st["own"]["stages"]["1204"]["skip"] and not fk.orders


def test_1204_key_is_armed_with_the_owner_yes_and_guards_unchanged():
    import json
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    k = ov["owner_entries_1204"]
    assert k["armed"] is False and k["approved"] == "owner 03.12 22:37 «Да»" and k["condition"]["btc_close_above"] == 52900
    assert k["condition"]["last_1h_bar_utc"] == "2026-12-03T21:00:00Z" and k["expires_utc"] == "2026-12-03T22:15:00Z"
    assert k["lev_max"] == 3 and k["risk_pct"] == 0.005 and k["tp"]["BTC"] == 55000 and k["pre_nfp"]["t_utc"] == "2026-12-04T13:00:00Z"
    assert ov["fut_pause_1203"]["on"] is True and ov["dca_real_1202"]["bots"] == 20 and ov["owner_sizing_1203"]["max_total_risk_pct"] == 3
    assert not OE.cfg1204(ov) and OE.cfg1204({"owner_entries_1204": {**k, "armed": True}})


def test_1204_pre_nfp_tightens_every_open_stop(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _bars1h(monkeypatch, 99500.0)
    st, logs = {}, []
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 60_000, F.nosleep, logs.append)
    s0 = {f["coin"]: f["stop"] for f in st["own"]["stages"]["1204"]["fills"] if f.get("filled")}
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 15 * H_ + 60_000, F.nosleep, logs.append)
    S = st["own"]["stages"]["1204"]
    assert S.get("pre_nfp_done")
    moved = {e["coin"]: e["stop"] for e in logs if e.get("ev") == "owner_pre_nfp_stop"}
    assert moved and all(moved[c] > s0[c] for c in moved)
    assert any("перед NFP" in a["text"] for a in st["own"]["alerts"])


class _LevCtx:
    """a minimal ctx for the leverage / orphan-algo path"""
    def __init__(self, lev, algos, pos=None):
        self.lev, self.al, self.pos, self.posted = lev, algos, pos or {}, []

    def get(self, path, params=None):
        if path.endswith("leverage-info"):
            return [{"posSide": "long", "lever": str(self.lev)}]
        if path.endswith("orders-algo-pending"):
            return [a for a in self.al if a["ordType"] == params["ordType"]]
        return []

    def post(self, path, body):
        self.posted.append((path, body))
        if path.endswith("cancel-algos"):
            ids = {b["algoId"] for b in body}
            self.al = [a for a in self.al if a["algoId"] not in ids]

    def positions(self, fresh=False):
        return self.pos

    def forget(self, inst):
        pass


def test_59668_cancels_only_our_orphans_then_sets_the_leverage():
    """04.12 00:00: OKX 59668 on BTC — leftover algo orders block set-leverage; only OUR orders with no position behind are cancelled"""
    algos = [{"ordType": "conditional", "instId": "BTC-USDT-SWAP", "algoId": "1", "algoClOrdId": "cnqos1796314829801", "posSide": "long", "side": "sell"},
             {"ordType": "move_order_stop", "instId": "BTC-USDT-SWAP", "algoId": "2", "algoClOrdId": "someoneelse", "posSide": "long", "side": "sell"}]
    ctx = _LevCtx(5, algos)
    calls = []

    class FUx:
        @staticmethod
        def set_leverage(c, inst, lev, long):
            calls.append(lev)
            if any(a["algoId"] == "1" for a in c.al):
                raise RuntimeError("OKX /api/v5/account/set-leverage: 59668 Cancel isolated margin TP/SL, trailing, trigger…")
    st, logs = {}, []
    assert OE.ensure_lev(ctx, FUx, "BTC-USDT-SWAP", 3, st, NOW, logs.append) == 3
    cancelled = [b for p, b in ctx.posted if p.endswith("cancel-algos")]
    assert cancelled == [[{"instId": "BTC-USDT-SWAP", "algoId": "1"}]] and [a["algoId"] for a in ctx.al] == ["2"]   # «someoneelse» untouched
    assert "не тронуто" in st["own"]["alerts"][-1]["text"] and calls == [3, 3]
    # already at ×3 → no set-leverage call at all
    calls.clear()
    assert OE.ensure_lev(_LevCtx(3, []), FUx, "BTC-USDT-SWAP", 3, {}, NOW, logs.append) == 3 and calls == []
    # a position behind our order → it is NOT an orphan; still blocked at ×5 → the entry is skipped (never above the approved ×3)
    live = _LevCtx(5, algos[:1], pos={"BTC-USDT-SWAP": {"long": True, "sz": 1}})
    assert OE.ensure_lev(live, FUx, "BTC-USDT-SWAP", 3, {}, NOW, logs.append) == 0 and not [p for p, b in live.posted if p.endswith("cancel-algos")]


def test_1204_btc_retry_within_the_price_band_and_expiry(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _bars1h(monkeypatch, 99500.0)
    real = FU.set_leverage
    state = {"block": True}

    def setlev(c, inst, lev, long):
        if inst == "BTC-USDT-SWAP" and state["block"]:
            raise RuntimeError("59668 Cancel isolated margin TP/SL, trailing, trigger and chase orders")
        return real(c, inst, lev, long)
    monkeypatch.setattr(FU, "set_leverage", setlev)
    monkeypatch.setattr(OE, "_cur_lev", lambda c, i, long=True: 5)
    monkeypatch.setattr(OE, "orphan_algos", lambda c, i, long=True: ([], []))
    k = _k1204()
    k["owner_entries_1204"]["retry"] = {"BTC": {"min_px": 99000, "close_ref": 99500.0, "max_above_close_pct": 2, "until_utc": _iso(NOW + 45 * 60_000), "tries": 3}}
    st = {}
    OE.step(ctx, FU, ap, st, k, 10000.0, NOW + 60_000, F.nosleep, lambda *_: None)
    S = st["own"]["stages"]["1204"]
    assert not any(f.get("filled") for f in S["fills"] if f["coin"] == "BTC") and any(f.get("filled") for f in S["fills"] if f["coin"] == "ETH")
    state["block"] = False
    OE.step(ctx, FU, ap, st, k, 10000.0, NOW + 120_000, F.nosleep, lambda *_: None)
    btc = [f for f in S["fills"] if f["coin"] == "BTC" and f.get("filled")]
    assert len(btc) == 2 and S.get("retry_BTC_done") and "BTC открыт повторно" in st["own"]["alerts"][-1]["text"]
    n = len(fk.orders)
    OE.step(ctx, FU, ap, st, k, 10000.0, NOW + 180_000, F.nosleep, lambda *_: None)
    assert len([o for o in fk.orders[n:] if o.get("attachAlgoOrds")]) == 0


def test_1204_btc_retry_skips_when_chasing_or_expired(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _bars1h(monkeypatch, 99500.0)
    k = _k1204()
    k["owner_entries_1204"]["retry"] = {"BTC": {"min_px": 99000, "close_ref": 90000.0, "max_above_close_pct": 2, "until_utc": _iso(NOW + 45 * 60_000)}}
    st = {"own": {"stages": {"1204": {"t": NOW, "c4": 99500.0, "fills": [{"coin": "BTC", "error": "59668"}, {"coin": "ETH", "filled": 1, "avg_px": 3000, "stop": 2900}]}}}}
    r = OE.step(ctx, FU, ap, st, k, 10000.0, NOW + 60_000, F.nosleep, lambda *_: None)
    assert "не догоняем" in r["1204"]["retry"]["BTC"] and not fk.orders                 # 100 000 > 90 000 × 1.02
    OE.step(ctx, FU, ap, st, k, 10000.0, NOW + 46 * 60_000, F.nosleep, lambda *_: None)
    assert st["own"]["alerts"][-1]["text"].startswith("BTC пропущен: срок повтора вышел") and not fk.orders


def test_a_full_stop_before_the_target_half_is_reported_once(monkeypatch):
    """04.12: ETH (07:54) and BTC (09:50 Kyiv) closed whole on the exchange stop before the target half — no alert was written"""
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    k = {"owner_entries_1203": {"on": True, "risk_pct": 0.005, "lev_max": 3, "tp_btc": 104000, "now": {"stops": {"BTC": 97000}}}}
    st, logs = {}, []
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW, F.nosleep, logs.append)
    ctx.forget("BTC-USDT-SWAP")
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW + 60_000, F.nosleep, logs.append)          # still open: remembered, no alert
    assert "BTC" in st["own"]["runners"] and not any("закрыт" in a["text"] for a in st["own"].get("alerts") or [])
    fk.pos["BTC-USDT-SWAP"] = 0                                                         # the whole position stopped out
    ctx.forget("BTC-USDT-SWAP")
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW + 120_000, F.nosleep, logs.append)
    ctx.forget("BTC-USDT-SWAP")
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW + 180_000, F.nosleep, logs.append)
    al = [a for a in st["own"].get("alerts") or [] if "закрыт" in a["text"]]
    assert len(al) == 1 and "целиком" in al[0]["text"]


def test_a_stopped_out_owner_long_always_gets_an_alert(monkeypatch):
    """04.12 07:55 Kyiv: ETH (1204) hit its exchange stop before its target half — no runner record, so no alert went out"""
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _bars1h(monkeypatch, 99500.0)
    st = {}
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 60_000, F.nosleep, lambda *_: None)
    pos = ctx.positions(fresh=True)
    gone = {k: v for k, v in pos.items() if k != "ETH-USDT-SWAP"}
    monkeypatch.setattr(ctx, "positions", lambda fresh=False: gone)
    real_get = ctx.get

    def get(path, params=None, **kw):
        if path.endswith("positions-history"):
            return [{"instId": "ETH-USDT-SWAP", "direction": "long", "closeAvgPx": "2900.1", "realizedPnl": "-48.6", "uTime": str(NOW + 3_600_000)}]
        return real_get(path, params, **kw)
    monkeypatch.setattr(ctx, "get", get)
    logs = []
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 2 * 3_600_000, F.nosleep, logs.append)
    eth = [a["text"] for a in st["own"]["alerts"] if a["text"].startswith("Сделка системы ETH")]
    assert eth == ["Сделка системы ETH (лонг): позиция закрыта целиком на OKX по 2900.1 (стоп был " + f"{[f for f in st['own']['stages']['1204']['fills'] if f['coin'] == 'ETH'][0]['stop']:g}" + "), итог -48.60 $"]
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 3 * 3_600_000, F.nosleep, logs.append)
    assert len([a for a in st["own"]["alerts"] if a["text"].startswith("Сделка системы ETH")]) == 1                # once


def test_cn_system_1204_armed_with_the_owner_yes_and_its_limits():
    import json
    m = json.load(open("config/owner_overrides.json", encoding="utf-8"))["cn_system_1204"]
    assert m["armed"] is True and m["approved"] == "owner 04.12 08:46 «Да»" and "18:57" in m["disarmed_ru"]    # 04.12: demo only
    assert "Включай уровни" in m["armed_ru"] and "0.5%" in m["armed_ru"]                                       # 08.12: levels only
    assert [s for s, x in m["sleeves"].items() if x["armed"]] == [] and "16.12" in m["sleeves"]["levels"]["paused_1216_ru"]   # 16.12: levels off (owner)
    assert m["sleeves"]["own"]["armed"] is False and m["sleeves"]["whales"]["armed"] is False and "−0,19R" in m["sleeves"]["levels"]["disarmed_ru"]
    assert m["global"]["max_total_risk_pct"] == 3 and m["global"]["weekly_loss_cap_usd"] == -300
    assert m["sleeves"]["levels"]["risk_pct_of_equity"] == 0.5 and m["sleeves"]["levels"]["kill_usd"] == -100 and m["sleeves"]["levels"]["max_open"] == 2 and m["sleeves"]["whales"]["max_open"] == 3 and m["sleeves"]["own"]["kill_usd"] == -100


def test_be_floor_1204_keeps_the_runner_at_entry_plus_fees(monkeypatch):
    """04.12 08:46 (owner «Да»): after target 1 the runner's stop is max(trail 1.5 ATR, entry + fees) — the tested d15 variant"""
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    k = {"owner_entries_1203": {"on": True, "risk_pct": 0.005, "lev_max": 3, "tp_btc": 104000, "now": {"stops": {"BTC": 97000}}},
         "be_floor_1204": {"armed": True, "approved": "owner 04.12 08:46 «Да»"}}
    st, logs = {}, []
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW, F.nosleep, logs.append)
    run = next(f for f in st["own"]["stages"]["now"]["fills"] if f["part"] == "остаток")
    fk.pos["BTC-USDT-SWAP"] = run["filled"]
    monkeypatch.setitem(F.PX, "BTC", 103000.0)
    rows = [(NOW + i * 3_600_000, 1, 1, 1, 100400.0 + 20 * i) for i in range(20)]          # the trail (~99 300) is below entry
    monkeypatch.setattr(OE, "_closed", lambda c, i, bar, n: [(t, o, c_ + 500, c_ - 500, c_) for t, o, h, l, c_ in rows])
    ctx.forget("BTC-USDT-SWAP")
    OE.step(ctx, FU, ap, st, k, 2000.0, NOW + 20 * 3_600_000, F.nosleep, logs.append)
    r = st["own"]["runners"]["BTC"]
    assert r["stop"] >= run["avg_px"] * (1 + OE.BE_FEE) - 1                                   # not below entry + fees
    import json
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    assert "08:46" in ov["be_floor_1204"]["approved"]


def test_pre_nfp_below_entry_is_one_atr_under_the_price(monkeypatch):
    """04.12 08:46 (owner «Да»): price under entry → stop = max(stop, price − 1 ATR 1h), not 0.5 % under the price"""
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _bars1h(monkeypatch, 99500.0)
    st, logs = {}, []
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 60_000, F.nosleep, logs.append)
    monkeypatch.setitem(F.PX, "BTC", 99000.0)                                                  # below the ~100 500 entry
    OE.step(ctx, FU, ap, st, _k1204(), 10000.0, NOW + 15 * H_ + 60_000, F.nosleep, logs.append)
    moved = {e["coin"]: e["stop"] for e in logs if e.get("ev") == "owner_pre_nfp_stop"}
    from cnq.agents import reentry as RE
    a = RE.atr(OE._closed(ctx, "BTC-USDT-SWAP", "1H", 30))
    assert abs(moved["BTC"] - (99000.0 - a)) < 1.0 and moved["BTC"] < 99000.0 * 0.995
    import json
    k = json.load(open("config/owner_overrides.json", encoding="utf-8"))["owner_entries_1204"]["pre_nfp"]
    assert k["t_utc"] == "2026-12-04T13:00:00Z" and "08:46" in k["approved"]


def _kreb(**kw):
    return {"rebound_1204": {"armed": True, "event_end_utc": _iso(NOW - 20 * H_), "not_before_utc": _iso(NOW - H_), "expires_utc": _iso(NOW + 48 * H_),
                             "cancel_below": 50000.0, "coins": ["ETH", "SOL", "BTC"], "max_coins": 2, "risk_pct": 0.005, "lev_max": 3,
                             "max_stop_pct": 6, "be_floor": True, **kw}, "owner_sizing_1203": {"risk_pct_of_equity": 0.5, "max_total_risk_pct": 3}}


def _reb_rows(p, t_end, retest=True):
    """before the event flat; after it: a drop to the low, a bounce ≥ 1.5 ATR, then the last bar tests the low and closes green above"""
    rows = [(t_end - (30 - i) * H_, p, p * 1.003, p * 0.997, p) for i in range(30)]
    seq = [0.97, 0.95, 0.93, 0.925, 0.94, 0.96, 0.975, 0.98, 0.97, 0.955, 0.94, 0.932]
    for j, c in enumerate(seq):
        o = (seq[j - 1] if j else 1.0) * p
        rows.append((t_end + j * H_, o, max(o, c * p) * 1.002, min(o, c * p) * 0.998, c * p))
    t = t_end + len(seq) * H_
    rows.append((t, 0.932 * p, 0.939 * p, 0.926 * p, 0.936 * p) if retest else (t, 0.932 * p, 0.95 * p, 0.93 * p, 0.948 * p))
    return rows


def _reb_ctx(monkeypatch, funding, btc_close=None, retest=True):
    t_end = NOW - 20 * H_
    def closed(ctx, inst, bar, n):
        coin = inst.split("-")[0]
        p = {"BTC": 100000.0, "ETH": 3000.0, "SOL": 200.0}[coin]
        rows = _reb_rows(p, t_end, retest)
        if coin == "BTC" and btc_close:
            rows[-1] = rows[-1][:4] + (btc_close,)
        return rows
    monkeypatch.setattr(OE, "_closed", closed)
    monkeypatch.setattr(OE, "_funding", lambda ctx, inst: funding.get(inst.split("-")[0]))
    for c, p in (("ETH", 3000.0), ("SOL", 200.0), ("BTC", 100000.0)):
        monkeypatch.setitem(F.PX, c, p * 0.937)


def test_rebound_setup1_enters_two_coins_with_negative_funding_once(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _reb_ctx(monkeypatch, {"ETH": -0.0001, "SOL": 0.0002, "BTC": -0.0001})
    st = {}
    OE.step(ctx, FU, ap, st, _kreb(), 10000.0, NOW, F.nosleep, lambda *_: None)
    ent = [o for o in fk.orders if o.get("attachAlgoOrds")]
    assert {o["instId"] for o in ent} == {"ETH-USDT-SWAP", "BTC-USDT-SWAP"} and len(ent) == 4      # SOL: funding positive → no
    S = st["own"]["stages"]["rebound"]
    for c, p in (("ETH", 3000.0), ("BTC", 100000.0)):
        fs = [f for f in S["fills"] if f["coin"] == c and f.get("filled")]
        assert all(f["stop"] < p * 0.925 for f in fs) and sum(f["risk_usd"] for f in fs) <= 50 * 1.03
        assert next(f for f in fs if f["part"] == "цель")["tp"] > fs[0]["avg_px"]
    assert S.get("done") and any("отскок (второй тест минимума" in a["text"] for a in st["own"]["alerts"])
    n = len(fk.orders)
    OE.step(ctx, FU, ap, st, _kreb(), 10000.0, NOW + 60_000, F.nosleep, lambda *_: None)
    assert len([o for o in fk.orders[n:] if o.get("attachAlgoOrds")]) == 0


def test_rebound_waits_until_16_kyiv_and_needs_the_retest(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _reb_ctx(monkeypatch, {"ETH": -0.0001, "SOL": -0.0001, "BTC": -0.0001})
    st = {}
    r = OE.step(ctx, FU, ap, st, _kreb(not_before_utc=_iso(NOW + H_)), 10000.0, NOW, F.nosleep, lambda *_: None)
    assert not fk.orders and "16:00" in r["1204"]["rebound"]["why"]
    fk2, ctx2 = ctx_with(monkeypatch, 1, 1)
    _reb_ctx(monkeypatch, {"ETH": -0.0001, "SOL": -0.0001, "BTC": -0.0001}, retest=False)
    OE.step(ctx2, FU, ap, {}, _kreb(), 10000.0, NOW, F.nosleep, lambda *_: None)
    assert not fk2.orders                                                                          # no test of the low → no entry


def test_rebound_cancelled_by_an_hourly_btc_close_below_the_low(monkeypatch):
    fk, ctx = ctx_with(monkeypatch, 1, 1)
    _reb_ctx(monkeypatch, {"ETH": -0.0001, "SOL": -0.0001, "BTC": -0.0001})
    st = {}
    OE.step(ctx, FU, ap, st, _kreb(cancel_below=95000.0, not_before_utc=_iso(NOW - 10 * H_)), 10000.0, NOW, F.nosleep, lambda *_: None)
    assert not fk.orders and st["own"]["stages"]["rebound"]["done"] and "отскок отменён" in st["own"]["alerts"][-1]["text"]


def test_rebound_key_setup1_only_disarmed_after_the_replay():
    import json
    k = json.load(open("config/owner_overrides.json", encoding="utf-8"))["rebound_1204"]
    assert k["armed"] is False and "−0,05R" in k["disarmed_ru"] and k["approved"] == "owner 04.12 14:50 «Заливай» + «И включай»" and k["setup"] == "post_crash_retest_low_fundneg"
    assert k["max_coins"] == 2 and k["risk_pct"] == 0.005 and k["be_floor"] is True and k["coins"] == ["ETH", "SOL", "BTC"]
    assert k["cancel_below"] == 50068 and k["not_before_utc"] == "2026-12-04T14:00:00Z" and k["expires_utc"] == "2026-12-06T00:00:00Z"
    assert "level" not in k and not OE.cfg_rebound({"rebound_1204": k}) and OE.cfg_rebound({"rebound_1204": {**k, "armed": True}})
