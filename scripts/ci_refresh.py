"""Candle refresh: 15m candles for the starter universe (BingX) into the SQLite store.
Only 15m is needed: the terminal resamples 1h/4h/1d itself. Failures per symbol are logged, not fatal.

19.10.2026 (owner: «сделки должны моментально открываться»): this step took 11 minutes of every 18-minute GitHub run because it
re-checked 400 days of gaps and funding for 54 coins each time. Now:
  CNQ_REFRESH=quick — only the bars after the last stored one (the 18 core coins + the 36 lab coins unless CNQ_REFRESH_EXTRA=0);
                      a coin with no history still gets its full backfill;
  CNQ_REFRESH=full  — the old full check (gaps, funding, lab coins).
Both modes also keep ≥ 250 days of 1d candles per core coin (cnq/terminal/daily.py — the long regime's true 200-day average).
Default (GitHub): full once every 6 hours (UTC hour % 6 == 0, first 20 minutes), quick otherwise. The server engine
(cnq/engine.py) runs quick every minute and full every 15 minutes."""
import datetime as dt
import os
import sys
import time

sys.path.insert(0, os.getcwd())
from cnq.bingx.rest import BingXRest  # noqa: E402
from cnq.collector.backfill import backfill  # noqa: E402
from cnq.config import Config  # noqa: E402
from cnq.store.db import Store  # noqa: E402
from cnq.terminal import daily  # noqa: E402


def mode() -> str:
    m = os.environ.get("CNQ_REFRESH", "").strip().lower()
    if m in ("quick", "full", "funding"):
        return m
    now = dt.datetime.now(dt.timezone.utc)
    return "full" if now.hour % 6 == 0 and now.minute < 20 else "quick"


def quick(store: Store, symbols: list[str], rest: BingXRest) -> int:
    """Only the bars after the last stored one (the last one is re-fetched: it may have been open)."""
    ok, now = 0, int(time.time() * 1000)
    for bx in symbols:
        try:
            _first, last, _n = store.candle_bounds(bx, "15m")
            if last is None:
                backfill(Config(symbol=bx), store, days=int(os.environ.get("CNQ_CI_DAYS", "400")), intervals=("15m",))
            else:
                store.upsert_candles(bx, "15m", rest.klines_range(bx, "15m", last, now))
            ok += 1
        except Exception as e:  # noqa: BLE001
            print("quick refresh failed", bx, repr(e))
    return ok


M15 = 900_000
STATE = os.path.join("data", "refresh_state.json")


def plan(core: list, extra: list, last_of: dict, fetched: dict, now: int, budget: int, core_age_s: int = 120) -> list:
    """03.12 (engine cycle 57.6 s, the candles step 28.8 s at 1.05 s a request): a budget of kline requests per cycle, spent on
    (1) core coins whose stored bars stop before the current 15m bar (the last one has closed → finalize it + take the new one),
    (2) lab coins whose bars stop before the current bar (demo desks only: no open-bar refresh), (3) core coins whose open bar was
    fetched ≥ core_age_s ago, oldest first (the leftover: ~5 a minute → each core open bar every ~3 min). A coin with no history
    goes first (its backfill). Steady load ≈ 1.2 core + 2.4 lab finals a minute, the rest of the budget on the open bars."""
    cur = now - now % M15
    new = [bx for bx in core + extra if last_of.get(bx) is None]
    fin = sorted([bx for bx in core if last_of.get(bx) is not None and last_of[bx] < cur], key=lambda b: fetched.get(b, 0))
    old = sorted([bx for bx in core if last_of.get(bx) is not None and last_of[bx] >= cur and now - fetched.get(bx, 0) >= core_age_s * 1000],
                 key=lambda b: fetched.get(b, 0))
    lab = sorted([bx for bx in extra if last_of.get(bx) is not None and last_of[bx] < cur], key=lambda b: fetched.get(b, 0))
    out = []
    for bx in new + fin + lab + old:
        if bx not in out:
            out.append(bx)
    return out[:max(0, budget)]


def budgeted(store: Store, core: list, extra: list, rest: BingXRest, budget: int) -> int:
    import json
    now = int(time.time() * 1000)
    try:
        with open(STATE, encoding="utf-8") as f:
            fetched = json.load(f)
    except (OSError, ValueError):
        fetched = {}
    last_of = {bx: store.candle_bounds(bx, "15m")[1] for bx in core + extra}
    todo = plan(core, extra, last_of, fetched, now, budget)
    ok = 0
    for bx in todo:
        try:
            if last_of.get(bx) is None:
                backfill(Config(symbol=bx), store, days=int(os.environ.get("CNQ_CI_DAYS", "400")), intervals=("15m",))
            else:
                store.upsert_candles(bx, "15m", rest.klines_range(bx, "15m", last_of[bx], now))
            fetched[bx] = now
            ok += 1
        except Exception as e:  # noqa: BLE001
            print("quick refresh failed", bx, repr(e))
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(fetched, f)
        os.replace(STATE + ".tmp", STATE)
    except OSError:
        pass
    cur = now - now % M15
    lag = [bx for bx in core if (last_of.get(bx) or 0) < cur and bx not in todo]
    print(f"budgeted refresh {ok}/{len(todo)} fetched (budget {budget}); core still before the current bar: {len(lag)}")
    return ok


def main() -> int:
    cfg = Config()
    store = Store(cfg.db_path)
    days = int(os.environ.get("CNQ_CI_DAYS", "400"))
    m = mode()
    t0 = time.time()
    core = [bx for bx, _ in cfg.universe]
    if m == "funding":                       # the server engine, once an hour: the last 2 days of funding for the core coins
        rest, now, n = BingXRest(cfg.bingx), int(time.time() * 1000), 0
        sl = os.environ.get("CNQ_REFRESH_SLICE", "")
        if "/" in sl:                        # 11.11: «k/n» — the k-th of n slices (the engine spreads the hour over 6 cycles)
            k, n_ = (int(x) for x in sl.split("/"))
            core = core[k::n_]
            extra_daily = list(cfg.b_extra)[k::n_]
        else:
            extra_daily = list(cfg.b_extra)
        for bx in core:
            try:
                store.upsert_funding(bx, rest.funding_history(bx, start_ms=now - 2 * 86_400_000, end_ms=now))
                n += 1
            except Exception as e:  # noqa: BLE001
                print("funding failed", bx, repr(e))
        nd = daily.refresh(store, rest, core + extra_daily, now, max_n=2)   # 11.11: daily bars, ≤ 2 coins a slice, off the minute loop
        print(f"funding {n}/{len(core)}, {nd} daily bars in {time.time() - t0:.0f}s")
        return 0
    if m == "quick":
        rest = BingXRest(cfg.bingx)          # the documented limit is 1 request a second per IP — kept (18 coins ≈ 20 s)
        bud = os.environ.get("CNQ_REFRESH_BUDGET", "").strip()
        if bud.isdigit():                    # 03.12: the server engine — a fixed request budget per cycle (see plan)
            budgeted(store, core, list(cfg.b_extra), rest, int(bud))
            print(f"quick refresh (budget {bud}) in {time.time() - t0:.0f}s")
            return 0
        ok = quick(store, core, rest)
        extra = os.environ.get("CNQ_REFRESH_EXTRA", "1")
        if extra == "1":
            quick(store, list(cfg.b_extra), rest)
        elif "/" in extra:                   # "k/n": the k-th of n slices of the lab coins (the engine spreads them over cycles)
            k, n_ = (int(x) for x in extra.split("/"))
            quick(store, list(cfg.b_extra)[k::n_], rest)
        # 11.11: the server's minute loop (CNQ_REFRESH_EXTRA «k/n») never fetches daily bars — it does that once an hour in the
        # «funding» mode; a quick refresh on GitHub still keeps them (each coin at most once per daily.RETRY_MS)
        nd = daily.refresh(store, rest, core, int(time.time() * 1000)) if "/" not in extra else 0
        print(f"quick refresh {ok}/{len(core)} symbols, {nd} daily bars in {time.time() - t0:.0f}s")
        return 0 if ok else 1
    ok = 0
    for bx in core:
        try:
            r = backfill(Config(symbol=bx), store, days=days, intervals=("15m",))
            ok += 1
            print(bx, "15m", r.get("15m"))
        except Exception as e:  # noqa: BLE001
            print("backfill failed", bx, repr(e))
    print(f"backfilled {ok}/{len(core)} symbols in {time.time() - t0:.0f}s")
    # 10.11: daily candles for the true 200-day average of the long regime (≥ 250 days kept), the lab coins included
    print("daily bars:", daily.refresh(store, BingXRest(cfg.bingx), core + list(cfg.b_extra), int(time.time() * 1000)))
    for bx in cfg.b_extra:   # lab-only alt coins: 75 days is enough (σ over 30 days, 14-day range, store check needs 60)
        try:
            r = backfill(Config(symbol=bx), store, days=75, intervals=("15m",))
            print(bx, "15m (lab)", r.get("15m"))
        except Exception as e:  # noqa: BLE001
            print("backfill failed", bx, repr(e))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
