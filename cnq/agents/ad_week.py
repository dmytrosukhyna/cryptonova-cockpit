"""25.12 (owner 21:47: «раз в неделю нам нужно делать какую-то рекламу… генерировать картинку, сколько в плюс, сделок, процентов…
со ссылкой на приложение, с разъяснением, что вы можете просто на собственном биржевом счете начать копировать»): the weekly ad of
«CRYPTO NOVA AI Futures» for the channel — Monday 11–13 Kyiv, the finished week Mon–Sun (public_real.json «strategy» prev_*; a forced
send uses the week so far). A 1080×1350 PNG card (HTML → Playwright / Chromium on the runner) + a short caption. % and counts only,
never $, never the mechanics. No trades or numbers older than 3 h → no ad."""
from __future__ import annotations

import datetime as dt
import html as H
import os

from . import futures_text as FT

# 25.12 (coordinator): «абсолютно бесплатно» only after the owner confirms the OKX lead profit-share setting — one constant to change
FREE_RU = "подключение бесплатное"
DISCLAIMER_RU = "Прошлые результаты не гарантируют будущих. Торговля криптовалютой связана с риском."
MAX_AGE_MS = 3 * 3_600_000
W, HGT = 1080, 1350


def week_stats(sg: dict | None, now_ms: int, current: bool = False) -> dict | None:
    """{n, wins, pct, d0, d1 (ms)} of the finished week (prev_*) or, forced, of the week so far; None when it can not be said"""
    if not isinstance(sg, dict) or now_ms - float(sg.get("asof") or 0) > MAX_AGE_MS:
        return None
    k = "week" if current else "prev"
    n, pct, d0 = int(sg.get(f"{k}_n") or 0), sg.get(f"{k}_pct"), sg.get(f"{k}_from")
    if not n or pct is None or not d0:
        return None
    d1 = now_ms if current else int(d0) + 7 * 86_400_000 - 60_000
    return {"n": n, "wins": int(sg.get(f"{k}_wins") or 0), "pct": float(pct), "d0": int(d0), "d1": int(d1), "current": current}


def _dates(s: dict, tz) -> str:
    a, b = (dt.datetime.fromtimestamp(x / 1000, tz) for x in (s["d0"], s["d1"]))
    return f"{a:%d.%m}–{b:%d.%m.%Y}"


def caption(s: dict, tz, copy_url: str | None, app_url: str) -> str:
    """the photo caption (≤ 1024 visible characters): the result, how it works, how to connect, the app, the disclaimer"""
    head = f"<b>{FT.LABEL} · {'неделя' if not s['current'] else 'неделя на сегодня'} {_dates(s, tz)}</b>"
    res = f"{FT.closed_phrase(s['n'], s['wins']).capitalize()}, <b>{FT.pct1(s['pct'])}</b> к бюджету стратегии."
    how = "Система CRYPTO NOVA AI торгует сама — 24/7, без выходных, на реальном счёте."
    parts = [head, res, how]
    if copy_url:
        parts.append(f"Подключите стратегию на собственном биржевом счёте через копи-трейдинг OKX — {FREE_RU}: "
                     f"<a href=\"{H.escape(copy_url, quote=True)}\">профиль на OKX</a>")
    parts.append(f"Приложение CRYPTO NOVA AI: <a href=\"{H.escape(app_url, quote=True)}\">App Store</a>")
    parts.append(DISCLAIMER_RU)
    return "\n\n".join(parts)


def card_html(s: dict, tz) -> str:
    n, wins = s["n"], s["wins"]
    side = 64 if n <= 40 else 52 if n <= 70 else 40 if n <= 120 else 28
    cells = "".join(f'<i class="{"w" if i < wins else "l"}"></i>' for i in range(min(n, 240)))
    pct = FT.pct1(s["pct"])
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:{W}px;height:{HGT}px;background:radial-gradient(ellipse at 20% 0%,#0f3b2a 0%,#07110d 45%,#050807 100%);color:#e9f5ee;
 font-family:"Inter","Helvetica Neue","DejaVu Sans",Arial,sans-serif;padding:84px 80px;display:flex;flex-direction:column}}
.brand{{font-size:40px;font-weight:800;letter-spacing:6px}} .brand b{{color:#2ee88b}}
.label{{margin-top:14px;font-size:28px;color:#9cc7b1;letter-spacing:1px}}
.big{{margin-top:70px;font-size:220px;font-weight:900;line-height:1;color:#2ee88b;letter-spacing:-6px}}
.sub{{margin-top:14px;font-size:38px;color:#cfe9dc}}
.pct{{margin-top:48px;font-size:120px;font-weight:800;color:#fff}} .pct small{{display:block;font-size:32px;font-weight:500;color:#9cc7b1;margin-top:8px}}
.grid{{margin-top:56px;display:flex;flex-wrap:wrap;gap:12px;max-height:330px;overflow:hidden}}
.grid i{{width:{side}px;height:{side}px;border-radius:10px;display:block}} .grid i.w{{background:#2ee88b;box-shadow:0 0 18px rgba(46,232,139,.35)}}
.grid i.l{{background:#3a4440}}
.foot{{margin-top:auto;display:flex;justify-content:space-between;font-size:28px;color:#9cc7b1}}
</style></head><body>
<div class="brand">CRYPTO NOV<b>Λ</b> AI</div>
<div class="label">{H.escape(FT.LABEL)} · реальный счёт</div>
<div class="big">{wins}/{n}</div>
<div class="sub">{"сделок закрыто в плюс" if wins != 1 else "сделка закрыта в плюс"}</div>
<div class="pct">{H.escape(pct)}<small>к бюджету стратегии за неделю</small></div>
<div class="grid">{cells}</div>
<div class="foot"><span>{H.escape(_dates(s, tz))}</span><span>24/7 · без выходных</span></div>
</body></html>"""


def render(html: str, path: str) -> str | None:
    """HTML → PNG with Playwright / Chromium; None when the browser is not there (tests, a runner without it) — never raises"""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:  # noqa: BLE001
        return None
    try:
        with sync_playwright() as p:
            exe = os.environ.get("CNQ_CHROME")
            try:
                b = p.chromium.launch(**({"executable_path": exe} if exe else {}))
            except Exception:  # noqa: BLE001 — no bundled Chromium: a system Chrome, when there is one
                b = next((p.chromium.launch(executable_path=c) for c in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser")
                          if os.path.exists(c)), None)
                if b is None:
                    return None
            pg = b.new_page(viewport={"width": W, "height": HGT})
            pg.set_content(html)
            pg.screenshot(path=path, full_page=False)
            b.close()
        return path if os.path.exists(path) else None
    except Exception:  # noqa: BLE001
        return None
