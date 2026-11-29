"""п. 313 (backlog): лонг-копия против ончейна.

Заранее (до результатов), 29.11 21:20 Афин:
- выборка: все закрытые сделки отслеживаемых трейдеров в data/whale_trades/*.jsonl (04.11–29.11),
  только монеты, которые хоть раз были в списке smart_money (data/smart_money/watchlist/*.json);
  отдельно — сделки трейдеров закреплённого списка (proxy стола «Киты»; сам стол хранит 20 закрытых).
- статус монеты на момент входа = статус в последнем дневном снимке с asof <= open_t (без заглядывания).
- группы лонгов: «продают» против остальных лонгов; доход = exit/entry − 1 − 0.20% издержек.
- зависимость: среднее по кластеру (трейдер, монета, день входа), t по кластерам.
- ворота: ≥ 15 кластеров в группе, разница («продают» − остальные) < 0 в обеих половинах
  (04–16.11 / 17–29.11), t ≤ −2. Один вариант. Шорты — справочно.
"""
import json, glob, collections, math, os, sys
from datetime import datetime, timezone
R = sys.argv[1] if len(sys.argv) > 1 else '.'
snaps = []
for f in sorted(glob.glob(f'{R}/data/smart_money/watchlist/*.json')):
    j = json.load(open(f))
    snaps.append((j['asof'], {t['symbol']: t['status'] for t in j['tokens']}))
snaps.sort()
watched = set(s for _, m in snaps for s in m)
FOLLOW = {'慢就是快Mike8', '法兰西基金', '背道而驰', 'BTC杰师傅', 'Иван'}
def status(sym, t):
    st = None
    for a, m in snaps:
        if a > t: break
        st = m.get(sym)
    return st
rows = []; seen = set()
for f in sorted(glob.glob(f'{R}/data/whale_trades/*.jsonl')):
    for l in open(f):
        r = json.loads(l)
        if r.get('kind') != 'closed' or r['coin'] not in watched: continue
        k = (r['trader'], r['id'])
        if k in seen: continue
        seen.add(k)
        if not r.get('entry') or not r.get('exit'): continue
        st = status(r['coin'], r['open_t'])
        if st is None: continue
        sgn = 1 if r['side'] == 'LONG' else -1
        ret = sgn * (r['exit'] / r['entry'] - 1) - 0.002
        day = datetime.fromtimestamp(r['open_t'] / 1000, timezone.utc).strftime('%Y-%m-%d')
        rows.append(dict(tr=r['trader'], name=r.get('name'), coin=r['coin'], side=r['side'], st=st, ret=ret, day=day))
def stats(rs):
    cl = collections.defaultdict(list)
    for r in rs: cl[(r['tr'], r['coin'], r['day'])].append(r['ret'])
    v = [sum(x) / len(x) for x in cl.values()]
    n = len(v)
    if n < 2: return n, len(rs), (v[0] if v else float('nan')), float('nan'), float('nan'), len({c[0] for c in cl})
    m = sum(v) / n; sd = math.sqrt(sum((x - m) ** 2 for x in v) / (n - 1))
    return n, len(rs), m, (m / (sd / math.sqrt(n)) if sd else float('nan')), sum(x > 0 for x in v) / n, len({c[0] for c in cl})
def diff(a, b):
    na, _, ma, ta, _, _ = stats(a); nb, _, mb, tb, _, _ = stats(b)
    # Welch по кластерам
    def cv(rs):
        cl = collections.defaultdict(list)
        for r in rs: cl[(r['tr'], r['coin'], r['day'])].append(r['ret'])
        return [sum(x) / len(x) for x in cl.values()]
    va, vb = cv(a), cv(b)
    if len(va) < 2 or len(vb) < 2: return float('nan'), float('nan')
    def var(v): m = sum(v) / len(v); return sum((x - m) ** 2 for x in v) / (len(v) - 1)
    se = math.sqrt(var(va) / len(va) + var(vb) / len(vb))
    d = sum(va) / len(va) - sum(vb) / len(vb)
    return d, d / se if se else float('nan')
out = {}
for label, sub in (('все трейдеры', rows), ('закреплённый список', [r for r in rows if r['name'] in FOLLOW])):
    for side in ('LONG', 'SHORT'):
        s = [r for r in sub if r['side'] == side]
        sell = [r for r in s if r['st'] == 'продают']; oth = [r for r in s if r['st'] != 'продают']
        acc = [r for r in s if r['st'] == 'накопление']
        res = {}
        for nm, g in (('продают', sell), ('остальные', oth), ('накопление', acc)):
            n, nt, m, t, wp, ntr = stats(g)
            res[nm] = dict(clusters=n, trades=nt, mean_pct=round(m * 100, 3), t=round(t, 2), win=round(wp, 3) if wp == wp else None, traders=ntr)
        d, td = diff(sell, oth); res['разница'] = dict(pp=round(d * 100, 3), t=round(td, 2))
        for h, (lo, hi) in (('1-я половина', ('2026-11-04', '2026-11-16')), ('2-я половина', ('2026-11-17', '2026-11-29'))):
            a = [r for r in sell if lo <= r['day'] <= hi]; b = [r for r in oth if lo <= r['day'] <= hi]
            d, td = diff(a, b); res[h] = dict(pp=round(d * 100, 3), t=round(td, 2), n_sell=stats(a)[0], n_oth=stats(b)[0])
        cc = collections.Counter(r['coin'] for r in sell); res['монеты_продают'] = cc.most_common(8)
        out[f'{label} · {side}'] = res
print(json.dumps(out, ensure_ascii=False, indent=1))
