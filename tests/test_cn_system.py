"""04.12 (owner 08:35 / 08:42 / 08:46): «система CRYPTO NOVA AI» on the real account — gates, sleeves, kill switches, the evening line."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import okx_fake as F  # noqa: E402
from cnq.execution import cn_system as CN  # noqa: E402
from cnq.execution import okx_autopilot as ap  # noqa: E402
from cnq.execution import okx_futures as FU  # noqa: E402
from cnq.execution import okx_owner_entry as OE  # noqa: E402

NOW = F.NOW
H = 3_600_000


def K(**sl):
    base = {"levels": {"armed": True, "risk_pct_of_equity": 0.25, "max_open": 2, "kill_usd": -100, "max_slip_pct": 0.3},
            "whales": {"armed": True, "risk_pct_of_equity": 0.25, "max_open": 3, "kill_usd": -100, "allow": ["bn:1"]},
            "own": {"armed": True, "risk_pct_of_equity": 0.5, "max_open": 2, "kill_usd": -100, "setups": ["post_crash_retest_low_fundneg"], "coins": ["SOL"]},
            "dca": {"armed": True, "kill_usd": None}}
    for k, v in sl.items():
        base[k] = {**base[k], **v}
    return {CN.KEY: {"armed": True, "global": {"max_total_risk_pct": 3, "weekly_loss_cap_usd": -300}, "sleeves": base}}


def ctx_():
    fk = F.FakeOkx(balances={"USDT": 10000.0})
    cl = ap.connect(F.env(), fk, {}, F.nosleep)
    return fk, FU.Ctx(cl, cl.config(), F.env())


def bars(p, n=40, t0=NOW - 40 * H):
    return [(t0 + i * H, p, p * 1.004, p * 0.996, p) for i in range(n)]


def test_off_unless_armed_and_the_key_is_prepared():
    import json
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    k = ov[CN.KEY]
    assert k["global"]["max_total_risk_pct"] == 3 and k["global"]["weekly_loss_cap_usd"] == -300
    assert k["sleeves"]["whales"]["allow"] == ["bn:5316060030180960000"]                     # BTC-No1 only; 186***7315 stays on paper
    assert all(k["sleeves"][s]["kill_usd"] == -100 for s in ("levels", "whales", "own"))
    assert CN.step(None, FU, ap, {}, {CN.KEY: {**k, "armed": False}}, 10000.0, NOW, F.nosleep, lambda *_: None, data={}) is None


def test_gates_blackout_veto_caps_and_shared_instrument():
    k = CN.cfg(K())
    st = {}
    d = {"events": [(NOW + 20 * 60_000, "NFP")], "shocks": [], "board_score": 0.0}
    assert "новостное окно: NFP" in CN.gate(k, st, "levels", "SOL", "LONG", 25, 10000, NOW, d, {})
    d = {"events": [], "shocks": [{"seen_t": NOW - 10 * 60_000, "direction": "bear", "severity": 4, "category": "hack", "title": "x"}], "board_score": 0}
    assert "новость против" in CN.gate(k, st, "levels", "SOL", "LONG", 25, 10000, NOW, d, {})
    assert CN.gate(k, st, "levels", "SOL", "SHORT", 25, 10000, NOW, d, {}) is None                 # a bearish shock does not block a short
    d = {"events": [], "shocks": [], "board_score": -1.8}
    assert "доска критериев" in CN.gate(k, st, "levels", "SOL", "LONG", 25, 10000, NOW, d, {})
    d = {"events": [], "shocks": [], "board_score": 0}
    assert "уже есть позиция" in CN.gate(k, st, "levels", "SOL", "LONG", 25, 10000, NOW, d, {"SOL-USDT-SWAP": {"long": True}})
    CN.led(st)["trades"] += [{"sleeve": "own", "coin": "X", "risk_usd": 290.0, "inst": "X-USDT-SWAP", "side": "LONG", "t": NOW}]
    assert "общий риск" in CN.gate(k, st, "levels", "SOL", "LONG", 25, 10000, NOW, d, {})
    assert len(CN.led(st)["vetoes"]) == 5                                                          # every refusal is logged
    k2 = CN.cfg(K(levels={"armed": False}))
    assert CN.gate(k2, {}, "levels", "SOL", "LONG", 25, 10000, NOW, d, {}) == "рукав не включён"


def test_kill_switches_and_the_weekly_cap():
    k = CN.cfg(K())
    st = {}
    L = CN.led(st)
    L["trades"] += [{"sleeve": "levels", "closed_t": NOW - H, "pnl": -101.0}]
    CN.kills(k, st, NOW)
    assert "levels" in L["paused"] and "whales" not in L["paused"] and any("рукав «levels» на паузе" in a["text"] for a in L["alerts"])
    L["trades"] += [{"sleeve": "whales", "closed_t": NOW - H, "pnl": -99.0}, {"sleeve": "own", "closed_t": NOW - H, "pnl": -101.0}]
    CN.kills(k, st, NOW)
    assert L["paused"].get("_all") and any("недельный убыток" in a["text"] for a in L["alerts"])
    assert "вся система на паузе" in CN.gate(k, st, "whales", "BTC", "SHORT", 25, 10000, NOW, {"events": [], "shocks": []}, {})


def test_retest_low_detector():
    p = 100.0
    t_end = NOW - 30 * H
    rows = [(NOW - (60 - i) * H, p, p * 1.003, p * 0.997, p) for i in range(30)]                 # before the event
    seq = [97, 95, 93, 92.5, 94, 96, 97.5, 98, 97, 95.5, 94, 93.2]                              # low 92.5 → bounce → back to it
    for j, c in enumerate(seq):
        o = seq[j - 1] if j else p
        rows.append((t_end + j * H, o, max(o, c) * 1.002, min(o, c) * 0.998, c))
    last_o = 93.2
    rows.append((t_end + len(seq) * H, last_o, 93.9, 92.6, 93.6))                                 # tests 92.5 (+0.1 %), closes green above
    sg = CN.detect_retest_low(rows, t_end, -0.0001)
    assert sg and sg["low"] < 92.6 and sg["stop"] < sg["low"]
    assert CN.detect_retest_low(rows, t_end, 0.0001) is None                                     # funding not negative → no signal
    d = [(NOW - (5 - i) * 86_400_000 - NOW % 86_400_000, 1, 1, 1, c) for i, c in enumerate([60000, 59000, 54000, 53500, 53000])]
    assert CN.capitulation_end(d, NOW) is not None and CN.capitulation_end(d, NOW + 5 * 86_400_000) is None


def test_levels_sleeve_enters_new_paper_trades_only_with_two_halves(monkeypatch):
    fk, ctx = ctx_()
    monkeypatch.setattr(OE, "_closed", lambda c, i, bar, n: bars(200.0))
    monkeypatch.setattr(OE, "_cur_lev", lambda c, i, long=True: 3)
    ov = K()
    old = {"coin": "SOL", "side": "L", "entry": 200.0, "opened_t": NOW - 5 * H, "stop": 194.0, "tgt": 212.0}
    data = {"events": [], "shocks": [], "board_score": 0, "levels": {"open": [old]}, "whales": {}}
    st = {}
    CN.step(ctx, FU, ap, st, ov, 10000.0, NOW, F.nosleep, lambda *_: None, data=data)
    assert not [o for o in fk.orders if o.get("attachAlgoOrds")]                                  # the first pass only learns
    new = {"coin": "SOL", "side": "L", "entry": 200.2, "opened_t": NOW, "stop": 194.0, "tgt": 212.0}
    data["levels"]["open"] = [old, new]
    out = CN.step(ctx, FU, ap, st, ov, 10000.0, NOW + 60_000, F.nosleep, lambda *_: None, data=data)
    ent = [o for o in fk.orders if o.get("attachAlgoOrds")]
    assert len(ent) == 2 and all(o["side"] == "buy" for o in ent) and out["opened"][0]["sleeve"] == "levels"
    assert out["opened"][0]["risk_usd"] <= 10000 * 0.0025 * 1.05                                  # 0.25 % of equity
    assert any(o.get("ordType") == "move_order_stop" for o in fk.algo_posts)                     # the rest trails on OKX
    assert any("levels: лонг SOL" in a["text"] for a in CN.led(st)["alerts"])


def test_whale_sleeve_allow_list_atr_stop_and_exit_with_the_whale(monkeypatch):
    fk, ctx = ctx_()
    monkeypatch.setattr(OE, "_closed", lambda c, i, bar, n: bars(100000.0))
    monkeypatch.setattr(OE, "_cur_lev", lambda c, i, long=True: 3)
    ov = K()
    data = {"events": [], "shocks": [], "board_score": 0, "levels": {}, "whales": {"open": []}}
    st = {}
    CN.step(ctx, FU, ap, st, ov, 10000.0, NOW, F.nosleep, lambda *_: None, data=data)
    data["whales"]["open"] = [{"whale": "bn:1", "coin": "BTC", "side": "SHORT", "opened_t": NOW}, {"whale": "bn:2", "coin": "ETH", "side": "LONG", "opened_t": NOW}]
    out = CN.step(ctx, FU, ap, st, ov, 10000.0, NOW + 60_000, F.nosleep, lambda *_: None, data=data)
    assert [r["coin"] for r in out["opened"]] == ["BTC"] and out["opened"][0]["side"] == "SHORT"     # bn:2 is not on the list
    r = out["opened"][0]
    a = CN.atr(bars(100000.0))
    assert abs(r["stop"] - (100000.0 + 1.5 * a)) < 0.02 * a + 1 and r["lev"] <= 3
    data["whales"]["open"] = []
    out = CN.step(ctx, FU, ap, st, ov, 10000.0, NOW + 120_000, F.nosleep, lambda *_: None, data=data)
    assert out["closed"] and CN.open_trades(st) == []


def test_evening_lines_and_status(tmp_path):
    k = CN.cfg(K(own={"armed": False}))
    st = {}
    CN.led(st)["trades"] += [{"sleeve": "levels", "closed_t": NOW, "pnl": 3.5, "t": NOW - H}]
    lines = CN.daily_lines(k, st, NOW)
    assert any(x.startswith("levels: работает; сегодня закрыто 1 (+3.50 $)") for x in lines) and any(x.startswith("own: не включён") for x in lines)
    CN.evening(k, st, NOW - NOW % 86_400_000 + 19 * H)
    assert "итог дня по рукавам" in CN.led(st)["alerts"][-1]["text"] and CN.led(st)["alerts"][-1]["text"].startswith("Система CRYPTO NOVA AI")
    CN.status(st, {"CNQ_DATA_DIR": str(tmp_path)}, NOW)
    assert (tmp_path / "cn_system.json").exists()


def test_one_live_alert_per_sleeve():
    fk, ctx = ctx_()
    st = {}
    data = {"events": [], "shocks": [], "levels": {}, "whales": {}}
    CN.step(ctx, FU, ap, st, K(own={"armed": False}), 10000.0, NOW, F.nosleep, lambda *_: None, data=data)
    CN.step(ctx, FU, ap, st, K(own={"armed": False}), 10000.0, NOW + 60_000, F.nosleep, lambda *_: None, data=data)
    live = [a["text"] for a in CN.led(st)["alerts"] if "включён на реальные деньги" in a["text"]]
    assert len(live) == 3 and not any("свои сетапы" in x for x in live)


def test_capitulation_days_within_3_days_merge_into_the_first():
    """04.12: as the study — a crash day < 3 days after the event belongs to it; the 72 h window counts from the first day"""
    D = 86_400_000
    base = NOW - NOW % D - 6 * D
    closes = [60000, 56000, 52000, 51000, 50800, 50700, 50600]           # −6.7 % (day 1), −7.1 % (day 2), then flat
    d = [(base + i * D, 1, 1, 1, c) for i, c in enumerate(closes)]
    first_end = base + 2 * D                                             # the end of day 1
    assert CN.capitulation_end(d, first_end + 10 * H) == first_end      # day 2 does not restart the window
    assert CN.capitulation_end(d, first_end + 73 * H) is None
