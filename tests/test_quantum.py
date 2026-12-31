"""04.12 (owner 17:42): «квантовая тема» — the basket from OKX's list, the GOOD / THREAT classes, the paper desk (paper only)."""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H = 3_600_000
NOW = 1_796_400_000_000 // (4 * H) * (4 * H)


def test_basket_only_listed_coins():
    from cnq.agents import quantum as QT
    assert QT.basket(["ZEC", "STRK", "ALGO", "QRL", "BTC"]) == ["ZEC", "STRK", "ALGO", "QRL"]
    assert QT.basket(["ZEC"]) == ["ZEC", "STRK", "ALGO"]                       # the core stays; QRL only when OKX lists it


def test_classes_en_ru():
    from cnq.agents import quantum as QT
    b = ["ZEC", "STRK", "ALGO", "QRL"]
    assert QT.classify("Algorand completes post-quantum Falcon upgrade", "", b) == {"cls": "GOOD", "coins": ["ALGO"]}
    assert QT.classify("Researchers warn quantum computer could break Bitcoin ECDSA by 2030", "", b)["cls"] == "THREAT"
    assert QT.classify("Starknet: квантово-устойчивые подписи внедрены в сеть", "", b) == {"cls": "GOOD", "coins": ["STRK"]}
    assert QT.classify("Квантовый компьютер угрожает биткоину", "", b)["cls"] == "THREAT"
    assert QT.classify("Bitcoin ETF inflows rise", "", b) is None


def test_paper_desk_good_breakout_long_and_threat_pair():
    from cnq.agents import quantum as QT
    t_ev = NOW - 12 * H
    rows = [(t_ev - (40 - i) * H, 10.0, 10.05, 9.95, 10.0) for i in range(40)]
    for j in range(8):
        t = t_ev + j * H
        rows.append((t, 10.0, 10.05 if j < 4 else 10.6, 9.95, 10.0 if j < 4 else 10.5))
    st, box = {}, []
    news = [{"id": "g1", "t": t_ev, "cls": "GOOD", "coins": ["ALGO"]}, {"id": "t1", "t": NOW, "cls": "THREAT", "coins": []}]
    px = {"ALGO": 10.5, "ZEC": 500.0, "STRK": 0.12, "BTC": 50000.0}
    out = QT.step(st, NOW, news, px, lambda c: rows, box.append, ["ZEC", "STRK", "ALGO"])
    assert any(x.get("coin") == "ALGO" for x in out["opened"]) and any("basket" in x for x in out["opened"])
    assert any("лонг ALGO" in x and "Только бумага" in x for x in box) and any("пара лонг корзина" in x for x in box)
    px2 = {"ALGO": 10.4, "ZEC": 550.0, "STRK": 0.13, "BTC": 48000.0}
    out = QT.step(st, NOW + 73 * H, news, px2, lambda c: rows, box.append, ["ZEC", "STRK", "ALGO"])
    kinds = {x["kind"] for x in st["closed"]}
    assert "pair" in kinds and "long" in kinds and any("пара корзина / шорт BTC закрыта" in x for x in box)


def test_news_monitor_writes_kvant_news(tmp_path, monkeypatch):
    from cnq.agents import quantum as QT
    monkeypatch.setattr(QT, "basket", lambda listed=None: ["ZEC", "STRK", "ALGO"])
    q = QT.classify("Zcash announces quantum-resistant upgrade", "", QT.basket())
    assert q == {"cls": "GOOD", "coins": ["ZEC"]} and "ХОРОШО" in QT.text_ru({"title": "x", "source": "s"}, q)


def test_volume_spike_long_short_and_paper_exit():
    from cnq.agents import quantum as QT
    t0 = NOW - 200 * 900_000
    base = [(t0 + i * 900_000, 10.0, 10.02, 9.98, 10.0, 1000.0) for i in range(120)]
    up = base + [(t0 + 120 * 900_000, 10.0, 10.31, 9.99, 10.3, 5000.0)]                    # ×5, +3 %, close at the top
    s = QT.spike(up, 4.0)
    assert s and s["side"] == "LONG" and s["x"] == 5.0
    assert QT.spike(up, 6.0) is None                                                         # the 6× threshold: not a spike
    dn = base + [(t0 + 120 * 900_000, 10.0, 10.01, 9.69, 9.7, 5000.0)]
    assert QT.spike(dn, 4.0)["side"] == "SHORT"
    mid = base + [(t0 + 120 * 900_000, 10.0, 10.31, 9.99, 10.1, 5000.0)]                     # close not in the upper third
    assert QT.spike(mid, 4.0) is None
    st, box = {}, []
    QT.vol_step(st, NOW, lambda c: up, box.append, ["ZEC"])
    assert "Квант-объём: ZEC — всплеск объёма ×5" in box[0] and st["vol"]["open"]
    later = up + [(t0 + (121 + i) * 900_000, 10.3, 10.32 + 0.02 * i, 10.28, 10.3 + 0.02 * i, 1000.0) for i in range(100)]
    out = QT.vol_step(st, NOW + 30 * H, lambda c: later, box.append, ["ZEC"])
    assert out["closed"] and out["closed"][0]["why"] in ("24 ч", "стоп") and "закрыт" in box[-1]


def test_protection_stories_are_good_breaks_are_threats():
    from cnq.agents import quantum as QT
    b = ["ZEC", "STRK", "ALGO", "IOTA"]
    assert QT.classify("Aptos Labs unveils USDC vault to prepare stablecoin holders for quantum computers", "", b)["cls"] == "GOOD"
    assert QT.classify("Offchain: Post-Quantum Cryptography for Arbitrum", "", b)["cls"] == "GOOD"
    assert QT.classify("Google claims quantum computer cracked RSA-2048", "", b)["cls"] == "THREAT"
    assert QT.classify("Квантовый компьютер угрожает биткоину", "", b)["cls"] == "THREAT"


def test_seen_cap_keeps_recent_ids_no_duplicate_pairs():
    """16.12: with > 500 seen ids the cap must drop the OLDEST ids — a recent THREAT must not reopen a pair every pass"""
    from cnq.agents import quantum as QT
    b = ["ZEC", "STRK", "ALGO"]
    px = {"ZEC": 30.0, "STRK": 0.1, "ALGO": 0.2, "BTC": 44000.0}
    st = {"seen": [f"old{i}" for i in range(600)]}
    news = [{"id": "thr1", "t": NOW, "cls": "THREAT", "coins": [], "title": "quantum threat"}]
    msgs = []
    for k in range(20):
        st = json.loads(json.dumps(st))
        QT.step(st, NOW + k * 15 * 60_000, news, px, lambda c: [], msgs.append, b)
    assert len(st["pairs"]) == 1
    assert sum("УГРОЗА" in m for m in msgs) == 1
    assert st["seen"][-1] == "thr1" and len(st["seen"]) == 500


def test_neutral_quantum_mention_is_not_threat():
    from cnq.agents import quantum as QT
    b = ["ZEC", "STRK", "ALGO", "QRL"]
    assert QT.classify("BLOOMBERG LAW: Bitcoin Tops $51,000 Amid Signs of Consensus on Quantum Security", "", b) is None
    assert QT.classify("Quantum of solace? Bitcoin's year end rally bursts through $50,000 on cryptography hopes", "", b) is None
    assert QT.classify("Researchers warn quantum computer could break Bitcoin ECDSA by 2030", "", b)["cls"] == "THREAT"
