"""03.12 (owner 12:36): «Ситуация сейчас (тест)» — adaptive stance, paper only."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H = 3_600_000


def _rows(t0, n, start, step):
    return [[t0 + i * H, start + i * step, start + i * step + 0.2, start + i * step - 0.2, start + i * step] for i in range(n)]


def test_falling_market_gives_short_and_a_break_opens_btc_plus_alts(tmp_path):
    from cnq.agents import situation_desk as SD
    from cnq.api import situation as SA
    t0 = 1_796_000_000_000 // H * H
    coins = {c: _rows(t0, 300, 100, -0.05 * (1 + k / 10)) for k, c in enumerate(SA.COINS)}
    for c in coins:
        last = coins[c][-1][4]
        coins[c][-2][4] = coins[c][-2][3] = last - 3
        coins[c][-1][4] = coins[c][-1][3] = last - 4
    F = {"coins1h": coins, "btc1h": coins["BTC"], "btc4h": _rows(t0, 100, 200, -0.5), "oi_chg4h": 0.02, "fund": 0.0001, "lsr": 1.2,
         "lean": "шорт", "fng": 30, "fng_d": -12}
    sc = SD.scores(F)
    assert sc["trend"] == -1.0 and sc["breadth"] < 0 and sc["derivs"] == -1.0 and sc["analyst"] == -1.0 and sc["sentiment"] == -0.5
    assert SD.stance(sc, {k: 1.0 for k in SD.INPUTS})[0] == "short"
    q = SA.Situation(str(tmp_path / "s"), str(tmp_path))
    st = q.tick(now=t0 + 300 * H, F=F)
    assert len(st["open"]) == 5 and st["open"][0]["coin"] == "BTC" and all(p["side"] == "short" for p in st["open"])
    assert all(p["stop"] > p["entry"] for p in st["open"])
    F2 = dict(F, lean="лонг", oi_chg4h=-0.01, fng_d=15, coins1h={c: r[:-2] + [r[-3], r[-3]] for c, r in coins.items()})
    F2["btc1h"] = F2["coins1h"]["BTC"]
    st = q.tick(now=t0 + 301 * H, F=F2)
    code, d = q.desk()
    assert code == 200 and d["data"]["label_ru"] == "наблюдение — не доказано" and d["data"]["weights"]["trend"] == 1.0
    w = SD.reweight([[t0 + i * 900_000, {"trend": (1 if (i // 16) % 2 else -1)}, 100 + (1 if (i // 16) % 2 else -1) * (i % 16)] for i in range(400)], t0 + 400 * 900_000)
    assert w is None or w.get("trend", 0) >= 0
    import inspect
    assert "place_order" not in inspect.getsource(SD) + inspect.getsource(SA)


def test_btcalts_variants_short_the_top_beta_alts_on_a_confirmed_btc_break():
    from cnq.agents import btcalts_desk as BA
    t0 = 1_796_000_000_000 // H * H
    coins = {c: _rows(t0, 300, 100, 0.0) for c in ("BTC", "ETH", "SOL", "DOGE", "XRP")}
    for k, c in enumerate(coins):
        coins[c][-2] = [t0 + 298 * H, 100, 100.1, 97 - k, 97 - k]
        coins[c][-1] = [t0 + 299 * H, 97 - k, 97.2 - k, 96 - k, 96.5 - k]
    F = {"coins1h": coins, "btc4h": _rows(t0, 100, 100, -0.1)}
    assert BA.trigger(coins["BTC"], "close2") == ("S", 99.8)
    st = BA.step(None, t0 + 300 * H, {"assets": "top3", "conf": "close2", "entry": "now", "exit": "2R", "regime": "off"}, F)
    assert len(st["open"]) == 3 and all(p["side"] == "S" and p["stop"] > p["entry"] and p["tgt"] < p["entry"] for p in st["open"])
    st2 = BA.step(None, t0 + 300 * H, {"assets": "btc", "conf": "close2", "entry": "pullback", "exit": "trail", "regime": "on"}, F)
    assert st2["pend"] and st2["pend"][0]["coin"] == "BTC" and st2["pend"][0]["entry"] > coins["BTC"][-1][4]
