"""The «толпа vs крупные» logger on the server (owner 06.12 20:50; research and paper only — nothing here trades).
Every 5 minutes, for BTC / ETH / SOL: Binance USDT-M crowd / top-account / top-position long shares, open interest, the taker
buy / sell ratio (5m), the OKX rubik account ratio (1H) and the OKX price → <run>/data/crowd/log.jsonl, one row per coin per 5-minute
timestamp, kept for good (Binance serves only ~30 days, so this log IS the deep history in 2–3 months). The first run back-fills
what Binance still has (≤ 30 days at 5m). Outputs: <run>/data/crowd/crowd.json (the indicator + the signals for the hit log),
web/crowd.json (the panel; GitHub contents API every 15 min), GET /v2/diag/crowd_hist (the log at 1 h, public market data — the
tester in GitHub Actions reads it). A source that fails is named in «errors»; nothing is estimated."""
from __future__ import annotations

import base64
import json
import os
import threading
import time

EVERY_S = 300
PUB_MS = 15 * 60_000


class Crowd:
    def __init__(self, data_dir: str, web_dir: str, env=None, http=None):
        self.dir, self.web = data_dir, web_dir
        os.makedirs(self.dir, exist_ok=True)
        self.env = os.environ if env is None else env
        self.http = http
        self.last_err = None
        self.errors = {}

    @property
    def log_path(self):
        return os.path.join(self.dir, "log.jsonl")

    def load(self, since: int = 0) -> dict:
        by = {}
        try:
            with open(self.log_path, encoding="utf-8") as f:
                for ln in f:
                    try:
                        r = json.loads(ln)
                    except ValueError:
                        continue
                    if r.get("t", 0) >= since:
                        by.setdefault(r["coin"], []).append(r)
        except OSError:
            pass
        return by

    def _try(self, name, fn, default=None):
        try:
            v = fn()
            self.errors.pop(name, None)
            return v
        except Exception as e:  # noqa: BLE001
            self.errors[name] = f"{type(e).__name__}"[:60]
            return default

    def collect(self, coin: str, backfill: bool, now: int) -> list:
        from cnq.agents import crowd as C
        kw = {"http": self.http} if self.http else {}
        series = {}
        for m in C.BN_EP:
            if backfill:                             # ≤ 30 days back at 5m, 500 a page
                acc, end = {}, now
                for _ in range(20):
                    page = self._try(f"binance {m}", lambda: C.bn_series(coin, m, "5m", 500, end=end, **kw), {}) or {}
                    if not page:
                        break
                    acc.update(page)
                    end = min(page) - 1
                    if end < now - 30 * C.DAY:
                        break
                    time.sleep(0.15)
                series[m] = acc
            else:
                series[m] = self._try(f"binance {m}", lambda: C.bn_series(coin, m, "5m", 6, **kw), {}) or {}
        okx = self._try("okx rubik", lambda: C.okx_crowd(coin, "1H", **kw), {}) or {}
        px = self._try("okx price", lambda: C.okx_px(coin, "5m", 300, **kw), {}) or {}
        ts = sorted(set(series.get("crowd") or {}) | set(px))
        okx_t = sorted(okx)
        rows = []
        for t in ts:
            r = {"t": t, "coin": coin, **{m: (series.get(m) or {}).get(t) for m in C.BN_EP}}
            o = [okx[x] for x in okx_t if x <= t]
            r["okx_crowd"] = o[-1] if o else None
            r["px"] = px.get(t)
            if r["crowd"] is None and r["okx_crowd"] is None:
                continue
            rows.append(r)
        return rows

    def tick(self, now: int | None = None):
        from cnq.agents import crowd as C
        now = int(now or time.time() * 1000)
        try:
            have = self.load(now - 35 * C.DAY)
            new = []
            for coin in C.COINS:
                last = max((r["t"] for r in have.get(coin) or []), default=0)
                rows = [r for r in self.collect(coin, backfill=not last, now=now) if r["t"] > last and r["t"] <= now - C.M5 // 2]
                # a 5m row whose Binance values are not all in yet waits for the next pass (unless it is older than 15 min)
                rows = [r for r in rows if r.get("crowd") is not None or r["t"] < now - 15 * 60_000]
                new += rows
                have.setdefault(coin, []).extend(rows)
            if new:
                with open(self.log_path, "a", encoding="utf-8") as f:
                    for r in sorted(new, key=lambda r: (r["coin"], r["t"])):
                        f.write(json.dumps(r, ensure_ascii=False) + "\n")
            doc = C.public_doc(have, now, dict(self.errors))
            sig = []
            for coin, x in (doc.get("coins") or {}).items():
                sig += [[t, txt] for t, txt in C.signals(x.get("now"), coin)]
            st = {"t": now, "doc": doc, "signals": sig, "rows_logged": len(new)}
            with open(os.path.join(self.dir, "crowd.json.tmp"), "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False)
            os.replace(os.path.join(self.dir, "crowd.json.tmp"), os.path.join(self.dir, "crowd.json"))
            try:
                with open(os.path.join(self.web, "crowd.json"), "w", encoding="utf-8") as f:
                    json.dump(doc, f, ensure_ascii=False)
            except OSError:
                pass
            pub = os.path.join(self.dir, "pub_t")
            last_pub = int(open(pub).read() or 0) if os.path.exists(pub) else 0
            if self.http is None and now - last_pub >= PUB_MS and self.publish(doc, now):
                with open(pub, "w") as f:
                    f.write(str(now))
            self.last_err = None
            return st
        except Exception as e:  # noqa: BLE001
            self.last_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    def hist_1h(self) -> dict:
        """the whole log at 1 h (the last row of each hour) — for the tester"""
        out = {}
        for coin, rows in self.load(0).items():
            by = {}
            for r in rows:
                by[r["t"] // 3_600_000] = r
            out[coin] = [[r["t"], r.get("crowd"), r.get("top_acc"), r.get("top_pos"), r.get("oi"), r.get("taker"), r.get("okx_crowd"), r.get("px")]
                         for _, r in sorted(by.items())]
        return {"cols": ["t", "crowd", "top_acc", "top_pos", "oi", "taker", "okx_crowd", "px"], "coins": out}

    def publish(self, doc: dict, now: int) -> bool:
        from cnq.execution import ivan_watch
        tok, repo = self.env.get("CNQ_GH_TOKEN", ""), self.env.get("CNQ_GH_REPO") or ivan_watch.DEFAULT_REPO
        if not tok:
            return False
        url = f"https://api.github.com/repos/{repo}/contents/web/crowd.json"
        hdr = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "User-Agent": "cnq-crowd"}
        return bool(ivan_watch.put_contents(url, hdr, base64.b64encode(json.dumps(doc, ensure_ascii=False).encode()).decode(),
                                            f"crowd {time.strftime('%Y-%m-%d %H:%M', time.gmtime(now / 1000))}"))

    def start(self):
        def loop():
            while True:
                self.tick()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="crowd").start()
