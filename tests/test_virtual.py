"""04.12 18:57 (owner «продолжать… только на демо счете»): the real-account snapshot (read-only), the virtual account (demo badge
always), the real card «торговля остановлена 04.12», the DCA stop (no new bots, no safety orders, TPs stay)."""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NOW = 1_796_400_000_000


def snap():
    return {"t": NOW, "total_usd": 9647.0, "coins": {"BTC": {"qty": 0.0925, "usd": 4689.0, "avg_px": 60000.0}, "USDT": {"qty": 869.7, "usd": 869.7},
                                                    "ZEC": {"qty": 0.27, "usd": 230.0}},
            "spot_orders": [], "swaps": [{"inst": "XRP-USDT-SWAP", "side": "long", "sz": 10, "avg_px": 2.0, "margin": 20.0, "lev": 5.0}],
            "swap_orders": [{"inst": "XRP-USDT-SWAP", "px": 2.02, "reduce_only": True}], "dca_bots": {}}


def test_virtual_seed_mark_and_badge(tmp_path):
    from cnq.api import virtual as V
    v = V.seed(snap(), {"curve": [[1, -5.0]], "closed": [], "start_usd": 10276.0, "since": 0}, 5000.0)
    v = V.mark(v, {"BTC-USDT": 50000.0, "ZEC-USDT": 800.0, "XRP-USDT-SWAP": 2.01}, 5050.0, NOW + 900_000)
    assert abs(v["parts"]["spot_usd"] - (0.0925 * 50000 + 0.27 * 800)) < 0.01 and v["parts"]["usdt_usd"] == 869.7
    assert abs(v["parts"]["dca_desk_usd"] - 2.5) < 1e-6 and v["parts"]["dca_open_usd"] > 0
    v = V.mark(v, {"BTC-USDT": 50000.0, "ZEC-USDT": 800.0, "XRP-USDT-SWAP": 2.03}, 5050.0, NOW + 1_800_000)
    assert not v["dca_open"] and v["dca_realized"] > 0                                          # the TP traded → closed there
    d = V.public_doc(v)
    assert d["is_demo"] is True and "виртуальный счёт с 04.12" in d["badge"] and "демо" in d["badge"] and d["name"] == "CRYPTO NOVA AI · демо"
    assert "avg_px" not in json.dumps(d) and "qty" not in json.dumps(d)                          # no cost basis or quantities in public


def test_snapshot_is_read_only_and_once(tmp_path):
    from cnq.execution import real_snapshot as RS

    class Ctx:
        posted = []

        def get(self, path, params=None):
            if path.endswith("account/balance"):
                return [{"totalEq": "9647", "details": [{"ccy": "BTC", "eq": "0.0925", "availBal": "0.02", "frozenBal": "0.0725", "eqUsd": "4689",
                                                         "accAvgPx": "60000"}, {"ccy": "USDT", "eq": "869.7", "eqUsd": "869.7"}]}]
            if path.endswith("orders-algo-pending") and params.get("ordType") == "conditional":
                return [{"instId": "BTC-USDT", "side": "sell", "sz": "0.0725", "slTriggerPx": "49400"}]
            if path.endswith("orders-pending") and params.get("instType") == "SPOT":
                return [{"instId": "ZEC-USDT", "ordType": "limit", "side": "buy", "sz": "0.18", "px": "820"}]
            return []

        def post(self, *a, **k):
            self.posted.append(a)
    st = {}
    ov = {"real_stop_1204": {"on": True}}
    s = RS.step(Ctx(), ov, st, NOW, {"CNQ_DATA_DIR": str(tmp_path)})
    assert s["coins"]["BTC"]["locked"] == 0.0725 and s["spot_orders"][0]["trigger"] == 49400 and s["spot_orders"][1]["px"] == 820
    assert Ctx.posted == [] and RS.step(Ctx(), ov, st, NOW + 60_000, {"CNQ_DATA_DIR": str(tmp_path)}) is None   # never trades; once
    a = json.load(open(tmp_path / "real_snapshot.json", encoding="utf-8"))["alerts"][0]
    assert "средняя 60000" in a["text"] and "средняя" not in a["inbox_text"] and "Открытых фьючерсов (DCA-ботов) нет" in a["text"]


def test_real_card_stays_real_and_new_entries_stay_off():
    from cnq.execution import public_real as PR
    ov = json.load(open("config/owner_overrides.json", encoding="utf-8"))
    assert PR.stopped_ru(ov) is None and "19:27" in ov["real_stop_1204"]["changed_ru"]          # 04.12 19:27: no «stopped» card
    assert PR.stopped_ru({"real_stop_1204": {"on": True}}) == "торговля остановлена 04.12"
    assert ov["dca_real_1202"]["no_new_buys"] is False and "19:27" in ov["dca_real_1202"]["no_new_buys_ru"] and ov["dca_real_1202"]["kill_loss"] == 50 and ov["cn_system_1204"]["armed"] is True and ov["hack_short_1203"]["armed"] is False
    assert [s for s, x in ov["cn_system_1204"]["sleeves"].items() if x["armed"]] == ["levels"]                # 08.12: only the levels sleeve
    assert ov["spot_protect_1203"]["on"] is True and ov["zec_spot_1203"]["on"] is True                    # the spot stops stay
    assert ov["fut_pause_1203"]["on"] is True


def test_paper_desks_count_as_250_sleeves():
    from cnq.api import virtual as V
    D = {"real": ("Реальный", [{"t": NOW + 1, "usd": 999.0, "pct": None, "r": None}], 1500.0),
         "levels": ("Уровни", [{"t": NOW - 10, "usd": 50.0, "pct": None, "r": None}, {"t": NOW + 10, "usd": 100.0, "pct": None, "r": None}], 5000.0),
         "exp_x": ("Эксперимент", [{"t": NOW + 10, "usd": None, "pct": 2.0, "r": None}, {"t": NOW + 20, "usd": None, "pct": -1.0, "r": None}], 1000.0)}
    tot, by = V.desks_usd(D, NOW)
    assert by == {"Уровни": 5.0, "Эксперимент": 2.5} and tot == 7.5                    # since the switch only; the real account is not a desk
    v = V.seed(snap(), {}, None)
    v = V.mark(v, {"BTC-USDT": 50000.0, "ZEC-USDT": 800.0, "XRP-USDT-SWAP": 2.0}, None, NOW + 900_000, D)
    assert v["parts"]["desks_usd"] == 7.5 and V.public_doc(v)["parts"]["desks"]["Уровни"] == 5.0


def test_app_feed_shows_the_demo_only_with_its_badge(tmp_path):
    from cnq.agents import app_home as AH
    assert AH._demo_account(str(tmp_path)) is None
    (tmp_path / "virtual_account.json").write_text(json.dumps({"is_demo": True, "equity_usd": 9650.0, "badge": "демо · виртуальный счёт с 04.12"}), encoding="utf-8")
    d = AH._demo_account(str(tmp_path))
    assert d["is_demo"] is True and "демо" in d["name"] and "виртуальный счёт с 04.12" in d["badge"]
    (tmp_path / "virtual_account.json").write_text(json.dumps({"equity_usd": 9650.0}), encoding="utf-8")
    assert AH._demo_account(str(tmp_path)) is None                                       # without the demo flag: never shown
