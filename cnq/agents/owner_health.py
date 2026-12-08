"""«Состояние системы» for the owner (09.11.2026, owner 21:40: «я сам ничего не понимаю, привести в порядок все сервисы»):
one row per service in plain Russian — what it does, when it last ran, 🟢 работает / 🟡 задержка / 🔴 сбой, and one line on what
to do when it is red. Built only from what the system already records: web/system_status.json (vip_feeds), web/engine.json,
web/gh_runs.json (scripts/ci_runs.py), file timestamps, the channel's sent posts (agents.sqlite channel_posts).
Writes web/owner_health.json — the owner-only card at the very top of cryptonova.vip."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
from zoneinfo import ZoneInfo

KYIV = ZoneInfo("Europe/Kyiv")
GREEN, YELLOW, RED, INFO = "ok", "delay", "fail", "info"
ICON = {GREEN: "🟢", YELLOW: "🟡", RED: "🔴", INFO: "⚪"}
WORD = {GREEN: "работает", YELLOW: "задержка", RED: "сбой", INFO: "ждёт подключения"}   # INFO never counts in «overall»
# a failed GitHub step that is GitHub's own trouble, not ours: it passes on the next run by itself
TRANSIENT = re.compile(r"set up job|checkout|setup-python|cache|restore|commit refreshed|push|upload|download|post |complete job", re.I)
ASK = "Напишите Claude: «проверь {x}» — он посмотрит журнал и починит."


def _load(out: str, name: str) -> dict:
    try:
        d = json.load(open(os.path.join(out, name), encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


_LIVE: dict = {}


def _live(out: str, name: str) -> dict:
    """10.11 (owner: «Ленты приложения» yellow all morning while the app was fresh): the pipeline reads its own checkout, made
    ~20 minutes before this step, while the server pushes app_home / engine / public_real / whales_live every 2–3 minutes. In the
    pipeline (GITHUB_ACTIONS) the newest pushed version is read from origin/main; elsewhere — the local file."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        import subprocess
        if "fetched" not in _LIVE:
            _LIVE["fetched"] = subprocess.run(["git", "fetch", "-q", "--depth=1", "origin", "main"], capture_output=True, timeout=60).returncode == 0
        if _LIVE["fetched"]:
            try:
                r = subprocess.run(["git", "show", f"FETCH_HEAD:web/{name}"], capture_output=True, timeout=30)
                if r.returncode == 0:
                    d = json.loads(r.stdout.decode("utf-8"))
                    if isinstance(d, dict):
                        return d
            except Exception:  # noqa: BLE001
                pass
    return _load(out, name)


def _ms(v) -> int | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return int(v if v > 1e12 else v * 1000) if v > 0 else None


def _age_min(t, now) -> float | None:
    t = _ms(t)
    return (now - t) / 60000 if t else None


def _by_age(t, now, ok_min, red_min) -> str:
    a = _age_min(t, now)
    return RED if a is None or a > red_min else YELLOW if a > ok_min else GREEN


def _comp(S: dict, key: str) -> dict:
    return next((c for c in S.get("components") or [] if isinstance(c, dict) and c.get("key") == key), {})


def _row(key, name, what, last, status, note, todo, now: int | None = None) -> dict:
    if status not in (GREEN, INFO) and not note:                 # 10.11: a yellow / red row always says why, in plain words
        a = _age_min(last, now or int(time.time() * 1000))
        note = (f"последнее обновление {int(a)} мин назад" if a is not None and a < 120 else
                f"последнее обновление {a / 60:.0f} ч назад" if a is not None else "нет отметки времени")
    return {"key": key, "name": name, "what": what, "last": _ms(last), "status": status, "icon": ICON[status], "word": WORD[status],
            "note": note, "todo": todo if status == RED else None}


def _gh(R: dict, key: str, now: int, ok_min: int, red_min: int, last_t=None) -> tuple[str, str, int | None]:
    """a workflow's state from its last finished runs: success → by age; the last one failed in a GitHub step (checkout, cache,
    push …) or after a success → «временный сбой GitHub, повторится сам»; two failures in a row → сбой"""
    runs = [r for r in (R.get("workflows") or {}).get(key) or [] if r.get("status") == "completed" and r.get("conclusion") != "cancelled"]
    if not runs:
        if not _ms(last_t):
            return YELLOW, "нет данных о запусках GitHub в этом прогоне", None
        return (_by_age(last_t, now, ok_min, red_min), "", _ms(last_t))
    last = runs[0]
    t = max(_ms(last_t) or 0, _ms(last.get("t_end")) or 0) or None
    if last.get("conclusion") == "success":
        return _by_age(t, now, ok_min, red_min), "", t
    step = last.get("failed_step") or ""
    two = len(runs) > 1 and runs[1].get("conclusion") == "failure"
    if not two and (not step or TRANSIENT.search(step)):
        return YELLOW, "временный сбой GitHub, повторится сам" + (f" (шаг «{step}»)" if step else ""), t
    if not two:
        return YELLOW, f"один запуск упал на шаге «{step}» — следующий обычно проходит", t
    return RED, f"два запуска подряд упали{f' на шаге «{step}»' if step else ''}", t


def build(out: str = "web", conn=None, now: int | None = None) -> dict:
    now = int(now or time.time() * 1000)
    kyiv = dt.datetime.fromtimestamp(now / 1000, KYIV)
    today = kyiv.strftime("%Y-%m-%d")
    S, E, R = _load(out, "system_status.json"), _live(out, "engine.json"), _load(out, "gh_runs.json")
    rows = []

    # 1. the real account's autopilot
    ap, pr = _comp(S, "autopilot"), _comp(S, "public_real")
    t_pr = _ms(_live(out, "public_real.json").get("asof")) or pr.get("last_ok")
    st = _by_age(t_pr, now, 35, 75)
    note = ""
    if ap.get("status") == "stopped":
        st, note = YELLOW, "включён глобальный стоп — новых ордеров нет, позиции держат свои стопы"
    elif ap.get("status") in ("stale", "error"):
        st, note = RED, ap.get("note_ru") or "замок автопилота не продлевается"
    rows.append(_row("autopilot", "Автопилот реального счёта (фьючерсы + спот)",
                     "Сам ведёт реальный счёт на OKX: открывает и закрывает сделки по сигналам системы, держит спот-ядро.",
                     t_pr, st, note, "Позиции при этом защищены стопами на бирже. " + ASK.format(x="автопилот на сервере"), now))
    # 1b. 11.11: every non-core spot coin must have its stop ON THE EXCHANGE — yellow when one is missing for over 15 minutes
    ss = [x for x in (_live(out, "public_real.json").get("spot_stops") or []) if isinstance(x, dict)]
    late = [x for x in ss if not x.get("ok") and x.get("since") and now - int(x["since"]) > 15 * 60_000]
    rows.append(_row("spot_stops", "Стопы спота на бирже",
                     "У каждой монеты спота вне ядра (BTC / ETH / SOL — без стопа) должен стоять защитный стоп-ордер на OKX.",
                     t_pr, YELLOW if late else st if st == RED else _by_age(t_pr, now, 35, 75),
                     ("нет стопа на бирже: " + ", ".join(x["sym"] for x in late) + " — причина в журнале автопилота") if late else
                     (f"стопы стоят: {', '.join(x['sym'] for x in ss if x.get('ok'))}" if any(x.get("ok") for x in ss) else ""),
                     "Монету без стопа защищает только проверка модели раз в 30 минут. " + ASK.format(x="стопы спота на OKX"), now))
    # 2. trader polling
    t_w = max(_ms(_live(out, "whales_live.json").get("asof")) or 0, _ms(_load(out, "whale_watch.json").get("asof")) or 0) or None
    rows.append(_row("traders", "Опрос трейдеров",
                     "Каждые несколько минут смотрит, что делают отобранные трейдеры, — отсюда сигналы для фьючерсов.",
                     t_w, _by_age(t_w, now, 45, 120), "", ASK.format(x="опрос трейдеров"), now))
    # 2b. 18.11 (owner): «Иван Тест 2 / 3 / 4: копирование» — from the server's own line in whales_live.json (no keys, masked names)
    wl = _live(out, "whales_live.json")
    lv = ((wl.get("desk") or {}).get("live") or {})
    t_l = _ms(lv.get("t")) or _ms(wl.get("asof"))
    srcs = [x for x in lv.get("sources") or [] if isinstance(x, dict)]
    on = [x for x in srcs if x.get("copy_on")]
    if "sources" not in lv:
        rows.append(_row("ivan_tests", "Иван Тест 2/3/4: копирование", "Копии тест-счетов Ивана на реальный счёт — только счета, у которых "
                         "владелец включил «Копировать на реальный счёт».", t_l, INFO, "автопилот ещё не публикует строку тест-счетов "
                         "(старая версия кода на сервере)", None, now))
    elif not on:
        why = {"нет файла": "на сервере автопилот не видит подключённых тест-счетов (нет файла счетов)",
               "нет доступа": "автопилот не может прочитать файл тест-счетов (нет доступа)",
               "файл повреждён": "файл тест-счетов не читается (повреждён)"}.get(lv.get("tests_file"))
        nos = int(lv.get("tests_on_no_slot") or 0)
        bad = why if lv.get("tests_file") not in (None, "ok") and int(lv.get("tests_n") or 0) == 0 else None
        rows.append(_row("ivan_tests", "Иван Тест 2/3/4: копирование", "Копии тест-счетов Ивана на реальный счёт — только счета, у которых "
                         "владелец включил «Копировать на реальный счёт».", t_l, YELLOW if nos else INFO,
                         (f"копирование включено у {nos} счёта, но номер счёта (2/3/4) не назначен" if nos else
                          bad or "копирование ни у одного тест-счёта не включено"), None, now))
    else:
        parts, worst = [], GREEN
        for x in on:
            nm = str(x.get("name") or x.get("id"))
            if x.get("read_ok") is False:
                parts.append(f"{nm} — ошибка чтения ({x.get('err') or 'без кода'})"); worst = YELLOW if worst != RED else worst
                if x.get("last_read_t") and now - int(x["last_read_t"]) > 60 * 60_000 or not x.get("last_read_t"):
                    worst = RED
            elif x.get("read_ok") is None:
                parts.append(f"{nm} — ещё не опрошен"); worst = YELLOW if worst == GREEN else worst
            elif not x.get("open_n"):
                parts.append(f"{nm} — нет позиций")
            else:
                parts.append(f"{nm} — позиций {x['open_n']}, наших копий {x.get('copies_n') or 0}")
        if not lv.get("follow_fresh", True):
            worst, parts = YELLOW, parts + ["список отбора устарел — новых копий нет"]
        st_ = worst if worst != GREEN else _by_age(t_l, now, 45, 120)
        rows.append(_row("ivan_tests", "Иван Тест 2/3/4: копирование", "Копии тест-счетов Ивана на реальный счёт — только счета, у которых "
                         "владелец включил «Копировать на реальный счёт».", t_l, st_, "; ".join(parts),
                         ASK.format(x="копирование тест-счетов Ивана"), now))
    # 3. the GitHub data pipeline
    t_site = max(_ms(_load(out, "status.json").get("time")) or 0, _ms(_load(out, "version.json").get("time")) or 0) or None
    st, note, t = _gh(R, "site", now, 75, 180, t_site)
    rows.append(_row("pipeline", "Конвейер данных (GitHub, раз в 30 минут)",
                     "Собирает новости, рынок, спот-портфель, отчёты и посты; затем обновляет сайт.", t, st, note,
                     ASK.format(x="конвейер данных site.yml"), now))
    # 4. publishing the panel
    st, note, t = _gh(R, "publish", now, 60, 180, R.get("pages_t"))
    if R.get("pages_t") and _age_min(R["pages_t"], now) is not None:
        st2 = _by_age(R["pages_t"], now, 60, 180)
        st = st2 if st == GREEN else st
    rows.append(_row("publish", "Публикация панели (сайт cryptonova.vip)",
                     "Выкладывает свежие данные на сайт — то, что вы видите на этой панели.", R.get("pages_t") or t, st, note,
                     ASK.format(x="публикацию сайта"), now))
    # 5. TG channel posts
    last_post, slots = None, set()
    if conn is not None:
        try:
            r = conn.execute("SELECT MAX(sent_at) FROM channel_posts").fetchone()
            last_post = r[0] if r else None
            slots = {s for (s,) in conn.execute("SELECT slot FROM channel_posts WHERE day=?", (today,)).fetchall()}
        except Exception:  # noqa: BLE001
            pass
    miss = [w for w, h in (("утренний", 9.5), ("вечерний", 22.25)) if kyiv.hour + kyiv.minute / 60 >= h
            and (("morning" if w == "утренний" else "evening") not in slots)]
    if conn is None:
        st, note = YELLOW, "нет данных о постах в этом прогоне"
    elif miss:
        st, note = RED, f"сегодня не вышел {' и '.join(miss)} пост"
    else:
        st, note = (GREEN if last_post else YELLOW), ""
    rows.append(_row("channel", "Посты в Telegram-канал",
                     "Утренний обзор, главные новости и вечерние итоги в канале @crypto_nova_news (с 23:00 до 08:00 тишина).",
                     last_post, st, note, ASK.format(x="посты в канал"), now))
    # 6. the morning report
    M = _live(out, "morning.json")
    if M.get("day") == today:
        st, note = (GREEN if M.get("audio") else YELLOW), ("" if M.get("audio") else "текст есть, озвучка не получилась")
    elif kyiv.hour < 7 or (kyiv.hour == 7 and kyiv.minute < 30):
        st, note = GREEN, "сегодняшний будет в 07:00"
    else:
        st, note = RED, "сегодняшний доклад не собран"
    rows.append(_row("morning", "Утренний доклад (07:00)", "Короткий доклад о ночи и счёте: пуш в приложение и голос.",
                     M.get("asof"), st, note, ASK.format(x="утренний доклад"), now))
    # 7. the researcher
    rc = _comp(S, "researcher")
    st = {"ok": GREEN, "stale": YELLOW}.get(rc.get("status"), RED) if rc else RED
    rows.append(_row("researcher", "Дежурный исследователь (раз в час)", "Раз в час проверяет рынок и сделки и пишет короткую запись в журнал дежурства.",
                     rc.get("last_ok"), st, "", ASK.format(x="дежурного исследователя"), now))
    # 8. the trading journal
    J = _load(out, "journal.json")
    jd = ((J.get("entries") or [{}])[0] or {}).get("date")
    yday = (kyiv - dt.timedelta(days=1)).strftime("%Y-%m-%d")
    st = GREEN if jd == today or (jd == yday and kyiv.hour < 11) else YELLOW if jd == yday else RED
    jt = int(dt.datetime.strptime(jd, "%Y-%m-%d").replace(hour=9, tzinfo=KYIV).timestamp() * 1000) if jd else None
    rows.append(_row("journal", "Дневник сделок (раз в сутки, ~09:00)", "Каждое утро записывает итог суток: счёт, сделки, что было важно.",
                     jt, st, "" if st == GREEN else f"последняя запись — {jd or 'нет'}", ASK.format(x="дневник сделок"), now))
    # 9. the app's feeds (the server engine)
    t_a = _ms(_live(out, "app_home.json").get("asof"))
    st = _by_age(t_a, now, 10, 30)
    if E.get("errors"):
        st = RED if st == RED else YELLOW
    rows.append(_row("feeds", "Ленты приложения (сервер, каждую минуту)", "Главный экран, сигналы и пуши приложения — их пересчитывает сервер.",
                     t_a, st, ("ошибки шагов: " + ", ".join(map(str, E["errors"]))[:120]) if E.get("errors") else "", ASK.format(x="сервер и ленты приложения"), now))
    # 10. NOVA chat and voice
    api, vc = _comp(S, "api"), _comp(S, "voice")
    st = {"ok": GREEN, "stale": YELLOW}.get(api.get("status"), RED) if api else YELLOW
    B = _load(out, "brief.json")
    note = ""
    bv = str(B.get("voice") or "")
    if st == GREEN and B and (not B.get("audio") or "ru-RU" not in bv):
        st, note = YELLOW, "голос отчёта запасной (не русский)" if B.get("audio") else "отчёт без озвучки"
    rows.append(_row("nova", "NOVA: чат и голос", "Отвечает на вопросы в приложении и озвучивает отчёты.",
                     api.get("last_ok") or vc.get("last_ok"), st, note, ASK.format(x="NOVA (API приложения /v2/health)"), now))
    # 11.11: «Питер (MT5)» — the MT5 bridge's heartbeat (API /v2/health → system_status api.peter); observation only
    pt = (api or {}).get("peter") or {}
    from cnq.api.peter import HB_STALE_MIN, gold_market_open
    hb = _ms(pt.get("last_hb"))
    mkt = gold_market_open(now)
    if not pt:
        st, note = YELLOW, "нет данных от API в этом прогоне"
    elif not pt.get("configured"):
        st, note = YELLOW, "токен моста ещё не создан — сервер создаст его сам после перезапуска API"
    elif not hb:                                 # 11.11: before his first heartbeat ever — information, not a delay
        st, note = INFO, "счёт ещё ни разу не подключался"
    elif mkt and _age_min(hb, now) > HB_STALE_MIN:
        st, note = YELLOW, f"нет связи с терминалом Golden Donut {int(_age_min(hb, now))} мин (рынок золота открыт)"
    else:
        st, note = GREEN, "" if mkt else "рынок золота закрыт"
    src = {"cloud": "облако MetaApi", "ea": "советник в терминале"}.get(pt.get("source"))
    if pt.get("cloud_set") and not hb:
        st, note = INFO, "облако подключено, первых данных ещё не было"
    elif pt.get("source") == "cloud" and st == YELLOW:
        note = f"облако MetaApi не отдаёт данные {int(_age_min(hb, now))} мин (рынок золота открыт)"
    row = _row("peter", "Golden Donut (MT5)", "Наблюдение за сделками трейдера по золоту в MetaTrader 5 — только чтение, без ордеров.",
               hb, st, note, ASK.format(x="подключение Golden Donut (MT5)"), now)
    row["source"] = src
    rows.append(row)
    worst = RED if any(r["status"] == RED for r in rows) else YELLOW if any(r["status"] == YELLOW for r in rows) else GREEN
    return {"asof": now, "overall": worst, "icon": ICON[worst], "rows": rows,
            "about_ru": "🟢 работает · 🟡 задержка (обычно проходит сама) · 🔴 сбой — нужна помощь · ⚪ ждёт подключения (не считается). Время — последний успешный запуск."}


def run(out: str = "web", conn=None, now: int | None = None, db_path: str = "data/agents.sqlite") -> dict:
    d = build(out, conn, now)
    if os.path.exists(db_path):                    # 29.11: in the pipeline this is the live database (channel_review)
        d = with_channel_blocks(d, db_path, now)
    tmp = os.path.join(out, "owner_health.json.tmp")
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, os.path.join(out, "owner_health.json"))
    return d


def with_stop_reasons(doc: dict, state: dict | None) -> dict:
    """11.11 (owner-only): the server, serving the sealed health file to the signed-in owner, adds the reason of every missing spot
    stop from its own autopilot state («spot_stop_missing» {coin: {t, why}}) — the raw OKX text never goes into a public file"""
    miss = (state or {}).get("spot_stop_missing") or {}
    if not isinstance(doc, dict) or not miss:
        return doc
    rows = []
    for r in doc.get("rows") or []:
        if isinstance(r, dict) and r.get("key") == "spot_stops":
            r = {**r, "reasons": [{"sym": c, "since": (v or {}).get("t"), "why": str((v or {}).get("why") or "")[:400]}
                                  for c, v in sorted(miss.items())],
                 "note": "нет стопа на бирже: " + "; ".join(f"{c} — {str((v or {}).get('why') or 'причина не записана')[:300]}"
                                                         for c, v in sorted(miss.items()))}
        rows.append(r)
    return {**doc, "rows": rows}


def with_ladder(doc: dict, state: dict | None) -> dict:
    """20.11 (owner-only): the server adds the owner's BTC ladder (levels, open / filled orders) from its autopilot state when it
    serves the sealed health file — the levels never go to a public file"""
    from cnq.execution import okx_ladder
    sm = okx_ladder.summary(state)
    if not isinstance(doc, dict) or not sm:
        return doc
    bad = sm["failed"] > 0
    st_ = YELLOW if bad else (GREEN if sm["status"] in ("open", "done") else INFO)
    lv = sorted({o["level"] for o in sm["orders"]}, reverse=True)
    note = (f"лестница {sm['status']}: ордеров открыто {sm['open']}, с исполнением {sm['filled_n']} на ${sm['filled_usd']:.2f} из "
            f"${sm['planned_usd']:.2f}; уровни BTC {', '.join(f'{x:,.0f}'.replace(',', ' ') for x in lv)}"
            + (f"; не выставлено: {sm['failed']}" + "".join(f" ({o['ccy']} {o['px']}: {o['why']})" for o in sm["orders"] if o["state"] == "failed")[:300] if bad else ""))
    row = _row("ladder", "Лестница BTC (решение владельца 20.11)", "Лимитные покупки ядра BTC / ETH / SOL у июльского минимума BTC; без стопов, "
               "срок 14 дней.", sm.get("placed_t"), st_, note, ASK.format(x="лестницу BTC"), int(time.time() * 1000))
    row["ladder"] = sm
    return {**doc, "rows": [r for r in doc.get("rows") or [] if r.get("key") != "ladder"] + [row]}


def with_probation(doc: dict, fut_state: dict | None, ov: dict | None = None) -> dict:
    """22.11 (owner 17:55, owner-only): Ivan on probation — the guard's state from the futures sleeve (paused or watching)"""
    from cnq.execution import ivan_probation as IP, owner_overrides
    c = IP.cfg(ov if ov is not None else owner_overrides.load())
    if not isinstance(doc, dict) or not c:
        return doc
    P = (fut_state or {}).get("ivan_probation") or {}
    paused = bool(P.get("paused"))
    note = (f"НОВЫЕ КОПИИ ИВАНА НА ПАУЗЕ: {P.get('why')} — открытые доживают со своими стопами; вернуть — только «да» владельца"
            if paused else "наблюдение: 3 убыточных закрытия подряд, PF 10 последних < 0,8 или просадка копий > 4% бюджета → пауза новых копий")
    row = _row("ivan_probation", "Иван на проверке (решение владельца 22.11)", "Только уменьшает риск: ставит на паузу новые копии Ивана.",
               P.get("t"), RED if paused else GREEN, note, ASK.format(x="проверку Ивана"), int(time.time() * 1000))
    row["probation"] = P
    return {**doc, "rows": [r for r in doc.get("rows") or [] if r.get("key") != "ivan_probation"] + [row]}


def with_risk_level(doc: dict, fut_state: dict | None, ov: dict | None = None) -> dict:
    """22.11 18:07 (owner-only): «Риск: X%» — the real risk per new copy now (the ladder of «halfrisk_1122») and its last change"""
    from cnq.execution import owner_overrides, risk_ladder as RL
    h = (ov if ov is not None else owner_overrides.load()).get("halfrisk_1122") or {}
    if not isinstance(doc, dict) or not h:
        return doc
    S = (fut_state or {}).get("risk_ladder") or {}
    lvl = RL.level(S) if h.get("ladder") else float(h.get("risk") or 0.01)
    last = (S.get("log") or [None])[-1]
    note = (f"риск на новую копию {lvl * 100:g}% бюджета фьючерсов, дневной стоп {RL.day_loss(lvl) * 100:g}%"
            + (f"; последняя смена {last['from'] * 100:g}% → {last['to'] * 100:g}%: {last['why']}" if last else "; смен ещё не было"))
    row = _row("risk_level", f"Риск: {lvl * 100:g}%", "Лестница риска 1% → 1,5% → 2% (решение владельца 22.11): вверх только после серии "
               "побед, вниз — сразу при ошибках.", (last or {}).get("t"), GREEN, note, ASK.format(x="лестницу риска"), int(time.time() * 1000))
    row["risk_ladder"] = {"level": lvl, "log": (S.get("log") or [])[-10:]}
    return {**doc, "rows": [r for r in doc.get("rows") or [] if r.get("key") != "risk_level"] + [row]}


def with_channel_blocks(doc: dict, db_path: str, now: int | None = None) -> dict:
    """29.11 (owner): a news-channel slot blocked by the pre-publish check twice in a row today (and not posted) → a red row with the
    problems the check found (from agents.sqlite channel_review, committed by the pipeline)"""
    import json as _j
    import sqlite3 as _sq
    if not isinstance(doc, dict):
        return doc
    try:
        c = _sq.connect(f"file:{db_path}?mode=ro", uri=True)
        day = time.strftime("%Y-%m-%d", time.gmtime(((now or int(time.time() * 1000)) + 2 * 3_600_000) / 1000))     # Kyiv day ≈ UTC + 2
        rows = c.execute("SELECT slot, time, log FROM channel_review WHERE day=? ORDER BY time", (day,)).fetchall()
        posted = {r[0] for r in c.execute("SELECT slot FROM channel_posts WHERE day=?", (day,)).fetchall()}
    except Exception:  # noqa: BLE001
        return doc
    by: dict = {}
    for slot, t, log in rows:
        try:
            L = _j.loads(log)
        except ValueError:
            continue
        by.setdefault(slot, []).append((t, L))
    bad = []
    for slot, evs in by.items():
        if slot in posted or slot.startswith("trade"):
            continue
        tail = [L for _t, L in evs[-2:]]
        if len(tail) == 2 and all(L.get("blocked") for L in tail):
            bad.append((slot, evs[-1][0], tail[-1].get("blocked")))
    if not bad:
        row = _row("channel_blocks", "Канал новостей: проверка перед публикацией", "Пост не вышел, если проверка дважды подряд его остановила.",
                   now or int(time.time() * 1000), GREEN, "сегодня слоты не блокировались дважды подряд", None, now)
    else:
        note = "; ".join(f"{s}: " + " | ".join(map(str, p or []))[:200] for s, _t, p in bad)
        row = _row("channel_blocks", "Канал новостей: проверка перед публикацией", "Пост не вышел, если проверка дважды подряд его остановила.",
                   max(t for _s, t, _p in bad), RED, "заблокировано дважды подряд — " + note, ASK.format(x="канал новостей"), now)
    return {**doc, "rows": [r for r in doc.get("rows") or [] if r.get("key") != "channel_blocks"] + [row]}


# 08.12: at the end of the module — above, it ran before with_channel_blocks existed (NameError every pipeline run since 29.11)
if __name__ == "__main__":
    import sqlite3
    c = None
    try:
        c = sqlite3.connect("data/agents.sqlite")
    except Exception:  # noqa: BLE001
        c = None
    for r in run("web", c)["rows"]:
        print(r["icon"], r["name"], "|", r["note"])
