"""Re-entry watch (owner 03.12.2026 14:18–14:19: «Закрываем лонги, пока что останавливаем торговлю» + «keep watching… send a re-entry
proposal; he decides»). PROPOSAL ONLY — nothing re-opens automatically while the pause keys are set (fut_pause_1203, dca_real_1202
pause). Signals on BTC (config/owner_overrides.json spot_protect_1203 «reentry»):
  reclaim — the last CLOSED 4h bar closes above 52 200;
  oi_reset — BTC open interest ≥ 10% below its 3-day high (the liquidation flush done);
  funding — the current BTC perp funding is negative;
  higher_low — the latest 4h pivot low is above the previous one.
Confirmed rebound = the reclaim AND ≥ 2 of the other three. Then a proposal per coin (BTC + the closed longs ETH, SOL, DOT, DOGE, LTC):
entry zone (the last close down to 0.5 × ATR4h), stop under the coin's latest 4h pivot low − 0.3 × ATR, size by risk: 0.5% of the
account per coin, ≤ 2% in total, ×3 leverage at most — small and protective by default (it is the owner's money)."""
from __future__ import annotations

COINS = ["BTC", "ETH", "SOL", "DOT", "DOGE", "LTC"]
RISK_PER, RISK_TOTAL, MAX_LEV = 0.005, 0.02, 3


def atr(rows: list, n: int = 14) -> float:
    tr = [max(r[2] - r[3], abs(r[2] - p[4]), abs(r[3] - p[4])) for p, r in zip(rows, rows[1:])]
    tr = tr[-n:]
    return sum(tr) / len(tr) if tr else 0.0


def pivots_low(rows: list, k: int = 2) -> list:
    """(t, low) of the 4h pivot lows: a low below the k bars on each side (closed bars only)"""
    out = []
    for i in range(k, len(rows) - k):
        lo = rows[i][3]
        if all(lo < rows[j][3] for j in range(i - k, i + k + 1) if j != i):
            out.append((rows[i][0], lo))
    return out


def signals(btc4h: list, oi: list, funding: float | None, cfg: dict) -> dict:
    """btc4h: closed 4h bars [(t, o, h, l, c)]; oi: [(t, oi)] oldest first"""
    lvl = float(cfg.get("btc_reclaim_4h") or 52200)
    s = {"reclaim": bool(btc4h) and btc4h[-1][4] > lvl, "btc_close4h": btc4h[-1][4] if btc4h else None}
    if oi:
        hi = max(v for _, v in oi[-72:])
        chg = (oi[-1][1] / hi - 1) * 100 if hi else 0.0
        s["oi_vs_3d_high_pct"] = round(chg, 1)
        s["oi_reset"] = chg <= float(cfg.get("oi_reset_pct") or -10)
    else:
        s["oi_reset"] = False
    s["funding"] = funding
    s["funding_negative"] = funding is not None and funding < 0
    pl = pivots_low(btc4h)
    s["higher_low"] = len(pl) >= 2 and pl[-1][1] > pl[-2][1]
    s["pivot_lows"] = [round(x[1], 1) for x in pl[-2:]]
    s["confirmed"] = s["reclaim"] and sum(bool(s[k]) for k in ("oi_reset", "funding_negative", "higher_low")) >= 2
    return s


def proposal(bars4h: dict) -> list:
    out = []
    for c in COINS:
        rows = bars4h.get(c) or []
        if len(rows) < 20:
            continue
        a = atr(rows)
        last = rows[-1][4]
        pl = pivots_low(rows)
        piv = pl[-1][1] if pl else min(r[3] for r in rows[-12:])
        stop = piv - 0.3 * a
        if stop >= last * 0.995:
            continue
        lo_z = max(last - 0.5 * a, stop + 0.5 * a)
        dist = (lo_z + last) / 2
        stop_pct = (dist - stop) / dist * 100
        out.append({"coin": c, "zone": [round(lo_z, 6), round(last, 6)], "stop": round(stop, 6), "stop_pct": round(stop_pct, 2),
                    "risk_pct": RISK_PER * 100, "notional_pct": round(min(RISK_PER * 100 / stop_pct * 100, 100 * MAX_LEV / len(COINS)), 1)})
    return out


def _n(x: float) -> str:
    return f"{x:,.6g}".replace(",", " ")


def text(s: dict, props: list) -> str:
    head = (f"🔁 Сигналы на возврат подтверждены: BTC закрыл 4ч выше уровня ({_n(s['btc_close4h'])}), "
            f"OI {s.get('oi_vs_3d_high_pct')}% от 3-дневного максимума, фандинг {s.get('funding')}, более высокий минимум: "
            f"{'да' if s.get('higher_low') else 'нет'}.")
    lines = [f"{p['coin']}: вход {_n(p['zone'][0])}–{_n(p['zone'][1])}, стоп {_n(p['stop'])} (−{p['stop_pct']}%), риск {p['risk_pct']:g}% счёта "
             f"→ позиция ≈{p['notional_pct']:g}% счёта" for p in props]
    return "\n".join([head, "Предложение (только с вашего «да»; торговля на паузе, сама ничего не откроет; плечо ≤ ×3, риск всего ≤ 2%):"] + lines)
