"""Chart-pattern risk flags (owner 03.12.2026 15:34: BTC built a descending triangle on the 4h from 19.11 — flat ~58k support tested
again and again under falling highs 64k → 61k — and broke down today; the quantum news was only the trigger, the system should have
flagged it in advance). Run hourly on the 4h and 1d candles of BTC / ETH / SOL (the server's velocity thread; web/patterns.json in CI).

Patterns (bars: [(t, o, h, l, c)], closed, oldest first; pivots = a low / high beyond the 2 bars on each side):
  • descending triangle — ≥ 3 pivot lows within 0.6 ATR of one flat support AND ≥ 3 strictly lower pivot highs after the first touch
    on a falling line; no close below the support before the break;
  • ascending triangle — the mirror: a flat resistance (≥ 3 pivot highs within 0.6 ATR) under ≥ 3 higher lows on a rising line;
  • weakening support — ≥ 3 touches of one support with each bounce (the highest high between two touches − the support) smaller.
Output per pattern: the levels (support / resistance, the line now), the height (the first lower high − the support), the measured
target (the height projected from the break), the status: forming / near (the close within 1% of the level) / broken_down / broken_up
(a CLOSE beyond the level by 0.1%, or beyond the line). A RISK FLAG only — no trade by itself; a confirmed break feeds the paper desks."""
from __future__ import annotations

TOL_ATR = 0.6
MIN_TOUCH = 3
NEAR_PCT = 1.0
BREAK_BUF = 0.001


def atr(rows: list, n: int = 14) -> float:
    tr = [max(r[2] - r[3], abs(r[2] - p[4]), abs(r[3] - p[4])) for p, r in zip(rows, rows[1:])]
    tr = tr[-n:]
    return sum(tr) / len(tr) if tr else 0.0


def pivots(rows: list, k: int = 2) -> tuple[list, list]:
    """(lows, highs): [(index, price)] — confirmed pivots only (k bars on each side)"""
    lo, hi = [], []
    for i in range(k, len(rows) - k):
        win = rows[i - k:i + k + 1]
        if rows[i][3] == min(r[3] for r in win) and sum(1 for r in win if r[3] == rows[i][3]) == 1:
            lo.append((i, rows[i][3]))
        if rows[i][2] == max(r[2] for r in win) and sum(1 for r in win if r[2] == rows[i][2]) == 1:
            hi.append((i, rows[i][2]))
    return lo, hi


def _flat(points: list, tol: float, side: str) -> list | None:
    """the largest cluster of pivot prices within tol of each other that ends with the latest such pivots → [(i, p)] or None"""
    best = None
    for j in range(len(points)):
        ref = points[j][1]
        cl = [(i, p) for i, p in points[j:] if abs(p - ref) <= tol]
        if len(cl) >= MIN_TOUCH and (best is None or len(cl) > len(best) or (len(cl) == len(best) and cl[0][0] < best[0][0])):
            best = cl
    return best


def _line(pts: list) -> tuple[float, float]:
    """least-squares line through [(i, p)] → (slope per bar, intercept)"""
    n = len(pts)
    mx = sum(i for i, _ in pts) / n
    my = sum(p for _, p in pts) / n
    sxx = sum((i - mx) ** 2 for i, _ in pts) or 1.0
    b = sum((i - mx) * (p - my) for i, p in pts) / sxx
    return b, my - b * mx


def _chain(pts: list, down: bool) -> list:
    """03.12 (the 58k triangle was missed): the longest strictly falling (down) / rising (up) chain of pivots in time order that
    ENDS at the latest pivot — a minor counter-pivot no longer breaks the line (64k → 62.2k → 61.5k → 60.7k)"""
    n = len(pts)
    if n == 0:
        return []
    best = [1] * n
    prev = [-1] * n
    tot = [p for _, p in pts]                     # tie-break: the outer envelope (the higher highs / lower lows)
    sg = 1 if down else -1
    for i in range(n):
        for j in range(i):
            ok = pts[j][1] > pts[i][1] if down else pts[j][1] < pts[i][1]
            if ok and (best[j] + 1 > best[i] or (best[j] + 1 == best[i] and sg * (tot[j] + pts[i][1]) > sg * tot[i])):
                best[i], prev[i] = best[j] + 1, j
                tot[i] = tot[j] + pts[i][1]
    i = n - 1
    out = []
    while i >= 0:
        out.insert(0, pts[i])
        i = prev[i]
    return out


def _run(pts: list, down: bool) -> list:
    """the longest strictly monotone tail of pivots (lower highs if down, higher lows if not)"""
    out = [pts[-1]] if pts else []
    for q in reversed(pts[:-1]):
        if (down and q[1] > out[0][1]) or (not down and q[1] < out[0][1]):
            out.insert(0, q)
        else:
            break
    return out


def detect(rows: list, tf: str = "4h", coin: str = "BTC", lookback: int = 120) -> list[dict]:
    """→ [pattern dicts] on the last `lookback` closed bars (the break, if any, is judged on the LAST closed bar)"""
    rows = rows[-lookback:]
    if len(rows) < 30:
        return []
    a = atr(rows)
    if a <= 0:
        return []
    tol = TOL_ATR * a
    body = rows[:-1]                                   # the pattern is drawn on the bars before the last one
    lo, hi = pivots(body)
    last = rows[-1]
    n = len(rows) - 1
    out = []
    for kind, flat_pts, other, down in (("descending_triangle", lo, hi, True), ("ascending_triangle", hi, lo, False)):
        cl = _flat(flat_pts, tol, "low" if down else "high")
        if not cl:
            continue
        level = sorted(p for _, p in cl)[len(cl) // 2]
        first = cl[0][0]
        # the flat level must hold on closes from its first touch to the bar before the last
        if any((down and r[4] < level * (1 - BREAK_BUF) - tol) or (not down and r[4] > level * (1 + BREAK_BUF) + tol) for r in body[first:]):
            continue
        cand = [q for q in other if q[0] >= first - 12]
        seq = _chain(cand, down)
        if len(seq) < MIN_TOUCH:
            continue
        (i0, p0), (i1, p1) = seq[0], seq[-1]                  # the line as drawn: through the first and the last pivot of the chain
        b = (p1 - p0) / max(1, i1 - i0)
        c0 = p0 - b * i0
        # no pivot of the other side clearly beyond the line (the line really caps / floors the price)
        if any((down and p > b * i + c0 + 1.5 * tol) or (not down and p < b * i + c0 - 1.5 * tol) for i, p in cand if i >= seq[0][0]):
            continue
        if (down and b >= 0) or (not down and b <= 0):
            continue
        if any((down and p <= level + tol) or (not down and p >= level - tol) for _, p in seq):
            continue
        line_now = b * n + c0
        height = abs(seq[0][1] - level)
        target = level - height if down else level + height
        cls = last[4]
        if down:
            status = ("broken_down" if cls < level * (1 - BREAK_BUF) else "broken_up" if cls > line_now
                      else "near" if (cls / level - 1) * 100 <= NEAR_PCT else "forming")
        else:
            status = ("broken_up" if cls > level * (1 + BREAK_BUF) else "broken_down" if cls < line_now
                      else "near" if (1 - cls / level) * 100 <= NEAR_PCT else "forming")
        out.append({"coin": coin, "tf": tf, "kind": kind, "level": round(level, 6), "touches": len(cl),
                    "line_now": round(line_now, 6), "line_pts": [[rows[i][0], round(p, 6)] for i, p in seq],
                    "touch_t": [rows[i][0] for i, _ in cl], "height": round(height, 6), "target": round(target, 6),
                    "status": status, "close": cls, "t": last[0], "since": rows[first][0],
                    "id": f"{coin}-{tf}-{kind[:4]}-{int(level)}-{rows[first][0] // 1000}"})
    # weakening bounces off one support
    cl = _flat(lo, tol, "low")
    if cl and len(cl) >= MIN_TOUCH:
        level = sorted(p for _, p in cl)[len(cl) // 2]
        bounces = [max(r[2] for r in body[i:j + 1]) - level for (i, _), (j, _) in zip(cl, cl[1:]) if j > i]
        tail = bounces[-(MIN_TOUCH - 1):]
        if len(tail) >= MIN_TOUCH - 1 and all(x > y for x, y in zip(tail, tail[1:])):
            cls = last[4]
            out.append({"coin": coin, "tf": tf, "kind": "weakening_support", "level": round(level, 6), "touches": len(cl),
                        "bounces": [round(x, 6) for x in bounces], "touch_t": [rows[i][0] for i, _ in cl],
                        "height": round(bounces[0], 6), "target": round(level - bounces[0], 6),
                        "status": "broken_down" if cls < level * (1 - BREAK_BUF) else "near" if (cls / level - 1) * 100 <= NEAR_PCT else "forming",
                        "close": cls, "t": last[0], "since": rows[cl[0][0]][0],
                        "id": f"{coin}-{tf}-weak-{int(level)}-{rows[cl[0][0]][0] // 1000}"})
    return out


KIND_RU = {"descending_triangle": "нисходящий треугольник", "ascending_triangle": "восходящий треугольник",
           "weakening_support": "поддержка слабеет (отскоки всё меньше)"}
STATUS_RU = {"forming": "формируется", "near": "цена у уровня (≤ 1%)", "broken_down": "ПРОБОЙ ВНИЗ (закрытие под уровнем)",
             "broken_up": "пробой вверх", }


def _n(x: float) -> str:
    return f"{x:,.6g}".replace(",", " ")


def text(p: dict) -> str:
    lvl = "сопротивление" if p["kind"] == "ascending_triangle" else "поддержка"
    s = (f"📐 {p['coin']} {p['tf']}: {KIND_RU[p['kind']]} — {STATUS_RU.get(p['status'], p['status'])}. {lvl} {_n(p['level'])} "
         f"({p['touches']} касания)")
    if p.get("line_now"):
        s += f", линия {'максимумов' if p['kind'] == 'descending_triangle' else 'минимумов'} сейчас {_n(p['line_now'])}"
    s += f"; высота {_n(p['height'])} → цель по фигуре {_n(p['target'])}. Цена {_n(p['close'])}."
    return s
