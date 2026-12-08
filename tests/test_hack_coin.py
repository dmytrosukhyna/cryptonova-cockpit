"""03.12 (owner 17:15): «Взлом → шорт по монете» — the entity map, the paper desk with a trailing take-profit, the real version OFF."""
import okx_fake as F
from cnq.agents import hack_entities as E, hack_coin as HC
from cnq.execution import okx_autopilot as ap, okx_futures as FU, okx_hack_short as HS

T = 1_796_000_000_000
H = 3_600_000


def test_entities():
    P = E.protocols_index([{"name": "Cetus", "symbol": "CETUS", "chains": ["Sui"]}])
    assert [c for c, _ in E.extract("Cetus exploited for $223M on Sui", P)][:2] == ["CETUS", "SUI"]
    assert "ETH" in [c for c, _ in E.extract("Bybit hacked, $1.5B in ETH drained", P)]
    assert "USDT" not in [c for c, _ in E.extract("$USDT bridge exploit on Tron", P)]


def test_paper_short_trails_and_stops():
    swaps = {"CETUS-USDT-SWAP", "SUI-USDT-SWAP"}
    px = {"CETUS-USDT-SWAP": 1.0, "SUI-USDT-SWAP": 4.0}
    st = HC.step(None, T, [{"key": "a", "text": "Cetus exploited on Sui"}], {"cetus": ("CETUS", ["sui"])}, swaps, lambda i: px[i], lambda i, s: [])
    assert {o["coin"] for o in st["open"]} == {"CETUS", "SUI"} and st["open"][0]["size"] == 2000
    bars = {"CETUS-USDT-SWAP": [(T + 300_000, 1.0, 0.70, 0.72), (T + 600_000, 0.80, 0.71, 0.79)], "SUI-USDT-SWAP": [(T + 300_000, 4.7, 3.9, 4.6)]}
    st = HC.step(st, T + H, [], {}, swaps, lambda i: px[i], lambda i, s: bars[i])
    by = {c["coin"]: c for c in st["closed"]}
    assert by["CETUS"]["why"] == "трейлинг" and by["CETUS"]["pct"] > 20 and by["SUI"]["why"] == "стоп"


def test_real_version_is_off_until_armed():
    fk = F.FakeOkx(balances={"USDT": 5000.0})
    cl = ap.connect(F.env(), fk, {}, F.nosleep)
    ctx = FU.Ctx(cl, cl.config(), F.env())
    assert HS.step(ctx, FU, ap, {}, {"hack_short_1203": {"armed": False}}, 2000.0, T, F.nosleep, lambda e: None) is None
    import json
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    assert ov["hack_short_1203"]["armed"] is False and "18:57" in ov["hack_short_1203"]["disarmed_ru"]   # 04.12: demo only


def test_enforcement_shock_maps_to_the_exchange_token_and_dca_excludes_bnb():
    from cnq.agents import news_shock as NS
    c = NS.classify({"title": "US State Department accuses Binance of laundering $37B of Iranian money", "summary": ""})
    assert c["category"] == "enforcement" and c["direction"] == "bear" and c["severity"] >= 4
    assert [x for x, r in E.extract("State Department accuses Binance of laundering", {}) if r == "exchange"] == ["BNB"]
    st = HC.step(None, T, [{"key": "enf:1", "text": "Binance laundering Iran", "roles": ["exchange"], "kind": "enforcement"}], {},
                 {"BNB-USDT-SWAP", "ETH-USDT-SWAP"}, lambda i: 600.0, lambda i, s: [])
    assert [o["coin"] for o in st["open"]] == ["BNB"] and st["open"][0]["kind"] == "enforcement"
    import json
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    assert ov["dca_real_1202"]["exclude"] == [] and "Иран" in ov["dca_real_1202"]["exclude_reason"] and "08.12" in ov["dca_real_1202"]["exclude_reason"]   # 08.12: BNB back


def test_armed_real_hack_short_dry_run_on_cetus(tmp_path):
    """03.12 17:43 (owner: «Включай»): the named token only, 0.5% risk, ×3 isolated, stop +15%, an OKX trailing 8% after −3%;
    a chain token is never shorted; an entry and an exit alert; dry run on the Cetus incident (22.05.2025, $223M on Sui)"""
    import json
    F.PX["CETUS"] = 0.25
    F.SWAP_CT["CETUS"] = "10"
    F.SWAP_CT.setdefault("SUI", "1")
    F.PX.setdefault("SUI", 4.0)
    ns = tmp_path / "ns.json"
    json.dump({"shocks": [{"id": "s1", "category": "hack", "severity": 4, "seen_t": T - 3_600_000, "title": "Cetus exploited for $223M on Sui"}]}, open(ns, "w"))
    env = {**F.env(), "CNQ_NEWS_SHOCK": str(ns), "CNQ_HACKS_STATE": str(tmp_path / "none.json"), "CNQ_DATA_DIR": str(tmp_path)}
    fk = F.FakeOkx(balances={"USDT": 5000.0})
    cl = ap.connect(env, fk, {}, F.nosleep)
    ctx = FU.Ctx(cl, cl.config(), env)
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    assert "включай" in ov["hack_short_1203"]["reason"] and ov["hack_short_1203"]["armed"] is False      # 04.12 18:57: real trading stopped
    ov = {**ov, "hack_short_1203": {**ov["hack_short_1203"], "armed": True}}                            # the dry run of the armed path
    st, logs = {}, []
    out = HS.step(ctx, FU, ap, st, ov, 2000.0, T, F.nosleep, logs.append, env, protos={"cetus": ("CETUS", ["sui"])})
    ent = [o for o in fk.orders if o.get("attachAlgoOrds")]
    assert [o["instId"] for o in ent] == ["CETUS-USDT-SWAP"] and ent[0]["side"] == "sell"          # SUI (the chain) is not shorted
    sl = float(ent[0]["attachAlgoOrds"][0]["slTriggerPx"])
    assert abs(sl / 0.25 - 1.15) < 0.01 and all(float(x["lever"]) <= 3 for x in fk.levers)
    trail = [b for b in fk.algo_posts if b.get("ordType") == "move_order_stop"]
    assert trail and trail[0]["callbackRatio"] == "0.08" and trail[0]["side"] == "buy"
    r = out["opened"][0]
    assert r["filled"] and abs(r["filled"] * 10 * (sl - r["avg_px"]) - 2000 * 0.005) < 2000 * 0.005 * 0.2      # ≈ 0.5% of the budget at risk
    assert any("открыт шорт CETUS" in a["text"] for a in st["hack_short"]["alerts"])
    HS.status(st, env, T)
    assert json.load(open(tmp_path / "hack_short.json"))["open"]
    n = len(fk.orders)
    HS.step(ctx, FU, ap, st, ov, 2000.0, T + 60_000, F.nosleep, logs.append, env, protos={"cetus": ("CETUS", ["sui"])})
    assert len(fk.orders) == n                                                                        # one event, one entry


def _hs_ctx(tmp_path, shocks):
    import json
    F.PX["CETUS"] = 0.25
    F.SWAP_CT["CETUS"] = "10"
    ns = tmp_path / "ns.json"
    json.dump({"shocks": shocks}, open(ns, "w"))
    env = {**F.env(), "CNQ_NEWS_SHOCK": str(ns), "CNQ_HACKS_STATE": str(tmp_path / "none.json"), "CNQ_DATA_DIR": str(tmp_path)}
    fk = F.FakeOkx(balances={"USDT": 5000.0})
    cl = ap.connect(env, fk, {}, F.nosleep)
    return fk, FU.Ctx(cl, cl.config(), env), env


def test_hack_short_skips_a_post_mortem_and_a_story_first_reported_long_ago(tmp_path):
    """04.12 03:34 Kyiv: an APE short opened on a post-mortem 15.6 h after the exploit's first report — never again"""
    ov = {"hack_short_1203": {"armed": True}}
    pr = {"cetus": ("CETUS", ["sui"])}
    # (1) a follow-up story (post-mortem) → no entry, an alert
    fk, ctx, env = _hs_ctx(tmp_path, [{"id": "pm", "category": "hack", "severity": 4, "seen_t": T - 60_000,
                                       "title": "Cetus said in its post-mortem that a bug let an attacker drain $223M"}])
    st = {}
    HS.step(ctx, FU, ap, st, ov, 2000.0, T, F.nosleep, lambda *_: None, env, protos=pr)
    assert not [o for o in fk.orders if o.get("attachAlgoOrds")] and "продолжение истории" in st["hack_short"]["alerts"][-1]["text"]
    # (2) a fresh-looking title, but the first report about the same token is 15 h old → no entry
    fk, ctx, env = _hs_ctx(tmp_path, [{"id": "old", "category": "hack", "severity": 4, "seen_t": T - 15 * 3_600_000, "title": "Cetus exploited for $223M on Sui"},
                                      {"id": "new", "category": "hack", "severity": 4, "seen_t": T - 60_000, "title": "Cetus attacker moves stolen funds, Cetus exploited"}])
    st = {}
    HS.step(ctx, FU, ap, st, ov, 2000.0, T, F.nosleep, lambda *_: None, env, protos=pr)
    assert not [o for o in fk.orders if o.get("attachAlgoOrds")]
    assert "первое сообщение о взломе 15.0 ч назад" in st["hack_short"]["alerts"][-1]["text"]
    # (3) the first report itself (1 h old) still opens
    fk, ctx, env = _hs_ctx(tmp_path, [{"id": "s1", "category": "hack", "severity": 4, "seen_t": T - 3_600_000, "title": "Cetus exploited for $223M on Sui"}])
    HS.step(ctx, FU, ap, {}, ov, 2000.0, T, F.nosleep, lambda *_: None, env, protos=pr)
    assert [o["instId"] for o in fk.orders if o.get("attachAlgoOrds")] == ["CETUS-USDT-SWAP"]
    tr = [b for b in fk.algo_posts if b.get("ordType") == "move_order_stop"]
    assert tr and tr[0]["algoClOrdId"].startswith("cnqht")                       # ours: identifiable when it is left behind


def test_hack_short_close_now_closes_a_rule_breaking_short(tmp_path, monkeypatch):
    ov = {"hack_short_1203": {"armed": True}}
    pr = {"cetus": ("CETUS", ["sui"])}
    fk, ctx, env = _hs_ctx(tmp_path, [{"id": "s1", "category": "hack", "severity": 4, "seen_t": T - 3_600_000, "title": "Cetus exploited for $223M on Sui"}])
    st = {}
    HS.step(ctx, FU, ap, st, ov, 2000.0, T, F.nosleep, lambda *_: None, env, protos=pr)
    assert "CETUS-USDT-SWAP" in st["hack_short"]["open"]
    P = HS.params()
    monkeypatch.setattr(HS, "params", lambda: {**P, "close_now": {"CETUS-USDT-SWAP": "вход нарушил правило"}})
    HS.step(ctx, FU, ap, st, ov, 2000.0, T + 60_000, F.nosleep, lambda *_: None, env, protos=pr)
    assert "CETUS-USDT-SWAP" not in st["hack_short"]["open"] and "закрыт по рынку — вход нарушил правило" in st["hack_short"]["alerts"][-1]["text"]
    n = len(fk.orders)
    HS.step(ctx, FU, ap, st, ov, 2000.0, T + 120_000, F.nosleep, lambda *_: None, env, protos=pr)
    assert len(fk.orders) == n


def test_ape_close_is_configured_once_with_its_reason():
    import json
    r = json.load(open("config/hack_short.json", encoding="utf-8"))["real"]
    assert list(r["close_now"]) == ["APE-USDT-SWAP"] and "≤ 4 ч после инцидента" in r["close_now"]["APE-USDT-SWAP"]
