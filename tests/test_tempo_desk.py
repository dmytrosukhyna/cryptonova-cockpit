"""03.12 (lead decision): the «киты-темп» paper desk (186***7315 only) and its daily journal line."""
import json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T0 = 1_796_300_000_000


def test_tempo_desk_follows_only_its_list_on_paper():
    from cnq.agents import exp_factory as F
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "exp_watch_traders.json"), encoding="utf-8"))
    assert [w["addr"] for w in cfg["tempo"]] == ["okx:7D34F0975D241797"]          # HWAN100 is «НЕТ»: not on the list
    st = {}
    F.step(st, T0, {}, {}, {"BTC": 60000.0})
    F.ensure_specs(st, F.tempo_specs(["okx:X"]), T0, "киты-темп")
    ids = [s["id"] for s in st["specs"] if s["src"] == "tmp"]
    assert len(ids) == 2 and all(s["family"] == "киты-темп" for s in st["specs"] if s["src"] == "tmp")
    pos = {"okx:X": []}
    book, d = F.hl_book(None, ["okx:X"], lambda a: pos[a], T0, {})
    pos["okx:X"] = [{"coin": "ZEC", "side": "LONG", "entry": 800.0}]
    book, d = F.hl_book(book, ["okx:X"], lambda a: pos[a], T0 + 300_000, {"ZEC": 800.0})
    F.step(st, T0 + 300_000, {}, {"tmp": d}, {"ZEC": 800.0, "BTC": 60000.0})
    assert len([p for p in st["open"] if p["spec"] in ids and p["coin"] == "ZEC"]) == 2
    pos["okx:X"] = []
    book, d = F.hl_book(book, ["okx:X"], lambda a: pos[a], T0 + 3_600_000, {"ZEC": 840.0})
    F.step(st, T0 + 3_600_000, {}, {"tmp": d}, {"ZEC": 840.0, "BTC": 60000.0})
    assert len([c for c in st["closed"] if c["spec"] in ids and c["usd"] > 0]) == 2
    line = F.tempo_line(st, T0 + 3_600_000, {"okx:X": "186***7315"})
    assert line.startswith("Киты-темп (бумага): 186***7315 (стоп 16 %)") and "всего 1 сделок" in line and "открыто 0" in line


def test_engine_puts_the_tempo_line_in_the_journal():
    from cnq import engine as E
    with tempfile.TemporaryDirectory() as d:
        old = E.REPO
        E.REPO = d
        try:
            got = E.inbox_append([{"id": "tempo:1", "t": T0, "source": "киты-темп", "level": "обычно", "dest": "journal", "text": "Киты-темп (бумага): x"},
                                  {"id": "a", "t": T0, "source": "s", "text": "y"}])
        finally:
            E.REPO = old
        assert got[0].startswith("docs/journal/") and got[1].startswith("docs/inbox/")
        assert "Киты-темп (бумага): x" in open(os.path.join(d, got[0]), encoding="utf-8").read()


def test_candle_refresh_budget_plan():
    """03.12: the engine's candles step spends a fixed request budget — closed core bars, then lab bars, then stale open core bars"""
    import importlib.util
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location("ci_refresh", os.path.join(root, "scripts", "ci_refresh.py"))
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    now = T0 - T0 % 900_000 + 60_000                          # 1 min into a 15m bar
    cur = now - 60_000
    core = [f"C{i}" for i in range(18)]
    lab = [f"L{i}" for i in range(36)]
    last = {**{c: cur for c in core}, **{c: cur for c in lab}}
    fetched = {c: now - 30_000 for c in core + lab}
    assert R.plan(core, lab, last, fetched, now, 9) == []                          # everything fresh → no request at all
    last["C3"], last["L7"], last["C5"] = cur - 900_000, cur - 900_000, None
    fetched["C9"] = now - 200_000
    got = R.plan(core, lab, last, fetched, now, 9)
    assert got == ["C5", "C3", "L7", "C9"]                                          # backfill, core close, lab close, stale core open bar
    last.update({c: cur - 900_000 for c in core})
    assert len(R.plan(core, lab, last, fetched, now, 9)) == 9                      # the boundary minute: capped at the budget
