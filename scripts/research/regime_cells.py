"""п. 321 (backlog): общий контроль режима для проверок копирования.

Зачем: в п. 313/319 «сигнал против» оказался прокси режима рынка (лонги в падающем ноябре).
Любое сравнение групп копий («согласные/одиночные», «против/за», «быстрый выход» …) теперь
делается только ВНУТРИ ячейки: сторона копии × режим BTC × ISO-неделя входа.

Режим BTC: последнее закрытое UTC-дневное закрытие до входа против простой средней 50 закрытий,
кончающихся им (как п. 171): «выше» / «ниже». Источник — web/app_btc.json (дневные закрытия UTC).

Оценка: кластер = (трейдер, монета, день входа), значение = средний доход его копий.
В каждой ячейке, где есть кластеры обеих групп: d_c = mean(A) − mean(B), вес w_c = nA·nB/(nA+nB).
D = Σ w_c d_c / Σ w_c.  SE² = Σ w_c² (s²_A/nA + s²_B/nB) / (Σ w_c)², где s² — объединённая
внутриячеечная дисперсия кластеров своей группы (остатки от среднего ячейки). t = D / SE.
Ячейки, где есть только одна группа, в оценку не входят (это и есть контроль) — их число печатается.

Использование:
    from regime_cells import Regime, within_cell
    reg = Regime(root)                        # читает web/app_btc.json
    rows: dict(tr, coin, day, side, t, ret, grp: bool)
    within_cell(rows, reg) -> dict(D, t, cells, cells_used, nA, nB, naive_d, naive_t)
"""
import json, math, collections, os
from datetime import datetime, timezone

DAY = 86_400_000


class Regime:
    def __init__(self, root='.'):
        a = json.load(open(os.path.join(root, 'web', 'app_btc.json')))
        self.s, self.c = int(a['start_day']), [float(x) for x in a['closes']]

    def __call__(self, t_ms):
        d = int(t_ms // DAY) - 1                      # последний закрытый UTC-день
        i = d - self.s
        if i < 49 or i >= len(self.c):
            return None
        sma = sum(self.c[i - 49:i + 1]) / 50
        return 'выше' if self.c[i] >= sma else 'ниже'


def cell_of(side, t_ms, reg):
    dt = datetime.fromtimestamp(t_ms / 1000, timezone.utc)
    y, w, _ = dt.isocalendar()
    return (side, reg(t_ms), f'{y}-W{w:02d}')


def _clusters(rows, reg):
    cl = collections.defaultdict(list)
    meta = {}
    for r in rows:
        k = (r['tr'], r['coin'], r['day'], bool(r['grp']))
        cl[k].append(r['ret'])
        if k not in meta or r['t'] < meta[k][0]:
            meta[k] = (r['t'], r['side'])
    out = []
    for k, v in cl.items():
        t, side = meta[k]
        out.append((cell_of(side, t, reg), k[3], sum(v) / len(v)))
    return out


def _naive(cls):
    a = [x for _, g, x in cls if g]; b = [x for _, g, x in cls if not g]
    if len(a) < 2 or len(b) < 2:
        return float('nan'), float('nan')
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a) / (len(a) - 1); vb = sum((x - mb) ** 2 for x in b) / (len(b) - 1)
    se = math.sqrt(va / len(a) + vb / len(b))
    return (ma - mb) * 100, ((ma - mb) / se if se else float('nan'))


def within_cell(rows, reg):
    cls = _clusters(rows, reg)
    by = collections.defaultdict(lambda: ([], []))
    for c, g, x in cls:
        by[c][0 if g else 1].append(x)
    used = {c: v for c, v in by.items() if v[0] and v[1]}
    # объединённая внутриячеечная дисперсия по группе
    ss = [0.0, 0.0]; df = [0, 0]
    for A, B in used.values():
        for j, xs in enumerate((A, B)):
            m = sum(xs) / len(xs)
            ss[j] += sum((x - m) ** 2 for x in xs); df[j] += len(xs) - 1
    s2 = [ss[j] / df[j] if df[j] else float('nan') for j in (0, 1)]
    num = den = var = 0.0
    nA = nB = 0
    for A, B in used.values():
        na, nb = len(A), len(B)
        w = na * nb / (na + nb)
        d = sum(A) / na - sum(B) / nb
        num += w * d; den += w
        var += w * w * (s2[0] / na + s2[1] / nb)
        nA += na; nB += nb
    nd, nt = _naive(cls)
    if not den:
        return dict(D=float('nan'), t=float('nan'), cells=len(by), cells_used=0, nA=0, nB=0,
                    naive_d=round(nd, 3), naive_t=round(nt, 2))
    D = num / den; se = math.sqrt(var) / den
    return dict(D=round(D * 100, 3), t=round(D / se, 2) if se else float('nan'), cells=len(by),
                cells_used=len(used), nA=nA, nB=nB,
                nA_all=sum(1 for _, g, _ in cls if g), nB_all=sum(1 for _, g, _ in cls if not g),
                naive_d=round(nd, 3), naive_t=round(nt, 2))
