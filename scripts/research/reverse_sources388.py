"""п. 388 — «наоборот» для своих источников (предрегистрация, записано до прогона 09.12 03:30 Афин).

Источники и правило разворота:
 (а) стол «Киты» web/whales_live.json desk.closed: зеркальная копия с теми же входом/выходом;
     итог разворота, % объёма = −(pnl_pct/lev) − 0.11 (издержки круга) ; фандинг не учтён (знак меняется, мелочь).
 (б) сигналы CRYPTO NOVA AI (scorecard src=feed): итог исходной pct уже после комиссий 0.11;
     разворот = −pct − 0.22 (приближение: стоп/цели зеркально, выход на тех же событиях).
 (в) оценка новостей LLM (scorecard src=news, ev=dir): разворот = назвать противоположную сторону;
     смотрим долю попаданий разворота и Brier при p' = 1 − p, против монеты 0.25.
Режим BTC: M7 = BTC сейчас / BTC 7 дней назад − 1 по ряду px0 новостей BTC (scorecard), >0 = рост.
Ворота (одни для всех): n ≥ 50; (а),(б) PF разворота ≥ 1.3 в обеих хронологических половинах
и PF ≥ 1.0 в режиме роста BTC (M7 > 0, n ≥ 10); (в) доля попаданий разворота > 0.5 и Brier' < 0.25
в обеих половинах и на M7 > 0. Иначе — не прошло.
"""
import json, glob, bisect, sys
R = 'web/'
def load(pat):
    out = []
    for f in sorted(glob.glob(pat)):
        for l in open(f):
            l = l.strip()
            if l: out.append(json.loads(l))
    return out
led = {r['id']: r for r in load('data/scorecard/ledger-*.jsonl') + load('data/scorecard_ledger.jsonl')}
outs = {}
for r in load('data/scorecard/outcomes-*.jsonl') + load('data/scorecard_outcomes.jsonl'):
    outs[r['id']] = r
# BTC series
ser = sorted({(o['rec'] if False else led[i]['t'], o['px0']) for i, o in outs.items()
              if i.startswith('news:') and i.endswith(':BTC') and 'px0' in o and i in led})
ts = [a for a, _ in ser]; px = [b for _, b in ser]
def btc_at(t):
    k = bisect.bisect_right(ts, t) - 1
    return px[k] if k >= 0 and t - ts[k] < 3 * 86400e3 else None
def m7(t):
    a, b = btc_at(t), btc_at(t - 7 * 86400e3)
    return None if a is None or b is None else a / b - 1
def pf(x):
    g = sum(v for v in x if v > 0); l = -sum(v for v in x if v < 0)
    return round(g / l, 2) if l else float('inf')
def summ(name, rows):  # rows: (t, rev_pct, side, m7)
    rows.sort()
    h = len(rows) // 2
    def s(sub):
        v = [r[1] for r in sub]
        return f"n {len(v)} avg {sum(v)/len(v):+.2f}% PF {pf(v)}" if v else "n 0"
    print(f"== {name}: всё {s(rows)} | H1 {s(rows[:h])} | H2 {s(rows[h:])}")
    print(f"   M7>0 {s([r for r in rows if r[3] is not None and r[3] > 0])} | M7<=0 {s([r for r in rows if r[3] is not None and r[3] <= 0])} | M7 нет {len([r for r in rows if r[3] is None])}")
    for sd in sorted({r[2] for r in rows}):
        print(f"   разворот → {sd}: {s([r for r in rows if r[2] == sd])}; на M7>0 {s([r for r in rows if r[2]==sd and r[3] is not None and r[3] > 0])}")
# (a)
d = json.load(open(R + 'whales_live.json'))['desk']['closed']
ra = []
for c in d:
    lev = c.get('lev') or 1
    rev = -(c['pnl_pct'] / lev) - 0.11
    ra.append((c['opened_t'], rev, 'LONG' if c['side'] == 'SHORT' else 'SHORT', m7(c['opened_t'])))
summ('(а) стол «Киты», % объёма', ra)
since = 1796688000000 - 6 * 86400e3  # с 03.12 ~ после прошлой проверки
summ('(а) только копии после 03.12 00:00 UTC', [r for r in ra if r[0] >= 1796256000000])
# (b)
rb = []
for i, o in outs.items():
    if not i.startswith('feed:') or 'pct' not in o or i not in led: continue
    L = led[i]
    rb.append((L['t'], -o['pct'] - 0.22, 'SHORT' if L['side'] == 'LONG' else 'LONG', m7(L['t'])))
summ('(б) сигналы CRYPTO NOVA AI, %', rb)
# (c)
rc = []
for i, o in outs.items():
    if not i.startswith('news:') or i not in led or 'y' not in o: continue
    L = led[i]
    if L.get('ev') != 'dir' or L.get('dir') not in ('bull', 'bear'): continue
    p = 0.5 + L.get('conf', 0) / 2
    rc.append((L['t'], o['y'], p, L['dir'], L['hz'], m7(L['t'])))
rc.sort()
def nstat(sub):
    if not sub: return 'n 0'
    hit = sum(1 - r[1] for r in sub) / len(sub)
    br = sum(((1 - r[2]) - r[1]) ** 2 for r in sub) / len(sub)
    br50 = sum((0.5 - r[1]) ** 2 for r in sub) / len(sub)
    return f"n {len(sub)} разворот попал {hit:.3f} Brier' {br:.3f} (монета {br50:.3f})"
h = len(rc) // 2
print('== (в) новости LLM:', nstat(rc), '| H1', nstat(rc[:h]), '| H2', nstat(rc[h:]))
print('   M7>0', nstat([r for r in rc if r[5] is not None and r[5] > 0]), '| M7<=0', nstat([r for r in rc if r[5] is not None and r[5] <= 0]))
for dr in ('bull', 'bear'):
    print(f'   LLM сказал {dr}:', nstat([r for r in rc if r[3] == dr]), '| M7>0', nstat([r for r in rc if r[3] == dr and r[5] is not None and r[5] > 0]))
for hz in sorted({r[4] for r in rc}):
    sub = [r for r in rc if r[4] == hz]; hh = len(sub) // 2
    print(f'   {hz} ч:', nstat(sub), '| H1', nstat(sub[:hh]), '| H2', nstat(sub[hh:]), '| M7>0', nstat([r for r in sub if r[5] is not None and r[5] > 0]))
# share of bear calls
print('   доля медвежьих прогнозов', round(sum(r[3] == 'bear' for r in rc) / len(rc), 3), 'период', rc[0][0], rc[-1][0])
# справочно: 240 ч по стороне и число независимых новостей (кластеры по id новости)
for hz in (6, 48, 240):
    for dr in ('bull', 'bear'):
        sub = [r for r in rc if r[4] == hz and r[3] == dr]
        print(f'   {hz} ч, LLM {dr}:', nstat(sub))
ids240 = {i.split(':')[1] for i, o in outs.items() if i.startswith('news:') and i in led and led[i].get('hz') == 240 and led[i].get('ev') == 'dir' and 'y' in o}
print('   240 ч: независимых новостей', len(ids240))
