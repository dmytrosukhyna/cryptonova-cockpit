"""The loop's paper runner (owner 06.12 «рекурсивное самосовершенствование»; PAPER ONLY — nothing here can place an order).
Every hypothesis the tester passed (state «paper», paper_since) is followed on LIVE OKX candles from paper_since on, with the SAME
rule code as the test (loop_test.trades: same entry, stop, exit A, costs). Completed paper trades → research_loop.promotion():
  • ≥ 30 trades, PF ≥ 1.2 and the live avg R within 1σ of the backtest → state «предложение» + an inbox block «предложение
    владельцу» (a proposal only: real money needs the owner's yes as a key in config/owner_overrides.json);
  • live avg R worse than the backtest − 2σ → state «снята» + an inbox note (auto-kill).
Runs inside GitHub Actions (research-loop.yml); exchange data only there. Usage: loop_paper.py"""
import datetime as dt
import json
import os
import sys
import time
import urllib.request

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loop_test as LT  # noqa: E402
from cnq.agents import research_loop as RL  # noqa: E402

H, M15, DAY = 3_600_000, 900_000, 86_400_000
KYIV = dt.timezone(dt.timedelta(hours=2))
UA = {"User-Agent": "cnq-research/1.0"}


def get(url):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.loads(r.read().decode())
        except Exception:  # noqa: BLE001
            time.sleep(2)
    return {}


def okx(coin, bar, t0, step):
    """OKX swap candles from t0 to now (history endpoint, newest first, paged by «after»)"""
    out, after = {}, int(time.time() * 1000) + step
    for _ in range(300):
        d = get(f"https://www.okx.com/api/v5/market/history-candles?instId={coin}-USDT-SWAP&bar={bar}&limit=100&after={after}").get("data") or []
        if not d:
            break
        for r in d:
            if str(r[8] if len(r) > 8 else "1") == "1":                    # confirmed bars only
                out[int(r[0])] = (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7] if len(r) > 7 else r[5]))
        after = min(int(r[0]) for r in d)
        if after <= t0:
            break
        time.sleep(0.12)
    rows = [out[k] for k in sorted(out)]
    return tuple(np.array([r[i] for r in rows], dtype=np.int64 if i == 0 else float) for i in range(6))


def paper_trades(h, cache):
    p = h.get("params") or {}
    since = int(h.get("paper_since") or h.get("tested") or 0)
    t0 = since - 40 * DAY                              # warm-up for the 30-day low / ATR / the 96-bar volume median
    coin = p.get("coin", "BTC")

    def hourly(c):
        k = (c, "1H")
        if k not in cache:
            cache[k] = okx(c, "1H", t0, H)
        return cache[k]
    h1 = hourly(coin)
    b1 = hourly("BTC")
    m15 = None
    if h.get("template") == "volume_spike":
        k = (coin, "15m")
        if k not in cache:
            cache[k] = okx(coin, "15m", t0, M15)
        m15 = cache[k]
    if len(h1[0]) < 300:
        return None
    xs = LT.trades(h, h1[:5], (b1[0], b1[4]), m15) if len(h1[0]) else None
    return None if xs is None else [r for ts, r in xs if ts >= since]


def main():
    cur = RL.latest(RL.load())
    live = [h for h in cur.values() if h.get("state") == "paper" and h.get("verdict") != "дубль"]
    cache, upd, notes = {}, [], []
    for h in live:
        R = paper_trades(h, cache)
        if R is None:
            continue
        st, note = RL.promotion(h, R)
        n = len(R)
        g, l_ = sum(x for x in R if x > 0), -sum(x for x in R if x < 0)
        row = {"id": h["id"], "paper_n": n, "paper_avg_r": round(sum(R) / n, 3) if n else None, "paper_pf": round(g / l_, 2) if l_ else None,
               "paper_note": note, "paper_checked": int(time.time() * 1000)}
        if st != "paper":
            row["state"] = st
            notes.append((st, h, note))
        upd.append(row)
    RL.append(upd)
    doc = RL.publish(RL.load())
    if notes:
        now = dt.datetime.now(KYIV)
        txt = []
        for st, h, note in notes:
            head = "Предложение владельцу (только предложение; реальные деньги — лишь с вашим «да»)" if st == "предложение" else "Снята автоматически"
            txt.append(f"- **{head}:** {h['title']} — {note}.")
        with open(f"docs/inbox/{now:%Y-%m-%d}.md", "a", encoding="utf-8") as f:
            f.write(f"\n## {now:%H:%M} Киев · петля исследований · обычно\n\n" + "\n".join(txt) + "\n")
    print(f"::notice title=loop paper::{len(live)} on paper, {len(notes)} state changes; {doc['line_ru']}", flush=True)


if __name__ == "__main__":
    main()
