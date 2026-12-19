"""19.12 (owner «Да, сделай все улучшения»): paper desks negative 2+ months with n ≥ 20 are paused — the risk gate blocks their new
entries, the app-signal accounts take no trade after the pause, the strategies feed shows «Приостановлена» with the reason."""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_the_paused_list_and_the_kept_desks():
    d = json.load(open(os.path.join(ROOT, "config", "paper_pauses.json"), encoding="utf-8"))["desks"]
    assert {"app_as_is", "app_as_last", "app_improved", "app_both", "lsn", "brk", "lab"} <= set(d)
    for keep in ("d1", "d2", "d3", "d4", "app_reverse", "app_reverse_long", "app_smart", "meme_desk", "ivan", "levels_lab"):
        assert keep not in d
    assert all(v.get("reason_ru") and v.get("since") for v in d.values())


def test_gate_blocks_a_paused_desk_and_not_others():
    from cnq.risk import gate
    assert "пауза по решению владельца" in (gate.conveyor_block("lsn", "/nonexistent") or "")
    assert gate.conveyor_block("d1", "/nonexistent") is None


def test_app_account_takes_no_trade_after_the_pause():
    import inspect
    from cnq.agents import app_signals as A
    src = inspect.getsource(A.run_account)
    assert 'paper_pause(f"app_{key}")' in src and 'r["t"] >= pause_t' in src


def test_strategies_feed_marks_paused():
    from cnq.agents import vip_feeds as V
    src = open(V.__file__, encoding="utf-8").read()
    assert "paper_pause(d[\"key\"])" in src and "\"Paused\"" in src
