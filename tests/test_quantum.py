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
