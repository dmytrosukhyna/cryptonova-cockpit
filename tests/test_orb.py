"""06.12 (owner): the NY-open 5-minute opening-range breakout — the day rules on synthetic candles, DST-aware sessions."""
import datetime as dt, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "research"))


def _bars(seq, t0=0):
    return [(t0 + i * 300_000, *b) for i, b in enumerate(seq)]


def test_long_retest_hits_2r_and_close_variant_skips_the_breakout_candle():
    import orb_study as O
    # opening candle H 101 L 99; breakout close 101.5; retest touches 101; then up to 105 (2R = 101 + 2×2 = 105)
    seq = [(100, 101, 99, 100.5), (100.5, 101.6, 100.4, 101.5), (101.5, 101.6, 100.9, 101.2), (101.2, 103, 101.1, 102.9), (102.9, 105.2, 102.8, 105)]
    seq += [(105, 105, 104, 104.5)] * 70
    r = O.day_trade(_bars(seq), "a")
    assert r[0] == 2.0 and r[2] == 1 and abs(r[1] - 2 * 0.0007 * 101 / 2) < 1e-9
    assert O.day_trade(_bars(seq), "b")[0] == 2.0                     # stop at 100: risk 1 → target 103 reached
    c = O.day_trade(_bars(seq), "c")                                   # entry 101.5, stop 99, target 106.5 → session close 104.5
    assert abs(c[0] - (104.5 - 101.5) / 2.5) < 1e-9


def test_short_stop_and_no_breakout():
    import orb_study as O
    seq = [(100, 101, 99, 100), (99.5, 99.6, 98.5, 98.8), (98.8, 99.2, 98.7, 99.0), (99, 101.2, 98.9, 101)] + [(101, 101, 100, 100.5)] * 70
    assert O.day_trade(_bars(seq), "a")[0] == -1.0
    flat = [(100, 101, 99, 100)] + [(100, 100.5, 99.5, 100)] * 75
    assert O.day_trade(_bars(flat), "a") is None


def test_sessions_follow_new_york_time_across_dst_and_the_grid_is_26():
    import orb_study as O
    o, e = O.session_window("ny", dt.date(2026, 7, 6))
    assert dt.datetime.fromtimestamp(o / 1000, dt.timezone.utc).strftime("%H:%M") == "13:30"
    o, e = O.session_window("ny", dt.date(2026, 1, 5))
    assert dt.datetime.fromtimestamp(o / 1000, dt.timezone.utc).strftime("%H:%M") == "14:30" and (e - o) == 390 * 60_000
    assert len(O.GRID) == 26 and len({O.cfg_id(*c) for c in O.GRID}) == 26 and all("{" not in O.cfg_title(*c) for c in O.GRID)


def test_fifteen_minute_range_confirms_on_15m_closes_and_filter_blocks_the_other_side():
    import orb_study as O
    seq = [(100, 101, 99, 100)] * 3 + [(100, 101.2, 100, 101.1), (101.1, 101.2, 100.8, 100.9), (100.9, 101.0, 100.7, 100.8)]   # 15m close 100.8 < H: no breakout yet
    seq += [(100.8, 101.6, 100.8, 101.5)] * 3 + [(101.5, 101.5, 100.9, 101.2)] + [(101.2, 106, 101.1, 105.5)] * 70
    r = O.day_trade(_bars(seq), "a", 15)
    assert r and r[2] == 1 and r[0] == 2.0
    assert O.day_trade(_bars(seq), "a", 15, allow=-1) is None
