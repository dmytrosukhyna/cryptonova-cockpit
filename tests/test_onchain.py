"""06.12 20:59 (owner): on-chain wallets, step (a) Hyperliquid — the in-sample filter and the delayed copy on synthetic fills."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "research"))

DAY, MIN = 86_400_000, 60_000
T0 = 1_790_000_000_000 // DAY * DAY


def _round_trips(t0, n, gain, coin="BTC"):
    out = []
    for i in range(n):
        g = gain + (i % 3) * 0.5
        t = t0 + i * DAY // 2
        out.append({"coin": coin, "px": "100", "sz": "1", "side": "B", "time": t, "startPosition": "0", "dir": "Open Long", "closedPnl": "0", "fee": "0.05", "crossed": True})
        out.append({"coin": coin, "px": str(100 + g), "sz": "1", "side": "A", "time": t + 3_600_000, "startPosition": "1", "dir": "Close Long",
                    "closedPnl": str(g), "fee": "0.05", "crossed": True})
    return out


def test_insample_filter_numbers():
    import onchain_hl as O
    s = O.insample(_round_trips(T0, 170, 2.0), T0, T0 + 90 * DAY)
    assert s["closes"] == 170 and s["pnl"] > 0 and s["months_pos"] == 3 and s["maker_pct"] == 0 and s["fills_day"] < 100


def test_delayed_copy_pays_costs_and_follows_from_flat(monkeypatch):
    import onchain_hl as O
    fl = _round_trips(T0, 120, 2.0)
    monkeypatch.setattr(O, "px1m", lambda coin, t: None)        # no candles → the wallet's own fill price
    series, peak = O.copy(fl, T0, T0 + 60 * DAY, 5)
    st = O.stat(series, peak)
    gross = 120 * 2.5
    assert 0 < sum(series) < gross and st["t"] > 0 and st["months_pos"] >= 2
    # a coin the wallet already held at the start is copied only after it is flat
    pre = [{"coin": "ETH", "px": "10", "sz": "1", "side": "A", "time": T0 + MIN, "startPosition": "5", "dir": "Close Long", "closedPnl": "1", "fee": "0", "crossed": True}]
    s2, p2 = O.copy(pre, T0, T0 + 20 * DAY, 1)
    assert sum(s2) == 0 and p2 == 0
