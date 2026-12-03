"""03.12 (owner 15:34): the BTC 4h descending triangle (flat ~58k under falling highs 64k → 61k) flagged before the break; the break
feeds the paper desks; alerts once per status."""
import json, os, random, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H4 = 14_400_000
T = 1_795_000_000_000


def tri(extra=()):
    random.seed(7)
    pts = [(0, 60000), (8, 64000), (16, 58050), (24, 62500), (32, 57950), (40, 61200), (48, 58000), (54, 60200), (60, 58100), (64, 58300)]
    c = []
    for (a, pa), (b, pb) in zip(pts, pts[1:]):
        c += [pa + (pb - pa) * (i - a) / (b - a) for i in range(a, b)]
    c.append(pts[-1][1])
    rows = []
    for i, x in enumerate(c):
        x2 = x * (1 + random.uniform(-0.002, 0.002))
        rows.append((T + i * H4, x2, x2 * 1.004, x2 * 0.996, x2))
    for k, (o, h, l, cl) in enumerate(extra):
        rows.append((T + (len(c) + k) * H4, o, h, l, cl))
    return rows


def test_descending_triangle_flagged_near_then_broken():
    from cnq.agents import patterns as P
    f = {p["kind"]: p for p in P.detect(tri())}
    d = f["descending_triangle"]
    assert d["status"] == "near" and 57500 < d["level"] < 58200 and d["touches"] >= 3 and len(d["line_pts"]) >= 3
    assert d["target"] < d["level"] - 3000
    b = {p["kind"]: p for p in P.detect(tri([(58300, 58400, 56500, 56800)]))}["descending_triangle"]
    assert b["status"] == "broken_down" and "ПРОБОЙ ВНИЗ" in P.text(b)
    flat = [(T + i * H4, 100.0, 100.5, 99.5, 100.0 + (i % 3) * 0.01) for i in range(80)]
    assert not [p for p in P.detect(flat) if p["kind"] == "descending_triangle"]


def test_server_alerts_once_and_the_break_feeds_the_paper_desks(tmp_path, monkeypatch):
    from cnq.api import news_shock as NA, velocity as VA
    from cnq.agents import news_shock as NS
    ns = NA.NewsShock(str(tmp_path / "ns"), str(tmp_path), llm=False)
    monkeypatch.setattr(ns, "owner_chat", lambda: "1")
    vw = VA.Velocity(str(tmp_path / "vel"), ns)
    sent = []
    snd = lambda txt, chat=None: sent.append(txt) or True
    r = vw.tick_patterns(now=T, bars={("BTC", "4h"): tri()}, send=snd)
    assert any(p["kind"] == "descending_triangle" for p in r["flags"]) and "нисходящий треугольник" in sent[0]
    vw.tick_patterns(now=T + 3_600_000, bars={("BTC", "4h"): tri()}, send=snd)
    assert len(sent) == 1                                                                      # the same status: no new alert
    vw.tick_patterns(now=T + 7_200_000, bars={("BTC", "4h"): tri([(58300, 58400, 56500, 56800)])}, send=snd)
    assert len(sent) == 2 and "ПРОБОЙ ВНИЗ" in sent[1]
    st = json.load(open(tmp_path / "ns" / "state.json"))
    assert NS.active(st, T + 7_300_000, 6.0, "bear", True)["source"] == "patterns"
    assert NS.news_score(st, T + 7_300_000) == -1.0


def test_the_0312_shape_is_flagged_before_the_break():
    """the 58k triangle: highs 64k → 62.2k → (61.0k, a minor counter-pivot) → 61.5k → 60.7k over a ~58k floor — flagged while forming"""
    from cnq.agents import patterns as P
    random.seed(2)
    pts = [(0, 61000), (6, 64000), (14, 58200), (22, 62200), (30, 57900), (36, 60990), (40, 58600), (46, 61490), (52, 58150), (58, 60730),
           (64, 58300), (68, 58500)]
    c = []
    for (a, pa), (b, pb) in zip(pts, pts[1:]):
        c += [pa + (pb - pa) * (i - a) / (b - a) for i in range(a, b)]
    c.append(pts[-1][1])
    rows = []
    for i, x in enumerate(c):
        x2 = x * (1 + random.uniform(-0.002, 0.002))
        rows.append((T + i * H4, x2, x2 * 1.006, x2 * 0.994, x2))
    seen = [p["status"] for k in range(56, len(rows) + 1) for p in P.detect(rows[:k]) if p["kind"] == "descending_triangle"]
    assert "forming" in seen and "near" in seen
