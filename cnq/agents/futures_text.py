"""25.12 (owner 21:47: «не стратегия Криптонова AI, а Криптонова AI Futures… Закрыла 44 сделки, все 44 в плюс, 3,7 к бюджету
стратегии»): one place for the public name and the result lines of the strategy — % of its own budget, trade counts, Russian plurals.
Never a $ amount, never the mechanics. Read from public_real.json «strategy» (cnq/execution/public_real.strategy_pct)."""
from __future__ import annotations

LABEL = "CRYPTO NOVA AI Futures"


def pct1(v) -> str:
    v = round(float(v or 0.0), 1)
    return ("+" if v > 0 else "−" if v < 0 else "") + f"{abs(v):.1f}".replace(".", ",") + "%"


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    return one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def closed_phrase(n: int, wins: int) -> str:
    """«закрыто 44 сделки — все 44 в плюс» / «закрыта 1 сделка — в плюс» / «закрыто 9 сделок — в плюс 7 из 9»"""
    n, wins = int(n or 0), int(wins or 0)
    verb = plural(n, "закрыта", "закрыто", "закрыто")
    head = f"{verb} {n} {plural(n, 'сделка', 'сделки', 'сделок')}"
    if n == 1:
        return head + (" — в плюс" if wins == 1 else " — в минус")
    return head + (f" — все {n} в плюс" if wins == n else f" — в плюс {wins} из {n}")


def week_line(sg: dict, prev: bool = False) -> str | None:
    """«CRYPTO NOVA AI Futures за неделю: закрыто 44 сделки — все 44 в плюс, +3,7% к бюджету стратегии»; None without trades"""
    k = "prev" if prev else "week"
    n = int((sg or {}).get(f"{k}_n") or 0)
    if not sg or not n or sg.get(f"{k}_pct") is None:
        return None
    return f"{LABEL} за неделю: {closed_phrase(n, sg.get(f'{k}_wins') or 0)}, {pct1(sg[f'{k}_pct'])} к бюджету стратегии"


def counts(n, wins, losses=None) -> str:
    """«8 сделок: в плюс 8, в минус 0» (26.12 owner: «количество сделок… сколько в плюс, сколько в минус, сколько процентов»)"""
    n, wins = int(n or 0), int(wins or 0)
    losses = int(losses) if losses is not None else n - wins
    return f"{n} {plural(n, 'сделка', 'сделки', 'сделок')}: в плюс {wins}, в минус {losses}"


def day_line(sg: dict) -> str:
    """26.12 (owner, 08:03: «надо количество сделок писать… детальнее… это наша самая сильная часть и визитная карточка»):
    <b>CRYPTO NOVA AI Futures</b>
    — за сутки: 8 сделок: в плюс 8, в минус 0 · +0,5%
    — с понедельника: 48 сделок: в плюс 48, в минус 0 · +3,9% к бюджету стратегии
    Older writers without day_wins: the day keeps only the % and the count."""
    dn = int(sg.get("day_n") or 0)
    if "day_wins" in sg:
        d = f"{counts(dn, sg.get('day_wins'), sg.get('day_losses'))} · {pct1(sg.get('day_pct'))}" if dn else f"сделок не было · {pct1(sg.get('day_pct'))}"
    else:
        d = f"{dn} {plural(dn, 'сделка', 'сделки', 'сделок')} · {pct1(sg.get('day_pct'))}" if dn else f"сделок не было · {pct1(sg.get('day_pct'))}"
    wn = int(sg.get("week_n") or 0)
    w = (f"{counts(wn, sg.get('week_wins'), sg.get('week_losses'))} · {pct1(sg.get('week_pct'))}" if wn
         else f"сделок не было · {pct1(sg.get('week_pct'))}")
    return f"<b>{LABEL}</b>\n— за сутки: {d}\n— с понедельника: {w} к бюджету стратегии"
