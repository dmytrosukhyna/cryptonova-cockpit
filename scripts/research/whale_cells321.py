"""п. 321 (backlog): перепроверка п. 127 (согласие) и п. 132 (встречные киты) с контролем ячейки
«сторона копии × режим BTC × ISO-неделя» (scripts/research/regime_cells.py).

Заранее (до результатов), 30.11 21:20 Афин. Данные — data/whale_trades (04–30.11, все отслеживаемые трейдеры
bn/okx/hl), копия = закрытая сделка трейдера, доход = сторона × (exit/entry − 1) − 0.20% (как п. 319).
Позиция трейдера живёт [open_t, close_t] закрытой сделки; у ещё открытых — [первый, последний снимок] kind=open.
Три проверки (поправка на 3 варианта: порог |t| ≥ 2.4 вместо 2):
  T1 (п. 127 согласие): A = в момент входа другой трейдер открыл ту же монету в ту же сторону за прошлые 24 ч.
      Ворота: D > 0 в обеих половинах, t ≥ 2.4, ≥ 15 кластеров A в учтённых ячейках каждой половины.
  T2 (п. 132 встречный): A = в момент входа другой трейдер держит монету в противоположную сторону.
      Ворота: D < 0 в обеих половинах, t ≤ −2.4, ≥ 15 кластеров A в каждой половине.
  T3 (п. 132 большинство): только оспоренные входы (T2 = A); A = сторона копии в меньшинстве (противных
      трейдеров больше, чем «своих», без самого трейдера). Ворота те же, что T2.
  Справочно (не проверка): п. 319 «против HL-консенсуса» тем же хелпером.
Половины: 04–16.11 / 17–30.11 (UTC). Если что-то пройдёт — только запись вперёд у стола; правила денег не меняются.
"""
import json, glob, collections, math, sys, os
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from regime_cells import Regime, within_cell

R = sys.argv[1] if len(sys.argv) > 1 else '.'
OUT = sys.argv[2] if len(sys.argv) > 2 else None
COST = 0.002
SPLIT = datetime(2026, 11, 17, tzinfo=timezone.utc).timestamp() * 1000
reg = Regime(R)

closed, seen = [], set()
snap = collections.defaultdict(lambda: [None, None, None])     # (trader, coin, side, entry) -> [first, last, src]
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
            seen.add(k); closed.append(r)
        elif r.get('kind') == 'open' and r.get('asof'):
            k = (r['trader'], r['coin'], r['side'], round(float(r.get('entry') or 0), 6))
            s = snap[k]
            s[0] = r['asof'] if s[0] is None else min(s[0], r['asof'])
            s[1] = r['asof'] if s[1] is None else max(s[1], r['asof'])
            s[2] = r.get('src')

iv = collections.defaultdict(list)          # coin -> [(t0, t1, trader, side, src)]
opens = collections.defaultdict(list)       # coin -> [(open_t, trader, side)]
for r in closed:
    if r.get('open_t') and r.get('close_t'):
        iv[r['coin']].append((r['open_t'], r['close_t'], r['trader'], r['side'], r.get('src')))
        opens[r['coin']].append((r['open_t'], r['trader'], r['side']))
for (tr, coin, side, _e), (a, b, src) in snap.items():
    iv[coin].append((a, b, tr, side, src))
    opens[coin].append((a, tr, side))   # первый снимок — нижняя оценка входа


def holders(coin, t, me, src=None):
    L, S = set(), set()
    for a, b, tr, sd, s in iv.get(coin, ()):
        if tr == me or not (a <= t <= b) or (src and s != src):
            continue
        (L if sd == 'LONG' else S).add(tr)
    return L, S


def agreed(coin, side, t, me):
    return any(tr != me and sd == side and t - 86_400_000 <= a < t for a, tr, sd in opens.get(coin, ()))


rows = []
for r in closed:
    if not r.get('entry') or not r.get('exit') or not r.get('open_t'):
        continue
    sg = 1 if r['side'] == 'LONG' else -1
    ret = sg * (r['exit'] / r['entry'] - 1) - COST
    if not math.isfinite(ret) or abs(ret) > 5:
        continue
    t = r['open_t']
    L, S = holders(r['coin'], t, r['trader'])
    same, opp = (L, S) if r['side'] == 'LONG' else (S, L)
    hL, hS = holders(r['coin'], t, r['trader'], 'hl')
    hsame, hopp = (hL, hS) if r['side'] == 'LONG' else (hS, hL)
    rows.append(dict(tr=r['trader'], coin=r['coin'], side=r['side'], t=t, ret=ret,
                     day=datetime.fromtimestamp(t / 1000, timezone.utc).strftime('%Y-%m-%d'),
                     h=1 if t < SPLIT else 2,
                     agree=agreed(r['coin'], r['side'], t, r['trader']),
                     contested=len(opp) >= 1, minority=len(opp) > len(same),
                     hl_against=len(hopp) >= 2 and len(hopp) > len(hsame)))


def run(rs, key):
    out = {}
    for h in (0, 1, 2):
        sub = [dict(x, grp=x[key]) for x in rs if h == 0 or x['h'] == h]
        out['all' if h == 0 else f'h{h}'] = within_cell(sub, reg)
    return out


def gate(o, sign):
    ok = all(o[h]['cells_used'] and o[h]['nA'] >= 15 for h in ('h1', 'h2'))
    ok = ok and all((o[h]['D'] > 0) if sign > 0 else (o[h]['D'] < 0) for h in ('h1', 'h2'))
    ok = ok and ((o['all']['t'] >= 2.4) if sign > 0 else (o['all']['t'] <= -2.4))
    return 'прошло' if ok else 'не прошло'


O = {'copies': len(rows), 'regimes': dict(collections.Counter(reg(x['t']) for x in rows)),
     'flags': {k: sum(x[k] for x in rows) for k in ('agree', 'contested', 'minority', 'hl_against')}}
O['T1_agree'] = run(rows, 'agree'); O['T1_agree']['verdict'] = gate(O['T1_agree'], +1)
O['T2_contested'] = run(rows, 'contested'); O['T2_contested']['verdict'] = gate(O['T2_contested'], -1)
cont = [x for x in rows if x['contested']]
O['T3_minority'] = run(cont, 'minority'); O['T3_minority']['verdict'] = gate(O['T3_minority'], -1)
O['ref_319_hl_against'] = run(rows, 'hl_against')
for side in ('LONG', 'SHORT'):
    O[f'ref_by_side_{side}'] = {k: within_cell([dict(x, grp=x[k]) for x in rows if x['side'] == side], reg)
                                for k in ('agree', 'contested', 'hl_against')}
print(json.dumps(O, ensure_ascii=False, indent=1))
if OUT:
    json.dump(O, open(OUT, 'w'), ensure_ascii=False, indent=1)
