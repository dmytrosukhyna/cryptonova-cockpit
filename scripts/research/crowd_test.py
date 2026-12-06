"""«Толпа vs крупные» — the depth probe and the tester of the owner's crowd hypotheses (06.12 20:50; research only).
  probe — how far back each source goes: Binance futures/data (crowd, top accounts, top positions, OI, taker) at 5m / 1h / 4h and
          OKX rubik long-short-account-ratio at 5m / 1H / 1D (paged back until the source stops) → docs/research/crowd_depth.md.
  test  — the ledger's crowd rows (templates crowd_extreme / crowd_surge / crowd_div, pre-registered in research_loop.TEMPLATES) on
          ALL the history there is: Binance 1h (≤ 30 days) ∪ the server's own 5-minute log at 1 h (GET /v2/diag/crowd_hist), the price
          from OKX 1H candles. Same windows as the loop: holdout = the last 90 days of the data, «12m» / «2y» = before it; same exit A
          as the loop (loop_test.sim_side). Too little history before the holdout → «мало данных (история N дней)», and the row is
          re-tested every week (research-crowd.yml) as the log fills. BH over the family «crowd».
  register — writes the 9 pre-registered rows (H1–H3 × BTC / ETH / SOL, source owner) once.
Exchange data only inside GitHub Actions. Usage: crowd_test.py probe|test|register"""
import datetime as dt
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cnq.agents import crowd as C  # noqa: E402
from cnq.agents import research_loop as RL  # noqa: E402

H, DAY = 3_600_000, 86_400_000
SERVER = "https://app.crypto-capital.app"


def _get(url):
    for _ in range(3):
        try:
            return C.http_get(url, timeout=25)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(1.5)
    raise err  # noqa: F821


def probe():
    now = int(time.time() * 1000)
    lines = ["# Толпа vs крупные: глубина истории источников", "", f"Проверено {dt.datetime.utcfromtimestamp(now / 1000):%d.%m.%Y %H:%M} UTC "
             "(листаем назад, пока источник отдаёт данные).", "", "| Источник | Метрика | Период | Самая ранняя точка | Дней | Точек |", "|---|---|---|---|---|---|"]
    res = {}
    for per, step in (("5m", 300_000), ("1h", H), ("4h", 4 * H)):
        for m in C.BN_EP:
            acc, end, err = {}, now, None
            for _ in range(60):
                try:
                    page = C.bn_series("BTC", m, per, 500, end=end, http=_get)
                except Exception as e:  # noqa: BLE001
                    err = f"{type(e).__name__}: {str(e)[:60]}"
                    break
                if not page or min(page) >= end:
                    break
                acc.update(page)
                end = min(page) - 1
                time.sleep(0.2)
            first = min(acc) if acc else None
            res[f"binance {m} {per}"] = {"first": first, "n": len(acc), "err": err}
            lines.append(f"| Binance | {m} | {per} | {dt.datetime.utcfromtimestamp(first / 1000):%d.%m.%Y %H:%M} " if first else f"| Binance | {m} | {per} | — ")
            lines[-1] += f"| {round((now - first) / DAY, 1) if first else '—'} | {len(acc)}{' · ошибка ' + err if err else ''} |"
    for per in ("5m", "1H", "1D"):
        acc, end, err = {}, now, None
        for _ in range(80):
            try:
                page = C.okx_crowd("BTC", per, http=_get, end=end)
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}: {str(e)[:60]}"
                break
            if not page or min(page) >= end:
                break
            acc.update(page)
            end = min(page)
            time.sleep(0.25)
        first = min(acc) if acc else None
        res[f"okx crowd {per}"] = {"first": first, "n": len(acc), "err": err}
        lines.append((f"| OKX rubik | long-short-account-ratio | {per} | {dt.datetime.utcfromtimestamp(first / 1000):%d.%m.%Y %H:%M} " if first else
                      f"| OKX rubik | long-short-account-ratio | {per} | — ") + f"| {round((now - first) / DAY, 1) if first else '—'} | {len(acc)}{' · ошибка ' + err if err else ''} |")
    lines += ["", "Наш сервер пишет все метрики каждые 5 минут с 06.12.2026 (cnq/api/crowd.py) — это и будет глубокая история."]
    os.makedirs("docs/research", exist_ok=True)
    with open("docs/research/crowd_depth.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("::notice title=crowd depth::" + json.dumps({k: (round((now - v["first"]) / DAY, 1) if v["first"] else v["err"]) for k, v in res.items()})[:1500], flush=True)


def register():
    have = {r["id"] for r in RL.load()}
    rows = []
    day = dt.datetime.now(dt.timezone(dt.timedelta(hours=2))).strftime("%Y-%m-%d")
    for coin in C.COINS:
        for hid, tpl, p in (("H1", "crowd_extreme", {"pct": 10, "hold": 24}), ("H2", "crowd_surge", {"x": 3, "hold": 24}),
                            ("H3", "crowd_div", {"y": 3, "hold": 24}),
                            # 06.12 21:10: Binance answers 451 from GitHub runners and keeps 30 days; OKX rubik keeps 1D ≈ 3 years and
                            # 1H ≈ 60 days → the same rules on the OKX crowd, pre-registered before their first test
                            ("H1o", "crowd_extreme", {"pct": 10, "hold": 24, "src": "okx1D"}), ("H2o", "crowd_surge", {"x": 3, "hold": 24, "src": "okx1H"})):
            rid = f"crowd1206_{hid}_{coin}"
            if rid in have:
                continue
            p = {"coin": coin, **p}
            title = RL.TEMPLATES[tpl].format(**p) + ({"okx1D": " · толпа по OKX, дневные данные", "okx1H": " · толпа по OKX, часовые данные"}.get(p.get("src"), ""))
            rows.append({"id": rid, "source": "owner", "family": RL.FAMILY_OF[tpl], "template": tpl, "params": p, "date": day,
                         "title": title, "verdict": "не проверено",
                         "note_ru": "владелец 06.12 20:50: индикатор «толпа» (видео о розничных счетах лонг/шорт против цены)"})
    RL.append(rows)
    print(f"::notice title=crowd register::{len(rows)} rows; {RL.publish(RL.load())['line_ru']}", flush=True)


def okx_history(coin, per):
    """{hour t: {crowd}} from OKX rubik (1H ≈ 60 days, 1D ≈ 3 years); a value is used only from the END of its period (stamp + period),
    spread over every hour until the next one is known"""
    step = {"1H": H, "1D": DAY}[per]
    acc, end = {}, int(time.time() * 1000)
    for _ in range(80):
        try:
            page = C.okx_crowd(coin, per, http=_get, end=end)
        except Exception as e:  # noqa: BLE001
            print(f"::warning title=crowd okx {coin} {per}::{type(e).__name__}", flush=True)
            break
        if not page or min(page) >= end:
            break
        acc.update(page)
        end = min(page)
        time.sleep(0.25)
    S = {}
    ks = sorted(acc)
    for i, t in enumerate(ks):
        known = t + step
        nxt = ks[i + 1] + step if i + 1 < len(ks) else known + step
        for h in range(known // H * H, nxt, H):
            S[h] = {"crowd": acc[t]}
    return S


def history(coin, src=None):
    """{hour t: {crowd, top_pos}} from Binance 1h (≤ 30 days) ∪ the server log — or, for the OKX variants, OKX rubik; price bars OKX 1H"""
    now = int(time.time() * 1000)
    S = {}
    if src in ("okx1H", "okx1D"):
        S = {t + H: v for t, v in okx_history(coin, src[3:]).items()}      # trades() reads hour x at stamp x + 1h
    for m in (("crowd", "top_pos") if not src else ()):
        end = now
        for _ in range(4):
            try:
                page = C.bn_series(coin, m, "1h", 500, end=end, http=_get)
            except Exception as e:  # noqa: BLE001
                print(f"::warning title=crowd binance {coin} {m}::{type(e).__name__}", flush=True)
                break
            if not page or min(page) >= end:
                break
            for t, v in page.items():
                S.setdefault(t // H * H, {})[m] = v
            end = min(page) - 1
            time.sleep(0.2)
    try:
        if src:
            raise LookupError("okx variant")
        sv = _get(SERVER + "/v2/diag/crowd_hist")
        cols = sv.get("cols") or []
        for r in (sv.get("coins") or {}).get(coin) or []:
            d = dict(zip(cols, r))
            x = S.setdefault(int(d["t"]) // H * H, {})
            for m in ("crowd", "top_pos"):
                if d.get(m) is not None:
                    x.setdefault(m, d[m])
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        print(f"::warning title=crowd server log::{type(e).__name__}", flush=True)
    bars, after = {}, now + H
    t_min = min(S) - 40 * DAY if S else now - 60 * DAY
    for _ in range(400):
        d = (_get(f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar=1H&limit=100&after={after}") or {}).get("data") or []
        if not d:
            break
        for r in d:
            if str(r[8] if len(r) > 8 else "1") == "1":
                bars[int(r[0])] = (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]))
        after = min(int(r[0]) for r in d)
        if after <= t_min:
            break
        time.sleep(0.12)
    return S, [bars[k] for k in sorted(bars)]


def trades(hyp, S, bars):
    """the pre-registered crowd rule on hourly bars → [(entry t, R)]; the crowd value of hour t is the one known at its close"""
    import exit_ladder as EX
    import loop_test as LT
    p = hyp.get("params") or {}
    tpl = hyp["template"]
    t = [b[0] for b in bars]
    import numpy as np
    o, h, l, c = (np.array([b[k] for b in bars], dtype=float) for k in (1, 2, 3, 4))
    crowd = [S.get(x + H, {}).get("crowd") for x in t]          # Binance stamps the period END; the bar [x, x+1h) ↔ stamp x+1h
    top = [S.get(x + H, {}).get("top_pos") for x in t]
    out, busy = [], -1
    for i in range(30, len(c) - 75):
        if i <= busy or crowd[i] is None:
            continue
        long = None
        if tpl == "crowd_extreme":
            win = [x for x in crowd[max(0, i - 720):i + 1] if x is not None]
            if len(win) < 168:                                  # ≥ 7 days of the crowd before an extreme can be named
                continue
            pc = 100 * (sum(1 for x in win if x < crowd[i]) + 0.5 * sum(1 for x in win if x == crowd[i])) / len(win)   # mid-rank: a flat crowd is no extreme
            if pc >= 100 - p.get("pct", 10):
                long = False
            elif pc <= p.get("pct", 10):
                long = True
        elif tpl in ("crowd_surge", "crowd_div"):
            if i < 4 or crowd[i - 4] is None:
                continue
            dc = crowd[i] - crowd[i - 4]
            if tpl == "crowd_surge":
                dp = c[i] / c[i - 4] - 1
                if dc >= p.get("x", 3) and dp < 0:
                    long = False
                elif dc <= -p.get("x", 3) and dp > 0:
                    long = True
            else:
                if top[i] is None or top[i - 4] is None:
                    continue
                dt_ = top[i] - top[i - 4]
                if dc * dt_ < 0 and abs(dc - dt_) >= p.get("y", 3):
                    long = dt_ > 0
        if long is None:
            continue
        a = EX.atr_at(h, l, c, i)
        stop = (o[i + 1] - 1.5 * a) if long else (o[i + 1] + 1.5 * a)
        r = LT.sim_side(o, h, l, c, i + 1, long, stop, a)
        if r is not None and math.isfinite(r):
            out.append((t[i + 1], r))
            busy = i + min(int(p.get("hold", 24)), 72)
    return out


def test():
    import loop_test as LT
    cur = RL.latest(RL.load())
    rows = [h for h in cur.values() if str(h.get("template", "")).startswith("crowd_") and h.get("verdict") != "дубль"]
    cache, new = {}, []
    now = int(time.time() * 1000)
    for h in rows:
        coin = (h.get("params") or {}).get("coin", "BTC")
        src = (h.get("params") or {}).get("src")
        if (coin, src) not in cache:
            cache[(coin, src)] = history(coin, src)
        S, bars = cache[(coin, src)]
        days = round((max(S) - min(S)) / DAY, 1) if S else 0
        xs = trades(h, S, bars)
        t_end = bars[-1][0] if bars else now
        t_hold = t_end - RL.HOLDOUT_DAYS * DAY
        t_2y, t_12 = t_hold - 730 * DAY, t_hold - 365 * DAY
        w = {"2y": LT.stats([x for x in xs if t_2y <= x[0] < t_hold]), "12m": LT.stats([x for x in xs if t_12 <= x[0] < t_hold]),
             "holdout": LT.stats([x for x in xs if x[0] >= t_hold]), "all": LT.stats(xs)}
        rec = {"id": h["id"], "tested": now, "history_days": days, "windows": w, "n": w["2y"]["n"], "avg_r": w["2y"]["avg_r"], "t": w["2y"]["t"],
               "sd": w["2y"].get("sd")}
        if w["2y"]["t"] is None:
            rec["verdict"] = f"мало данных (история {days:g} дн.; до отложенных 90 дней сделок {w['2y']['n']}) — перепроверка каждую неделю"
            rec["t"] = None
        new.append(rec)
    RL.append(new)
    rows2 = list(RL.latest(RL.load()).values())
    passed = RL.bh_pass(rows2)
    fin = []
    for r in rows2:
        if str(r.get("template", "")).startswith("crowd_") and r.get("t") is not None:
            v = RL.verdict(r, passed)
            if v != r.get("verdict"):
                fin.append({"id": r["id"], "verdict": v, **({"state": "paper", "paper_since": now} if v == "прошла" and not r.get("state") else {})})
    RL.append(fin)
    doc = RL.publish(RL.load())
    for r in new:
        print(f"::notice title=crowd {r['id']}::" + json.dumps({k: r.get(k) for k in ("history_days", "verdict", "n", "avg_r", "t")} |
                                                            {"all": r["windows"]["all"]}, ensure_ascii=False)[:600], flush=True)
    print(f"::notice title=crowd tests::{len(new)} tested; {doc['line_ru']}", flush=True)


if __name__ == "__main__":
    {"probe": probe, "test": test, "register": register}[sys.argv[1]]()
