"""«Реальный счёт CRYPTO NOVA на OKX» (22.10.2026, owner: «Публичный портфель» = the real OKX account since 22.10 on top, the system
since 17.10 (demo) below it). The mirror (scripts/mirror_mac.sh → mirror.py) publishes an UNENCRYPTED summary of the SUB-ACCOUNT
ONLY — the autopilot's account, read with the autopilot's key through myspot_sub (GET only) — to web/public_real.json, at most
every 15 minutes. The owner's personal (main) account never goes there: this module does not know the MYSPOT_* key.

  {"exchange": "OKX", "since": ms, "start_usd", "equity_usd", "pnl_usd", "pnl_pct" (percent), "today_usd", "today_pct",
   "spot": [{"sym", "share" (% of the account), "usd", "copy", "copy_reason", "copy_pct"}], "usdt_pct", "usdt_usd",
   "alloc": where the dollars belong (myspot_sub.allocate) {"spot_coins_usd", "spot_cash_usd", "fut_budget_usd", "fut_margin_usd",
            "fut_reserve_usd", "active_coins_usd", "active_wait_usd", "other_usd", "spot_pct", "fut_pct", "active_pct"},
   "futures": [{"inst", "side": "long" | "short", "entry", "stop", "target", "upnl_pct" (price move, %), "upnl_usd", "copy",
                "copy_reason"}],
   copy: true = copied by the followers (spot: the coin is held as lead positions; futures: the position has lead sub-positions);
   copy_reason when false — okx_lead's codes: "usdc_only" (bought through USDC: OKX copies only USDT pairs), "not_supported" (not in
   OKX's copy list), "legacy" (a normal coin bought before the lead mode), "ordinary" (refused as a lead instrument / not a lead
   position / not a lead account); copy_pct = the lead share of the coin, %,
   "spot_pnl_usd" / "fut_pnl_usd": the result since the start split — futures = OKX's realized P/L of the swaps closed since the
   start (positions history, fees and funding included) + the open positions' P/L; spot (portfolio + active spot) = the rest of the
   account's result. null when the history can not be read,
   "closed_n" (futures positions closed since the start, OKX's own history), "curve": [[ms, $ result since the start]] (≤ 1 point
   per 15 min, compact), "asof": ms, "stale": bool,
   "copiers": how many people copy the account on OKX (lead trader; null otherwise), "copy_url": the lead trader's public OKX
   profile https://www.okx.com/copy-trading/account/{uniqueCode} (public by design; null when not a lead trader)}
28.10 (build 46, owner: the futures tab must show the real account's own trades, closed ones with their stats, and the spot tab its
own result by period): "closed": the futures positions closed since the start, OKX's own positions history, newest first, at most
CLOSED_MAX — [{"inst", "side", "open_px", "close_px", "move_pct" (the price move in the trade's direction, %), "pnl_usd" (OKX's
realizedPnl: fees and funding included), "lev", "opened", "closed", "partial" (OKX type 1 / 4: part of it may still be open)}]; "fut_curve": [[ms, $ futures result since the start]] at the
curve's own timestamps (from 28.10 on: points before it have no split — nothing is back-filled), so spot = curve − fut_curve; each
open futures position also has "mark" (OKX mark price), "lev" (the leverage OKX applies), "opened" (OKX cTime) and "sig" (the desk
trade it mirrors, «bal:<id>» — public in web/paper.json; null when not ours).
"actions": what the autopilot really did on this account since the start (its own logs on the writer's machine: spot portfolio
orders, active spot buys / sells, futures opens / closes, positions OKX closed at the stop or target), newest first, at most
ACTIONS_MAX, only filled orders — [{"t", "kind": spot_buy | spot_sell | active_buy | active_sell | fut_open | fut_close |
fut_reduce | fut_gone, "sym", "side" (futures: long | short), "usd" (spot: the filled amount), "px" (average fill price), "sig"}].
28.10 (owner): deposits, withdrawals and transfers between the main account and this sub-account are NOT a result. "flows":
{"in_usd", "out_usd", "net_usd", "n", "last_t", "events": [[ms, ± $]], "by": {kind: [n, $]}, "checked_t" (the last time both bill
lists were read — null: «0» is not confirmed)} — read from OKX's own bills
(funding: deposits, withdrawals, cancelled withdrawals, master ↔ sub transfers; trading: transfers that are not the account's own
funding ↔ trading moves), each valued in USDT at its time (USDT / USDC = 1, other coins at the 1-minute close then). Remembered in
the local state (a bill hash, never published), so bills older than OKX's windows still count. With F(t) = the flows up to t:
  result(t) = equity(t) − start − F(t)        (the published "curve", "pnl_usd", "today_usd"; the state keeps the raw equity − start)
  % = result ÷ (start + Σ flow × (now − t_flow) ÷ (now − since))       (Modified Dietz: a flow counts for the part of the period it
       was in the account — honest when money comes in late, and = result ÷ start when there are no flows; today: the same over the day)
No id, address or hash leaves this module; a failed read keeps the flows already known.
USDT = trading + funding (no Earn: the account is the system 1:1). No key, IP, UID or order id is ever written. No fake numbers:
when the autopilot is not running (no live holder of its lease, or the global stop) the numbers are real but "stale": true; when
the account can not be read, the last published numbers stay, with "stale": true and their old asof (readers also treat an asof
older than 2 hours as stale). today_* are null until a day-start value exists. On by default when OKX_API_* exist; OKX_PUBLIC=off
turns it off. Local state (the curve): ~/.cryptonova_public_real.json. One writer only (writer()): the Mac mirror while the
autopilot runs on the Mac, the server's autopilot service (okx_autopilot --loop with OKX_NODE=server) while it runs there.
Not financial advice. Stdlib only."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time

from . import ivan_watch
from . import myspot_sub as sub
from . import myspot_watch as ms

PATH = "web/public_real.json"
KEYS = ("exchange", "since", "start_usd", "equity_usd", "pnl_usd", "pnl_pct", "today_usd", "today_pct", "spot", "usdt_pct", "usdt_usd",
        "alloc", "futures", "closed_n", "curve", "asof", "stale", "copiers", "copy_url", "spot_pnl_usd", "fut_pnl_usd", "closed", "fut_curve",
        "actions", "flows", "copy_skips", "spot_stops", "spot_orders", "label_ru", "start_label_ru", "fut_realized_usd", "stopped_ru",
        "strategy")      # 25.12: the strategy CRYPTO NOVA AI in % of its own budget — day / since Monday (strategy_stats)
# 06.11 (owner: «счёт не копирует новые позиции китов»): why the futures sleeve did NOT open a desk trade — the latest reason per
# trade, last COPY_SKIPS_MAX, from okx_futures state «copy_skips» (desk trade id = «sig», OKX instrument, plain Russian reason)
COPY_SKIPS_MAX = 30
SPOT_KEYS = ("sym", "share", "usd", "copy", "copy_reason", "copy_pct")
FUT_KEYS = ("inst", "side", "entry", "stop", "target", "upnl_pct", "upnl_usd", "copy", "copy_reason", "mark", "lev", "opened", "sig")
CLOSED_KEYS = ("inst", "side", "open_px", "close_px", "move_pct", "pnl_usd", "lev", "opened", "closed", "partial")
CLOSED_MAX = 50
ACTION_KEYS = ("t", "kind", "sym", "side", "usd", "px", "sig")
ACTION_KINDS = ("spot_buy", "spot_sell", "active_buy", "active_sell", "fut_open", "fut_close", "fut_reduce", "fut_gone",
                "active_park", "active_unpark",        # 28.10 (owner's decision): «Импульс BTC» between its trades in BTC
                "spot_stop_set", "spot_stop_cancel", "spot_stop_fired")   # 09.11: spot stops on the exchange (okx_spot_stops)
# 11.11: «spot_stop_skip» (a stop that could not be placed) is owner-only — never in the public actions; its reason is in the
# autopilot state → «spot_stops» → the owner's health card
ACTIONS_MAX = 30
TAIL_BYTES = 512 * 1024
SYM_RE = re.compile(r"^[A-Z0-9]{1,20}$")
INST_RE = re.compile(r"^[A-Z0-9]{1,20}-(USDT|USDC|USD)-SWAP$")
SIG_RE = re.compile(r"^[a-z][a-z0-9]{1,7}:[A-Za-z0-9._-]{1,64}$")      # 17.11: «ivan2:…» (a digit in the desk key)
REASONS = ("usdc_only", "not_supported", "legacy", "ordinary")
EVERY_S = 15 * 60
STEP_MS = 15 * 60_000
STALE_MS = 2 * 3_600_000
DAY_MS = 86_400_000
CURVE_MAX, CURVE_RECENT = 480, 192            # ≤ 480 points: the last 2 days every 15 min, older ones one per 6 hours
HISTORY = "/api/v5/account/positions-history"
# 24.12 (owner: «отображать не с цифрами результаты на собственном портфеле, а только в процентах… и на споте, и на фьючах»,
# «с 01.01.27, чтобы по-честному было»): the PUBLIC file shows percent only, counted from a new public start, 01.01.2027 00:00 Kyiv.
#   • the base: the account's equity at the first ok pass at / after the start (≤ 15 min later) — state «pub_base», kept forever;
#     deposits, withdrawals and transfers stay out of the result exactly as before (the curve is net of flows; % = Modified Dietz
#     over the base + the flows after it, weighted by the time they were in);
#   • total % = (result now − result at the base) ÷ capital;   futures % = (futures P/L now − futures P/L at the base) ÷ capital;
#     spot % = total % − futures %  (spot = everything that is not the futures: the spot portfolio, the core, the active spot) —
#     so spot % + futures % = total % always; today % = the change of the «1 + total %» index since the day's start (00:00 UTC);
#   • every $ field the app reads keeps its name but is NOTIONAL: a $10 000 base — equity_usd = 10 000 × (1 + total %), results =
#     10 000 × their %, a row's $ (a coin, a position's P/L, a closed trade, an action) = its share of the account × the notional
#     equity; "notional_base": 10000. The real dollars go only to web/public_real.owner.enc.json (MYSPOT_PASS, the myspot scheme)
#     and the writer's local state; owner tools read them through load_full();
#   • before the start: no numbers at all — "pending": true and «Новый публичный отсчёт — с 1 января 2027».
PUBLIC_START = 1_798_754_400_000             # 01.01.2027 00:00 Europe/Kyiv (31.12.2026 22:00 UTC)
NOTIONAL = 10000.0
PENDING_RU = "Новый публичный отсчёт — с 1 января 2027"
PCT_NOTE_RU = ("Результат в % от капитала на 01.01.2027 00:00 (Киев); пополнения, выводы и переводы — не результат. "
               "Спот % + фьючерсы % = итог %. Суммы в $ в этом файле условные — на базу $10 000.")
OWNER_PATH = "web/public_real.owner.enc.json"
PUB_EXTRA = ("notional_base", "public_since", "pending", "pending_ru", "pct", "curve_pct", "pct_note_ru")


def _env(env=None) -> dict:
    return os.environ if env is None else env


def enabled(env=None) -> bool:
    return bool(sub.creds(env)) and (_env(env).get("OKX_PUBLIC") or "on").strip().lower() not in ("off", "no", "0", "false")


def state_path(env=None) -> str:
    return os.path.expanduser(_env(env).get("OKX_PUBLIC_STATE") or "~/.cryptonova_public_real.json")


def load_state(env=None) -> dict:
    try:
        with open(state_path(env), encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_state(st: dict, env=None) -> None:
    p = state_path(env)
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(st, f, separators=(",", ":"))
    os.replace(p + ".tmp", p)


def _r(v, n: int = 2):
    return None if v is None else round(float(v), n)


def closed_count(fetch, host: str, since: int, pages: int = 10) -> int | None:
    """Futures positions closed since the start — OKX's own positions history (GET, 100 a page). None when unreadable."""
    return closed_stats(fetch, host, since, pages)[0]


def closed_stats(fetch, host: str, since: int, pages: int = 10) -> tuple[int | None, float | None]:
    """(closed swaps since the start, their realized P/L in $ — realizedPnl: fees and funding included). (None, None) unreadable."""
    return closed_history(fetch, host, since, pages)[:2]


def _closed_row(h: dict) -> dict:
    """one closed swap of OKX's positions history in public words — no position or order id"""
    op, cp = ms._f(h.get("openAvgPx")), ms._f(h.get("closeAvgPx"))
    d = str(h.get("direction") or h.get("posSide") or "").lower()
    side = d if d in ("long", "short") else None
    move = ((cp / op - 1) * (1 if side == "long" else -1) * 100) if op and cp and side else None
    v = ms._f(h.get("realizedPnl"))
    return {"inst": str(h.get("instId") or ""), "side": side, "open_px": op, "close_px": cp, "move_pct": _r(move),
            "pnl_usd": _r(v if v is not None else ms._f(h.get("pnl"))), "lev": ms._f(h.get("lever")),
            "opened": int(ms._f(h.get("cTime")) or 0) or None, "closed": int(ms._f(h.get("uTime")) or 0) or None,
            "partial": str(h.get("type") or "") in ("1", "4")}        # OKX: 1 partly closed, 4 partly liquidated — the rest may be open


def closed_history(fetch, host: str, since: int, pages: int = 10) -> tuple[int | None, float | None, list]:
    """closed_stats + the closed swaps themselves (newest first, ≤ CLOSED_MAX). (None, None, []) when unreadable."""
    n, pnl, after, rows = 0, 0.0, None, []
    try:
        for _ in range(pages):
            d = ms._call(fetch, host, HISTORY, {"instType": "SWAP", "limit": "100", **({"after": after} if after else {})})
            older = False
            for h in d:
                ut = int(h.get("uTime") or 0)
                if ut >= since:
                    n += 1
                    v = ms._f(h.get("realizedPnl"))
                    pnl += v if v is not None else (ms._f(h.get("pnl")) or 0.0)
                    if len(rows) < CLOSED_MAX:
                        rows.append(_closed_row(h))
                else:
                    older = True
            if len(d) < 100 or older:
                break
            after = str(min(int(h.get("uTime") or 0) for h in d))
    except Exception:  # noqa: BLE001
        return None, None, []
    rows.sort(key=lambda r: -(r["closed"] or 0))
    return n, round(pnl, 2), rows


def _tail(path: str, n: int = TAIL_BYTES) -> list[dict]:
    """the last events of a JSON-lines log (the end of the file only); [] when it is missing"""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - n))
            raw = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    lines = raw.splitlines()[1:] if size > n else raw.splitlines()      # a cut first line is dropped
    out = []
    for ln in lines:
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if isinstance(ev, dict):
            out.append(ev)
    return out


def actions(since: int, logs: dict | None = None) -> list[dict]:
    """28.10 (build 46 §12.4 / §14): the autopilot's own filled orders on this account since the start, newest first — from its
    logs (okx_autopilot / okx_active / okx_futures .LOG), never a guess. No order id leaves this function."""
    from . import okx_active, okx_autopilot, okx_futures
    logs = logs or {"spot": okx_autopilot.LOG, "active": okx_active.LOG, "fut": okx_futures.LOG}
    out = []

    def add(ev, kind, sym, side=None, usd=None, px=None):
        t = int(ev.get("t") or 0)
        sym = str(sym or "").split("-")[0].upper()
        if t >= since and SYM_RE.match(sym):
            out.append({"t": t, "kind": kind, "sym": sym, "side": side, "usd": _r(usd), "px": ms._f(px) or None, "sig": ev.get("id")})
    for ev in _tail(logs["spot"]):
        if ev.get("ev") == "order" and (ms._f(ev.get("filled")) or 0) > 0 and ev.get("side") in ("buy", "sell"):
            add(ev, "spot_" + ev["side"], ev.get("ccy"), usd=ms._f(ev.get("usd")), px=ev.get("avg_px"))
        elif ev.get("ev") in ("spot_stop_set", "spot_stop_cancel", "spot_stop_fired"):   # 09.11: stops on OKX (px = trigger)
            add(ev, ev["ev"], ev.get("ccy"), usd=ms._f(ev.get("usd")), px=ev.get("px"))
    for ev in _tail(logs["active"]):
        if ev.get("ev") in ("buy", "sell", "park", "unpark") and (ms._f(ev.get("filled")) or 0) > 0:
            add(ev, "active_" + {"buy": "buy", "sell": "sell", "park": "park", "unpark": "unpark"}[ev["ev"]], ev.get("ccy") or ev.get("inst"),
                usd=ms._f(ev.get("usd")), px=ev.get("avg_px"))
    # 22.11 (post-mortem: closed trades without a desk-trade id): the futures log's close / reduce lines carry no «id» — they get the
    # sig of the open position on that instrument (the log is in time order); a close ends it. Every fut_* action carries the sig.
    held: dict = {}
    for ev in _tail(logs["fut"]):
        e_ = ev.get("ev")
        side = {"LONG": "long", "SHORT": "short"}.get(str(ev.get("side") or ""))
        inst = str(ev.get("inst") or "")
        sig = ev.get("id") or held.get(inst)
        if e_ == "open" and (ms._f(ev.get("sz")) or 0) > 0:
            if ev.get("id"):
                held[inst] = ev["id"]
            add(ev, "fut_open", ev.get("inst"), side, px=ev.get("avg_px"))
        elif e_ in ("close", "reduce") and ((ms._f(ev.get("filled")) or 0) > 0 or ev.get("lead")):
            add({**ev, "id": sig}, "fut_" + e_, ev.get("inst"), px=ev.get("avg_px"))
        elif e_ == "gone":
            add({**ev, "id": sig}, "fut_gone", ev.get("inst"))
        if e_ in ("close", "gone"):
            held.pop(inst, None)
    out.sort(key=lambda a: -a["t"])
    return out[:ACTIONS_MAX]


# ── 28.10: deposits / withdrawals / master ↔ sub transfers (read-only bills) ──────────────────────────────────────────────
FUND_BILLS, TRADE_BILLS = "/api/v5/asset/bills", "/api/v5/account/bills"
FUND_KIND = {"1": "deposit", "2": "withdrawal", "13": "withdrawal", "20": "transfer", "21": "transfer", "22": "transfer", "23": "transfer"}
FUND_INTERNAL = {"130", "131"}               # the account's own funding ↔ trading moves — not a flow
STABLE = {"USDT", "USDC", "USD"}
FLOW_KINDS = ("deposit", "withdrawal", "transfer")
FLOW_EVENTS_MAX = 200


def _bills(fetch, host: str, path: str, since: int, cursor: str, params: dict | None = None, pages: int = 5) -> list:
    """bills since `since`, newest first, page by page (asset bills page by ts, account bills by billId)"""
    out, after = [], None
    for _ in range(pages):
        d = ms._call(fetch, host, path, {**(params or {}), "limit": "100", **({"after": after} if after else {})})
        out += d
        if len(d) < 100 or any(int(b.get("ts") or 0) < since for b in d):
            break
        last = d[-1]
        after = str(last.get(cursor) or last.get("ts") or "")
        if not after:
            break
    return [b for b in out if int(b.get("ts") or 0) >= since]


def _px_at(fetch, host: str, ccy: str, t: int) -> float | None:
    """the coin's USDT price at t: 1 for USDT / USDC; else the close of the 1-minute candle at t (the ticker when there is none)"""
    if ccy in STABLE:
        return 1.0
    try:
        d = ms._call(fetch, host, "/api/v5/market/history-candles", {"instId": f"{ccy}-USDT", "bar": "1m", "after": str(t + 60_000), "limit": "1"},
                     signed=False)
        if d and ms._f(d[0][4]):
            return ms._f(d[0][4])
        d = ms._call(fetch, host, "/api/v5/market/ticker", {"instId": f"{ccy}-USDT"}, signed=False)
        return ms._f(d[0].get("last")) if d else None
    except Exception:  # noqa: BLE001
        return None


def _hid(prefix: str, b: dict) -> str:
    raw = f"{prefix}:{b.get('billId') or ''}:{b.get('ts')}:{b.get('ccy')}:{b.get('balChg')}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def read_flows(fetch, host: str, since: int, st: dict, now: int | None = None) -> None:
    """adds the new money flows since the start to st["flows"] {hash: [ms, ± $, kind]} (local state only). Never raises: a failed
    read leaves what is already known; a flow whose price can not be read now is tried again next time."""
    known = st.setdefault("flows", {})
    try:
        fund = _bills(fetch, host, FUND_BILLS, since, "ts")
    except Exception:  # noqa: BLE001
        fund = None
    try:
        trade = _bills(fetch, host, TRADE_BILLS, since, "billId", {"type": "1"})       # type 1 = transfer
    except Exception:  # noqa: BLE001
        trade = None
    if fund is not None and trade is not None:   # both bill lists read: «0 flows» is a fact, not a failed read
        st["flows_checked"] = int(now or time.time() * 1000)
    new = []
    internal = []
    for b in fund or []:
        typ, chg = str(b.get("type") or ""), ms._f(b.get("balChg"))
        if not chg:
            continue
        if typ in FUND_INTERNAL:
            internal.append([str(b.get("ccy") or ""), chg, int(b.get("ts") or 0)])
        elif typ in FUND_KIND:
            new.append((_hid("f", b), int(b.get("ts") or 0), str(b.get("ccy") or ""), chg, FUND_KIND[typ]))
    for b in trade or []:
        chg, ccy, t = ms._f(b.get("balChg")), str(b.get("ccy") or ""), int(b.get("ts") or 0)
        if not chg:
            continue
        twin = next((i for i in internal if i[0] == ccy and abs(i[1] + chg) <= 1e-9 + abs(chg) * 1e-6 and abs(i[2] - t) <= 120_000), None)
        if twin is not None:                       # the other half of a funding ↔ trading move inside this account
            internal.remove(twin)
            continue
        if fund is None:                           # without the funding bills an internal move can not be told apart — wait
            continue
        new.append((_hid("t", b), t, ccy, chg, "transfer"))
    for h, t, ccy, chg, kind in new:
        if h in known or not ccy:
            continue
        px = _px_at(fetch, host, ccy, t)
        if px is None:
            continue
        known[h] = [t, round(chg * px, 2), kind]


def flows_summary(st: dict, since: int) -> dict:
    ev = sorted((int(v[0]), float(v[1]), str(v[2])) for v in (st.get("flows") or {}).values()
                if isinstance(v, list) and len(v) == 3 and int(v[0]) >= since)
    by = {k: [0, 0.0] for k in FLOW_KINDS}
    for _t, u, k in ev:
        if k in by:
            by[k][0] += 1
            by[k][1] = round(by[k][1] + u, 2)
    inn = sum(u for _t, u, _k in ev if u > 0)
    out = -sum(u for _t, u, _k in ev if u < 0)
    return {"in_usd": _r(inn), "out_usd": _r(out), "net_usd": _r(inn - out), "n": len(ev), "last_t": ev[-1][0] if ev else None,
            "events": [[t, _r(u)] for t, u, _k in ev][-FLOW_EVENTS_MAX:], "by": by, "checked_t": st.get("flows_checked")}


def _by(v) -> list:
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        return [int(v[0]), round(float(v[1]), 2)]
    return [0, 0.0]


def _f_at(events: list, t: int) -> float:
    return sum(u for te, u in events if te <= t)


def dietz(base: float, events: list, t0: int, t1: int) -> float:
    """the capital a result is divided by: base + every flow in (t0, t1] weighted by the share of the period it was in"""
    span = max(1, t1 - t0)
    return base + sum(u * (t1 - te) / span for te, u in events if t0 < te <= t1)


def compact(curve: list, max_n: int = CURVE_MAX, recent: int = CURVE_RECENT) -> list:
    if len(curve) <= max_n:
        return curve
    old, new = curve[:-recent], curve[-recent:]
    out, last = [], None
    for p in old:
        if last is None or p[0] - last >= 6 * 3_600_000:
            out.append(p)
            last = p[0]
    return (out + new)[-max_n:]


def running(lease: dict | None) -> bool:
    """The autopilot is trading this account right now: a live holder of its lease and no global stop. Unknown → False."""
    return bool(lease) and not lease.get("error") and bool(lease.get("holder")) and not lease.get("stop")


def stopped_ru(ov: dict | None = None) -> str | None:
    """04.12 18:57 (owner: «продолжать… только на демо счете»): the real account's card says the trading stopped — never a fake curve"""
    try:
        if ov is None:
            from . import owner_overrides as O
            ov = O.load()
        k = (ov or {}).get("real_stop_1204") or {}
        return str(k.get("label_ru") or "торговля остановлена 04.12") if k.get("on") else None
    except Exception:  # noqa: BLE001
        return None


def writer(env=None) -> bool:
    """22.10: exactly one writer of web/public_real.json — the machine the autopilot runs on (the lease's «node»): the Mac mirror
    while it is «mac», the server's autopilot service while it is «server». Unknown (no token, unreadable lease) → nobody."""
    from . import okx_lease
    s = okx_lease.status(env)
    return bool(s) and not s.get("error") and s.get("node") == okx_lease.node_of(env)


def build(s: dict, st: dict, now: int, closed_n: int | None = None, fut_realized: float | None = None,
          closed_rows: list | None = None, acts: list | None = None) -> dict:
    """The public summary from myspot_sub.read() (an ok read). Updates st["curve"] and st["fut_curve"]."""
    start = s.get("start") or {}
    s0, since = float(start.get("usd") or sub.START_USD), int(start.get("t") or now)
    eq = float(s["total_usd"])
    fl = flows_summary(st, since)
    ev = [(t, u) for t, u in fl["events"]]
    raw = eq - s0                                  # the state's curve keeps equity − start; the flows come off at publishing
    pnl = raw - _f_at(ev, now)
    fpnl = None if fut_realized is None else fut_realized + sum(float(p.get("upl") or 0.0) for p in (s.get("futures") or {}).get("positions") or [])
    rs = start.get("src") == "restart"            # 21.11: positions open at the restart — their P/L before it is not counted
    if fpnl is not None and rs:
        fpnl -= float(start.get("upl0") or 0.0)
    curve = [p for p in st.get("curve") or [] if isinstance(p, list) and len(p) == 2 and p[0] >= since]
    fcurve = [p for p in st.get("fut_curve") or [] if isinstance(p, list) and len(p) == 2 and p[0] >= since]
    if not curve:
        curve = [[since, 0.0]]
        if not fcurve:
            fcurve = [[since, 0.0]]            # at the start both results are 0 by definition
    if now - curve[-1][0] >= STEP_MS:
        curve.append([now, round(raw, 2)])
        if fpnl is not None:
            fcurve.append([now, round(fpnl, 2)])
    st["curve"] = curve = compact(curve)
    ts = {p[0] for p in curve}
    st["fut_curve"] = fcurve = [p for p in fcurve if p[0] in ts]       # only at the curve's own (kept) timestamps
    day0 = now - now % DAY_MS
    refp = (since, 0.0) if since >= day0 else next(((t, v) for t, v in reversed(curve) if t < day0), None)
    today = today_pct = None
    if refp is not None:
        t_ref, raw_ref = refp
        today = pnl - (raw_ref - _f_at(ev, t_ref))                    # the change of the result, not of the money in the account
        cap = dietz(s0 + raw_ref, ev, t_ref, now)                       # the equity at the day's start + the day's flows, weighted
        today_pct = today / cap * 100 if cap else None
    cap_all = dietz(s0, ev, since, now)
    spot, cps = {}, {}
    for r in list((s.get("spot") or {}).get("rows") or []) + list((s.get("active") or {}).get("rows") or []):
        if r.get("usd"):
            spot[r["ccy"]] = spot.get(r["ccy"], 0.0) + float(r["usd"])
            cps.setdefault(r["ccy"], {k: r.get(k) for k in ("copy", "copy_reason", "copy_pct")})
    cash = float((s.get("cash") or {}).get("usd") or 0.0)
    fut = []
    for p in (s.get("futures") or {}).get("positions") or []:
        long = p.get("side") == "LONG"
        mv = ((p["mark"] / p["entry"] - 1) * (1 if long else -1) * 100) if p.get("mark") and p.get("entry") else None
        fut.append({"inst": p.get("inst"), "side": "long" if long else "short", "entry": p.get("entry"), "stop": p.get("stop"),
                    "target": p.get("tp"), "upnl_pct": _r(mv), "upnl_usd": _r(p.get("upl")), "copy": p.get("copy"),
                    "copy_reason": p.get("copy_reason"), "mark": p.get("mark"), "lev": p.get("lev"), "opened": p.get("ctime"),
                    "sig": p.get("sig")})
    return {"exchange": "OKX", "since": since, "start_usd": _r(s0), "equity_usd": _r(eq), "pnl_usd": _r(pnl),
            "pnl_pct": _r(pnl / cap_all * 100 if cap_all else None), "today_usd": _r(today), "today_pct": _r(today_pct),
            "spot": [{"sym": c, "share": _r(u / eq * 100 if eq else 0.0), "usd": _r(u), **cps.get(c, {})}
                     for c, u in sorted(spot.items(), key=lambda x: -x[1])],
            "spot_pnl_usd": _r(pnl - fpnl) if fpnl is not None else None, "fut_pnl_usd": _r(fpnl),
            "usdt_pct": _r(cash / eq * 100 if eq else 0.0), "usdt_usd": _r(cash), "alloc": dict(s.get("alloc") or {}), "futures": fut,
            "closed_n": int(closed_n or 0), "curve": [[int(t), _r(v - _f_at(ev, t))] for t, v in curve], "asof": now,
            "stale": not running(s.get("lease")), "flows": fl,
            "copiers": (s.get("lead") or {}).get("copiers"), "copy_url": (s.get("lead") or {}).get("url"),
            "closed": list(closed_rows or [])[:CLOSED_MAX], "fut_curve": [[int(t), _r(v)] for t, v in fcurve],
            "actions": list(acts or [])[:ACTIONS_MAX], "copy_skips": copy_skips(), "spot_stops": spot_stops(), "spot_orders": spot_orders(),
            "label_ru": (start.get("label_ru") or None) if rs else None,
            # 21.11 07:47 (owner): shown rounded «стартовый капитал ≈ $10 000»; every result uses the exact start_usd
            # 21.11 (fix): OKX's realized P/L of the swaps CLOSED since «since» only — the closed-trade total; fut_pnl_usd also holds
            # the open positions' P/L after the restart (their P/L before it, upl0, is taken off) and is not a closed total
            "fut_realized_usd": _r(fut_realized),
            "start_label_ru": ("стартовый капитал ≈ $" + f"{round(s0, -3):,.0f}".replace(",", " ")) if rs else None,
            "stopped_ru": stopped_ru(), "strategy": None}


def spot_orders(env=None) -> dict | None:
    """20.11: a neutral PUBLIC count of the resting spot limit buys (the owner's core ladder) — {open, filled, since}; no prices or
    levels (those are owner-only, owner_health.with_ladder)"""
    try:
        from . import okx_autopilot, okx_ladder
        sm = okx_ladder.summary(okx_autopilot.load_state(env))
    except Exception:  # noqa: BLE001
        return None
    if not sm:
        return None
    out = {"open": int(sm["open"]), "filled": int(sm["filled_n"]), "since": int(sm["placed_t"]) if sm.get("placed_t") else None}
    try:                                         # 21.11: the owner's core buy — per coin state / $ / refusal code (digits), no prices
        cs = okx_ladder.core_summary(okx_autopilot.load_state(env))
        if cs:
            out["core"] = {"status": cs["status"], "orders": [{k: x.get(k) for k in ("ccy", "state", "usd", "bought_usd", "tries", "code", "cash_short")}
                                                               for x in cs["orders"]]}
    except Exception:  # noqa: BLE001
        pass
    return out


def spot_stops(env=None) -> list:
    """11.11: a harmless PUBLIC summary of the protective spot stops — [{sym, ok, px, since}]: ok = on OKX at px; not ok = wanted but
    missing since `since`. The reason (raw OKX text) stays in the autopilot state — owner-only (owner_health.with_stop_reasons)."""
    try:
        from . import okx_autopilot
        st = okx_autopilot.load_state(env)
        miss = st.get("spot_stop_missing") or {}
        out = [{"sym": c, "ok": True, "px": ms._f((v or {}).get("px")) or None, "since": None}
               for c, v in sorted((st.get("spot_stops") or {}).items()) if c not in miss]
        # «code» — only the digits of OKX's own order code (sCode) from the reason, for diagnosis; the text stays owner-only
        out += [{"sym": c, "ok": False, "px": None, "since": int((v or {}).get("t") or 0) or None,
                 "code": (re.findall(r"sCode (\d{1,8})", str((v or {}).get("why") or "")) or [None])[0]} for c, v in sorted(miss.items())]
        return out
    except Exception:  # noqa: BLE001
        return []


def copy_skips(env=None) -> list:
    try:
        from . import okx_futures
        return list((okx_futures.load_state(env).get("copy_skips") or []))[-COPY_SKIPS_MAX:]
    except Exception:  # noqa: BLE001
        return []


def clean(doc: dict) -> dict:
    """Exactly the public keys, nothing else at any level (refuses anything that looks like an id, a key or an address)."""
    if set(doc) != set(KEYS):
        raise ValueError("public_real: wrong keys")
    out = {k: doc[k] for k in KEYS}
    out["spot"] = [{k: x.get(k) for k in SPOT_KEYS} for x in doc.get("spot") or []]
    out["futures"] = [{k: x.get(k) for k in FUT_KEYS} for x in doc.get("futures") or []]
    for x in out["spot"] + out["futures"]:            # only the known values: a bool (or null) and one of the codes
        x["copy"] = x["copy"] if isinstance(x.get("copy"), bool) else None
        x["copy_reason"] = x["copy_reason"] if x.get("copy_reason") in REASONS else None
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None      # noqa: E731
    for x in out["futures"]:                           # 28.10: numbers only; «sig» only in the desk-trade shape
        x["mark"], x["lev"] = num(x.get("mark")), num(x.get("lev"))
        x["opened"] = int(x["opened"]) if num(x.get("opened")) else None
        x["sig"] = x["sig"] if isinstance(x.get("sig"), str) and SIG_RE.match(x["sig"]) else None
    out["closed"] = []
    for x in (doc.get("closed") or [])[:CLOSED_MAX]:
        if not isinstance(x, dict) or not INST_RE.match(str(x.get("inst") or "")):
            continue
        r = {k: num(x.get(k)) for k in CLOSED_KEYS}
        r["inst"], r["side"] = x["inst"], x.get("side") if x.get("side") in ("long", "short") else None
        r["opened"], r["closed"] = (int(r["opened"]) if r["opened"] else None), (int(r["closed"]) if r["closed"] else None)
        r["partial"] = x.get("partial") is True
        out["closed"].append(r)
    out["actions"] = []
    for x in (doc.get("actions") or [])[:ACTIONS_MAX]:
        if not isinstance(x, dict) or x.get("kind") not in ACTION_KINDS or not SYM_RE.match(str(x.get("sym") or "")) or not num(x.get("t")):
            continue
        out["actions"].append({"t": int(x["t"]), "kind": x["kind"], "sym": x["sym"],
                               "side": x.get("side") if x.get("side") in ("long", "short") else None,
                               "usd": num(x.get("usd")), "px": num(x.get("px")),
                               "sig": x["sig"] if isinstance(x.get("sig"), str) and SIG_RE.match(x["sig"]) else None})
    f = doc.get("flows") if isinstance(doc.get("flows"), dict) else {}
    out["flows"] = {"in_usd": num(f.get("in_usd")) or 0.0, "out_usd": num(f.get("out_usd")) or 0.0, "net_usd": num(f.get("net_usd")) or 0.0,
                    "n": int(num(f.get("n")) or 0), "last_t": int(f["last_t"]) if num(f.get("last_t")) else None,
                    "events": [[int(e[0]), num(e[1])] for e in f.get("events") or []
                               if isinstance(e, (list, tuple)) and len(e) == 2 and num(e[0]) and num(e[1]) is not None][-FLOW_EVENTS_MAX:],
                    "by": {k: _by((f.get("by") if isinstance(f.get("by"), dict) else {}).get(k)) for k in FLOW_KINDS},
                    "checked_t": int(f["checked_t"]) if num(f.get("checked_t")) else None}
    out["fut_curve"] = [[int(p[0]), num(p[1])] for p in doc.get("fut_curve") or []
                        if isinstance(p, (list, tuple)) and len(p) == 2 and num(p[0]) and num(p[1]) is not None]
    out["alloc"] = {k: (doc.get("alloc") or {}).get(k) for k in sub.ALLOC_KEYS}
    out["copy_skips"] = [{"t": int(x["t"]), "sig": x["sig"] if isinstance(x.get("sig"), str) and SIG_RE.match(x["sig"]) else None,
                          "inst": x["inst"] if INST_RE.match(str(x.get("inst") or "")) else None, "why": str(x.get("why") or "")[:200]}
                         for x in (doc.get("copy_skips") or [])[-COPY_SKIPS_MAX:] if isinstance(x, dict) and num(x.get("t"))]
    out["spot_stops"] = [{"sym": x["sym"], "ok": bool(x.get("ok")), "px": num(x.get("px")), "since": int(x["since"]) if num(x.get("since")) else None,
                          **({"code": str(x["code"])} if str(x.get("code") or "").isdigit() else {})}
                         for x in (doc.get("spot_stops") or [])[:40] if isinstance(x, dict) and SYM_RE.match(str(x.get("sym") or ""))]
    so = doc.get("spot_orders") if isinstance(doc.get("spot_orders"), dict) else None
    out["spot_orders"] = ({"open": int(num(so.get("open")) or 0), "filled": int(num(so.get("filled")) or 0),
                           "since": int(num(so.get("since"))) if num(so.get("since")) else None} if so else None)
    co = (so or {}).get("core") if isinstance((so or {}).get("core"), dict) else None
    if out["spot_orders"] is not None and co:
        out["spot_orders"]["core"] = {"status": str(co.get("status") or "")[:12],
                                      "orders": [{"ccy": x["ccy"], "state": str(x.get("state") or "")[:20], "usd": num(x.get("usd")),
                                                  "bought_usd": num(x.get("bought_usd")), "tries": int(num(x.get("tries")) or 0),
                                                  **({"code": str(x["code"])} if str(x.get("code") or "").isdigit() else {}),
                                                  **({"cash_short": True} if x.get("cash_short") else {})}
                                                 for x in (co.get("orders") or [])[:6] if isinstance(x, dict) and SYM_RE.match(str(x.get("ccy") or ""))]}
    lb = doc.get("label_ru")                           # 21.11: «Реальный счёт CRYPTO NOVA AI · с 21.11.2026» after the restart
    out["label_ru"] = lb if isinstance(lb, str) and 0 < len(lb) <= 80 and "\n" not in lb else None
    sl = doc.get("start_label_ru")
    out["start_label_ru"] = sl if isinstance(sl, str) and 0 < len(sl) <= 60 and "\n" not in sl else None
    sr = doc.get("stopped_ru")
    out["stopped_ru"] = sr if isinstance(sr, str) and 0 < len(sr) <= 60 and "\n" not in sr else None
    fr = doc.get("fut_realized_usd")
    out["fut_realized_usd"] = fr if isinstance(fr, (int, float)) and not isinstance(fr, bool) else None
    sg = doc.get("strategy") if isinstance(doc.get("strategy"), dict) else None
    out["strategy"] = ({k: (sg.get(k) if isinstance(sg.get(k), (int, float)) and not isinstance(sg.get(k), bool) else None) for k in STRAT_KEYS}
                       if sg else None)
    out["copiers"] = int(doc["copiers"]) if isinstance(doc.get("copiers"), (int, float)) else None
    out["copy_url"] = doc["copy_url"] if isinstance(doc.get("copy_url"), str) and doc["copy_url"].startswith(sub.ld.PROFILE) else None
    return out


# 25.12 (owner, for «Cryptonova News»: «Просто пишем, что наша стратегия Cryptonova AI работает. Столько-то процентов в плюсе за
# сутки, за неделю… с понедельника по воскресенье»): the strategy's realized result (the real DCA sleeve's own closed trades —
# okx_dca state «closed», OKX's realizedPnl) over the last 24 h and since Monday 00:00 Kyiv, in % of the strategy's budget (the key's
# working_usd; when it changes inside the window — the time-weighted budget, its history kept in the writer's state). % and counts only.
STRAT_KEYS = ("asof", "day_pct", "day_n", "day_wins", "day_losses", "week_from", "week_pct", "week_n", "week_wins", "week_losses",
              "prev_from", "prev_pct", "prev_n", "prev_wins", "prev_losses")        # prev_*: the last FINISHED week Mon–Sun


def _monday_kyiv(now: int) -> int:
    import datetime as _dt
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Kyiv")
    except Exception:  # noqa: BLE001
        tz = _dt.timezone(_dt.timedelta(hours=2))
    d = _dt.datetime.fromtimestamp(now / 1000, tz)
    m = (d - _dt.timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(m.timestamp() * 1000)


def _twb(hist: list, a: int, b: int) -> float:
    """the time-weighted budget over [a, b] from [[t, budget], …] (a step; before the first point — the first budget)"""
    if not hist or b <= a:
        return float(hist[-1][1]) if hist else 0.0
    pts = sorted((int(t), float(v)) for t, v in hist)
    tot, cur, t0 = 0.0, pts[0][1], a
    for t, v in pts:
        if t <= a:
            cur = v
            continue
        if t >= b:
            break
        tot += cur * (t - t0)
        cur, t0 = v, t
    tot += cur * (b - t0)
    return tot / (b - a)


def strategy_pct(closed: list, hist: list, now: int) -> dict:
    """{"day_pct", "week_pct", counts} from the strategy's closed trades [{closed (ms), pnl ($)}] — % of the time-weighted budget"""
    rows = [(int(c["closed"]), float(c.get("pnl") or 0.0)) for c in closed or []
            if isinstance(c, dict) and c.get("closed") and not c.get("pending")]
    d0, w0 = now - DAY_MS, _monday_kyiv(now)
    day = [p for t, p in rows if d0 < t <= now]
    week = [p for t, p in rows if w0 <= t <= now]
    p0 = w0 - 7 * DAY_MS
    prev = [p for t, p in rows if p0 <= t < w0]
    bd, bw, bp = _twb(hist, d0, now), _twb(hist, w0, now), _twb(hist, p0, w0)
    return {"asof": now, "day_pct": _r(sum(day) / bd * 100) if bd else None, "day_n": len(day), "day_wins": sum(1 for p in day if p > 0),
            "day_losses": sum(1 for p in day if p < 0), "week_from": w0,
            "week_pct": _r(sum(week) / bw * 100) if bw else None, "week_n": len(week),
            "week_wins": sum(1 for p in week if p > 0), "week_losses": sum(1 for p in week if p < 0),
            "prev_from": p0, "prev_pct": _r(sum(prev) / bp * 100) if bp else None, "prev_n": len(prev),
            "prev_wins": sum(1 for p in prev if p > 0), "prev_losses": sum(1 for p in prev if p < 0)}


def strategy_stats(env, st: dict, now: int) -> dict | None:
    """the writer's pass: the real DCA sleeve's state on this machine + the key's working size; None when either is missing"""
    try:
        from . import okx_dca as D, owner_overrides as O
        w = float(D.working(O.load(env=env)))
        hist = st.setdefault("strat_budget", [])
        if not hist or float(hist[-1][1]) != w:
            hist.append([int(now), w])
        return strategy_pct(D.load_state(env).get("closed") or [], hist, now)
    except Exception:  # noqa: BLE001 — the summary never fails because of the strategy line
        return None


def public_start(env=None) -> int:
    """the public start (ms); OKX_PUBLIC_START (ms or ISO) overrides it — tests and a later owner decision only"""
    v = (_env(env).get("OKX_PUBLIC_START") or "").strip()
    if v:
        try:
            return int(v) if v.isdigit() else int(__import__("datetime").datetime.fromisoformat(v).timestamp() * 1000)
        except ValueError:
            pass
    return PUBLIC_START


def update_base(doc: dict, st: dict, now: int, start: int = PUBLIC_START) -> dict | None:
    """records the public base once, at the first ok pass at / after `start` (the full doc of that pass); the futures part's base is
    filled at the first pass that has it (OKX's history unreadable at the base pass). Returns the base (None before the start)."""
    b = st.get("pub_base") if isinstance(st.get("pub_base"), dict) else None
    if b is None and now >= start and doc.get("equity_usd") is not None and doc.get("pnl_usd") is not None:
        b = {"t": int(now), "start": int(start), "eq": float(doc["equity_usd"]), "res": float(doc["pnl_usd"]),
             "fut": doc.get("fut_pnl_usd"), "fut_realized": doc.get("fut_realized_usd"), "closed_n": int(doc.get("closed_n") or 0),
             "since": doc.get("since")}
        st["pub_base"] = b
    if b is not None and b.get("fut") is None and doc.get("fut_pnl_usd") is not None:
        b["fut"], b["fut_t"] = doc["fut_pnl_usd"], int(now)
        if b.get("fut_realized") is None:
            b["fut_realized"] = doc.get("fut_realized_usd")
    return b


def _kyiv_date(ms: int) -> str:
    import datetime as _dt
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Europe/Kyiv")
    except Exception:  # noqa: BLE001
        tz = _dt.timezone(_dt.timedelta(hours=2))
    return f"{_dt.datetime.fromtimestamp(ms / 1000, tz):%d.%m.%Y}"


def public_view(doc: dict, base: dict | None, start: int = PUBLIC_START) -> dict:
    """the full (owner) doc → the PUBLIC doc: the same keys the readers know + PUB_EXTRA, percent only, every $ notional (see
    PUBLIC_START above). No real dollar figure of the account survives: rows are rescaled to the notional equity, aggregates are
    10 000 × their %, flows are zeroed (the curve is already net of them)."""
    d = json.loads(json.dumps(clean(doc)))
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None      # noqa: E731
    eq = num(doc.get("equity_usd")) or 0.0
    asof = int(num(doc.get("asof")) or start)
    ev_all = [(int(e[0]), float(e[1])) for e in ((doc.get("flows") or {}).get("events") or []) if num(e[1]) is not None]
    pct = {"total": None, "spot": None, "futures": None, "today": None}
    curve_pct, curve_n, fcurve_n = [], [], []
    agg = dict.fromkeys(("start_usd", "equity_usd", "pnl_usd", "pnl_pct", "today_usd", "today_pct", "spot_pnl_usd", "fut_pnl_usd",
                         "fut_realized_usd"))
    if base is None and num(doc.get("start_usd")) and num(doc.get("since")) and num(doc.get("pnl_usd")) is not None:
        # 26.12 23:05 (owner: «в приложении нет доступа к данным… ничего не отображается»): a null public doc before 01.01 left the
        # app on «загружается». Until the new count starts, the public doc counts in % from the account's own start (since/start_usd,
        # result 0 there) — still notional, no real $; the 01.01 base replaces this the moment it is recorded.
        base = {"t": int(doc["since"]), "eq": float(doc["start_usd"]), "res": 0.0, "fut": 0.0, "fut_realized": 0.0, "closed_n": 0,
                "interim": True}
    pending = base is None
    if pending:
        notional_eq, bt = NOTIONAL, int(start)
    else:
        bt, B, r0 = int(base["t"]), float(base["eq"]), float(base["res"])
        ev = [(t, u) for t, u in ev_all if t > bt]

        def cap(t):
            return dietz(B, ev, bt, t)

        def P(res, t):
            c = cap(t)
            return (float(res) - r0) / c if c else None
        pts = [(bt, 0.0)] + [(int(t), P(v, int(t))) for t, v in doc.get("curve") or [] if int(t) > bt and num(v) is not None]
        p_now = P(doc["pnl_usd"], asof) if num(doc.get("pnl_usd")) is not None else None
        if p_now is not None and (not pts or pts[-1][0] < asof):
            pts.append((asof, p_now))
        pts = [(t, v) for t, v in pts if v is not None]
        f0 = num(base.get("fut"))
        pf_now = None
        if f0 is not None and num(doc.get("fut_pnl_usd")) is not None and cap(asof):
            pf_now = (float(doc["fut_pnl_usd"]) - f0) / cap(asof)
            fpts = [(bt, 0.0)] + [(int(t), (float(v) - f0) / cap(int(t))) for t, v in doc.get("fut_curve") or []
                                  if int(t) > bt and num(v) is not None and cap(int(t))]
            if fpts[-1][0] < asof:
                fpts.append((asof, pf_now))
            fcurve_n = [[t, _r(NOTIONAL * v)] for t, v in fpts]
        day0 = asof - asof % DAY_MS
        ref = 0.0 if bt >= day0 else next((v for t, v in reversed(pts) if t <= day0), None)
        today = ((1 + p_now) / (1 + ref) - 1) if p_now is not None and ref is not None and (1 + ref) else None
        if p_now is not None:
            notional_eq = NOTIONAL * (1 + p_now)
            pct.update(total=_r(p_now * 100), today=_r(today * 100) if today is not None else None)
            if pf_now is not None:
                pct.update(futures=_r(pf_now * 100), spot=_r(pct["total"] - _r(pf_now * 100)))    # adds up exactly after rounding
            fr0, fr = num(base.get("fut_realized")), num(doc.get("fut_realized_usd"))
            agg.update(start_usd=NOTIONAL, equity_usd=_r(notional_eq), pnl_usd=_r(NOTIONAL * p_now), pnl_pct=pct["total"],
                       today_usd=_r(NOTIONAL * (p_now - ref)) if ref is not None else None, today_pct=pct["today"],
                       spot_pnl_usd=_r(NOTIONAL * (p_now - pf_now)) if pf_now is not None else None,
                       fut_pnl_usd=_r(NOTIONAL * pf_now) if pf_now is not None else None,
                       fut_realized_usd=_r(NOTIONAL * (fr - fr0) / cap(asof)) if fr is not None and fr0 is not None and cap(asof) else None)
        else:
            notional_eq = NOTIONAL
        curve_pct = [[t, _r(v * 100)] for t, v in pts]
        curve_n = [[t, _r(NOTIONAL * v)] for t, v in pts]
    k = notional_eq / eq if eq else 0.0                     # a row's real $ → its share of the account × the notional equity
    sc = lambda v: _r(float(v) * k) if num(v) is not None else None      # noqa: E731
    for x in d["spot"]:
        x["usd"] = sc(x.get("usd"))
    for x in d["futures"]:
        x["upnl_usd"] = sc(x.get("upnl_usd"))
    d["usdt_usd"] = sc(d.get("usdt_usd"))
    d["alloc"] = {kk: (sc(v) if kk.endswith("_usd") else v) for kk, v in (d.get("alloc") or {}).items()}
    d["closed"] = [{**x, "pnl_usd": sc(x.get("pnl_usd"))} for x in d["closed"] if not pending and int(x.get("closed") or 0) >= bt]
    d["actions"] = [{**x, "usd": sc(x.get("usd"))} for x in d["actions"] if not pending and int(x.get("t") or 0) >= bt]
    so = d.get("spot_orders")
    if isinstance(so, dict) and isinstance(so.get("core"), dict):
        so["core"]["orders"] = [{**x, "usd": sc(x.get("usd")), "bought_usd": sc(x.get("bought_usd"))} for x in so["core"].get("orders") or []]
    for x in d.get("copy_skips") or []:                     # a reason text never carries a $ amount of the account
        x["why"] = re.sub(r"\$\s?\d[\d\s.,]*|\d[\d\s.,]*\s?\$", "$…", str(x.get("why") or ""))
    n_fl = 0 if pending else sum(1 for t, _u in ev_all if t > bt)
    fl = d.get("flows") or {}
    d["flows"] = {"in_usd": 0.0, "out_usd": 0.0, "net_usd": 0.0, "n": n_fl, "last_t": None, "events": [],
                  "by": {kk: [0, 0.0] for kk in FLOW_KINDS}, "checked_t": fl.get("checked_t")}
    d.update(agg)
    d.update({"since": bt, "curve": curve_n, "fut_curve": fcurve_n, "start_label_ru": None,
              "closed_n": 0 if pending else max(0, int(doc.get("closed_n") or 0) - int(base.get("closed_n") or 0)),
              "label_ru": PENDING_RU if pending else f"Публичный портфель CRYPTO NOVA AI · с {_kyiv_date(bt)}",
              "notional_base": NOTIONAL, "public_since": bt, "pending": pending, "pending_ru": PENDING_RU if pending else None,
              "pct": pct, "curve_pct": curve_pct, "pct_note_ru": PCT_NOTE_RU})
    return d


def clean_public(doc: dict) -> dict:
    """the shape check of a public doc: exactly KEYS + PUB_EXTRA and notional_base = 10 000 (anything else → ValueError)"""
    if set(doc) != set(KEYS) | set(PUB_EXTRA) or doc.get("notional_base") != NOTIONAL:
        raise ValueError("public_real: not a public (percent / notional) doc")
    return doc


def owner_blob(doc: dict, base: dict | None, env=None) -> dict | None:
    """the full doc with its real dollars + the public base, encrypted with MYSPOT_PASS (the myspot / ivan scheme); None without it"""
    pw = (_env(env).get("MYSPOT_PASS") or "").strip()
    if not pw:
        return None
    return ivan_watch.encrypt({**clean(doc), "pub_base": base}, pw, asof=doc.get("asof"))


def publish(doc: dict, token: str, repo: str = ivan_watch.DEFAULT_REPO, http=None, base: dict | None = None, env=None,
            start: int | None = None) -> bool:
    """web/public_real.json = the PUBLIC view (percent, notional $); web/public_real.owner.enc.json = the real $ (encrypted)"""
    if not token:
        return False
    url = f"https://api.github.com/repos/{repo}/contents/{PATH}"
    hdr = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "cnq-public-real"}
    pub = clean_public(public_view(doc, base, public_start(env) if start is None else start))
    body = json.dumps(pub, ensure_ascii=False, separators=(",", ":"))
    ok = ivan_watch.put_contents(url, hdr, base64.b64encode(body.encode()).decode(), "public real: update", http=http)
    blob = owner_blob(doc, base, env)
    if ok and blob is not None:
        try:
            ivan_watch.publish_ivan(blob, token, repo, http=http, path=OWNER_PATH, message="public real: owner (encrypted)")
        except Exception:  # noqa: BLE001 — the public file is out; the owner's copy follows on the next pass
            pass
    return ok


_FULL_CACHE: dict = {}


def load_full(web: str = "web", env=None, max_age_ms: int = STALE_MS) -> dict:
    """the account doc WITH its real dollars for the owner's tools and the real-money logic (the risk ladder, Ivan's probation, the
    strategy board): 1) the writer's own local state («last», this machine), when fresh; 2) web/public_real.owner.enc.json decrypted
    with MYSPOT_PASS; 3) the public doc (percent / notional — "notional_base" says so). {} when nothing is there."""
    now = int(time.time() * 1000)
    try:
        last = load_state(env).get("last")
        if isinstance(last, dict) and last.get("asof") and now - int(last["asof"]) <= max_age_ms and "notional_base" not in last:
            return last
    except Exception:  # noqa: BLE001
        pass
    pw = (_env(env).get("MYSPOT_PASS") or "").strip()
    op = os.path.join(web, os.path.basename(OWNER_PATH))
    if pw and os.path.exists(op):
        try:
            stt = os.stat(op)
            key = (op, stt.st_mtime, stt.st_size, hashlib.sha256(pw.encode()).hexdigest()[:8])
            if _FULL_CACHE.get("k") != key:
                with open(op, encoding="utf-8") as f:
                    full = ivan_watch.decrypt(f.read(), pw)
                _FULL_CACHE.clear()
                _FULL_CACHE.update(k=key, v=full)
            v = _FULL_CACHE.get("v")
            if isinstance(v, dict):
                return {kk: vv for kk, vv in v.items() if kk != "pub_base"}
        except Exception:  # noqa: BLE001 — a wrong passphrase or a broken file: the public doc below
            pass
    try:
        with open(os.path.join(web, "public_real.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def run(env=None, fetch=None, now: int | None = None, put=None, state: dict | None = None, save=None) -> dict | None:
    """read (GET only) → summary → publish when it changed. None when off. A failed read republishes the last numbers as stale."""
    if not enabled(env) or not writer(env):
        return None
    e = _env(env)
    now = int(now or time.time() * 1000)
    own_state = state is None                     # the server's own run (tests hand in a state) — only then the auto share
    if state is None:
        state = load_state(env)
        save = save or (lambda s_: save_state(s_, env))
    s = sub.read(env, fetch, now)
    if s and s.get("ok"):
        if fetch is None:
            fetch = ms.make_fetch(*sub.creds(env))
        host = "https://" + s["host"]
        try:                                       # 21.11 (owner): the restart of the public history, once, after his deposit
            from . import okx_restart
            old_t = int(s["start"].get("t") or now)
            if okx_restart.maybe_activate(s, state, now, env, closed_old=lambda: closed_history(fetch, host, old_t)[2]):
                s = {**s, "start": sub.start(env)}
        except Exception:  # noqa: BLE001 — never blocks the summary; the next pass tries again
            pass
        since = int(s["start"].get("t") or now)
        try:
            acts = actions(since)
        except Exception:  # noqa: BLE001 — the summary never fails because of a log
            acts = []
        try:
            read_flows(fetch, "https://" + s["host"], since, state, now)
        except Exception:  # noqa: BLE001 — never fails because of the flows: the known ones stay
            pass
        doc = clean({**build(s, state, now, *closed_history(fetch, "https://" + s["host"], since), acts=acts),
                     "strategy": strategy_stats(env, state, now)})
        update_base(doc, state, now, public_start(env))      # 24.12: the public base, once, at 01.01.2027 00:00 Kyiv
        try:                                       # 06.11 (owner 05.11, backlog 87): the weekly auto futures share
            if not own_state:
                raise LookupError
            from cnq.execution import auto_alloc
            closed_aa = doc.get("closed") or []
            if s["start"].get("src") == "restart":    # 21.11: the weekly review keeps its own 30 days of swaps, not the public window
                closed_aa = closed_history(fetch, host, auto_alloc.WHALE_ERA_MS)[2] or closed_aa
            auto_alloc.update(closed_aa, float(doc.get("start_usd") or 0.0), now, env=env)
        except Exception:  # noqa: BLE001 — the summary never fails because of the auto share
            pass
    elif state.get("last"):
        # the last real numbers, their own asof — never invented ones (a «last» from before 28.10 gets the new keys empty)
        doc = clean({**{k: None for k in KEYS}, "closed": [], "fut_curve": [], "actions": [], "flows": {}, "copy_skips": copy_skips(env), "spot_stops": spot_stops(env),
                     "spot_orders": spot_orders(env), **state["last"], "stale": True})
    else:
        return None
    if put is None:
        tok, repo = e.get("CNQ_GH_TOKEN", ""), e.get("CNQ_GH_REPO") or ivan_watch.DEFAULT_REPO
        put = (lambda d: publish(d, tok, repo, base=state.get("pub_base"), env=env)) if tok else None
    if doc != state.get("last") and put is not None:
        if not put(doc):
            raise RuntimeError("GitHub не принял web/public_real.json")
        state["last"] = doc
    if save:
        save(state)
    return doc
