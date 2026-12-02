"""02.12 (owner): DCA desks with a safety system — minute kill switch, desk stop, gates (paper only)."""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MIN, M15 = 60_000, 900_000


def test_kill_switch_flattens_longs_on_a_btc_drop_and_pauses(tmp_path):
    from cnq.agents import dca_desk as DD, dca_safe as DS
    c = {"base": "d1", "S2": "3", "S2h": 12, "S4": "off"}
    desks = {"x": {"c": c, "label": "t", "status": "не доказано"}}
    t0 = 1_764_000_000_000
    st = DS.new(t0, desks)
    d = st["desks"]["x"]
    d["open"].append(DD.open_bot(DD.VARIANTS["d1"], "SOL", "L", 100.0, t0))
    d["open"].append(DD.open_bot(DD.VARIANTS["d1"], "ETH", "S", 100.0, t0))
    px = {cc: 100.0 for cc in DD.COINS}
    for m in range(61):
        st = DS.minute(st, desks, t0 + m * MIN, dict(px))
    assert len(d["open"]) == 2
    px2 = dict(px, BTC=96.5, SOL=98.0)                                           # BTC −3.5 % in an hour
    st = DS.minute(st, desks, t0 + 61 * MIN, px2)
    assert [b["coin"] for b in d["open"]] == ["ETH"] and d["closed"][-1]["why"] == "килл-свитч" and d["kills"] == 1
    assert d["pause_until"] == t0 + 61 * MIN + 12 * 3_600_000
    assert abs(d["closed"][-1]["usd"] - (DD.upnl({**DD.open_bot(DD.VARIANTS["d1"], "SOL", "L", 100.0, t0)}, 98.0 * 0.997) - 0)) < 1


def test_gates_and_desk_stop():
    from cnq.agents import dca_desk as DD, dca_safe as DS
    F = {"fng": 50, "trend": 1, "s1": {"SOL": True, "ETH": False}, "hour": 14, "weekend": False, "macro_h": 2}
    X, ok, aL, aS = DS.gate_state({"S1": "on", "S6": "on"}, F, "SOL")
    assert not X and ok and aL and not aS
    assert not DS.gate_state({"S1": "on"}, F, "ETH")[1]
    assert DS.gate_state({"G5m": "4"}, F, "SOL")[0] and DS.gate_state({"G5s": "no_us"}, F, "SOL")[0]
    assert DS.unsupported({"base": "d1", "S2": "3", "ZZ": "on"}) == ["ZZ"]
    c = {"base": "d1", "S4": "5"}
    desks = {"y": {"c": c}}
    t0 = 1_764_000_000_000
    st = DS.new(t0, desks)
    d = st["desks"]["y"]
    for coin in ("SOL", "ETH", "XRP"):
        b = DD.open_bot(DD.VARIANTS["d1"], coin, "L", 100.0, t0)
        DD.step_bot(b, DD.VARIANTS["d1"], (100, 100, 91, 92), t0 + M15)
        d["open"].append(b)
    d["cash"] = 1000.0
    st = DS.minute(st, desks, t0 + 2 * M15, {cc: 88.0 for cc in DD.COINS})
    assert not d["open"] and d["desk_stops"] == 1 and d["closed"][0]["why"] == "стоп стола"


def test_api_runs_paper_desks_from_config(tmp_path, monkeypatch):
    from cnq.api import dca_safe as A
    from cnq.agents import dca_desk as DD
    cfgp = tmp_path / "desks.json"
    cfgp.write_text(json.dumps({"desks": {"x": {"c": {"base": "d1", "S2": "2", "S2h": 4}, "label": "t", "status": "не доказано"}}}))
    monkeypatch.setattr(A, "load_desks", lambda path=None, _p=str(cfgp): {k: v for k, v in json.load(open(_p))["desks"].items()})
    q = A.DcaSafe(str(tmp_path / "ds"))
    t0 = 1_764_000_000_000 // M15 * M15
    for m in range(3):
        assert q.tick_minute(now=t0 + m * MIN, px={c: 100.0 for c in DD.COINS}) is not None
    rows = [[t0 - (60 - i) * M15, 100, 100.1, 99.9, 100, 1.0] for i in range(60)]
    st = q.tick_bars(now=t0 + 5 * MIN, candles_fn=lambda c: rows, F={"trend": 1})
    assert st is not None and st["last_t"]["BTC"] == rows[-1][0]
    code, d = q.desk()
    assert code == 200 and d["data"]["desks"]["x"]["status"] == "не доказано"
    assert q.pulse()["desks"]["x"]["tr"] == 0
    import inspect
    from cnq.agents import dca_safe as DS
    src = inspect.getsource(DS) + inspect.getsource(A)
    assert "place_order" not in src and "okx_trade" not in src and "whales:" not in src


def test_watch_mode_logs_but_never_closes():
    from cnq.agents import dca_desk as DD, dca_safe as DS
    desks = {"w": {"c": {"base": "d1", "G1": "bias"}, "watch_s2": 3}}
    t0 = 1_764_000_000_000
    st = DS.new(t0, desks)
    d = st["desks"]["w"]
    d["open"].append(DD.open_bot(DD.VARIANTS["d1"], "SOL", "L", 100.0, t0))
    px = {cc: 100.0 for cc in DD.COINS}
    for m in range(61):
        st = DS.minute(st, desks, t0 + m * MIN, dict(px))
    st = DS.minute(st, desks, t0 + 61 * MIN, dict(px, BTC=96.0, SOL=97.0))
    assert len(d["open"]) == 1 and d["watch"][-1][2] == 1 and "наблюдение" in d["log"][-1][1]


def test_config_desks_are_all_supported_live():
    from cnq.api import dca_safe as A
    from cnq.agents import dca_safe as DS
    raw = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "dca_safe_desks.json")))
    assert raw["desks"] and all(not DS.unsupported(v["c"]) for v in raw["desks"].values())
    assert set(A.load_desks()) == set(raw["desks"])


def test_aggressive_lab2_desk_sizing_switches_and_levels():
    from cnq.agents import dca_desk as DD, dca_safe as DS
    spec = {"c": {"base": "lab2", "E": "level", "C3": "on", "G8p": "99", "GX": "on", "FJ": "on"},
            "cfg": {"n": 25, "lev": 10, "tp": 0.004, "k": 3, "step": 0.01, "mult": 1.3}}
    cfg = DS.cfg_of(spec)
    assert cfg["budget"] == 200.0 and cfg["lev"] == 10 and not DS.unsupported(spec["c"])
    assert DS.gate_state(spec["c"], {"fng": 10}, "SOL")[3] is False and DS.gate_state(spec["c"], {"fng": 10}, "SOL")[2] is True
    assert DS.gate_state(spec["c"], {"fng": 50, "fng_d": 16}, "SOL")[0] is True
    desks = {"a": spec}
    t0 = 1_764_000_000_000 // M15 * M15
    st = DS.new(t0, desks)
    assert st["desks"]["a"]["start"] == 5000.0
    rows = [[t0 - (60 - i) * M15, 100, 100.2, 99.8, 100, 1.0] for i in range(60)]
    st["last_t"] = {c: rows[-2][0] for c in DD.COINS}
    F = {"lev": {"SOL": (99.9, 103.0, 0.5)}, "brk": {}, "fng": 50}
    st = DS.bars(st, desks, t0, lambda c: rows, F)                              # SOL: the low 99.8 touches S 99.9, closes above → long
    assert [(b["coin"], b["side"]) for b in st["desks"]["a"]["open"]] == [("SOL", "L")]
    rows2 = rows + [[t0, 100, 100.1, 99.0, 99.2, 1.0]]
    st = DS.bars(st, desks, t0 + M15, lambda c: rows2, {"lev": {}, "brk": {"SOL": -1}, "fng": 50})
    d = st["desks"]["a"]
    assert not d["open"] and d["closed"][-1]["why"] == "пробой уровня"
    d["open"].append(DD.open_bot(cfg, "ETH", "S", 100.0, t0))
    st["feat"] = {"storm99": True}
    st = DS.minute(st, desks, t0 + 2 * M15, {c: 100.0 for c in DD.COINS})
    assert not d["open"] and d["closed"][-1]["why"] == "килл-свитч" and "шторм" in d["log"][-1][1]
