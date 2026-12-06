"""06.12 (owner: «рекурсивное самосовершенствование»): the loop's ledger, multiple-testing guard, promotion and meta step."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_bh_scales_with_the_family_and_needs_all_windows():
    from cnq.agents import research_loop as RL
    rows = [{"id": f"x{i}", "family": "momentum", "t": 0.5, "avg_r": 0.01} for i in range(40)] + [{"id": "good", "family": "momentum", "t": 3.1, "avg_r": 0.2}]
    assert "good" not in RL.bh_pass(rows)                                      # t 3.1 is not enough among 41 tests of the family
    assert "good" in RL.bh_pass(rows[-1:] + rows[:3])                            # but it is among 4
    h = {"id": "good", "t": 3.1, "avg_r": 0.2, "windows": {"12m": {"avg_r": 0.1}, "holdout": {"avg_r": -0.05}}}
    assert RL.verdict(h, {"good"}) == "не прошла"                              # the unseen holdout is negative
    h["windows"]["holdout"]["avg_r"] = 0.05
    assert RL.verdict(h, {"good"}) == "прошла"


def test_promotion_proposal_and_auto_kill():
    from cnq.agents import research_loop as RL
    h = {"avg_r": 0.2}
    st, _ = RL.promotion(h, [1.0, -0.5] * 15 + [0.4])
    assert st == "предложение"
    st, note = RL.promotion(h, [-1.0, -0.8, -1.0, -0.9, -1.1, -1.0, -0.7, -1.0])
    assert st == "снята" and "2σ" in note
    assert RL.promotion(h, [0.5, -0.4, 0.3])[0] == "paper"


def test_meta_thompson_and_report(tmp_path):
    from cnq.agents import research_loop as RL
    rows = [{"id": f"a{i}", "source": "owner", "verdict": "прошла" if i < 6 else "не прошла"} for i in range(10)] + \
           [{"id": f"b{i}", "source": "llm", "verdict": "не прошла"} for i in range(10)]
    m = RL.meta(rows, budget=200, seed=1)
    assert m["budget"]["owner"] > m["budget"]["llm"] and m["by_source"]["owner"]["rate"] == 0.6
    p = tmp_path / "l.jsonl"
    RL.append([{"id": "pm1", "template": "move_follow", "title": "x", "verdict": "не проверено"},
               {"id": "pm1", "verdict": "прошла", "avg_r": 0.15, "state": "paper"}, {"id": "bl1", "kind": "backfill"}], str(p))
    line = RL.report_line(RL.load(str(p)))
    assert line.startswith("петля: 1 гипотез, прошло 1, на бумаге 1, предложено 0") and "ещё 1 пунктов истории" in line


def test_backfill_parses_the_queue():
    from cnq.agents import research_loop as RL
    md = "| 12 | **Просьба Дмитрия: пробой** | сделано | n 434, −0,19R, t −1,95 — не прошло |\n| 13 | Разведка: киты | ждёт | |"
    r = RL.backfill(md)
    assert r[0]["source"] == "owner" and r[0]["n"] == 434 and r[0]["avg_r"] == -0.19 and r[0]["t"] == -1.95 and r[0]["verdict"] == "не прошла"
    assert r[1]["source"] == "scout" and r[1]["verdict"] == "ждёт"


def test_postmortem_moves_and_pre_registered_hypotheses():
    import random
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "research"))
    import postmortem as PM
    t0 = 1_796_400_000_000
    rows = [(t0 + i * 900_000, 100.0, 100.2, 99.8, 100.0, 1.0) for i in range(20)]
    rows += [(t0 + (20 + i) * 900_000, 100 - i, 100 - i, 99 - i, 99 - i, 5.0) for i in range(8)]
    mv = PM.moves(rows, t0, t0 + 30 * 900_000)
    assert mv and mv[0]["dir"] == "down" and mv[0]["pct"] <= -4
    hs = PM.hypotheses(mv[0], "BTC", [], {}, random.Random(1))
    assert 1 <= len(hs) <= 3 and all(h["template"] in PM.RL.TEMPLATES and h["params"]["coin"] == "BTC" for h in hs)


def test_the_same_rule_twice_is_one_test():
    from cnq.agents import research_loop as RL
    a = {"id": "pm1_a", "date": "2026-12-06", "template": "breakdown_follow", "params": {"coin": "ETH", "days": 30, "hold": 24}, "t": 2.35, "avg_r": 0.68, "family": "breakdown"}
    b = dict(a, id="pm1_b")
    up = RL.mark_dups([a, b])
    assert up == [{"id": "pm1_b", "verdict": "дубль", "dup_of": "pm1_a"}]
    b["verdict"] = "дубль"
    assert RL.bh_pass([a, b]) == RL.bh_pass([a])


def _series(n, start=1_700_000_000_000, step=3_600_000, px=100.0):
    import numpy as np
    t = np.array([start + i * step for i in range(n)], dtype=np.int64)
    c = np.full(n, px)
    return t, c


def test_breakdown_and_volume_templates_trade_on_arrays():
    import numpy as np
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "research"))
    import loop_test as LT
    n = 1200
    t, c = _series(n)
    c = c + np.sin(np.arange(n) / 5.0)                 # a calm range 99–101
    c[900:] = c[900:] - np.linspace(0, 15, n - 900)     # then a slide through the 30-day low
    o = np.r_[c[0], c[:-1]]
    h, l = np.maximum(o, c) + 0.2, np.minimum(o, c) - 0.2
    hyp = {"template": "breakdown_follow", "params": {"coin": "ETH", "days": 30, "hold": 24}}
    xs = LT.trades(hyp, (t, o, h, l, c), (t, c))
    assert xs and xs[0][0] > t[900] and xs[0][1] > 0          # the short after the break wins in a slide
    # volume: a 15m spike bar (10× volume, −3 %) → a short at the next full hour
    m = n * 4
    t15 = np.array([t[0] + i * 900_000 for i in range(m)], dtype=np.int64)
    o15 = np.full(m, 100.0); c15 = o15.copy(); v15 = np.ones(m)
    k = 2001
    c15[k] = 97.0; v15[k] = 10.0
    sp = LT.spikes((t15, o15, o15 + 0.1, np.minimum(o15, c15) - 0.1, c15, v15), 4, False)
    assert [s[0] for s in sp] == [int(t15[k])]
    hyp = {"template": "volume_spike", "params": {"coin": "ETH", "mult": 4, "dir": "down", "side": "шорт"}}
    ys = LT.trades(hyp, (t, o, h, l, c), (t, c), (t15, o15, o15 + 0.1, np.minimum(o15, c15) - 0.1, c15, v15))
    assert ys is not None and all(y[0] >= int(t15[k]) + 900_000 for y in ys)


def test_hitlog_keeps_30_days_and_new_keys_only(tmp_path):
    from cnq.api import hitlog as HL
    now = 1_800_000_000_000
    vel = {"hits": [{"t": now - 60_000, "tier": "T2", "dir": "down", "rules": [{"rule": "r5m"}]}]}
    sh = {"shocks": [{"source": "x", "seen_t": now - 120_000, "severity": 3, "direction": "down", "title": "Exchange hack"}]}
    ns = {"quantum": [{"id": "q1", "t": now - 31 * HL.DAY, "cls": "THREAT", "coins": ["BTC"], "title": "old"}]}
    p = str(tmp_path / "h.jsonl")
    assert HL.merge(p, HL.collect(vel, sh, ns, {}, now), now) == 2          # the 31-day-old item is not kept
    assert HL.merge(p, HL.collect(vel, sh, ns, {}, now), now) == 0          # nothing new on the next minute
    d = HL.public(p, now)
    assert d["n"] == 2 and d["hits"][0][1] == "новости" and d["hits"][1][1] == "скорость"
    assert HL.public(p, now + 31 * HL.DAY)["n"] == 0


def test_report_line_names_the_closest_when_nothing_passed(tmp_path):
    from cnq.agents import research_loop as RL
    p = tmp_path / "l.jsonl"
    RL.append([{"id": "a", "template": "breakdown_follow", "title": "пробой ETH", "verdict": "не прошла", "t": 2.35, "avg_r": 0.68,
                "windows": {"holdout": {"avg_r": -0.29}}}], str(p))
    line = RL.report_line(RL.load(str(p)))
    assert "ближе всех — пробой ETH" in line and "−" not in line and "-0.29R" in line


def test_paper_runner_promotes_and_kills(tmp_path, monkeypatch):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "research"))
    import loop_paper as LP
    from cnq.agents import research_loop as RL
    led, web = tmp_path / "l.jsonl", tmp_path / "w.json"
    monkeypatch.setattr(RL, "LEDGER", str(led)); monkeypatch.setattr(RL, "WEB", str(web))
    monkeypatch.chdir(tmp_path); os.makedirs("docs/inbox")
    RL.append([{"id": "good", "template": "move_follow", "title": "хорошая", "verdict": "прошла", "state": "paper", "avg_r": 0.2, "paper_since": 1},
               {"id": "bad", "template": "move_follow", "title": "плохая", "verdict": "прошла", "state": "paper", "avg_r": 0.5, "paper_since": 1}])
    monkeypatch.setattr(LP, "paper_trades", lambda h, cache: [1.0, -0.5] * 15 + [0.4] if h["id"] == "good" else [-1.0, -0.9, -1.1, -1.0, -0.8])
    LP.main()
    cur = RL.latest(RL.load())
    assert cur["good"]["state"] == "предложение" and cur["bad"]["state"] == "снята"
    txt = open(os.listdir("docs/inbox") and "docs/inbox/" + os.listdir("docs/inbox")[0], encoding="utf-8").read()
    assert "Предложение владельцу" in txt and "Снята автоматически" in txt
