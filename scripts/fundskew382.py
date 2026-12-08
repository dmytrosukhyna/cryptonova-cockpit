"""Researcher deep study 08.12.2026 15:20 Kyiv — backlog item 382: cross-sectional funding skew on Binance USDT perpetuals.

Source: Vine, «Alpha Research · Paper 2» (https://bryanvine.github.io/alpha-research/paper2.html) — 30 Binance perpetuals,
weekly: long the bottom tercile of 7-day funding, short the top tercile, dollar-neutral; claimed OOS Sharpe 0.39 at 6 bp,
PBO 0.81, drawdown −35 %. We test ONE variant on our costs.

RULES — fixed in this file BEFORE the first run (08.12.2026 13:20 UTC), no tuning afterwards:
  data      : data.binance.vision USDⓈ-M monthly 1d klines + monthly fundingRate, every USDT perpetual in the archive
              (S3 listing, delisted included), 2024-10 .. 2026-11.
  exclude   : non-USDT, quarterlies ("_"), USDC/FDUSD/BUSD/TUSD/USDP/DAI, BTCDOM/DEFI index, XAU/XAG/XPT/XPD.
  weeks     : every Monday 00:00 UTC from 2024-12-02 to the last Monday whose next Monday is <= 2026-11-30.
              Halves A = weeks starting 2024-12-02 .. 2025-11-30, B = 2025-12-01 .. 2026-11-23.
  universe  : at each Monday, symbols with a daily close on Sunday, >= 20 closes in the previous 30 days, a close 8 days
              earlier (listed >= 1 week) and >= 7 funding events in the 7-day window; top 30 by the previous 30 days'
              quote volume.
  signal    : F7 = sum of funding rates with calc_time in (Mon − 7 d, Mon + 1 min].
  portfolio : sort the 30 by F7; long the lowest 10, short the highest 10, weight 0.05 each (gross 1, net 0).
  P&L       : price leg = close(next Sunday) / close(Sunday) − 1 (if the coin stops trading inside the week -> its last close);
              funding leg = − sum of funding with calc_time in (Mon + 1 min, next Mon + 1 min] for longs, + the same for shorts;
              costs 0.05 % per side on turnover (sum |Δw| vs the previous week's weights; the 1st week = full entry) —
              that is our 0.10 % per round trip.
  PASS      : weekly net mean > 0 in BOTH halves AND t >= 2.0 over the 2 years (t = mean / sd · sqrt(n)).
  description: annualised Sharpe, cumulative, max drawdown; price vs funding vs cost parts; long leg vs short leg;
              a conservative cost line (full round trip every week = 0.10 %/week); most frequent long / short names
              (to see stock perpetuals); average F7 spread between the legs.

usage (research-analyze workflow, the npz argument is ignored):  python scripts/fundskew382.py okx15m.npz --md results.md
"""
import csv, io, math, os, re, sys, time, urllib.error, urllib.request, zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

import numpy as np

UM = "https://data.binance.vision/data/futures/um/monthly"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
CACHE = os.environ.get("FS_CACHE", "/tmp/fscache")
MONTHS = [f"{y}-{m:02d}" for y in (2024, 2025, 2026) for m in range(1, 13) if "2024-10" <= f"{y}-{m:02d}" <= "2026-11"]
DAY = 86400 * 1000
D0 = datetime(2024, 10, 1, tzinfo=timezone.utc)
T0 = int(D0.timestamp() * 1000)
ND = (datetime(2026, 12, 1, tzinfo=timezone.utc) - D0).days
SPLIT = datetime(2025, 12, 1, tzinfo=timezone.utc)
TOPN, LEG, W, SIDE_COST, TCRIT = 30, 10, 0.05, 0.0005, 2.0
EXCL = re.compile(r"^(USDC|FDUSD|BUSD|TUSD|USDP|DAI|BTCDOM|DEFI|XAU|XAG|XPT|XPD)USDT$")


def note(title, msg, level="notice"):
    m = str(msg).replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{level} title={title}::{m}", flush=True)


def http(url, binary=False, tries=4):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "cnq-research/1.0"}), timeout=60) as r:
                b = r.read()
            return 200, (b if binary else b.decode())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, b""
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1 + k)
    return 0, b""


def symbols():
    syms, marker = set(), ""
    for _ in range(20):
        s, b = http(f"{S3}?delimiter=/&prefix=data/futures/um/monthly/klines/" + (f"&marker={marker}" if marker else ""))
        if s != 200:
            break
        p = re.findall(r"<Prefix>data/futures/um/monthly/klines/([A-Z0-9_]+)/</Prefix>", b)
        syms |= set(p)
        if "<IsTruncated>true</IsTruncated>" not in b or not p:
            break
        marker = f"data/futures/um/monthly/klines/{p[-1]}/"
    return sorted(s for s in syms if s.endswith("USDT") and "_" not in s and not EXCL.match(s))


def fetch(job):
    kind, sym, mo = job
    loc = os.path.join(CACHE, f"{sym}-{kind}-{mo}.zip")
    if os.path.exists(loc):
        return job, loc
    if os.path.exists(loc + ".none"):
        return job, None
    url = f"{UM}/klines/{sym}/1d/{sym}-1d-{mo}.zip" if kind == "k" else f"{UM}/fundingRate/{sym}/{sym}-fundingRate-{mo}.zip"
    s, b = http(url, binary=True)
    if s == 200:
        open(loc, "wb").write(b)
        return job, loc
    if s == 404:
        open(loc + ".none", "w").close()
    return job, None


def rows(loc):
    with zipfile.ZipFile(loc) as z:
        txt = z.open(z.namelist()[0]).read().decode()
    return [r for r in csv.reader(io.StringIO(txt)) if r and r[0][:1].isdigit()]


def load():
    os.makedirs(CACHE, exist_ok=True)
    syms = symbols()
    note("data", f"{len(syms)} USDT perpetual symbols in the archive")
    C = np.full((ND, len(syms)), np.nan); V = np.zeros((ND, len(syms)))
    F = {s: [] for s in syms}
    idx = {s: j for j, s in enumerate(syms)}
    jobs = [(k, s, m) for s in syms for m in MONTHS for k in ("k", "f")]
    with ThreadPoolExecutor(48) as ex:
        for (kind, sym, mo), loc in ex.map(fetch, jobs):
            if not loc:
                continue
            try:
                rr = rows(loc)
            except Exception:  # noqa: BLE001
                continue
            if kind == "k":
                j = idx[sym]
                for r in rr:
                    t = int(r[0]); t = t // 1000 if t > 10**14 else t
                    i = (t - T0) // DAY
                    if 0 <= i < ND and float(r[4]) > 0:
                        C[i, j] = float(r[4]); V[i, j] = float(r[7])
            else:
                for r in rr:
                    t = int(r[0]); t = t // 1000 if t > 10**14 else t
                    try:
                        F[sym].append((t, float(r[2])))
                    except (ValueError, IndexError):
                        pass
    keep = [j for j in range(len(syms)) if np.isfinite(C[:, j]).any()]
    Fa = {}
    for j in keep:
        a = np.array(sorted(F[syms[j]]), dtype=float).reshape(-1, 2)
        Fa[syms[j]] = a
    return [syms[j] for j in keep], C[:, keep], V[:, keep], Fa


def fsum(a, lo, hi):
    if len(a) == 0:
        return 0.0, 0
    m = (a[:, 0] > lo) & (a[:, 0] <= hi)
    return float(a[m, 1].sum()), int(m.sum())


def stats(x):
    x = np.asarray(x, float)
    if len(x) < 2:
        return dict(n=len(x), mean=float("nan"), t=float("nan"), sh=float("nan"), cum=float("nan"), dd=float("nan"))
    sd = x.std(ddof=1)
    eq = np.cumprod(1 + x); peak = np.maximum.accumulate(eq)
    return dict(n=len(x), mean=x.mean(), t=x.mean() / sd * math.sqrt(len(x)) if sd > 0 else float("nan"),
                sh=x.mean() / sd * math.sqrt(52) if sd > 0 else float("nan"), cum=eq[-1] - 1, dd=(eq / peak - 1).min())


def main():
    md = sys.argv[sys.argv.index("--md") + 1] if "--md" in sys.argv else "results.md"
    syms, C, V, F = load()
    note("data", f"{len(syms)} symbols with daily closes; funding series: {sum(1 for s in syms if len(F[s]))}")
    mondays = []
    d = datetime(2024, 12, 2, tzinfo=timezone.utc)
    while d + timedelta(days=7) <= datetime(2026, 11, 30, tzinfo=timezone.utc):
        mondays.append(d); d += timedelta(days=7)
    prev_w = {}
    rec = []
    longs_c, shorts_c = Counter(), Counter()
    for mon in mondays:
        s = (mon - D0).days  # day index of Monday; Sunday = s-1
        tm = int(mon.timestamp() * 1000)
        cand = []
        for j, sym in enumerate(syms):
            if not np.isfinite(C[s - 1, j]) or not np.isfinite(C[s - 8, j]):
                continue
            if np.isfinite(C[s - 30:s, j]).sum() < 20:
                continue
            f7, nf = fsum(F[sym], tm - 7 * DAY, tm + 60000)
            if nf < 7:
                continue
            cand.append((V[s - 30:s, j].sum(), j, sym, f7))
        cand.sort(reverse=True)
        uni = cand[:TOPN]
        if len(uni) < TOPN:
            note("skip", f"{mon.date()}: universe {len(uni)}", "warning"); continue
        uni.sort(key=lambda x: x[3])
        L, S = uni[:LEG], uni[-LEG:]
        w = {}
        price = fund = 0.0
        lp = sp = lf = sf = 0.0
        for side, grp in ((1, L), (-1, S)):
            for _, j, sym, f7 in grp:
                seg = C[s - 1:s + 7, j]
                ok = np.where(np.isfinite(seg))[0]
                r = seg[ok[-1]] / seg[0] - 1
                hf, _ = fsum(F[sym], tm + 60000, tm + 7 * DAY + 60000)
                pr, fr = side * W * r, -side * W * hf
                price += pr; fund += fr
                if side > 0:
                    lp += pr; lf += fr; longs_c[sym] += 1
                else:
                    sp += pr; sf += fr; shorts_c[sym] += 1
                w[sym] = side * W
        turn = sum(abs(w.get(k, 0) - prev_w.get(k, 0)) for k in set(w) | set(prev_w))
        cost = SIDE_COST * turn
        prev_w = w
        spread = np.mean([x[3] for x in S]) - np.mean([x[3] for x in L])
        rec.append(dict(mon=mon, half="A" if mon < SPLIT else "B", price=price, fund=fund, cost=cost,
                        net=price + fund - cost, lp=lp, lf=lf, sp=sp, sf=sf, turn=turn, spread=spread,
                        net_cons=price + fund - 0.001))
    out = ["# П. 382 — поперечный фандинг-перекос (Binance USDT-перпетуалы, топ-30, неделя, терцили)", ""]
    def line(name, key, sub=None):
        xs = [r[key] for r in rec if sub is None or r["half"] == sub]
        st = stats(xs)
        return f"| {name} | {st['n']} | {st['mean']*100:+.3f} % | {st['t']:+.2f} | {st['sh']:+.2f} | {st['cum']*100:+.1f} % | {st['dd']*100:.1f} % |"
    out += ["| ряд | недель | среднее/нед. | t | Шарп год | итог | просадка |", "|---|---|---|---|---|---|---|"]
    for nm, k in (("NET (основной)", "net"), ("цена", "price"), ("фандинг", "fund"), ("издержки", "cost"),
                  ("NET при полном круге 0.10 %/нед.", "net_cons"), ("лонг-нога цена", "lp"), ("шорт-нога цена", "sp"),
                  ("лонг-нога фандинг", "lf"), ("шорт-нога фандинг", "sf")):
        out.append(line(nm, k))
    for h in ("A", "B"):
        out.append(line(f"NET половина {h}", "net", h))
        out.append(line(f"цена половина {h}", "price", h))
        out.append(line(f"фандинг половина {h}", "fund", h))
    a, b, al = stats([r["net"] for r in rec if r["half"] == "A"]), stats([r["net"] for r in rec if r["half"] == "B"]), stats([r["net"] for r in rec])
    ok = a["mean"] > 0 and b["mean"] > 0 and al["t"] >= TCRIT
    verdict = "ПРОШЛО" if ok else "НЕ ПРОШЛО"
    out += ["", f"Оборот в среднем {np.mean([r['turn'] for r in rec]):.2f} из 2.0 за неделю; разрыв F7 шорт − лонг "
            f"{np.mean([r['spread'] for r in rec])*100:.3f} % за 7 дн. (медиана {np.median([r['spread'] for r in rec])*100:.3f} %).",
            "", "Чаще всего в лонге: " + ", ".join(f"{k} {v}" for k, v in longs_c.most_common(15)),
            "", "Чаще всего в шорте: " + ", ".join(f"{k} {v}" for k, v in shorts_c.most_common(15)),
            "", f"**Вердикт: {verdict}** (A {a['mean']*100:+.3f} %, B {b['mean']*100:+.3f} %, t {al['t']:+.2f}; ворота: обе > 0 и t ≥ 2)"]
    open(md, "w").write("\n".join(out) + "\n")
    note("ИТОГ 382", f"{verdict}: net/нед A {a['mean']*100:+.3f} % B {b['mean']*100:+.3f} % t {al['t']:+.2f} Шарп {al['sh']:+.2f} "
         f"итог {al['cum']*100:+.1f} % просадка {al['dd']*100:.1f} %; цена {stats([r['price'] for r in rec])['mean']*100:+.3f} "
         f"фандинг {stats([r['fund'] for r in rec])['mean']*100:+.3f} издержки {stats([r['cost'] for r in rec])['mean']*100:.3f}")
    print("\n".join(out))


if __name__ == "__main__":
    main()
