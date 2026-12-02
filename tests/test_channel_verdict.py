"""02.12 (owner): the channel verdict comes from the market-direction analyst (market_view), never repeats, no probabilities."""
import json, os, sqlite3, sys, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SUMMARY = ("Крайний страх (индекс 12). Биткоин около $59.8k: двенадцать часов стоит под пробитым $60.0k. Продавцы не давят — в стакане "
           "больше заявок на покупку. Но мелкие трейдеры продолжают набирать лонги, а плата за них выросла вдвое. Склон на сутки — "
           "нейтрально (50), на три дня — слабо к снижению (52), без изменений. Ниже $58.9k — к снижению на оба срока (55); закрытие выше "
           "$60.6k — нейтрально; выше $62.2k — слабо к росту на сутки (54). Дальше ADP 2.12, ФРС 9.12. Проверка на истории 2023–2026: "
           "ни один из 9 признаков не предсказывал направление надёжно.")


def _web():
    d = tempfile.mkdtemp()
    json.dump({"asof": time.time() * 1000, "updated": "2026-12-02T11:30Z", "summary_ru": SUMMARY, "events_48h": ["ADP 02.12 13:15 UTC", "ФРС 09.12"],
               "assets": [{"asset": "BTC", "direction": "нейтрально", "direction_72h": "шорт", "confidence": 50, "confidence_72h": 52}]},
              open(os.path.join(d, "market_view.json"), "w"), ensure_ascii=False)
    return d


def test_market_view_facts_words_levels_no_probabilities():
    from cnq.agents import channel as C
    mv = C.market_view_facts(_web())
    assert mv["lean_24h"] == "нейтрально" and mv["lean_72h"] == "слабо к снижению"
    assert mv["levels"][0] == "Ниже $58.9k — к снижению на оба срока" and all("(" not in x for x in mv["levels"]) and len(mv["levels"]) == 3
    assert mv["against"].startswith("Но мелкие") and mv["pro"].startswith("Продавцы не давят")
    assert "(52)" not in json.dumps(mv, ensure_ascii=False) and mv["events"][0] == "ADP 02.12 13:15 UTC"
    old = _web()
    j = json.load(open(os.path.join(old, "market_view.json")))
    j["asof"] = 1
    json.dump(j, open(os.path.join(old, "market_view.json"), "w"))
    assert C.market_view_facts(old) is None                                  # stale → the old system line


def test_verdict_variety_and_lint():
    from cnq.agents import channel as C
    mv = C.market_view_facts(_web())
    v1 = C.mv_verdict(mv, [])
    assert "слабо к снижению" in v1 and "$58.9k" in v1 and "(" not in v1
    v2 = C.mv_verdict(mv, [v1])
    assert not C.near_dup(v1, v2)
    v3 = C.mv_verdict(mv, [v1, v2])
    assert not C.near_dup(v3, v1) and not C.near_dup(v3, v2)
    ch = C.Channel(sqlite3.connect(":memory:"), _web())
    post = "<b>Итоги дня</b>\n\n<b>Вывод CRYPTO NOVA AI</b>\n" + v1
    assert any("повторяет вывод" in p for p in ch.lint(post, {"recent_verdicts": [v1]}))
    assert not any("повторяет вывод" in p for p in ch.lint(post, {"recent_verdicts": [v2]}))
    bad = "<b>Вывод CRYPTO NOVA AI</b>\nНа три дня слабо к снижению (52)."
    assert any("не сигнал" in p for p in ch.lint(bad, {"market_view": mv}))


def test_news_chase_line_at_most_once_a_week_and_recent_verdicts_read():
    from cnq.agents import channel as C
    ch = C.Channel(sqlite3.connect(":memory:"), _web())
    mv = C.market_view_facts(ch.out)
    item = {"title": "Новость", "summary": "Что-то случилось."}
    t1 = ch.template("news1", {"item": item, "market_view": mv, "recent_verdicts": [], "chase_used": False})
    assert "вдогонку" in t1
    ch.record("2026-12-02", "news1", t1)
    assert ch.chase_used_week() and ch.recent_verdicts()[0].startswith("На новость не торгуем вдогонку")
    t2 = ch.template("news2", {"item": item, "market_view": mv, "recent_verdicts": ch.recent_verdicts(), "chase_used": ch.chase_used_week()})
    assert "вдогонку" not in t2 and "слабо к снижению" in t2


def test_evening_template_uses_the_analyst():
    from cnq.agents import channel as C
    ch = C.Channel(sqlite3.connect(":memory:"), _web())
    mv = C.market_view_facts(ch.out)
    f = {"date": "2 декабря", "prices": {}, "market_view": mv, "recent_verdicts": [], "events": []}
    t = ch.template("evening", f)
    assert "Склон рынка" in C.verdict_of(t) and "вдогонку" not in t
