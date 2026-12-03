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
    assert ov["hack_short_1203"]["armed"] is False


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
    assert ov["dca_real_1202"]["exclude"] == ["BNB"] and "Иран" in ov["dca_real_1202"]["exclude_reason"]
