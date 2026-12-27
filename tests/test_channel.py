import json, os, re, sqlite3, tempfile, datetime as dt
from cnq.agents import channel


def _web(tmp):
    json.dump({"coins": [{"symbol": "BTC-USDT", "price": 81000, "chg24": -1.2, "regime": {"long": "BULL", "mid": "SHORT", "short": "DOWN", "atr_pct": 2.5},
                           "levels": [{"lo": 78500, "hi": 79000, "center": 78750, "touches": 4, "status": "ACTIVE", "dist_atr": 0.8},
                                      {"lo": 83000, "hi": 83400, "center": 83200, "touches": 3, "status": "ACTIVE", "dist_atr": 1.1}]}]},
              open(os.path.join(tmp, "terminal.json"), "w"))
    json.dump({"global": {"total_mcap": 2.7e12, "mcap_chg24": -5.9, "btc_dom": 60.0}, "fng": {"value": 53, "label": "нейтрально", "yesterday": 62, "week": 59},
               "top": [{"symbol": "BTC", "price": 80984, "chg24": -2.9, "chg7": -2.5, "ath_chg": -36, "rank": 1, "volume": 4e10},
                       {"symbol": "ETH", "price": 2366, "chg24": -2.3, "chg7": -4.1, "rank": 2, "volume": 2e10},
                       {"symbol": "USDGO", "price": 1, "chg24": 0.0, "rank": 50, "volume": 1e9}, {"symbol": "SOL", "price": 102, "chg24": -4.0, "rank": 5, "volume": 2e9}]},
              open(os.path.join(tmp, "markets.json"), "w"))
    json.dump({"open": {"BTC": {"p_up": 0.22, "up": 82331, "dn": 80141}}, "stats": {"n": 5, "hit_rate": 0.0, "brier": 0.61}}, open(os.path.join(tmp, "calibration.json"), "w"))
    now = int(dt.datetime.now().timestamp() * 1000)
    json.dump({"news": {"items": [{"id": "n2", "summary": "Fund inflows reached a record this week."}],
                        "impacts": [{"news_id": "n1", "title": "Mock one", "asset": "BTC", "category": "hack", "direction": "bear", "magnitude": 4, "reasoning": "mock: keyword rule", "created": now, "link": "https://x/1"},
                                    {"news_id": "n2", "title": "Приток в ETF обновил рекорд", "asset": "BTC", "category": "etf_flows", "direction": "bull", "magnitude": 4, "confidence": .7,
                                     "reasoning": "Фонды обязаны докупать под новые деньги.", "horizon": "days", "confirm": "закрепление выше 83 400", "created": now, "link": "https://www.coindesk.com/x", "source": "coindesk"}]}},
              open(os.path.join(tmp, "decision.json"), "w"))
    json.dump({"available": True, "summary": {"n_whales": 20, "total_long_usd": 5.3e7, "total_short_usd": 2.7e7, "bias": "LONG"}, "coins": [], "changes": []}, open(os.path.join(tmp, "whales.json"), "w"))
    json.dump({"profiles": {"cons": {"pnl_pct": 0.0, "open": []}, "bal": {"pnl_pct": 1.25, "open": [1, 2]}}, "closed": [], "stress": {"level": 2}}, open(os.path.join(tmp, "paper.json"), "w"))


def test_channel_templates_slots_and_guard():
    tmp = tempfile.mkdtemp(); _web(tmp)
    conn = sqlite3.connect(":memory:"); ch = channel.Channel(conn, tmp)
    m = ch.post("morning")
    assert "Доброе утро, дорогие подписчики" in m and "$80 984" in m and "Вывод CRYPTO NOVA AI" in m and "http" not in m
    n = ch.post("news1")
    assert n and "Приток в ETF" in n and "Mock one" not in n and 'href="https://www.coindesk.com/x"' in n and "CoinDesk" in n
    sent = []
    now = dt.datetime(2026, 10, 15, 8, 30, tzinfo=channel.KYIV)
    r = ch.run(lambda t: sent.append(t) or True, now=now)
    assert r["sent"] and "Утренний обзор" in sent[-1]
    assert not ch.run(lambda t: sent.append(t) or True, now=now)["sent"]              # once per slot
    r2 = ch.run(lambda t: sent.append(t) or True, now=now.replace(hour=11))
    assert r2["sent"] and "Приток в ETF" in sent[-1]
    r3 = ch.run(lambda t: sent.append(t) or True, now=now.replace(hour=15))
    assert not r3["sent"] and r3["why"] == "nothing worth posting"                    # the only strong news is used up
    ev = ch.run(lambda t: sent.append(t) or True, now=now.replace(hour=21, minute=40))   # 20.10: the evening slot opens at 21:30
    # 21.10 owner: a morning scenario that missed its target is not written about (BTC 81 000 never reached the 80 141 support)
    assert ev["sent"] and "Итоги дня" in sent[-1] and "Утром ставили" not in sent[-1] and "не сработал" not in sent[-1]
    # number guard: an invented figure is rejected, faithful text passes
    facts = ch.facts(ch.ctx(), now)
    assert not ch.guard("<b>Рынок:</b> биткоин $80 984, а завтра будет 95 000. " + "x" * 200, facts)
    assert ch.guard("<b>Рынок:</b> биткоин $80 984 (-2.9%). " + "я" * 200, facts)
    assert not ch.guard("<b>Рынок:</b> биткоин $80 984 (-2.9%), страх 53. " + "я" * 200, facts)   # 16.10: fear & greed no longer in facts


def test_llm_output_used_when_faithful():
    tmp = tempfile.mkdtemp(); _web(tmp)
    conn = sqlite3.connect(":memory:"); ch = channel.Channel(conn, tmp)
    class Good:
        def complete(self, s, u, temperature=0.2): return "<b>Доброе утро, дорогие подписчики!</b> Биткоин $80 984 (-2.9%), эфир $2 366.\n\n" + "Рынок нервный.\n" * 20
    class Bad:
        def complete(self, s, u, temperature=0.2): return "<b>Доброе утро!</b> Биткоин пробьёт 120 000 уже завтра. " + "Покупайте. " * 30
    assert "Биткоин $80 984" in ch.post("morning", llm=Good())
    assert "120 000" not in ch.post("morning", llm=Bad()) and "Утренний обзор рынка" in ch.post("morning", llm=Bad())


def test_english_news_translated_or_dropped():
    items = [{"title": "Arrest of HEX founder triggers panic selling", "mechanism": "Holders are forced to sell to cut losses.", "confirms_if": "", "summary": "Local media reported the arrest."}]
    assert channel.russify([dict(items[0])], None) == []                     # no translator → English item is not published
    class FakeLLM:
        def json(self, system, user):
            src = json.loads(user)
            ru = {"title": "Арест основателя HEX вызвал панические продажи", "mechanism": "Держатели вынуждены продавать, чтобы сократить убытки.",
                  "summary": "Местные СМИ сообщили об аресте."}
            return {k: ru[k.split(".", 1)[1]] for k in src}
    out = channel.russify([dict(items[0])], FakeLLM())
    assert out and out[0]["title"].startswith("Арест") and not channel.latin_heavy(out[0]["summary"])
    assert not channel.Channel.guard(None, "1. Mastercard platform lowers friction for banks and enterprises to hold stablecoins\n" + "а" * 300, {})


def test_factcheck_rejects_then_accepts():
    tmp = tempfile.mkdtemp(); _web(tmp)
    ch = channel.Channel(sqlite3.connect(":memory:"), tmp)
    facts = ch.facts(ch.ctx(), dt.datetime(2026, 10, 15, 20, 30, tzinfo=channel.KYIV))
    good = "<b>Итоги дня</b>\n\n" + "Биткоин закрыл день у $80 984, рынок нервный, работаем от зон, стоп заранее. " * 4
    good = good.strip()
    class LLM:
        def __init__(self): self.n = 0; self.prompts = []
        def complete(self, system, user, temperature=0.2):
            self.n += 1; self.prompts.append(user)
            return good.replace("Итоги дня", "Шапка дня") if self.n == 1 else good     # 1st draft has a service word
        def json(self, system, user):
            return {"ok": "завтра ждём 70 000" not in user, "problems": []}
    llm = LLM()
    out = ch.write("evening", facts, llm)
    assert out == good and llm.n == 2 and "Исправь" in llm.prompts[1] and ch.last_review[0]["problems"]
    class Picky(LLM):
        def json(self, system, user):
            return {"ok": False, "problems": ["зона подана как цель на завтра"]}
    p = Picky()
    assert ch.write("evening", facts, p) is None and p.n == 3          # never publishes a draft the fact-checker rejected


def test_lint_allows_repeated_bold_values_but_not_repeated_sections():
    """17.10: the evening post was blocked all evening because «+$0» was bold twice (futures and total after the reset)."""
    tmp = tempfile.mkdtemp()
    ch = channel.Channel(sqlite3.connect(":memory:"), tmp)
    ok = ("<b>Итоги дня · 17.10</b>\n\n<b>Итог дня по счетам:</b>\n— Фьючерсы (автопилот): <b>+$0</b>\n— Спот: <b>+$8</b>\n"
          "— Всего за день: <b>+$0</b>\n\n<b>Что дальше:</b>\n— Сценарий A: рост")
    assert "повторяющиеся разделы" not in ch.lint(ok, {})
    bad = ok + "\n\n<b>Что дальше:</b>\n— ещё раз"
    assert "повторяющиеся разделы" in ch.lint(bad, {})


def test_news_post_may_not_claim_a_fall_the_market_does_not_show():
    from cnq.agents.channel import Channel
    C = Channel.__new__(Channel)
    txt = "<b>Вывод CRYPTO NOVA AI:</b>\nСистема фиксирует падение. Страх приводит к массовой продаже, давление ощущается на биткоине."
    assert any("нет падения" in p for p in C.lint(txt, {"btc": {"chg24": "+0.4%"}}))
    assert not any("нет падения" in p for p in C.lint(txt, {"btc": {"chg24": "-3.2%"}}))
    ok = "<b>Вывод CRYPTO NOVA AI:</b>\nНовость может добавить осторожности, но на цене это пока не видно."
    assert not any("падения" in p for p in C.lint(ok, {"btc": {"chg24": "+0.4%"}}))
    n = {"title": "Китайский подозреваемый в $75 млн крипто‑преступной сети арестован в Бангкоке", "strength": "3/5"}
    assert Channel.minor_enforcement(n, {"title_en": "Chinese suspect in $75M crime network arrested"})
    assert not Channel.minor_enforcement({"title": "ETF на биткоин одобрен", "strength": "4/5"}, {})
    assert not Channel.minor_enforcement({"title": "Взлом биржи на $1.4 млрд", "strength": "3/5"}, {"title_en": "Exchange hacked, $1.4B stolen, suspect arrested"})


def test_evening_slot_opens_at_2130_kyiv():
    import datetime as dt
    from cnq.agents.channel import KYIV, slot_for
    at = lambda h, m: dt.datetime(2026, 10, 20, h, m, tzinfo=KYIV)
    assert slot_for(at(20, 30)) is None and slot_for(at(21, 29)) is None
    assert slot_for(at(21, 30)) == "evening" and slot_for(at(22, 59)) == "evening" and slot_for(at(23, 0)) is None
    assert slot_for(at(8, 0)) == "morning" and slot_for(at(11, 0)) == "news1"


def test_posts_show_levels_not_scenarios():
    # 21.10 owner chose option 2: the channel gives the day's levels, no A/B scenarios and no probabilities
    tmp = tempfile.mkdtemp(); _web(tmp)
    conn = sqlite3.connect(":memory:"); ch = channel.Channel(conn, tmp)
    m = ch.post("morning")
    assert "Уровни на день" in m and "Сопротивление: <b>82 331</b>" in m and "Поддержка: <b>80 141</b>" in m
    assert "Сценарий" not in m and "%)" not in m.split("Уровни на день")[1].split("Вывод")[0]
    now = dt.datetime(2026, 10, 15, 8, 30, tzinfo=channel.KYIV)
    ev = ch.post("evening", now.replace(hour=21, minute=40))
    assert "Уровни на завтра: сопротивление <b>82 331</b>, поддержка <b>80 141</b>" in ev and "Сценарий" not in ev
    assert ch.lint("— Сценарий A (основной): 56% — к сопротивлению 84 206", {})       # an LLM draft with scenarios is sent back


def test_deals_plural_and_caption_fit():
    from cnq.terminal.notify import fit_caption
    assert [channel.Channel._deals(n) for n in (1, 3, 9, 11, 21, 25)] == ["1 сделку", "3 сделки", "9 сделок", "11 сделок", "21 сделку", "25 сделок"]
    post = "<b>Итоги дня</b>\n\n" + "\n".join(f"— строка <b>{i}</b>" for i in range(60)) + "\n\n<b>Вывод CRYPTO NOVA AI</b>\nДолгосрочный тренд биткоина вверх."
    assert len(post) > 1024 >= len(__import__("re").sub(r"<[^>]+>", "", post))
    assert fit_caption(post) == post                                                   # tags don't count: nothing is cut
    long = post + "\n\n" + "я" * 400
    out = fit_caption(long)
    assert out == post and out.count("<b>") == out.count("</b>")                       # whole paragraphs dropped, never cut mid-tag


def test_post_picture_board_has_the_live_tiles():
    # 21.10 owner: «более интересный график … разное совмещать» — BTC chart on top, ETH / SOL / fear & greed / result tiles below
    from cnq.agents import postchart
    if postchart.Image is None:
        return
    tmp = tempfile.mkdtemp()
    base = os.path.join(tmp, "c.png"); postchart.Image.new("RGB", (1280, 720), (6, 11, 22)).save(base)
    candles = [[1_760_000_000_000 + i * 900_000, 100 + i % 7, 101 + i % 7, 99 + i % 7, 100 + (i % 9), 10] for i in range(400)]
    out = postchart.board(base, os.path.join(tmp, "b.png"), eth={"candles": candles, "price": 2447}, sol=None, eth_chg=1.6,
                          fng={"value": 63, "label": "Greed", "yesterday": 55}, result=[("Спот", "+$230", postchart.UP)])
    im = postchart.Image.open(out)
    assert im.size == (1280, 1000)


def test_post_album_wave_map_and_engines():
    # 21.10 owner: «либо в режиме волна … придумай что и показывай … продемонстрировать нашу технологичность» —
    # the wave look renders, the market map sizes tiles by cap, the engine card shows six engines with live numbers
    from cnq.agents import postchart
    if postchart.Image is None:
        return
    tmp = tempfile.mkdtemp()
    candles = [[1_760_000_000_000 + i * 900_000, 100 + i % 7, 101 + i % 7, 99 + i % 7, 100 + (i % 9), 10 + i % 5] for i in range(400)]
    coin = {"candles": candles, "price": 104, "levels": []}
    op = {"p_up": 0.6, "up": 108, "dn": 97}
    w = postchart.render(coin, op, None, os.path.join(tmp, "w.png"), conclusion=["Сценарий A (60%): рост к сопротивлению 108."], mode="wave")
    assert w and postchart.Image.open(w).size == (1280, 720)
    top = [{"symbol": f"C{i}", "mcap": 1e9 * (40 - i), "chg24": (i % 5) - 2.0} for i in range(30)] + [{"symbol": "USDT", "mcap": 1e11, "chg24": 0, "stable": True}]
    m = postchart.heatmap({"top": top, "global": {"total_mcap": 2.8e12, "btc_dom": 59.5}}, os.path.join(tmp, "m.png"))
    assert m and postchart.Image.open(m).size == (1280, 720)
    rects = postchart._squarify([(4.0, "a"), (2.0, "b"), (1.0, "c"), (1.0, "d")], 0, 0, 80, 100)
    assert abs(sum(r[2] * r[3] for r in rects) - 8000) < 1 and len(rects) == 4
    home = {"engine": {"cycle_sec": 60, "signals_checked": 327, "lab_tried": 800, "lab_tested": 260, "lab_passed": 30, "lab_reliable": 3},
            "portfolio": {"value_usd": 10193, "pnl_pct": 1.93, "curve": [[i, i * 1.5] for i in range(50)]}}
    risk = {"limits": [{"key": "leverage", "pct_of_limit": 66.7, "status": "ok"}, {"key": "coin", "pct_of_limit": 95, "status": "ok"}]}
    e = postchart.engine_card(home, {"counts": {"lab": 33, "paper": 13, "ready": 0}}, risk,
                              {"headline": {"recorded": 1615}, "chain": {"ledger": {"lines": 1615, "head": "39a07d3b"}}}, os.path.join(tmp, "e.png"))
    assert e and postchart.Image.open(e).size == (1280, 720)
    assert postchart.heatmap({"top": top[:3]}, os.path.join(tmp, "x.png")) is None       # too few coins → no map, post keeps one picture


def test_send_photo_album_falls_back_to_one_picture():
    from cnq.terminal import notify
    calls = []
    orig_album = notify.send_album
    try:
        notify.send_album = lambda paths, cap, tok, chat, pm="HTML": (calls.append(("album", len(paths))), False)[1]
        tmp = tempfile.mkdtemp(); a = os.path.join(tmp, "a.png"); open(a, "wb").write(b"x")
        import urllib.request as ur
        orig = ur.urlopen

        class R:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"ok": true}'
        ur.urlopen = lambda req, timeout=30: (calls.append(("photo", req.full_url.rsplit("/", 1)[-1])), R())[1]
        try:
            assert notify.send_photo([a, a, os.path.join(tmp, "missing.png")], "текст", token="t", chat="c")
        finally:
            ur.urlopen = orig
    finally:
        notify.send_album = orig_album
    assert calls == [("album", 2), ("photo", "sendPhoto")]


def test_closed_trade_gets_its_own_post_and_the_evening_lists_it():
    from cnq.agents import channel as _C; _C.Channel.DAY_RESULT = True     # 27.12: the day block is off in the channel; the computation stays tested
    """04.11: the test sets the clock to 14:05 Kyiv; day_result() and the 24 h windows read the wall clock, so the clock is
    frozen at that moment for the test (it used to fail whenever the suite ran far from 14:05 Kyiv)."""
    real_time = channel.time.time
    now = dt.datetime.now(channel.KYIV).replace(hour=14, minute=5)
    channel.time.time = lambda: now.timestamp()
    try:
        _closed_trade_body()
    finally:
        channel.time.time = real_time


def _closed_trade_body():
    """Owner 21.10: results of the trades go to the channel — a post per closed trade (bold date, picture card) and a
    «Сделки за день» block in the evening. Losses are posted like wins; old trades and night hours are skipped.
    31.10 (owner: the channel showed demo-desk losses of −$200 a trade): the trades and the day's result come ONLY from the
    real OKX account (public_real.json); the demo desks in paper.json are ignored."""
    tmp = tempfile.mkdtemp(); _web(tmp)
    now = dt.datetime.now(channel.KYIV).replace(hour=14, minute=5)
    ms = int(now.timestamp() * 1000)
    win = {"inst": "ARB-USDT-SWAP", "side": "long", "open_px": 0.17552, "close_px": 0.19237, "move_pct": 9.6, "pnl_usd": 19.06, "lev": 2.0,
           "opened": ms - 25 * 3600_000, "closed": ms - 3600_000, "partial": False}
    loss = {"inst": "DOT-USDT-SWAP", "side": "long", "open_px": 1.1121, "close_px": 1.0865, "move_pct": -2.3, "pnl_usd": -0.78, "lev": 2.0,
            "opened": ms - 26 * 3600_000, "closed": ms - 2 * 3600_000, "partial": False}
    old = dict(win, inst="SOL-USDT-SWAP", closed=ms - 3 * 86400_000)
    pj = json.load(open(os.path.join(tmp, "paper.json")))
    pj["profiles"]["bal"] = {"pnl_pct": 1.86, "pnl_usd": 186.34, "open": [], "stats": {"trades": 7, "winrate": 0.714},
                             "closed": [{"id": "E-X-1", "symbol": "XRP", "side": "LONG", "entry": 1, "qty": 2000, "pnl_usd": -212.0, "net_usd": -213.0,
                                         "opened": ms - 9 * 3600_000, "closed": ms - 3600_000, "exit_kind": "STOP"}]}   # demo loss: must never go out
    json.dump(pj, open(os.path.join(tmp, "paper.json"), "w"))
    real = {"exchange": "okx", "since": ms - 9 * 86400_000, "start_usd": 10024.4, "equity_usd": 9515.04, "pnl_usd": -509.36, "pnl_pct": -5.08,
            "stale": False, "closed": [old, loss, win], "futures": [{"inst": "OP-USDT-SWAP", "side": "long", "upnl_usd": -7.06}],
            "fut_pnl_usd": 18.28, "curve": [[ms - 40 * 3600_000, -583.0], [ms - 26 * 3600_000, -560.0], [ms, -509.36]],
            "fut_curve": [[ms - 40 * 3600_000, 0.0], [ms - 26 * 3600_000, 1.0], [ms, 18.28]]}
    json.dump(real, open(os.path.join(tmp, "public_real.json"), "w"))
    conn = sqlite3.connect(":memory:"); ch = channel.Channel(conn, tmp)
    sent, photos = [], []
    assert ch.trade_posts(lambda t: sent.append(t) or True, None, now) == [] and not sent   # owner 04.11: no per-trade posts by default
    ch.TRADE_POSTS = True
    out = ch.trade_posts(lambda t: sent.append(t) or True, lambda p, c: photos.append((p, c)) or True, now)
    assert len(out) == 2 and not any("SOL" in t or "XRP" in t for _, t in out)
    t_loss, t_win = out[0][1], out[1][1]
    d = now.strftime("%d.%m.%Y")
    # 24.12 (owner): percent only — the trade's % (price move), the futures result in % of the account; never a $ amount
    assert f"<b>Сделка закрыта · {d}</b>" in t_win and "<b>+9.6%</b>" in t_win and "Реальный счёт CRYPTO NOVA AI на OKX" in t_win
    assert "Демо" not in t_win and "<b>−2.3%</b>" in t_loss and "$" not in t_win + t_loss
    assert "в плюсе 2" in t_win and "итог <b>+0,19%</b>" in t_win
    assert len(photos) == 2 or len(sent) == 2                                # picture card when Pillow is there, text otherwise
    assert ch.trade_posts(lambda t: sent.append(t) or True, None, now) == []    # once per trade
    ch2 = channel.Channel(sqlite3.connect(":memory:"), tmp); ch2.TRADE_POSTS = True
    assert ch2.trade_posts(lambda t: True, None, now.replace(hour=3)) == []     # no posts at night
    blk = ch.trades_block(ch.ctx())
    assert blk.startswith("<b>Сделки за день (реальный счёт OKX):</b>\n— Закрыто 2 сделки, итог <b>+0,19%</b> счёта.")   # 18.28 / 9515
    assert "— В плюсе: ARB лонг +0,20%." in blk and "— В минусе: DOT лонг −0,008%." in blk and "$" not in blk
    assert "SOL" not in blk and "XRP" not in blk and "OP лонг: в работе" in blk and "стоп на бирже" not in blk   # no stop in the data
    dr = ch.day_result(ch.ctx())
    # 24.12: every part in % of the account at the day's start (9515.04 − 50.64): +17.28 / +33.36 / +50.64
    assert dr["total"] == "+0,54%" and dr["futures"] == "+0,18%" and dr["spot"] == "+0,35%" and dr["futures_trades_closed"] == 2
    assert dr["futures_line"] == "<b>+0,18%</b> (закрытые сделки +0,19%, открытые позиции −0,01%)" and "equity" not in dr
    ev = ch.post("evening", now=now.replace(hour=21, minute=40))
    assert "Сделки за день" not in ev                                         # 25.12 (owner): no trades list — one strategy line
    assert "−$212" not in ev and "−$213" not in ev and "реальный счёт CRYPTO NOVA AI на OKX" in ev
    assert ch.lint(ev, {}) == []


def test_evening_one_day_one_list_all_positions_and_sourced_news():
    from cnq.agents import channel as _C; _C.Channel.DAY_RESULT = True     # 27.12: the day block is off in the channel; the computation stays tested
    """09.11 (owner): the evening post listed 2 trades while «Система» said 14 closed; «Фьючерсы: +$18» vs closed −$8.87; the open
    positions were cut with «…»; a headline must come from the news feed with its source. One source and one period (the Kyiv
    day) for every count; all trades named or «и ещё N сделок на …» that adds up; the futures line splits closed / open."""
    real_time = channel.time.time
    now = dt.datetime.now(channel.KYIV).replace(hour=21, minute=40, second=0, microsecond=0)
    channel.time.time = lambda: now.timestamp()
    try:
        tmp = tempfile.mkdtemp(); _web(tmp)
        ms = int(now.timestamp() * 1000)
        d0 = int(now.replace(hour=0, minute=0).timestamp() * 1000)
        pnls = [10.87, -14.54, 2.16, 0.27, -4.43, 13.67, -15.81, 4.97, 3.47, -1.45, 0.91, -0.05, 1.11, -0.42]
        closed = [{"inst": f"C{i}-USDT-SWAP", "side": "long" if i % 3 else "short", "pnl_usd": p, "opened": d0, "closed": d0 + (i + 1) * 3600_000,
                   "partial": False} for i, p in enumerate(pnls)]
        closed.append({"inst": "OLD-USDT-SWAP", "side": "long", "pnl_usd": 99.0, "closed": d0 - 3600_000, "partial": False})   # yesterday
        fut = [{"inst": f"P{i}-USDT-SWAP", "side": "short" if i == 6 else "long", "upnl_usd": 1.0, "sig": f"whales:W-P{i}-L-1"} for i in range(7)]
        real = {"exchange": "okx", "since": ms - 9 * 86400_000, "equity_usd": 9000.0, "pnl_usd": -900.0, "pnl_pct": -9.0, "stale": False,
                "closed": closed, "futures": fut, "curve": [[d0 - 3600_000, -800.0], [ms, -790.0]], "fut_curve": [[d0 - 3600_000, 0.0], [ms, 18.0]]}
        json.dump(real, open(os.path.join(tmp, "public_real.json"), "w"))
        ch = channel.Channel(sqlite3.connect(":memory:"), tmp)
        x = ch.ctx()
        tot = round(sum(pnls), 2)
        blk = ch.trades_block(x, open_lines=False, now_ms=ms)
        pa = lambda v: ch._pa(v / 9000.0 * 100)                                         # noqa: E731 — 24.12: % of the account
        assert f"— Закрыто 14 сделок, итог <b>{pa(tot)}</b> счёта." in blk and "OLD" not in blk and "$" not in blk
        named = re.findall(r"C\d+ (?:лонг|шорт) ([+−]\d+,\d+%)", blk)
        rest = re.search(r"И ещё (\d+) \w+ на ([+−])(\d+,\d+)%", blk)
        assert len(named) + (int(rest.group(1)) if rest else 0) == 14
        small = ch.trades_block(x, open_lines=False, now_ms=ms, budget=120)
        assert "И ещё" in small and f"C5 лонг {pa(13.67)}" in small and f"C6 шорт {pa(-15.81)}" in small    # the biggest win and loss stay
        dr = ch.day_result(x)
        d0eq = 9000.0 - 10.0
        assert dr["futures_line"] == f"<b>{ch._pa(18 / d0eq * 100)}</b> (закрытые сделки {ch._pa(tot / d0eq * 100)}, открытые позиции {ch._pa((18 - tot) / d0eq * 100)})"
        ev = ch.post("evening", now=now)
        assert ev.count("закрыто сделок") == 0 and "Закрыто 14 сделок" not in ev     # 25.12: the post has no trades list
        assert len(re.sub(r"<[^>]+>", "", ch.shrink(ev))) <= 1024
        assert "долгосрочной средней" not in ev                    # 10.11: the exact indicator, never a vague claim
        from cnq.agents import whale_digest
        wb = whale_digest.block(tmp, ms, slot="evening", closed_line=False)
        assert "В работе 7: P0 лонг, P1 лонг, P2 лонг, P3 лонг, P4 лонг, P5 лонг, P6 шорт;" in wb and "…" not in wb and "закрыто" not in wb
        news = [{"title": "AVAX вырос после сделки с NYSE", "source": "cointelegraph", "link": "https://x"},
                {"title": "Выдумка без источника", "source": None, "link": None}]
        t = ch.sourced_events("<b>Итоги дня</b>\n\n<b>Главные события:</b>\n1. Что-то придуманное\n\n<b>Вывод</b>\nx", news)
        assert "— AVAX вырос после сделки с NYSE (Cointelegraph)" in t and "придуманное" not in t and "Выдумка" not in t
        assert "Сильных новостей не было" in ch.sourced_events("<b>Итоги дня</b>\n\n<b>Главное за день</b>\n— x", news[1:])
    finally:
        channel.time.time = real_time


def test_a_russian_headline_with_its_source_in_brackets_is_not_english():
    from cnq.agents.channel import latin_heavy
    assert not latin_heavy("— ETF Bitcoin фиксируют рекордный отток $5,5 млрд в ноябре (Decrypt)")       # 29.11 blocked twice
    assert not latin_heavy("— WLFI падает до рекордного минимума после поддержки займа (The Block)")
    assert latin_heavy("Bitcoin ETFs see record outflows as investors flee risk assets")


def test_owner_health_flags_a_slot_blocked_twice_in_a_row(tmp_path):
    import json, sqlite3, time
    from cnq.agents.owner_health import with_channel_blocks
    db = tmp_path / "a.sqlite"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE channel_review(day TEXT, slot TEXT, time INTEGER, log TEXT)")
    c.execute("CREATE TABLE channel_posts(day TEXT, slot TEXT, time INTEGER, text TEXT)")
    now = int(time.time() * 1000)
    day = time.strftime("%Y-%m-%d", time.gmtime((now + 2 * 3_600_000) / 1000))
    for k in range(2):
        c.execute("INSERT INTO channel_review VALUES(?,?,?,?)", (day, "evening", now - 60_000 * (2 - k), json.dumps({"blocked": ["строки на английском"]})))
    c.commit()
    d = with_channel_blocks({"rows": []}, str(db), now)
    r = d["rows"][-1]
    assert r["key"] == "channel_blocks" and r["status"] == "fail" and "evening" in r["note"]
    c.execute("INSERT INTO channel_posts VALUES(?,?,?,?)", (day, "evening", now, "x"))
    c.commit()
    assert with_channel_blocks({"rows": []}, str(db), now)["rows"][-1]["status"] == "ok"           # posted after all → fine


def _fb_channel(tmp_path, ref, now_px):
    import json, sqlite3
    from cnq.agents.channel import Channel
    ch = Channel(sqlite3.connect(":memory:"), str(tmp_path))
    ch.conn.execute("INSERT INTO channel_marks VALUES(?,?,?,?)", ("2026-11-30", "morning", 1, json.dumps(ref)))
    facts = {"prices": {c: {"usd": v} for c, v in now_px.items()}, "btc_levels": {"resistance": "62 100", "support": "60 400"},
             "system_line": "Рынок оживился. Фьючерсы ведёт система CRYPTO NOVA AI, у каждой сделки стоп на бирже. Третье предложение."}
    return ch, facts


def test_quiet_slot_fallback_posts_a_real_move_of_2_percent_with_levels_and_the_system_line(tmp_path):
    ch, facts = _fb_channel(tmp_path, {"BTC": 60000.0, "ETH": 1600.0, "SOL": 70.0}, {"BTC": "61 500", "ETH": "1 660", "SOL": "73.50"})
    t = ch.fallback_move("2026-11-30", "news1", facts)
    assert t.startswith("<b>Биткоин вырос на 2.5% с утреннего поста</b>")
    assert "— Биткоин: <b>$61 500</b> (было $60 000)" in t and "Солана: <b>$73.50</b> (+5.0%" in t and "Эфир: <b>$1 660</b> (+3.8%" in t     # ETH +3.75 % ≥ 3 %
    assert "Сопротивление: <b>62 100</b>" in t and "Поддержка: <b>60 400</b>" in t and "Третье предложение" not in t
    assert not ch.lint(t, {}) and "кит" not in t.lower() and "%" not in t.split("Уровни")[1].split("Система")[0]


def test_quiet_slot_fallback_stays_silent_below_2_percent_and_without_a_reference(tmp_path):
    ch, facts = _fb_channel(tmp_path, {"BTC": 60000.0, "ETH": 1600.0, "SOL": 70.0}, {"BTC": "61 100", "ETH": "1 700", "SOL": "75.00"})
    assert ch.fallback_move("2026-11-30", "news1", facts) is None                                  # BTC +1.8 %: nothing
    assert ch.fallback_move("2026-12-01", "news1", facts) is None                                  # no post earlier that day
    ch2, f2 = _fb_channel(tmp_path, {"BTC": 60000.0}, {"BTC": "58 700"})
    assert ch2.fallback_move("2026-11-30", "news2", f2).startswith("<b>Биткоин снизился на 2.2% с утреннего поста</b>")


def test_long_template_line_is_split_not_blocked_0812():
    """08.12: the LLM hit its daily token limit → the template went out with a 354-character «Вывод» line → «слишком длинный абзац»
    blocked the morning slot on every pass. The splitter keeps every word and number, only breaks lines ≤ 320."""
    v = ("Рынок спокоен, крупных новостей нет, биткоин торгуется у середины недельного диапазона. Ключевые уровни биткоина: 4ч-закрытие выше "
         "$47 700 и ниже $46 500 — их отмечаем на графике. Дальше в календаре: 09.12 — Решение ФРС 19:00 UTC (~35 ч, ждут повышения), "
         "10.12 — Инфляция США (CPI) 13:30 UTC — через ~54 ч, внутри окна 72 ч, 11.12 — Экспирация опционов Deribit.")
    assert len(v) > 320
    t = "<b>Вывод CRYPTO NOVA AI</b>\n" + v
    s = channel.split_long(t)
    assert all(len(re.sub(r"<[^>]+>", "", ln)) <= 320 for ln in s.splitlines())
    assert s.replace("\n", " ") == t.replace("\n", " ")                      # same words, numbers and length
    one = "а, " * 200                                                        # no sentence end at all → split at commas
    assert all(len(ln) <= 320 for ln in channel.split_long(one).splitlines())
    tmp = tempfile.mkdtemp(); _web(tmp)
    ch = channel.Channel(sqlite3.connect(":memory:"), tmp)
    orig = ch.post
    ch.post = lambda slot, now=None, llm=None: orig(slot, now, llm).replace("<b>Вывод CRYPTO NOVA AI</b>\n", "<b>Вывод CRYPTO NOVA AI</b>\n" + v + " ")
    sent = []
    r = ch.run(lambda x: sent.append(x) or True, now=dt.datetime(2026, 10, 15, 8, 30, tzinfo=channel.KYIV))
    assert r["sent"] and "Экспирация опционов Deribit" in sent[-1], r
