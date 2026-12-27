"""24.12 (owner: «отображать не с цифрами результаты на собственном портфеле, а только в процентах… и на споте, и на фьючах»,
«с 01.01.27, чтобы по-честному было»): web/public_real.json is percent-only from a new public start (01.01.2027 00:00 Kyiv), every
$ field the app reads is notional (a $10 000 base), the real dollars go only to the encrypted owner file. Made-up numbers only;
OKX and GitHub are never called."""
import base64
import json
import os
import re
import sqlite3
import tempfile

from cnq.agents import app_home
from cnq.execution import ivan_watch
from cnq.execution import public_real as PR
from test_public_home import T0, _cases

H = 3_600_000
S = PR.PUBLIC_START


def _full(t, eq, pnl, fut, curve, fut_curve, flows=(), closed=(), closed_n=10, fut_realized=40.0):
    """a full (owner) doc in the writer's shape — real dollars"""
    d = {k: None for k in PR.KEYS}
    d.update({"exchange": "OKX", "since": T0, "start_usd": 10276.07, "equity_usd": eq, "pnl_usd": pnl, "pnl_pct": -13.0, "today_usd": 80.4,
              "today_pct": 1.5, "spot": [{"sym": "BTC", "share": 25.0, "usd": round(eq * 0.25, 2), "copy": None, "copy_reason": None, "copy_pct": None}],
              "usdt_pct": 75.0, "usdt_usd": round(eq * 0.75, 2),
              "alloc": {k: (round(eq * 0.1, 2) if k.endswith("_usd") else 10.0) for k in PR.sub.ALLOC_KEYS},
              "futures": [{"inst": "BTC-USDT-SWAP", "side": "short", "entry": 47803.4, "stop": None, "target": None, "upnl_pct": -0.8,
                           "upnl_usd": -1.6, "copy": True, "copy_reason": None, "mark": 48191.6, "lev": 5.0, "opened": t - H, "sig": None}],
              "closed_n": closed_n, "curve": curve, "asof": t, "stale": False, "copiers": 0, "copy_url": None,
              "spot_pnl_usd": None if fut is None else round(pnl - fut, 2), "fut_pnl_usd": fut, "closed": list(closed), "fut_curve": fut_curve,
              "actions": [{"t": t - H, "kind": "spot_buy", "sym": "BTC", "side": None, "usd": 240.0, "px": 48000.0, "sig": None}],
              "flows": {"in_usd": sum(u for _t, u in flows if u > 0), "out_usd": 0.0, "net_usd": sum(u for _t, u in flows), "n": len(flows),
                        "last_t": flows[-1][0] if flows else None, "events": [list(e) for e in flows], "by": {}, "checked_t": t},
              "copy_skips": [], "spot_stops": [], "spot_orders": None, "label_ru": "Реальный счёт CRYPTO NOVA AI · с 21.11.2026",
              "start_label_ru": "стартовый капитал ≈ $10 000", "fut_realized_usd": fut_realized, "stopped_ru": None})
    return PR.clean(d)


def _money_strings(*vals):
    return {f"{v:.2f}".rstrip("0").rstrip(".") for v in vals}


def test_before_the_start_the_public_file_counts_from_the_account_start_in_notional_1226():
    # 26.12 (owner: the app showed nothing — a null public doc): before 01.01 the public doc counts in % from the account's own start
    t = S - 2 * H
    full = _full(t, 5549.27, -1186.5, -355.94, [[T0, 0.0], [t, -1186.5]], [[T0, 0.0], [t, -355.94]])
    st = {}
    assert PR.update_base(full, st, t, S) is None and "pub_base" not in st
    pub = PR.clean_public(PR.public_view(full, None, S))
    assert pub["pending"] is False and pub["since"] == T0 and pub["start_usd"] == 10000.0
    assert pub["pct"]["total"] == round(-1186.5 / 10276.07 * 100, 2) and pub["equity_usd"] == round(10000 * (1 - 1186.5 / 10276.07), 2)
    assert pub["curve_pct"] and pub["curve"]
    text = json.dumps(pub)
    for real in _money_strings(5549.27, 1387.32, 4161.95, 1186.5, 355.94, 10276.07, 80.4):
        assert real not in text, real
    # no start in the doc at all → still pending, no numbers
    bare = {**full, "start_usd": None}
    pub2 = PR.clean_public(PR.public_view(bare, None, S))
    assert pub2["pending"] is True and pub2["pct"]["total"] is None and pub2["equity_usd"] is None


def test_the_base_is_recorded_once_and_the_result_is_percent_with_a_deposit_left_out():
    t0, t1, tf = S + 7 * 60_000, S + 10 * H, S + 5 * H
    st = {}
    full0 = _full(t0, 5000.0, -1000.0, 50.0, [[T0, 0.0], [t0, -1000.0]], [[T0, 0.0], [t0, 50.0]], closed_n=10, fut_realized=40.0)
    b = PR.update_base(full0, st, t0, S)
    assert b == st["pub_base"] and b["t"] == t0 and b["eq"] == 5000.0 and b["res"] == -1000.0 and b["fut"] == 50.0 and b["closed_n"] == 10
    pub0 = PR.public_view(full0, b, S)
    assert pub0["pending"] is False and pub0["since"] == t0 and pub0["pct"]["total"] == 0.0 and pub0["equity_usd"] == 10000.0
    assert pub0["label_ru"] == "Публичный портфель CRYPTO NOVA AI · с 01.01.2027"
    # 10 h later: a $1 000 deposit at t0 + 5 h (not a result), +$100 earned, of it futures +$30
    closed = [{"inst": "APT-USDT-SWAP", "side": "long", "open_px": 1.0, "close_px": 1.01, "move_pct": 1.0, "pnl_usd": 2.0, "lev": 5.0,
               "opened": t0 - 2 * H, "closed": t0 - H, "partial": False},              # before the base: not public
              {"inst": "OP-USDT-SWAP", "side": "long", "open_px": 1.0, "close_px": 1.01, "move_pct": 1.0, "pnl_usd": 6.1, "lev": 5.0,
               "opened": t0 + H, "closed": t0 + 2 * H, "partial": False}]
    full1 = _full(t1, 6100.0, -900.0, 80.0, [[T0, 0.0], [t0, -1000.0], [t1, -900.0]], [[T0, 0.0], [t0, 50.0], [t1, 80.0]],
                  flows=[(tf, 1000.0)], closed=closed, closed_n=13, fut_realized=60.0)
    assert PR.update_base(full1, st, t1, S)["t"] == t0                               # never moved
    pub = PR.clean_public(PR.public_view(full1, st["pub_base"], S))
    cap = 5000.0 + 1000.0 * (t1 - tf) / (t1 - t0)                                     # Modified Dietz: 5 500
    P, Pf = 100.0 / cap, 30.0 / cap
    assert pub["pct"]["total"] == round(P * 100, 2) == 1.82 and pub["pct"]["futures"] == round(Pf * 100, 2)
    assert abs(pub["pct"]["spot"] - (P - Pf) * 100) <= 0.011 and round(pub["pct"]["spot"] + pub["pct"]["futures"], 2) == pub["pct"]["total"]
    assert pub["equity_usd"] == round(10000 * (1 + P), 2) and pub["pnl_usd"] == round(10000 * P, 2) and pub["start_usd"] == 10000.0
    assert pub["fut_pnl_usd"] == round(10000 * Pf, 2) and pub["spot_pnl_usd"] == round(10000 * (P - Pf), 2)
    assert pub["fut_realized_usd"] == round(10000 * 20.0 / cap, 2)
    assert pub["curve_pct"][0] == [t0, 0.0] and pub["curve_pct"][-1] == [t1, round(P * 100, 2)] and pub["curve"][-1] == [t1, round(10000 * P, 2)]
    assert pub["fut_curve"][-1] == [t1, round(10000 * Pf, 2)]
    assert pub["closed_n"] == 3 and [c["inst"] for c in pub["closed"]] == ["OP-USDT-SWAP"]       # counted from the public start
    assert pub["flows"]["n"] == 1 and pub["flows"]["events"] == [] and pub["flows"]["net_usd"] == 0.0   # the deposit: not a result, no $
    k = pub["equity_usd"] / 6100.0
    assert pub["spot"][0]["usd"] == round(1525.0 * k, 2) and pub["closed"][0]["pnl_usd"] == round(6.1 * k, 2)
    text = json.dumps(pub)
    for real in _money_strings(6100.0, 5000.0, 1525.0, 4575.0, 900.0, 1000.0, 6.1, 240.0, 10276.07):
        assert not re.search(r"(?<![\d.])" + re.escape(real) + r"(?![\d])", text), real
    assert "≈ $" not in text and pub["start_label_ru"] is None


def test_publish_sends_the_percent_file_and_the_real_dollars_only_encrypted():
    t0 = S + 60_000
    full = _full(t0, 5549.27, -1186.5, -355.94, [[T0, 0.0], [t0, -1186.5]], [[T0, 0.0], [t0, -355.94]])
    st = {}
    PR.update_base(full, st, t0, S)
    puts = {}

    def http(method, url, headers, data):
        if method == "GET":
            return 404, None
        puts[url.rsplit("/contents/", 1)[1]] = json.loads(base64.b64decode(json.loads(data)["content"]))
        return 201, {}
    env = {"MYSPOT_PASS": "a long owner pass phrase"}
    assert PR.publish(full, "tok", "o/r", http=http, base=st["pub_base"], env=env, start=S)
    pub, blob = puts["web/public_real.json"], puts["web/public_real.owner.enc.json"]
    assert pub["notional_base"] == 10000.0 and pub["equity_usd"] == 10000.0 and "5549.27" not in json.dumps(pub)
    assert set(blob) <= ivan_watch.BLOB_KEYS and "5549" not in json.dumps(blob)
    own = ivan_watch.decrypt(blob, env["MYSPOT_PASS"])
    assert own["equity_usd"] == 5549.27 and own["pnl_usd"] == -1186.5 and own["pub_base"]["eq"] == 5549.27
    # the owner's tools read the real dollars back (load_full), the public readers get the percent file
    d = tempfile.mkdtemp()
    json.dump(pub, open(os.path.join(d, "public_real.json"), "w"))
    json.dump(blob, open(os.path.join(d, "public_real.owner.enc.json"), "w"))
    no_state = {"OKX_PUBLIC_STATE": os.path.join(d, "none.json")}
    assert PR.load_full(d, {**env, **no_state})["equity_usd"] == 5549.27
    assert PR.load_full(d, no_state)["notional_base"] == 10000.0                      # no passphrase → the public file
    puts.clear()
    assert PR.publish(full, "tok", "o/r", http=http, base=st["pub_base"], env={}, start=S)
    assert list(puts) == ["web/public_real.json"]                                    # no passphrase → no owner file, never plain


def _app_dir(pub):
    d = tempfile.mkdtemp()
    c = _cases()[0]
    for name, obj in (("paper.json", {**c["paper"], "profile_list": [{"key": "bal", "risk": 0.01, "max_open": 4}]}),
                      ("portfolio.json", {"portfolios": {"ideas": c["ideas"]}}), ("public_real.json", pub)):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            json.dump(obj, f)
    return d


def test_app_home_and_the_voice_report_speak_in_percent_only():
    t0, t1 = S + 60_000, S + 30 * H
    full0 = _full(t0, 5000.0, -1000.0, 50.0, [[T0, 0.0], [t0, -1000.0]], [[T0, 0.0], [t0, 50.0]])
    st = {}
    b = PR.update_base(full0, st, t0, S)
    full1 = _full(t1, 5110.0, -890.0, 80.0, [[T0, 0.0], [t0, -1000.0], [t1 - H, -900.0], [t1, -890.0]],
                  [[T0, 0.0], [t0, 50.0], [t1 - H, 75.0], [t1, 80.0]])
    pub = PR.public_view(full1, b, S)
    doc = app_home.run(sqlite3.connect(":memory:"), _app_dir(pub), now=t1 + 60_000)
    pp = doc["public_portfolio"]
    assert pp["pct"] == pub["pct"] and pp["pct"]["total"] == 2.2 and pp["notional_base"] == 10000.0
    assert pp["spot"]["pct"] == pub["pct"]["spot"] and pp["futures"]["pct"] == pub["pct"]["futures"]    # contributions: they add up
    assert re.findall(r"\$\s?[\d\u00a0 ]+\d", pp["note"]) == ["$10\u00a0000"] and "условные" in pp["note"] and "процент" in pp["note"] and pp["flows_note"] is None and pp["moved"] is None
    assert "$" not in pp["spot"]["base_note"] and doc["public_pending"] is None
    text = doc["report"]["text"]
    acct = text.split("Биткоин")[0]                                 # the account's sentences (a coin price may be in $ — it is not the account)
    assert "Публичный портфель CRYPTO\u00a0NOVA\u00a0AI с 1 января: плюс 2,2 процента" in acct and "доллар" not in acct and "$" not in text
    assert "у каждой стоп на бирже" not in text and "общий стоп" in text
    for real in ("5\u00a0110", "5110", "890", "1\u00a0000"):
        assert real not in acct, real
    # before the start: no numbers, the pending line
    pend = PR.public_view({**full0, "start_usd": None}, None, S)   # 26.12: no account start at all → still pending
    doc = app_home.run(sqlite3.connect(":memory:"), _app_dir({**pend, "asof": S - H}), now=S - H)
    assert doc["public_portfolio"] is None and doc["public_pending"]["label"] == "Новый публичный отсчёт — с 1 января 2027"
    assert "Новый публичный отсчёт" in doc["report"]["text"] and "доллар" not in doc["report"]["text"].split("Биткоин")[0]
    assert "real" not in (doc.get("public") or {})


# ── 25.12 (owner, «Cryptonova News»): «Стратегия CRYPTO NOVA AI: за сутки … · с понедельника …», Sunday «Итоги недели (пн–вс)» ──
MON = 1_798_408_800_000            # Monday 28.12.2026 00:00 Kyiv


def test_strategy_pct_day_and_since_monday_on_the_time_weighted_budget():
    assert PR._monday_kyiv(MON + 3 * 86_400_000 + 5 * H) == MON and PR._monday_kyiv(MON - 1) == MON - 7 * 86_400_000
    now = MON + 4 * 86_400_000                                       # Friday 00:00
    closed = [{"closed": MON - H, "pnl": 50.0},                      # last week: not counted
              {"closed": MON + H, "pnl": 2.0}, {"closed": MON + 2 * 86_400_000, "pnl": 3.0},
              {"closed": now - 2 * H, "pnl": 1.5}, {"closed": now - H, "pnl": -0.5}, {"closed": now - H, "pnl": 9.0, "pending": True}]
    hist = [[MON - 10 * 86_400_000, 100.0], [MON + 2 * 86_400_000, 500.0]]      # $100 until Wednesday, then $500
    s = PR.strategy_pct(closed, hist, now)
    twb = (100.0 * 2 + 500.0 * 2) / 4                                 # 300
    assert s["week_from"] == MON and s["week_n"] == 4 and s["week_wins"] == 3 and s["week_losses"] == 1
    assert s["week_pct"] == round(6.0 / twb * 100, 2) and s["day_pct"] == round(1.0 / 500.0 * 100, 2) and s["day_n"] == 2
    assert PR.strategy_pct([], [[MON, 500.0]], now)["day_pct"] == 0.0
    st = {}
    doc = PR.clean({**_full(now, 5000.0, -1.0, 1.0, [[T0, 0.0]], [[T0, 0.0]]), "strategy": {**s, "junk": "x"}})
    assert list(doc["strategy"]) == list(PR.STRAT_KEYS) and PR.public_view(doc, None, S)["strategy"] == doc["strategy"]
    assert "pub_base" not in st


def _chan(strategy, pending=True, pct=None, since=None):
    import sqlite3 as _s
    import test_channel as TC
    from cnq.agents import channel
    d = os.path.join(tempfile.mkdtemp(), "web")                    # its own config/ next to it (channel_once.json)
    os.makedirs(d)
    TC._web(d)
    pr = {"pending": pending, "since": since or S, "strategy": strategy, "pct": pct or {}, "notional_base": 10000.0, "stale": False,
          "futures": [], "closed": []}
    json.dump(pr, open(os.path.join(d, "public_real.json"), "w", encoding="utf-8"))
    return channel, channel.Channel(_s.connect(":memory:"), d)


def test_the_strategy_line_and_the_sunday_week_post_say_percent_only_no_mechanics():
    from cnq.agents import channel as _C; _C.Channel.DAY_RESULT = False
    import time as _t
    from cnq.agents import channel as C
    now_ms = int(_t.time() * 1000)
    sg = {"asof": now_ms, "day_pct": 0.0, "day_n": 0, "week_from": now_ms - 6 * 86_400_000, "week_pct": 4.24, "week_n": 31,
          "week_wins": 30, "week_losses": 1}
    channel, ch = _chan(sg)
    assert ch.strategy_line(ch.ctx()) == "<b>CRYPTO NOVA AI Futures</b>\n— за сутки: сделок не было · 0,0%\n— с понедельника: 31 сделка: в плюс 30, в минус 1 · +4,2% к бюджету стратегии"
    sun = channel.kyiv_now(now_ms)
    wk = ch.weekly_post(sun)
    assert "Итоги недели (пн–вс)" in wk and "CRYPTO NOVA AI Futures за неделю: закрыта 31 сделка — в плюс 30 из 31, +4,2% к бюджету стратегии." in wk
    assert "Публичный портфель" not in wk and "$" not in wk and ch.lint(wk, {}) == []    # pending until 01.01: no portfolio line
    _c, ch2 = _chan(sg, pending=False, pct={"total": 1.84}, since=S)
    assert "Публичный портфель" not in ch2.weekly_post(sun)          # 27.12 (owner): the channel shows only CRYPTO NOVA AI Futures
    _c, ch3 = _chan({**sg, "asof": now_ms - 5 * H})
    assert ch3.strategy_line(ch3.ctx()) == "" and ch3.weekly_post(sun) is not None    # an old line is never printed as today's
    # the pre-publish check blocks the mechanics words
    for bad in ("DCA-боты работают", "у бота нет стопа", "весь рукав", "торгуем без стопа", "сетка ордеров", "кит открыл лонг"):
        assert any("механика" in p for p in ch.lint(bad, {})), bad
    for ok in ("Работа над приложением", "Китай снизил ставку", "Стратегия CRYPTO NOVA AI работает"):
        assert not any("механика" in p for p in ch.lint(ok, {})), ok
    assert "CRYPTO NOVA AI Futures в работе: 2 сделки" in C.Channel.system_line({"autopilot": {"n": 2}})
    assert "стоп" not in C.Channel.system_line({"autopilot": {"n": 2}})


def test_sunday_evening_slot_sends_the_week_after_the_evening_post():
    import datetime as dt
    import time as _t
    now_ms = int(_t.time() * 1000)
    sg = {"asof": now_ms, "day_pct": 0.3, "day_n": 2, "week_from": now_ms - 6 * 86_400_000, "week_pct": 1.5, "week_n": 9,
          "week_wins": 9, "week_losses": 0}
    channel, ch = _chan(sg)
    n = channel.kyiv_now(now_ms)
    sunday = (n + dt.timedelta(days=(6 - n.weekday()) % 7)).replace(hour=21, minute=45)
    day = sunday.strftime("%Y-%m-%d")
    ch.record(day, "evening", "x")
    sent = []
    r = ch.run(lambda t: sent.append(t) or True, now=sunday)
    assert r["slot"] == "weekly" and r["sent"] and sent and "Итоги недели (пн–вс)" in sent[-1]
    assert ch.run(lambda t: sent.append(t) or True, now=sunday)["why"] == "already posted"
    mon = sunday + dt.timedelta(days=1)
    ch.record(mon.strftime("%Y-%m-%d"), "evening", "x")
    assert ch.run(lambda t: sent.append(t) or True, now=mon)["slot"] == "evening"            # Monday: no week post


def test_block_uses_strategy_pct_not_empty_trade_list_1225(tmp_path):
    import json, time
    from cnq.agents import whale_digest as W
    now = time.time() * 1000
    (tmp_path / "public_real.json").write_text(json.dumps({"pending": True, "equity_usd": None, "closed": [],
        "strategy": {"asof": now - 60000, "day_pct": 0.46, "day_n": 6, "week_pct": 3.67, "week_n": 44, "week_wins": 44}}))
    wk = W.block(str(tmp_path), now, slot="evening", with_trades=True, hours=7 * 24, period_ru="За неделю", highlights=0)
    assert "закрыто 44 сделки — все 44 в плюс, <b>+3,7%</b> к бюджету стратегии" in wk and "CRYPTO NOVA AI Futures" in wk
    assert "не было" not in wk and "DCA" not in wk
    day = W.block(str(tmp_path), now, slot="evening", highlights=0)
    assert "+0,5%" in day and "сделок 6" in day
    (tmp_path / "public_real.json").write_text(json.dumps({"pending": True, "equity_usd": None, "closed": []}))
    assert W.block(str(tmp_path), now, hours=7 * 24, period_ru="За неделю") == ""


# ── 25.12 21:47 (owner): «CRYPTO NOVA AI Futures», the week line and the Monday ad (photo + caption) ─────────────────────────
def test_futures_week_line_plurals():
    from cnq.agents import futures_text as FT
    sg = {"week_n": 44, "week_wins": 44, "week_pct": 3.67}
    assert FT.week_line(sg) == "CRYPTO NOVA AI Futures за неделю: закрыто 44 сделки — все 44 в плюс, +3,7% к бюджету стратегии"
    assert FT.closed_phrase(9, 7) == "закрыто 9 сделок — в плюс 7 из 9" and FT.closed_phrase(21, 21) == "закрыта 21 сделка — все 21 в плюс"
    assert FT.closed_phrase(1, 1) == "закрыта 1 сделка — в плюс" and FT.closed_phrase(12, 11) == "закрыто 12 сделок — в плюс 11 из 12"
    assert FT.week_line({"week_n": 0, "week_pct": 0.0}) is None
    assert PR.strategy_pct([{"closed": MON - H, "pnl": 5.0}], [[MON - 30 * 86_400_000, 500.0]], MON + H)["prev_pct"] == 1.0


def test_monday_ad_caption_picture_guard_and_the_force_key(monkeypatch):
    import datetime as dt
    import time as _t
    from cnq.agents import ad_week as AW
    from cnq.agents import channel as _C
    real_render = AW.render
    n = _C.kyiv_now(int(_t.time() * 1000))
    monday = (n + dt.timedelta(days=(7 - n.weekday()) % 7)).replace(hour=11, minute=20)
    now_ms = int(monday.timestamp() * 1000)
    sg = {"asof": now_ms, "day_pct": 0.2, "day_n": 2, "week_from": now_ms - 86_400_000, "week_pct": 0.5, "week_n": 6, "week_wins": 6,
          "week_losses": 0, "prev_from": now_ms - 8 * 86_400_000, "prev_pct": 3.67, "prev_n": 44, "prev_wins": 44, "prev_losses": 0}
    channel, ch = _chan(sg)
    pr = json.load(open(os.path.join(ch.out, "public_real.json")))
    pr["copy_url"] = "https://www.okx.com/copy-trading/account/ABC123"
    json.dump(pr, open(os.path.join(ch.out, "public_real.json"), "w"))
    cap, png = None, None
    monkeypatch.setattr(AW, "render", lambda html, path: None)                         # no browser → no ad (never text-only)
    photos = []
    r = ch.run(lambda t: True, now=monday, photo_fn=lambda p, c: photos.append((p, c)) or True)
    assert r["slot"] != "ad_week" and not photos and not ch.already(monday.strftime("%Y-%m-%d"), "ad_week")
    html_seen = []
    monkeypatch.setattr(AW, "render", lambda html, path: html_seen.append(html) or path)
    r = ch.run(lambda t: True, now=monday, photo_fn=lambda p, c: photos.append((p, c)) or True)
    assert r["slot"] == "ad_week" and r["sent"] and len(photos) == 1
    cap = photos[0][1]
    assert "<b>CRYPTO NOVA AI Futures · неделя" in cap and "Закрыто 44 сделки — все 44 в плюс, <b>+3,7%</b> к бюджету стратегии." in cap
    assert "24/7" in cap and "копи-трейдинг OKX — подключение бесплатное" in cap and "copy-trading/account/ABC123" in cap
    assert ch.APP_STORE in cap and cap.endswith("Прошлые результаты не гарантируют будущих. Торговля криптовалютой связана с риском.")
    assert "$" not in re.sub(r"<a [^>]*>", "", cap) and not channel.MECH_WORDS.search(cap) and "абсолютно" not in cap
    assert "44/44" in html_seen[0] and html_seen[0].count('class="w"') == 44 and "CRYPTO NOV<b>Λ</b> AI" in html_seen[0] and "$" not in html_seen[0]
    assert ch.run(lambda t: True, now=monday, photo_fn=lambda p, c: photos.append((p, c)) or True)["slot"] != "ad_week"   # once
    # a forced ad (channel_once «ad_week») shows the week so far, once per version
    os.makedirs(os.path.join(os.path.dirname(ch.out), "config"), exist_ok=True)
    json.dump({"ad_week": "1"}, open(os.path.join(os.path.dirname(ch.out), "config", "channel_once.json"), "w"))
    wed = monday.replace(hour=14) + dt.timedelta(days=2)
    pr["strategy"]["asof"] = int(wed.timestamp() * 1000)
    json.dump(pr, open(os.path.join(ch.out, "public_real.json"), "w"))
    ch.run(lambda t: True, now=wed, photo_fn=lambda p, c: photos.append((p, c)) or True)
    assert len(photos) == 2 and "Закрыто 6 сделок — все 6 в плюс, <b>+0,5%</b>" in photos[1][1] and "неделя на сегодня" in photos[1][1]
    ch.run(lambda t: True, now=wed, photo_fn=lambda p, c: photos.append((p, c)) or True)
    assert len(photos) == 2
    # no trades / old numbers → no ad
    assert AW.week_stats({**sg, "prev_n": 0}, now_ms) is None and AW.week_stats({**sg, "asof": now_ms - 4 * H}, now_ms) is None
    import sys as _sys
    monkeypatch.setitem(_sys.modules, "playwright.sync_api", None)                     # no browser library → None, never raises
    assert real_render("<html></html>", os.path.join(tempfile.mkdtemp(), "x.png")) is None


def test_day_line_detailed_counts_1226():
    from cnq.agents import futures_text as FT
    sg = {"day_pct": 0.49, "day_n": 8, "day_wins": 8, "day_losses": 0, "week_pct": 3.94, "week_n": 48, "week_wins": 48, "week_losses": 0}
    assert FT.day_line(sg) == ("<b>CRYPTO NOVA AI Futures</b>\n— за сутки: 8 сделок: в плюс 8, в минус 0 · +0,5%"
                               "\n— с понедельника: 48 сделок: в плюс 48, в минус 0 · +3,9% к бюджету стратегии")
    assert "8 сделок · +0,5%" in FT.day_line({k: v for k, v in sg.items() if k not in ("day_wins", "day_losses")})
