"""29.11 (owner): «Выходные → понедельник (тест)» — entry at the CME open on a ≥ 1 % weekend move, exit Monday 21:00 UTC, shadow gap fill."""
import datetime as dt, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H = 3_600_000


def ms(*a):
    return int(dt.datetime(*a, tzinfo=dt.timezone.utc).timestamp() * 1000)


def test_weekend_desk_tonight_btc_long_eth_flat_and_monday_exit(tmp_path):
    from cnq.agents import weekend_desk as WD
    from cnq.api import weekend as WA
    tm = WD.times(ms(2026, 11, 29, 19, 45))
    assert tm["fri_close"] == ms(2026, 11, 27, 22) and tm["sun_open"] == ms(2026, 11, 29, 23) and tm["mon_exit"] == ms(2026, 11, 30, 21)
    fri = {"BTC": 59765.7, "ETH": 1662.95, "SOL": 71.9}
    now_px = {"BTC": 60386.9, "ETH": 1666.39, "SOL": 72.14}

    def hourly(c):
        return [[ms(2026, 11, 27, 22) + k * H, fri[c] if k == 0 else now_px[c], now_px[c] * 1.001, now_px[c] * 0.999, now_px[c]] for k in range(60)]

    def daily(c):
        return [[k, 1, now_px[c] * 1.02, now_px[c] * 0.98, now_px[c]] for k in range(30)]
    q = WA.Weekend(str(tmp_path / "wk"))
    st = q.tick(now=ms(2026, 11, 29, 22, 50), hourly=hourly, daily=daily, last=lambda c: now_px[c])
    assert not st["open"]                                                       # before the CME open: nothing
    st = q.tick(now=ms(2026, 11, 29, 23, 5), hourly=hourly, daily=daily, last=lambda c: now_px[c])
    assert [(p["coin"], p["side"]) for p in st["open"]] == [("BTC", "L")] and st["weeks"]["2026-11-29"]["ETH"]["w_pct"] == 0.21
    p = st["open"][0]
    assert abs((p["entry"] - p["stop"]) - 1.5 * 0.04 * 60386.9) < 1 and p["notional"] <= 10_000
    st = q.tick(now=ms(2026, 11, 30, 1), hourly=hourly, daily=daily, last=lambda c: now_px[c])
    assert len(st["open"]) == 1                                                 # no second entry the same week
    st = q.tick(now=ms(2026, 11, 30, 21, 5), hourly=hourly, daily=daily, last=lambda c: now_px[c] * 1.01)
    assert not st["open"] and st["closed"][0]["why"] == "понедельник 21:00 UTC" and st["closed"][0]["pct"] > 0.8
    sh = st["shadow"][0]
    assert sh["side"] == "S" and sh["tgt"] == 59765.7 and not sh["open"]
    code, d = q.desk()
    assert code == 200 and d["data"]["label_ru"] == "наблюдение — не доказано"
    import inspect
    from cnq.api import server
    assert '"/v2/owner/weekend"' in inspect.getsource(server) and "api.weekend.start()" in inspect.getsource(server)
    assert "okx_futures" not in inspect.getsource(WD) and "whales:" not in inspect.getsource(WD)
