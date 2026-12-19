"""03.12 14:12 (owner, «spot_protect_1203»): exchange stops on the whole core BTC / ETH / SOL; the buy-back limit only after a stop
fills; DCA new longs paused. Made-up prices (the fake OKX: BTC 100 000, ETH 3 000, SOL 200)."""
import json
import okx_fake as F
from cnq.execution import okx_autopilot as ap
from cnq.execution import okx_spot_stops as ss

NOW = F.NOW
OV = {"spot_protect_1203": {"on": True, "stops": {"BTC": 90000, "ETH": 2700, "SOL": 180}, "buyback": {"BTC": 85000, "ETH": 2500, "SOL": 170}}}


def test_core_stops_on_whole_quantity_then_buyback_only_after_the_fill():
    fk = F.FakeOkx(balances={"USDT": 100.0, "BTC": 0.01, "ETH": 0.5, "SOL": 3.0, "AAA": 50.0}, fill=0.0)
    cl = ap.connect(F.env(), fk, {}, F.nosleep)
    st, logs, alerts = {}, [], []
    core = ss.protect_stops(OV)
    r = ss.sync(cl, {"portfolios": {"ideas": {"positions": []}}}, st, NOW, logs.append, avail={"BTC": 0.01, "ETH": 0.5, "SOL": 3.0}, core=core)
    got = {b["instId"]: b for b in fk.algo_posts}
    assert set(got) == {"BTC-USDT", "ETH-USDT", "SOL-USDT"}
    assert float(got["BTC-USDT"]["sz"]) == 0.01 and float(got["BTC-USDT"]["slTriggerPx"]) == 90000 and got["BTC-USDT"]["side"] == "sell"
    assert got["SOL-USDT"]["slOrdPx"] == "-1" and float(got["ETH-USDT"]["sz"]) == 0.5
    assert not fk.orders                                                              # nothing sold, no buy-back yet
    assert ss.buybacks(cl, st, OV, r.get("fired_k") or {}, NOW, logs.append, alerts.append) == [] and not fk.orders
    # BTC's stop fires on OKX (it disappears without our cancel) → at once the buy-back limit of the same USDT amount (capped by free USDT)
    fk.algos = [a for a in fk.algos if not a["instId"].startswith("BTC")]
    fk.bal["USDT"] = 1000.0
    r = ss.sync(cl, {"portfolios": {"ideas": {"positions": []}}}, st, NOW + 60_000, logs.append, avail={"ETH": 0.5, "SOL": 3.0}, core=core)
    assert r["fired"] == ["BTC"]
    notes = ss.buybacks(cl, st, OV, r.get("fired_k") or {}, NOW + 60_000, logs.append, alerts.append)
    o = fk.orders[-1]
    assert o["instId"] == "BTC-USDT" and o["side"] == "buy" and o["ordType"] == "limit" and float(o["px"]) == 85000
    assert abs(float(o["sz"]) * 85000 - 900) < 10                                     # 0.01 × 90 000 = $900
    assert "откуп BTC ≤ 85000" in notes[0] and any("Стоп ядра сработал" in a for a in alerts) and any("Лимит на откуп" in a for a in alerts)
    n = len(fk.orders)
    ss.buybacks(cl, st, OV, r.get("fired_k") or {}, NOW + 120_000, logs.append, alerts.append)
    assert len(fk.orders) == n                                                        # never twice
    assert st["spot_protect"]["BTC"]["buyback"]["status"] in ("canceled", "filled")   # its state is followed (and alerted)


def test_owner_override_and_dca_pause_are_set():
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    sp = ov["spot_protect_1203"]
    assert sp["on"] and sp["stops"] == {"BTC": 40400, "ETH": 1385, "SOL": 59.40} and sp["buyback"] == {}      # 14:18: no auto buy-backs; 05.12 07:03: BTC 40 400 (the manual buy-back; moved under the 05.12 low 40 762)
    assert "07:03" in sp["btc_1205_ru"]
    assert sp["reentry"]["btc_reclaim_4h"] == 52200
    assert ov["dca_real_1202"]["pause"] is False and ov["dca_real_1202"]["long_only"] is False and ov["dca_real_1202"]["pause_longs"] is False and ov["dca_real_1202"]["close_longs"]
    assert ov["fut_pause_1203"]["on"] is True
    assert ov["nospotsell_1123"]["stops_keep"] is True and ov["news_guard_1203"]["armed"] is False


def test_no_buyback_when_the_owner_removed_it_and_live_ones_are_cancelled():
    fk = F.FakeOkx(balances={"USDT": 1000.0, "BTC": 0.01}, fill=0.0)
    cl = ap.connect(F.env(), fk, {}, F.nosleep)
    ov = {"spot_protect_1203": {"on": True, "stops": {"BTC": 90000}, "buyback": {}}}
    st = {"spot_protect": {"ETH": {"fired_t": NOW - 1, "buyback": {"ordId": "o9", "inst": "ETH-USDT", "status": "live"}}}}
    alerts = []
    ss.buybacks(cl, st, ov, {"BTC": {"sz": 0.01, "px": 90000}}, NOW, lambda e: None, alerts.append)
    assert not fk.orders and st["spot_protect"]["BTC"]["fired_t"] and "buyback" not in st["spot_protect"]["BTC"]
    assert st["spot_protect"]["ETH"]["buyback"]["status"] == "cancelled_by_owner" and any("автоматического откупа нет" in a for a in alerts)


def test_futures_pause_closes_longs_and_blocks_new_copies():
    from cnq.execution import owner_overrides as O
    a = O.active({"fut_pause_1203": {"on": True, "set": NOW}}, NOW + 1, real=True)
    assert not O.blocked(O.active({"fut_pause_1203": {"on": True, "set": NOW}}, NOW + 1), "ETH", "LONG", NOW)   # paper desks keep running
    assert O.blocked(a, "ETH-USDT-SWAP", "LONG", NOW - 3600_000)               # the held long is closed
    assert O.blocked(a, "BTC", "SHORT", NOW + 60_000)                          # no new short either
    assert O.blocked(a, "BTC", "SHORT", NOW - 60_000) is None                  # a held short keeps its stop
    assert O.blocked(O.active({"fut_pause_1203": {"on": False, "set": NOW}}, NOW + 1, real=True), "ETH", "LONG", NOW) is None
