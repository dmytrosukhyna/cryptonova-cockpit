"""24.12 (owner «Да, следи»): the owner's watched Hyperliquid wallets — info only, a mocked API, nothing traded."""
import json
import os
import tempfile

from cnq.agents import wallet_watch as WW

A = "0x99b807575a97d8bc68e758fea7ae311a828ec23b"
W = [{"addr": A, "label_ru": "Кит 0x99b8 · BTC-лонг $12M"}]
T = 1_798_000_000_000
M = 10 * 60_000


def _cs(pos, av=5_500_000.0):
    return {"marginSummary": {"accountValue": str(av)},
            "assetPositions": [{"position": {"coin": c, "szi": str(s), "entryPx": str(e), "unrealizedPnl": "0", "leverage": {"value": 10}}}
                               for c, s, e in pos]}


class Api:
    def __init__(self):
        self.cs, self.fills, self.calls = _cs([("BTC", 250, 47725)]), [], []

    def __call__(self, body):
        self.calls.append(body["type"])
        if body["type"] == "clearinghouseState":
            if self.cs is None:
                raise OSError("down")
            return self.cs
        return self.fills


def test_config_has_the_owners_wallet():
    w = WW.load_cfg()
    assert w[0]["addr"] == A and w[0]["label_ru"] == "Кит 0x99b8 · BTC-лонг $12M" and "не копируем" in w[0]["why_ru"]


def test_baseline_then_close_with_pnl_once_then_open_flip_size_and_drop():
    api, sent, st = Api(), [], {}
    send = lambda t: sent.append(t) or True                                        # noqa: E731
    assert WW.tick(st, T, W, api, send) == [] and not sent                          # the first pass: the baseline only
    assert WW.tick(st, T + M, W, api, send) == []                                   # nothing changed
    api.cs = None
    assert WW.tick(st, T + 2 * M, W, api, send) == []                               # a failed read changes nothing
    api.cs = _cs([])
    api.fills = [{"coin": "BTC", "dir": "Close Long", "px": "48900", "sz": "250", "closedPnl": "290000"}]
    out = WW.tick(st, T + 3 * M, W, api, send)
    assert out == ["Кит 0x99b8: закрыл лонг BTC 250 → 0 по ~48 900, прибыль ~$290 тыс."] and len(sent) == 1
    assert "только наблюдение" in sent[0]
    assert WW.tick(st, T + 4 * M, W, api, send) == []                               # dedupe
    api.cs = _cs([("BTC", -100, 49000)])
    assert WW.tick(st, T + 5 * M, W, api, send) == ["Кит 0x99b8: открыл шорт BTC 100 по 49 000 ×10."]
    api.cs, api.fills = _cs([("BTC", 120, 48000)]), [{"coin": "BTC", "dir": "Close Short", "px": "48000", "sz": "100", "closedPnl": "-100000"}]
    assert WW.tick(st, T + 6 * M, W, api, send) == [
        "Кит 0x99b8: развернул BTC — был шорт 100, теперь лонг 120 по 48 000; по закрытой части убыток ~$100 тыс."]
    api.cs = _cs([("BTC", 140, 48000)])
    assert WW.tick(st, T + 7 * M, W, api, send) == []                               # +17 % — below the 25 % line
    api.cs = _cs([("BTC", 200, 48100)])
    assert WW.tick(st, T + 8 * M, W, api, send) == ["Кит 0x99b8: увеличил лонг BTC 140 → 200 (+43%), средняя 48 100."]
    api.cs = _cs([("BTC", 200, 48100)], av=4_000_000.0)
    assert WW.tick(st, T + 9 * M, W, api, send) == ["Кит 0x99b8: счёт упал на 27% за сутки — $5,5 млн → $4,0 млн."]
    assert WW.tick(st, T + 10 * M, W, api, send) == []                              # once a day
    assert all("$" not in t or "Кит" in t for t in sent) and len(sent) == 5


def test_an_undelivered_message_is_retried_next_pass():
    api, st = Api(), {}
    WW.tick(st, T, W, api, None)
    api.cs = _cs([])
    assert WW.tick(st, T + M, W, api, lambda t: False) == []
    sent = []
    assert WW.tick(st, T + 2 * M, W, api, lambda t: sent.append(t) or True) == ["Кит 0x99b8: закрыл лонг BTC 250 → 0."]


def test_the_server_thread_hook_throttles_and_keeps_its_state():
    from cnq.api import velocity
    d = tempfile.mkdtemp()
    v = velocity.Velocity(d)
    api, sent = Api(), []
    assert v.tick_wallets(T, api, sent.append, W) == []
    assert v.tick_wallets(T + 60_000, api, sent.append, W) is None                 # every 10 min only
    api.cs = _cs([])
    assert v.tick_wallets(T + M, api, lambda t: sent.append(t) or True, W) == ["Кит 0x99b8: закрыл лонг BTC 250 → 0."]
    st = json.load(open(os.path.join(d, "wallet_watch.json"), encoding="utf-8"))
    assert st["w"][A]["pos"] == {} and len(sent) == 1
