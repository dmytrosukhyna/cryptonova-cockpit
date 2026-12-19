"""19.12: one instant owner alert per real close — bots, TP / SL, liquidation, the owner's own manual positions — and per spot stop fill."""
import json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cnq.execution import close_alerts as CA  # noqa: E402

NOW = 1_797_700_000_000


class Ctx:
    def __init__(self):
        self.hist, self.orders = [], {}

    def get(self, path, params=None, signed=True):
        if path == "/api/v5/account/positions-history":
            return list(self.hist)
        if path == "/api/v5/trade/orders-history":
            return self.orders.get(params["instId"], [])
        return []


def row(pid, inst, t, pnl, direction="short", typ="2", px=40000):
    return {"posId": pid, "instId": inst, "uTime": str(t), "realizedPnl": str(pnl), "direction": direction, "type": typ, "closeAvgPx": str(px)}


def test_every_close_alerts_once_with_reason_and_result():
    tmp = tempfile.mkdtemp()
    env = {"CNQ_DATA_DIR": tmp}
    lp = os.path.join(tmp, "okx_autopilot.jsonl")
    open(lp, "w").write(json.dumps({"ev": "spot_stop_fired", "ccy": "OLD", "t": 1}) + "\n")
    c = Ctx()
    c.hist = [row("old", "BTC-USDT-SWAP", NOW - 9_000_000, 5)]
    assert CA.step(c, NOW, env, lp)["new"] == 0                                   # the first pass only learns
    c.hist += [row("p1", "BTC-USDT-SWAP", NOW + 1000, -12.5), row("p2", "ETH-USDT-SWAP", NOW + 2000, 7.25, "long"),
               row("p3", "SOL-USDT-SWAP", NOW + 3000, -50, "long", typ="3"), row("p4", "DOGE-USDT-SWAP", NOW + 4000, 0.31, "long")]
    c.orders = {"BTC-USDT-SWAP": [{"state": "filled", "accFillSz": "1", "fillTime": str(NOW + 1000), "clOrdId": "", "source": ""}],   # the owner, by hand
                "ETH-USDT-SWAP": [{"state": "filled", "accFillSz": "1", "fillTime": str(NOW + 2000), "algoId": "123", "clOrdId": ""}],
                "DOGE-USDT-SWAP": [{"state": "filled", "accFillSz": "5", "fillTime": str(NOW + 4000), "clOrdId": "cnqdt17977000001"}]}
    with open(lp, "a") as f:
        f.write(json.dumps({"ev": "spot_stop_fired", "ccy": "HYPE", "px": 25.1, "t": NOW + 5}) + "\n")
    r = CA.step(c, NOW + 60_000, env, lp)
    assert r["new"] == 5
    txt = [a["text"] for a in CA.load(env)["alerts"]]
    assert any("BTC шорт: вручную" in t and "−$12.50" in t for t in txt)
    assert any("ETH лонг: TP" in t and "+$7.25" in t for t in txt)
    assert any("SOL лонг: ликвидация" in t for t in txt)
    assert any("DOGE лонг: DCA тейк" in t for t in txt)
    assert any("Спот: сработал биржевой стоп HYPE по 25.1" in t for t in txt) and not any("OLD" in t for t in txt)
    assert CA.step(c, NOW + 120_000, env, lp)["new"] == 0                         # deduped by position id + close time


def test_relay_lists_the_close_alerts_file():
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cnq", "api", "velocity.py"), encoding="utf-8").read()
    assert "close_alerts.json" in src
