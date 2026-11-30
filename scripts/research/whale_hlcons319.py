"""п. 319 (backlog): копия против позиций топ-трейдеров Hyperliquid (перпы), а не против ERC-20 потоков.

Заранее (до результатов), 30.11 03:30 Афин:
- «умные кошельки HL» = все счета Hyperliquid (src «hl»), которые изучение китов ведёт в data/whale_trades (04.11–30.11);
  так выборка не зависит от сегодняшнего рейтинга (в smart_money сейчас 17 лучших по P&L из них — это было бы заглядывание).
- позиция HL-счёта по монете живёт [open_t, close_t] закрытой сделки, а для ещё открытых — [первый снимок, последний снимок]
  из строк kind=open (asof). Позицию считаем по трейдеру и стороне (несколько ордеров одного трейдера = один голос).
- статус монеты для копии в момент её входа t (open_t трейдера) — без самого копируемого трейдера:
  «против» = на противоположной стороне ≥ 2 HL-счёта и их больше, чем на стороне копии;
  «за» = на стороне копии ≥ 2 и их больше, чем на противоположной; иначе «нет».
- выборка копий: все закрытые сделки всех отслеживаемых трейдеров (bn/okx/hl), доход = сторона × (exit/entry − 1) − 0.20%.
- зависимость: среднее по кластеру (трейдер, монета, день входа), t по кластерам (Welch).
- ворота (один вариант): ≥ 15 кластеров «против», разница («против» − остальные) < 0 в обеих половинах
  (04–16.11 / 17–30.11), t ≤ −2. «За» против «нет» — справочно, без решения.
- если пройдёт — только запись вперёд у стола (как п. 318), правила денег не меняются.
"""
import json, glob, collections, math, sys
from datetime import datetime, timezone

R = sys.argv[1] if len(sys.argv) > 1 else '.'
OUT = sys.argv[2] if len(sys.argv) > 2 else None
COST = 0.002
SPLIT = datetime(2026, 11, 17, tzinfo=timezone.utc).timestamp() * 1000

closed, seen = [], set()
snap = collections.defaultdict(lambda: [None, None])          # (trader, coin, side, entry) -> [first asof, last asof]
for f in sorted(glob.glob(f'{R}/data/whale_trades/*.jsonl')):
    for l in open(f):
        try:
            r = json.loads(l)
        except Exception:
            continue
        if r.get('kind') == 'closed':
            k = (r['trader'], r.get('id'), r.get('open_t'))
            if k in seen:
                continue
            seen.add(k)
            closed.append(r)
        elif r.get('kind') == 'open' and r.get('src') == 'hl' and r.get('asof'):
            k = (r['trader'], r['coin'], r['side'], round(float(r.get('entry') or 0), 6))
            s = snap[k]
            s[0] = r['asof'] if s[0] is None else min(s[0], r['asof'])
            s[1] = r['asof'] if s[1] is None else max(s[1], r['asof'])

iv = collections.defaultdict(list)                             # coin -> [(t0, t1, trader, side)]
for r in closed:
    if r.get('src') == 'hl' and r.get('open_t') and r.get('close_t'):
        iv[r['coin']].append((r['open_t'], r['close_t'], r['trader'], r['side']))
for (tr, coin, side, _e), (a, b) in snap.items():
    iv[coin].append((a, b, tr, side))
hl_traders = {x[2] for v in iv.values() for x in v}


def status(coin, side, t, me):
    L, S = set(), set()
    for a, b, tr, sd in iv.get(coin, ()):
        if tr == me or not (a <= t <= b):
            continue
        (L if sd == 'LONG' else S).add(tr)
    same, opp = (L, S) if side == 'LONG' else (S, L)
    if len(opp) >= 2 and len(opp) > len(same):
        return 'против'
    if len(same) >= 2 and len(same) > len(opp):
        return 'за'
    return 'нет'


rows = []
for r in closed:
    if not r.get('entry') or not r.get('exit') or not r.get('open_t') or r['coin'] not in iv:
        continue
    sg = 1 if r['side'] == 'LONG' else -1
    ret = sg * (r['exit'] / r['entry'] - 1) - COST
    if not math.isfinite(ret) or abs(ret) > 5:
        continue
    day = datetime.fromtimestamp(r['open_t'] / 1000, timezone.utc).strftime('%Y-%m-%d')
    rows.append(dict(tr=r['trader'], coin=r['coin'], side=r['side'], ret=ret, day=day, h=1 if r['open_t'] < SPLIT else 2,
                     st=status(r['coin'], r['side'], r['open_t'], r['trader'])))


def clusters(rs):
    cl = collections.defaultdict(list)
    for r in rs:
        cl[(r['tr'], r['coin'], r['day'])].append(r['ret'])
    return [sum(x) / len(x) for x in cl.values()]


def ms(v):
    n = len(v)
    if n < 2:
        return n, (v[0] if v else float('nan')), float('nan')
    m = sum(v) / n
    return n, m, math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1))


def cmp(a, b):
    va, vb = clusters(a), clusters(b)
    na, ma, sa = ms(va); nb, mb, sb = ms(vb)
    if na < 2 or nb < 2:
        return dict(n_a=na, n_b=nb, m_a=ma, m_b=mb, d=float('nan'), t=float('nan'))
    se = math.sqrt(sa ** 2 / na + sb ** 2 / nb)
    return dict(n_a=na, n_b=nb, m_a=round(ma * 100, 3), m_b=round(mb * 100, 3), d=round((ma - mb) * 100, 3),
                t=round((ma - mb) / se, 2) if se else float('nan'),
                win_a=round(sum(x > 0 for x in va) / na, 3), win_b=round(sum(x > 0 for x in vb) / nb, 3))


O = {'hl_traders': len(hl_traders), 'copies': len(rows), 'by_status': dict(collections.Counter(r['st'] for r in rows))}
for side in ('ALL', 'LONG', 'SHORT'):
    rs = [r for r in rows if side == 'ALL' or r['side'] == side]
    ag = [r for r in rs if r['st'] == 'против']; rest = [r for r in rs if r['st'] != 'против']
    O[side] = {'all': cmp(ag, rest),
               'h1': cmp([r for r in ag if r['h'] == 1], [r for r in rest if r['h'] == 1]),
               'h2': cmp([r for r in ag if r['h'] == 2], [r for r in rest if r['h'] == 2]),
               'ref_za_vs_net': cmp([r for r in rs if r['st'] == 'за'], [r for r in rs if r['st'] == 'нет'])}
a = O['ALL']
ok = (a['all']['n_a'] >= 15 and a['h1']['d'] < 0 and a['h2']['d'] < 0 and a['all']['t'] <= -2)
O['verdict'] = 'прошло' if ok else 'не прошло'
print(json.dumps(O, ensure_ascii=False, indent=1))
if OUT:
    json.dump(O, open(OUT, 'w'), ensure_ascii=False, indent=1)
