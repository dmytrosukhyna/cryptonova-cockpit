"""03.12 (owner 15:37 / 15:38): the TA catalog (Wyckoff first) and the lab's Wyckoff spring / UTAD definitions."""
import json, os, sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "research"))


def test_catalog_wyckoff_first_and_testable():
    cat = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "ta_catalog.json"), encoding="utf-8"))
    ms = cat["methods"]
    assert ms[0]["family"] == "wyckoff" and {m["id"] for m in ms} >= {"wy_spring", "wy_utad", "wy_sos_lps", "wy_sow_lpsy", "wy_effort", "smc_bos", "pat_desc_tri"}
    assert all(m["definition"] and m["source"] and m["status"] in cat["statuses"] for m in ms)


def test_spring_and_utad_in_a_trading_range():
    try:
        import pandas  # noqa: F401 — the lab runs on the research runner (numpy + pandas); the CI test image has no pandas
    except ImportError:
        return
    import ta_lab as L
    n = 160
    rng = np.random.default_rng(1)
    c = 100 + np.sin(np.arange(n) / 3) * 3 + rng.normal(0, 0.2, n)          # a 94–106 range
    o = np.r_[c[0], c[:-1]]
    h, l = np.maximum(o, c) + 0.3, np.minimum(o, c) - 0.3
    l[140], c[140], o[140], h[140] = 92.0, 97.5, 97.0, 98.0                   # a spring: below the range, a close back inside
    b = L.prep({"t": np.arange(n) * 14_400_000, "o": o, "h": h, "l": l, "c": c, "v": np.ones(n)})
    sp = L.wyckoff(b, "spring")
    assert any(i == 140 and s == 1 for i, s, _, _ in sp)
    c2, o2, h2, l2 = c.copy(), o.copy(), h.copy(), l.copy()
    c2[140], o2[140], h2[140], l2[140] = 102.0, 103.0, 108.5, 101.5             # an UTAD: above the range, a close back inside
    ut = L.wyckoff(L.prep({"t": np.arange(n) * 14_400_000, "o": o2, "h": h2, "l": l2, "c": c2, "v": np.ones(n)}), "utad")
    assert any(i == 140 and s == -1 for i, s, _, _ in ut)
    r = L.simulate(b, sp, False)
    assert set(r) == {"2R", "24b", "edge"}


def test_overfit_pbo_and_dsr():
    """17.12 (backlog 372 + 391): noise variants → PBO near 0.5 and a low DSR; one real edge among them → PBO low, DSR high"""
    try:
        import pandas  # noqa: F401
    except ImportError:
        return
    import ta_lab as L
    rng = np.random.default_rng(3)
    M = rng.normal(0, 1, (40, 96))
    a = L.pbo_cscv(M, S=8)
    assert 0.25 <= a["pbo"] <= 0.75
    sr = L._sharpe(M)
    assert L.dsr(M[int(np.argmax(sr))], sr)["dsr"] < 0.9
    M[0] += 0.8
    b = L.pbo_cscv(M, S=8)
    assert b["pbo"] < 0.1
    sr = L._sharpe(M)
    assert L.dsr(M[0], sr)["dsr"] > 0.95
    W = L.DAY * 7
    tr = {("m", "v", "1h", "2R"): [(i * W, 1.0 if i % 2 else -0.5) for i in range(30)], ("m", "w", "1h", "2R"): [(0, 1.0)]}
    keys, X = L.weekly_matrix(tr, 0, 29 * W)
    assert keys == [("m", "v", "1h", "2R")] and X.shape == (1, 30) and X[0, 1] == 1.0
