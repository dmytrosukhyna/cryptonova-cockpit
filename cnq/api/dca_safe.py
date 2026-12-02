"""DCA desks with a safety system (owner 02.12.2026). PAPER ONLY, owner-only, TEST — never routed to the real account.
A 60-second loop: OKX last prices (one tickers call) → the kill switch and the desk equity stop (cnq/agents/dca_safe.minute);
every 10 minutes: closed 15m candles → the bots, plus the live features for the entry gates (cnq/agents/dca_safe.bars).
Which combos run: config/dca_safe_desks.json (from the safety lab). State in <run>/data/dca_safe (never in web/, never pushed).
GET /v2/owner/dca_safe, /v2/admin/dca_safe."""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import statistics
import threading
import time
import urllib.request

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
EVERY_MIN_S, EVERY_BAR_S = 60, 600
HOUR, DAY = 3_600_000, 86_400_000


def load_desks(path=None):
    try:
        d = json.load(open(path or os.path.join(ROOT, "config", "dca_safe_desks.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    from cnq.agents import dca_safe as DS
    return {k: v for k, v in (d.get("desks") or {}).items() if not DS.unsupported(v["c"])}


def _okx(path, **q):
    from cnq.agents import levels_desk as LD
    return LD._http(path, **q)


def tickers(http=None):
    from cnq.agents import dca_desk as DD
    d = (http or _okx)("/api/v5/market/tickers", instType="SWAP") or []
    want = {f"{c}-USDT-SWAP": c for c in DD.COINS}
    return {want[r["instId"]]: float(r["last"]) for r in d if r.get("instId") in want and r.get("last")}


def candles(coin, bar="15m", limit=100, http=None):
    d = (http or _okx)("/api/v5/market/candles", instId=f"{coin}-USDT-SWAP", bar=bar, limit=limit) or []
    rows = [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7] if len(r) > 7 else r[5])]
            for r in d if str(r[8] if len(r) > 8 else "1") == "1"]
    time.sleep(0.12)
    return sorted(rows)


def adx(rows, n=14):
    tr_s = pdm_s = ndm_s = a = None
    for i in range(1, len(rows)):
        h, l, pc, ph, pl = rows[i][2], rows[i][3], rows[i - 1][4], rows[i - 1][2], rows[i - 1][3]
        up, dn = h - ph, pl - l
        pdm = up if up > dn and up > 0 else 0.0
        ndm = dn if dn > up and dn > 0 else 0.0
        tr = max(h - l, abs(h - pc), abs(l - pc))
        if tr_s is None:
            tr_s, pdm_s, ndm_s = tr * n, pdm * n, ndm * n
        else:
            tr_s += tr - tr_s / n
            pdm_s += pdm - pdm_s / n
            ndm_s += ndm - ndm_s / n
        if tr_s > 0:
            pdi, ndi = 100 * pdm_s / tr_s, 100 * ndm_s / tr_s
            dx = 100 * abs(pdi - ndi) / (pdi + ndi) if pdi + ndi else 0.0
            a = dx if a is None else a + (dx - a) / n
    return a


def atr_series(rows, n=14):
    out, a = [], None
    for i in range(1, len(rows)):
        tr = max(rows[i][2] - rows[i][3], abs(rows[i][2] - rows[i - 1][4]), abs(rows[i][3] - rows[i - 1][4]))
        a = tr if a is None else a + (tr - a) / n
        out.append(a)
    return out


def _pct_hi(hist, x, q=0.9, minn=96):
    h = [v for v in hist if v is not None and v == v]
    if x is None or len(h) < minn:
        return False
    s = sorted(h)
    return x > s[int(q * (len(s) - 1))]


def _z(hist, x, minn=96):
    h = [v for v in hist if v is not None and v == v]
    if x is None or len(h) < minn:
        return 0.0
    m = sum(h) / len(h)
    sd = statistics.pstdev(h) or 1.0
    return (x - m) / sd


class DcaSafe:
    def __init__(self, data_dir: str):
        self.dir = data_dir
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()
        self.last_err: str | None = None
        self.hourly = {"t": 0}

    def _load(self, name):
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def _save(self, name, doc):
        p = os.path.join(self.dir, name)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        os.replace(p + ".tmp", p)

    # the slow features (refreshed once an hour)
    def refresh_hourly(self, now, http=None, need_levels=False):
        from cnq.agents import dca_desk as DD, dca_safe as DS
        if now - self.hourly["t"] < HOUR:
            return self.hourly
        H = {"t": now, "s1": {}, "vol_spike": {}, "quiet": {}, "fund_hi": {}}
        b1 = candles("BTC", "1H", 300, http)
        a = atr_series(b1)
        H["atr_spike"] = bool(len(a) > 100 and a[-1] > 2.5 * statistics.median(a[-300:]))
        bd = candles("BTC", "1Dutc", 40, http)
        sma = sum(r[4] for r in bd[-20:]) / 20 if len(bd) >= 20 else None
        dev = abs(bd[-1][4] / sma - 1) if sma else 1.0
        b4 = candles("BTC", "4H", 300, http)
        e20 = DD.ema_last([r[4] for r in b4], 20)
        e50 = DD.ema_last([r[4] for r in b4], 50)
        H["trend"] = 0 if e20 is None or len(b4) < 50 else (1 if e20 > e50 else -1)
        for coin in DD.COINS:
            try:
                h1 = candles(coin, "1H", 300, http)
                h4 = candles(coin, "4H", 300, http)
            except Exception:  # noqa: BLE001
                continue
            ad = adx(h1[-120:]) if len(h1) > 40 else None
            w = []
            for i in range(19, len(h4)):
                cl = [r[4] for r in h4[i - 19:i + 1]]
                m = sum(cl) / 20
                w.append(4 * math.sqrt(sum((x - m) ** 2 for x in cl) / 20) / m)
            bblo = len(w) > 60 and w[-1] < statistics.median(w[-180:])
            H["s1"][coin] = bool(ad is not None and ad < 20 and bblo and dev <= 0.05)
            v = [sum(r[5] for r in h1[i - 3:i + 1]) for i in range(3, len(h1))]       # rolling 1h of hourly rows = the hour itself
            if len(v) > 50:
                med = statistics.median(v)
                H["vol_spike"][coin] = v[-1] > 3 * med
                H["quiet"][coin] = h1[-1][5] < statistics.median([r[5] for r in h1])
            try:
                fr = (http or _okx)("/api/v5/public/funding-rate-history", instId=f"{coin}-USDT-SWAP", limit=1) or []
                H["fund_hi"][coin] = bool(fr and abs(float(fr[0].get("realizedRate") or fr[0].get("fundingRate") or 0)) > 0.0005)
            except Exception:  # noqa: BLE001
                pass
        H["btc_vol_spike"] = H["vol_spike"].get("BTC", False)
        if need_levels:                                     # C2 / C3 (lab v2): the levels desk's levels on OKX H1, per coin
            from cnq.agents import levels_desk as LD
            H["lev"], H["brk"] = {}, {}
            for coin in DD.COINS:
                try:
                    rows = LD.hourly(coin, pages=8, http=http or LD._http)
                    if len(rows) < 250:
                        continue
                    PP = LD.prep(*[[r[j] for r in rows] for j in range(6)])
                    m = len(rows) - 1
                    s_, r_, _, _ = LD.nearest(LD.levels_at(PP, m), PP["c"][m])
                    sp, rp, _, _ = LD.nearest(LD.levels_at(PP, m - 1), PP["c"][m - 1])
                    a = PP["atr"][m] or 0.0
                    H["lev"][coin] = (s_, r_, a)
                    H["brk"][coin] = -1 if sp and PP["c"][m] < sp - 0.1 * a else (1 if rp and PP["c"][m] > rp + 0.1 * a else 0)
                except Exception:  # noqa: BLE001
                    continue
        try:
            req = urllib.request.Request("https://api.alternative.me/fng/?limit=3&format=json", headers={"User-Agent": "cnq/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                fd = json.loads(r.read().decode()).get("data") or []
            # yesterday's value (as in the backtest: day D is used from D+1)
            today = now // DAY * DAY
            past = sorted([(int(x["timestamp"]) * 1000, float(x["value"])) for x in fd if int(x["timestamp"]) * 1000 < today])
            H["fng"] = past[-1][1] if past else None
            H["fng_jump"] = len(past) >= 2 and abs(past[-1][1] - past[-2][1]) >= 10
            H["fng_d"] = abs(past[-1][1] - past[-2][1]) if len(past) >= 2 else 0.0
        except Exception:  # noqa: BLE001
            H["fng"], H["fng_jump"], H["fng_d"] = None, False, 0.0
        _ = DS
        self.hourly = H
        return H

    def features(self, st, now, K, http=None):
        H = self.refresh_hourly(now, http)
        F = {k: v for k, v in H.items() if k != "t"}
        tc = now
        ev = []
        for e in json.load(open(os.path.join(ROOT, "scripts", "macro_events.json")))["events"]:
            if e.get("type") in ("FOMC", "CPI", "NFP") and e.get("utc"):
                ev.append(int(dt.datetime.strptime(e["utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc).timestamp() * 1000))
        F["macro_h"] = min((abs(x - tc) for x in ev), default=1e9) / HOUR
        F["weekend"] = dt.datetime.utcfromtimestamp(tc / 1000).weekday() >= 5
        F["hour"] = dt.datetime.utcfromtimestamp(tc / 1000).hour
        # the cross-asset stress from the 15m candles (24 h windows); thresholds from the state's own 30-day history
        rets = {c: [r[i][4] / r[i - 1][4] - 1 for i in range(len(r) - 96, len(r))] for c, r in K.items() if len(r) >= 97}
        hist = st.setdefault("fhist", {})
        if len(rets) >= 10 and "BTC" in rets:
            m = [statistics.mean(x) for x in zip(*rets.values())]
            var_m = statistics.pvariance(m)
            var_i = statistics.mean(statistics.pvariance(v) for v in rets.values())
            corr = var_m / var_i if var_i else None
            h1 = [K[c][-1][4] / K[c][-5][4] - 1 for c in rets]
            disp = statistics.pstdev(h1)
            rvb = statistics.pstdev(rets["BTC"])
            rva = statistics.median(statistics.pstdev(v) for c, v in rets.items() if c != "BTC")
            rvd = abs(math.log(rva / rvb)) if rvb and rva else None
            b = K["BTC"][-1]
            rng = b[2] - b[3]
            wick = max(b[2] - max(b[1], b[4]), min(b[1], b[4]) - b[3]) / rng if rng else 0
            vmed = statistics.median([r[5] for r in K["BTC"]])
            liq = wick >= 0.6 and b[5] > 3 * vmed
            a1 = atr_series(K["BTC"])
            v1 = sum(r[5] for r in K["BTC"][-4:])
            F["corr_hi"] = _pct_hi(hist.get("corr", []), corr)
            F["corr97"] = _pct_hi(hist.get("corr", []), corr, 0.97)
            F["corr99"] = _pct_hi(hist.get("corr", []), corr, 0.99)
            F["disp_hi"] = _pct_hi(hist.get("disp", []), disp)
            F["rv_hi"] = _pct_hi(hist.get("rvd", []), rvd)
            if liq:
                st["liq_until"] = now + 4 * HOUR
            F["liq_proxy"] = now < (st.get("liq_until") or 0)
            fngd = _z(hist.get("fngd", []), F.get("fng_d") or 0.0)
            F["storm"] = (_z(hist.get("atr", []), math.log(a1[-1]) if a1 and a1[-1] > 0 else None) + _z(hist.get("vol", []), math.log(v1 + 1))
                          + _z(hist.get("corr", []), corr) + fngd)
            F["storm95"] = _pct_hi(hist.get("storm", []), F["storm"], 0.95)
            F["storm99"] = _pct_hi(hist.get("storm", []), F["storm"], 0.99)
            for k_, x in (("storm", F["storm"]), ("corr", corr), ("disp", disp), ("rvd", rvd), ("atr", math.log(a1[-1]) if a1 and a1[-1] > 0 else None),
                          ("vol", math.log(v1 + 1)), ("fngd", F.get("fng_d") or 0.0)):
                hist[k_] = (hist.get(k_, []) + [x])[-4320:]                 # 30 days of 10-minute ticks
        try:
            tk = (http or _okx)("/api/v5/rubik/stat/taker-volume", ccy="BTC", instType="CONTRACTS", period="5m") or []
            sb = sum(float(r[2]) for r in tk[:12])
            ss = sum(float(r[1]) for r in tk[:12])
            sh = sb / (sb + ss) if sb + ss else 0.5
            F["taker_x"] = sh < 0.4 or sh > 0.6
        except Exception:  # noqa: BLE001
            F["taker_x"] = False
        try:
            oi = (http or _okx)("/api/v5/public/open-interest", instType="SWAP", instId="BTC-USDT-SWAP") or []
            v = float(oi[0]["oiCcy"]) if oi else None
            ring = st.setdefault("oi_ring", [])
            if v:
                ring.append([now, v])
                st["oi_ring"] = ring[-12:]
            old = next((x for t, x in st["oi_ring"] if t <= now - HOUR + 300_000), None)
            F["oi_fast"] = bool(v and old and abs(v / old - 1) >= 0.05)
        except Exception:  # noqa: BLE001
            F["oi_fast"] = False
        return F

    def tick_minute(self, now=None, px=None):
        from cnq.agents import dca_safe as DS
        now = int(now or time.time() * 1000)
        desks = load_desks()
        if not desks:
            return None
        with self.lock:
            try:
                st = self._load("state.json") or DS.new(now, desks)
                for k, spec in desks.items():
                    if k not in st["desks"]:
                        st["desks"][k] = DS.new(now, {k: spec})["desks"][k]
                st = DS.minute(st, desks, now, px if px is not None else tickers(), bool(self.hourly.get("atr_spike")))
                self._save("state.json", st)
                self._save("dca_safe_desk.json", DS.public(st, desks))
                self.last_err = None
                return st
            except Exception as e:  # noqa: BLE001
                self.last_err = f"min:{type(e).__name__}"
                return None

    def tick_bars(self, now=None, candles_fn=None, F=None):
        from cnq.agents import dca_desk as DD, dca_safe as DS
        now = int(now or time.time() * 1000)
        desks = load_desks()
        if not desks:
            return None
        try:
            if F is None:
                self.refresh_hourly(now, need_levels=any(v["c"].get("E", "rsi") != "rsi" or v["c"].get("C3") == "on"
                                                         for v in desks.values()))  # the slow part, outside the lock (the minute kill switch keeps running)
            cache = {}

            def cf(c):
                if c not in cache:
                    cache[c] = (candles_fn or candles)(c)
                return cache[c]
            for c in DD.COINS:
                try:
                    cf(c)
                except Exception:  # noqa: BLE001
                    cache[c] = []
        except Exception as e:  # noqa: BLE001
            self.last_err = f"feat:{type(e).__name__}"
            return None
        with self.lock:
            try:
                st = self._load("state.json") or DS.new(now, desks)
                for k, spec in desks.items():
                    if k not in st["desks"]:
                        st["desks"][k] = DS.new(now, {k: spec})["desks"][k]
                if F is None:
                    F = self.features(st, now, {c: cf(c) for c in DD.COINS})
                st = DS.bars(st, desks, now, cf, F)
                self._save("state.json", st)
                self._save("dca_safe_desk.json", DS.public(st, desks))
                self.last_err = None
                return st
            except Exception as e:  # noqa: BLE001
                self.last_err = f"bar:{type(e).__name__}"
                return None

    def desk(self):
        d = self._load("dca_safe_desk.json")
        if d is None:
            return 503, {"error": "no_data", "last_error": self.last_err}
        return 200, {"name": "dca_safe", "data": d}

    def pulse(self):
        d = self._load("dca_safe_desk.json") or {}
        return {"err": self.last_err, "t": d.get("t"), "t_min": d.get("t_min"),
                "desks": {k: {"tr": v["advertised"]["trades"], "win": v["advertised"]["win_pct"], "eq": v["honest"]["equity"],
                              "open": v["honest"]["open_bots"], "dd": v["honest"]["max_dd_pct"], "liq": v["honest"]["liquidations"],
                              "kills": v.get("kills"), "st": v.get("status")} for k, v in (d.get("desks") or {}).items()}}

    def start(self):
        def loop_min():
            while True:
                self.tick_minute()
                time.sleep(EVERY_MIN_S)

        def loop_bar():
            while True:
                self.tick_bars()
                time.sleep(EVERY_BAR_S)
        threading.Thread(target=loop_min, daemon=True, name="dca-safe-min").start()
        threading.Thread(target=loop_bar, daemon=True, name="dca-safe-bar").start()
