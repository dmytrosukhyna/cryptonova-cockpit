"""«Автопилот OKX · фьючерсы» (22.10.2026) — the futures sleeve of the owner's OKX sub-account follows FUTURES · CRYPTO NOVA
(«отобранные сигналы»): the desks the closed system's header adds up — the MAIN desk and «Импульс BTC» (imp), plus
«Сигналы CRYPTO NOVA» (own) once its live record passes the gate (≥ 30 trades, ≥ +0.3 % a trade) — the same open / close / stop /
target events the Bybit demo mirror follows (web/paper.json; cnq/execution/mirror.py fetch_desk / step). The header shows them as
ONE $10 000 account (their average), so each desk gets an equal part of the budget.
The main desk (28.10, owner: «система должна автоматически определять самую эффективную систему и переключаться на нее»): «current» of
web/desk_select.json (cnq/agents/desk_select.py — slow, evidence-based, at most once in 7 days, never with an open position of the
current desk on this account), read through panel_header.main_desk like the panel header; missing / broken / unreachable →
«Агрессивная» (the owner's 28.10 choice). OKX_FUT_PROFILES overrides everything. Guard: while this account still holds a position of
the previous main desk (state «main»), that desk stays the main one until the position is closed — a position never changes desk.

What it does, once a minute inside the autopilot window (okx_autopilot --loop) and once on --run:
  • a desk trade → a USDT-margined perpetual swap (instType SWAP,
    <COIN>-USDT-SWAP), isolated margin, a limit IOC entry at most OKX_SLIP (0.4 %) worse than the best price, with a stop-loss
    (and the desk's final target) ATTACHED to the order (attachAlgoOrds, trigger on the last price — what a lead trader needs);
    the stop is then checked on OKX: missing or wrong → amended or placed again for the whole position; if that fails too, the
    position is closed at once — never a position without a stop;
  • a moved desk stop / target → the OKX stop / target amended; a partial desk exit (qty_left) → a reduce-only partial close;
  • a trade the desk closed → a reduce-only market close of the whole position and its stop orders cancelled;
  • a position closed by OKX itself (stop or target hit) → forgotten.
Late-join guard (22.10 review): a desk trade is mirrored only if it was opened after the autopilot's first live start (and is ≤ 45
min old), OR the price now is at most OKX_FUT_JOIN_GAP (0.3 %) worse than the desk's entry; otherwise it is skipped («пропущено:
сделка открыта раньше, цена ушла на X% от входа системы») and looked at again a minute later. The size always comes from the worst
price the entry may fill at vs the desk's stop, so the risk stays within the cap whatever the fill.

Size: the desk's own risk (risk_usd ÷ desk equity) applied to the desk's part of the FUTURES BUDGET = OKX_FUT_SHARE (0.15 since the
owner's decision of 28.10; 0.25 before) of the STARTING capital + the futures' own result (budget(), okx_alloc.fut_budget). Leverage
stays 2x, at most 3x (owner's decision of 28.10: no change). Hard caps (env can only make them stricter):
  leverage ≤ 3 (OKX_FUT_MAX_LEV, default 2; isolated margin, set per instrument) and all positions' notional ≤ budget × leverage;
  risk per trade = the desk's own risk share × this desk's part of the budget (owner 22.10: «риск как у системы»), never more than
  1 % of the whole budget (distance to the stop × size);   at most 5 open positions;
  daily loss stop: realised P/L of the UTC day + open losses ≤ −3 % of the budget → no new entries until the next UTC day;
  the kill switch ~/.cryptonova_okx_stop (shared with the spot autopilot): nothing is placed at all — positions keep their stops on
  OKX; `--fut-close` closes them now.
Money: real only with CNQ_LIVE_TRADING=yes given in the autopilot window («--live» + «ДА»); otherwise OKX demo trading (header
x-simulated-trading: 1, a demo key). A key with «Withdraw» is refused; the account must be in the «Фьючерсы» mode (acctLv 2, the
API's «Spot and futures mode»); in the «Спот» mode (acctLv 1) OKX has no swaps and this part does nothing. A copy trader account
(roleType 2) is refused: a lead must not copy anyone.
Lead trader («Копировать CRYPTO NOVA»): detected from the account config (roleType 1) or OKX_IS_LEAD=1. 22.10 (owner: everything
the account trades must be copyable): an entry on a swap that is not yet a lead instrument (traderInsts) first adds it —
POST /api/v5/copytrading/set-instruments, instType SWAP, the full list (current + new) — and enters in the same pass; when OKX
refuses, the entry goes as an ordinary order («не копируется»; the refusal is remembered for a day). Stops are set on the lead
sub-positions (/api/v5/copytrading/algo-order) and exits close the lead sub-positions (/api/v5/copytrading/close-subposition); a
position without lead sub-positions (opened before, or refused) keeps the ordinary stop, partial exits and reduce-only close. Every stop triggers on the last price. One position per instrument and
reduce-only exits: an order in the opposite direction is never used to exit.
Through USDC (22.10, owner: «если по USDT ничего нету, то надо через USDC»): a coin with no <COIN>-USDT-SWAP but a live
<COIN>-USDC-SWAP — OKX: settleCcy «Settlement and margin currency» = USDC, a linear contract whose ctVal is counted in ctValCcy =
the coin — is traded there with the same isolated sizing, risk, stop and exits. The margin (+ fee room) is bought as USDC on the
spot pair USDC-USDT just before the entry; after a close the freed USDC goes back to USDT (okx_autopilot.sweep, at the end of every
pass). Not for a lead trader (its instruments are USDT swaps). Off with OKX_FUT_USDC=off.
04.11 (owner, real money: «стол копирования китов уже +$800 — срочно внедрять; по китам повторяй их плечи; логику применять, но себя
не ужимать»): «Киты · копирование топ-5» (web/whales_top.json → desk.paper, cnq/agents/whale_study.py) is a desk like the others —
its copies come in the paper-desk trade shape and go through the same guards (stage share of the budget from desk_select.json
«stages.alloc», the risk caps, late-join guard, max positions, daily stop, a stop attached at OKX). Only its leverage differs: the
whale's own («copy_lev», 05.11: up to the COPY_MAX_LEV 20× backstop, OKX_FUT_COPY_MAX_LEV may lower it); the leverage room of the whole sleeve stays
budget × the general cap. Every position's leverage is also kept low enough that the stop sits well before liquidation
(lev ≤ 0.8 ÷ stop distance). The whales feed is fetched only while the desk has a share or a held position; unreadable while a
whale copy is held → the whole pass is skipped (never a close because a file did not load); older than 3 hours → no new entries.
On unless OKX_FUTURES=off. Log: data/okx_futures.jsonl. State: ~/.cryptonova_okx_futures.json.
Not financial advice: futures with leverage can lose money fast. Stdlib only."""
from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.error
import urllib.request

from ..agents import panel_header as ph
from . import myspot_watch as ms
from . import okx_alloc as al
from . import okx_autopilot as ap
from . import okx_lead as ld
from . import owner_overrides as ov

LOG = "data/okx_futures.jsonl"
FRESH_MS = 45 * 60_000
JOIN_GAP = 0.003            # a trade opened before the start is joined only while the price is ≤ 0.3 % worse than the desk's entry
MAX_LEV, DEF_LEV = 3, 2
# 05.11 09:52 (owner: «Какое у них плечо, такое и у нас»): copy desks trade the copied trader's OWN leverage; 20× is only the
# exchange / safety backstop. The risk is unchanged (2 % of the budget from the stop distance) — leverage only sets the margin — and
# the stop always sits before liquidation (LIQ_ROOM): a whale leverage that would put liquidation inside our stop is lowered and logged
COPY_MAX_LEV = 20
LIQ_ROOM = 0.8              # leverage ≤ 0.8 ÷ stop distance: the stop always triggers well before an isolated position is liquidated
WHALES = "whales"           # the copy desk's key (desk_select stages, the trade ids «whales:<id>»)
IVAN = "ivan"               # 06.11 (owner): Ivan's copies come from the same whale desk, held as «ivan:<id>» (the panel's «sig»), same budget
WHALES_STALE_MS = 3 * 3_600_000
# 17.11 (owner, real money): «Иван Тест 2 / 3 / 4» (Bybit sub-accounts the owner connected and switched on one by one) are copied like
# «ivan:» under their own desk keys. ALL Ivan desks together are ONE trader: ≤ IVAN_CAP of the futures budget as margin.
IVAN_KEYS = (IVAN, "ivan2", "ivan3", "ivan4")
IVAN_CAP = 0.50
IVAN_NAMES = {IVAN: "Иван · копия (выбор владельца)", "ivan2": "Иван · тест 2 · копия", "ivan3": "Иван · тест 3 · копия",
              "ivan4": "Иван · тест 4 · копия"}
COPY_PREFIXES = (WHALES + ":",) + tuple(k + ":" for k in IVAN_KEYS)    # 10.11: the only signals the real sleeve may open
NOT_COPY = "не сигнал копирования — отклонено"


def copy_sig(tid, env=None) -> bool:
    """10.11: may the real sleeve open this desk trade? Only «whales:…» / «ivan:…» (17.11: + «ivan2:» / «ivan3:» / «ivan4:»). OKX_FUT_ALLOW_DESKS (TESTS ONLY — never set on the
    server) lists more desk keys, «*» = any; the mechanics tests of the other desks use it"""
    if str(tid).startswith(COPY_PREFIXES):
        return True
    extra = str((env or {}).get("OKX_FUT_ALLOW_DESKS") or "").strip()
    return extra == "*" or (bool(extra) and str(tid).split(":", 1)[0] in {x.strip() for x in extra.split(",")})
# 05.11 15:18 (owner, real money, «и 1, и 2, и 3 запускать»): 3 % of the futures budget per trade (was 2 %); back to RISK_BACK (2 %)
# automatically while the rolling 7-day realised result is below −RISK_BACK_DD (−5 %) of the budget (logged «risk_back»)
RISK_CAP = 0.03
RISK_BACK, RISK_BACK_DD, RISK_BACK_DAYS = 0.02, 0.05, 7
# 05.11 15:18 (owner): the whole sleeve's notional ≤ the budget × ROOM_LEV (was the general 2×); a position's own leverage stays the
# desk's (copies: the whale's, ≤ 20×, liquidation beyond the stop); OKX_FUT_ROOM_LEV may lower it
ROOM_LEV = 5
RISK_MULT = 2.0            # owner 04.11: trades twice as large — the desk's own risk share × 2, still within RISK_CAP
MAX_POS = 15                # 04.11 22:35 (owner): 5 followed whales × their positions must fit (was 5); margin stays ≤ the budget
# 05.11 (watch): «instrument busy» is NOT final — the whale ETH/SOL shorts of 04.11 were skipped for good while another desk held
# ETH/SOL longs, and stayed uncopied after those closed (03:50 UTC). Re-checked every pass; the late-join guard still applies.
BUSY = "по этому инструменту уже есть позиция — вторую не открываю"
DAY_LOSS = 0.03             # 3 % of the futures budget per UTC day
OWN_GATE = (30, 0.3)        # «Сигналы CRYPTO NOVA» join the futures result after 30 closed trades at ≥ +0.3 % a trade (as the header)
MIN_STOP = 0.002            # a stop closer than 0.2 % to the price is not a trade
BUDGET_TTL = 15 * 60_000
VERIFY_MS = 10 * 60_000     # every open position's stop is re-checked on OKX at least this often
PX_TOL = 0.15               # OKX price vs the desk's entry (catches a wrong ticker mapping)
MAX_TRIES = 3
SRC = "https://raw.githubusercontent.com/dmytrosukhyna/cryptonova-cockpit/main/web/paper.json"
SEL_SRC = "https://raw.githubusercontent.com/dmytrosukhyna/cryptonova-cockpit/main/web/desk_select.json"
DAY = 86_400_000


class StopFailed(RuntimeError):
    pass


# ── env / state ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _env(env=None) -> dict:
    return os.environ if env is None else env


def enabled(env=None) -> bool:
    return (_env(env).get("OKX_FUTURES") or "on").strip().lower() not in ("off", "no", "0", "false")


def _num(e, k, d):
    try:
        v = float(e.get(k) or d)
        return v if v > 0 else d
    except ValueError:
        return d


def caps(env=None, ladder: bool = True) -> dict:
    """The hard caps. Env may only make them stricter."""
    e = _env(env)
    c = _caps(e)
    k = careful(env)                       # 21.11 (owner «аккуратно»): an owner override may only make it stricter
    if k.get("risk"):
        c["risk"] = min(c["risk"], float(k["risk"]))
    h = halfrisk(env)                      # 22.11 18:05 (owner): half the risk until the system is proven
    if h.get("ladder"):                    # 22.11 18:07: … then the risk ladder 1 → 1.5 → 2 % (its saved level; ≤ the caps above)
        if ladder:
            from . import risk_ladder as RL
            lvl = RL.level(load_state(env).get("risk_ladder"))
            c["risk"], c["day_loss"] = min(c["risk"], lvl), min(c["day_loss"], RL.day_loss(lvl))
        return c
    if h.get("risk"):
        c["risk"] = min(c["risk"], h["risk"])
    if h.get("day_loss"):
        c["day_loss"] = min(c["day_loss"], h["day_loss"])
    return c


def with_risk_ladder(cap: dict, st: dict, env, budget_usd: float, now: int, log=None) -> dict:
    """22.11 18:07 (owner, part of «halfrisk_1122»): the risk per NEW copy follows the ladder 1.0 → 1.5 → 2.0 % (risk_ladder.py) on
    the real copies closed since the override was set; the day stop follows the level (2 % / 3 %). Never above the caps already in
    force (RISK_CAP, «careful_21_11»), never above 2 %. Without «ladder» in the override: the fixed halfrisk caps."""
    try:
        from . import owner_overrides, risk_ladder as RL
        from . import ivan_probation as IP
        h = owner_overrides.load(env=env).get("halfrisk_1122") or {}
        if not h.get("ladder"):
            return cap
        web = _env(env).get("CNQ_WEB_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web")
        from . import public_real as PRL                                # 24.12: the real $ (the public file is in % / notional)
        pr = PRL.load_full(web, env) or {}
        since = owner_overrides._ms(h.get("set"))
        closes = sorted((int(x["closed"]), float(x.get("pnl_usd") or 0)) for x in pr.get("closed") or []
                        if isinstance(x, dict) and x.get("closed") and int(x["closed"]) >= since)
        upl = sum(float(x.get("upnl_usd") or 0) for x in pr.get("futures") or [] if int(x.get("opened") or 0) >= since)
        S = st.setdefault("risk_ladder", {})
        _S, why = RL.decide(S, closes, upl, budget_usd, now, h.get("ladder") if isinstance(h.get("ladder"), dict) else None)
        lvl = RL.level(S)
        if why and log:
            last = (S.get("log") or [{}])[-1]
            log({"ev": "risk_level", "from": last.get("from"), "to": last.get("to"), "why": why, "t": now})
        base = caps(env, ladder=False)                                  # the caps without the ladder (careful 2 %, RISK_CAP)
        return {**cap, "risk": min(base["risk"], lvl, RISK_CAP), "day_loss": min(base["day_loss"], DAY_LOSS, RL.day_loss(lvl))}
    except Exception:  # noqa: BLE001 — a broken ladder keeps the fixed (stricter) caps
        return cap


def halfrisk(env=None) -> dict:
    """22.11 18:05 (owner's yes: «стабильный плавный рост лучше, чем резкая просадка») — config/owner_overrides.json «halfrisk_1122»
    {"risk": 0.01 (per new copy, of the futures budget; was 2 %), "day_loss": 0.02 (day stop; was 3 %)}. Only ever stricter
    (risk ≤ RISK_CAP, day_loss ≤ DAY_LOSS); open positions keep their size and stops; removing the key restores the previous caps."""
    try:
        from . import owner_overrides
        k = owner_overrides.load(env=env).get("halfrisk_1122") or {}
        out = {}
        if 0 < float(k.get("risk") or 0) <= RISK_CAP:
            out["risk"] = float(k["risk"])
        if 0 < float(k.get("day_loss") or 0) <= DAY_LOSS:
            out["day_loss"] = float(k["day_loss"])
        if k.get("ladder"):
            out["ladder"] = k["ladder"]
        return out
    except Exception:  # noqa: BLE001
        return {}


def careful(env=None) -> dict:
    """21.11 07:46 (owner: «внимательно, аккуратно», all his money; careful with longs while the market falls) — config/owner_overrides.json
    «careful_21_11» {"risk": 0.02 (risk per copy, was 3 %), "long_cap_x": 1.0 (net LONG notional ≤ 1× the futures budget while BTC is
    not in its bull regime)}; only ever stricter (risk ≤ RISK_CAP, cap > 0). Missing / broken → {}."""
    try:
        from . import owner_overrides
        k = owner_overrides.load(env=env).get("careful_21_11") or {}
        out = {}
        if 0 < float(k.get("risk") or 0) <= RISK_CAP:
            out["risk"] = float(k["risk"])
        if float(k.get("long_cap_x") or 0) > 0:
            out["long_cap_x"] = float(k["long_cap_x"])
        return out
    except Exception:  # noqa: BLE001
        return {}


def btc_bull(path: str | None = None):
    """True / False / None — the BTC regime of the spot model (web/portfolio.json «btc_bull», the same file the spot step writes)"""
    try:
        p = path or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web", "portfolio.json")
        with open(p, encoding="utf-8") as f:
            v = json.load(f).get("btc_bull")
        return v if isinstance(v, bool) else None
    except Exception:  # noqa: BLE001
        return None


def long_room(env, bud: float, pos: dict, bull=None) -> float | None:
    """21.11: the $ of new LONG notional allowed now (None = no cap): long_cap_x × budget − (open long − open short notional),
    only while BTC is not in its bull regime (unknown counts as not bull)"""
    k = careful(env)
    if not k.get("long_cap_x") or bull is True:
        return None
    net = sum((p.get("notional") or 0.0) * (1 if p.get("long") else -1) for p in (pos or {}).values())
    return k["long_cap_x"] * float(bud or 0.0) - net


def _caps(e) -> dict:
    return {"lev": max(1, min(MAX_LEV, int(_num(e, "OKX_FUT_MAX_LEV", DEF_LEV)))),
            "copy_lev": max(1, min(COPY_MAX_LEV, int(_num(e, "OKX_FUT_COPY_MAX_LEV", COPY_MAX_LEV)))),
            "risk": min(RISK_CAP, _num(e, "OKX_FUT_RISK", RISK_CAP)),
            "room_lev": max(1, min(ROOM_LEV, int(_num(e, "OKX_FUT_ROOM_LEV", ROOM_LEV)))),
            "max_pos": max(1, min(MAX_POS, int(_num(e, "OKX_FUT_MAX_POS", MAX_POS)))),
            "day_loss": min(DAY_LOSS, _num(e, "OKX_FUT_DAY_LOSS", DAY_LOSS))}


def join_gap(env=None) -> float:
    try:
        v = float((_env(env).get("OKX_FUT_JOIN_GAP") or JOIN_GAP))
        return v if 0 <= v <= 0.02 else JOIN_GAP
    except ValueError:
        return JOIN_GAP


def start_key(cl: ap.Okx, env=None) -> str:
    """The first LIVE start counts for the real account; the first start for the demo one."""
    return "first_live" if ap.live(env) and not cl.demo else "started"


def usdc_on(env=None) -> bool:
    return (_env(env).get("OKX_FUT_USDC") or "on").strip().lower() not in ("off", "no", "0", "false")


def lead_forced(env=None) -> bool:
    return (_env(env).get("OKX_IS_LEAD") or "").strip().lower() in ("1", "yes", "on", "true")


def state_path(env=None) -> str:
    return os.path.expanduser(_env(env).get("OKX_FUT_STATE") or "~/.cryptonova_okx_futures.json")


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
        json.dump(st, f, ensure_ascii=False, separators=(",", ":"))
    try:
        os.chmod(p + ".tmp", 0o600)
    except OSError:
        pass
    os.replace(p + ".tmp", p)


def log(ev: dict, path: str | None = None) -> None:
    ap.log(ev, path or LOG)


def desk_src(env=None) -> tuple[str, list | None]:
    """(paper.json url, forced desk keys or None = the header's own set)."""
    e = _env(env)
    forced = [x.strip() for x in (e.get("OKX_FUT_PROFILES") or "").split(",") if x.strip()]
    return (e.get("OKX_FUT_SRC") or e.get("CNQ_MIRROR_SRC") or SRC), (forced or None)


def sel_src(env=None) -> str:
    """where web/desk_select.json is read: OKX_FUT_SEL_SRC, else next to the desks' paper.json, else the repository's file"""
    e = _env(env)
    if e.get("OKX_FUT_SEL_SRC"):
        return e["OKX_FUT_SEL_SRC"]
    src = desk_src(env)[0]
    return src[: -len("paper.json")] + ph.SEL_FILE if src.endswith("/paper.json") else SEL_SRC


def pick_desks(paper: dict, forced: list | None = None, sel: dict | None = None, prev: str | None = None, held=()) -> list:
    """[(key, desk)] — the desks of FUTURES · CRYPTO NOVA, as the header counts them: the main desk (desk_select.json «current» via
    panel_header.main_desk; none → «Агрессивная») + imp, + own after its gate. `prev` = the main desk of the last pass, `held` = the
    desks of this account's open positions: a previous main desk that still holds a position stays the main one until it closes."""
    pr = paper.get("profiles") or {}
    if not pr and paper.get("open") is not None:          # a single desk file
        return [(paper.get("profile") or "bal", paper)]
    if forced:
        keys = list(forced)
    else:
        keys = list(ph.nova_base(sel))
        s = (pr.get("own") or {}).get("stats") or {}
        if "own" not in keys and (s.get("trades") or 0) >= OWN_GATE[0] and s.get("avg_trade_pct") is not None \
                and s["avg_trade_pct"] >= OWN_GATE[1]:
            keys = keys + ["own"]
        if prev and prev not in keys and prev in held and prev in ph.MAIN_KEYS and isinstance(pr.get(prev), dict):
            keys[0] = prev                                  # never move an open position between desks: wait until it is closed
        # 30.10 (owner's staged promotion, real money): desks on a stage get their share of the budget (desk_select.json
        # «stages.alloc»); a desk the sleeve already holds a position of stays until it closes, even after a rollback to 0
        for k, share in staged_alloc(sel).items():
            if k not in keys and isinstance(pr.get(k), dict) and (share > 0 or k in held):
                keys.append(k)
        # 04.11: a desk this account holds a position of but that has no share any more (rolled back to 0, or dropped from the
        # ladder) stays followed — its position is closed by the desk, never because the desk left the list — with no budget for
        # new entries (desk_parts gives it 0)
        hold_only = [k for k in sorted(held) if k not in keys and isinstance(pr.get(k), dict)]
        return [(k, pr[k]) for k in keys if isinstance(pr.get(k), dict)] + [(k, {**pr[k], "_hold_only": True}) for k in hold_only]
    return [(k, pr[k]) for k in keys if isinstance(pr.get(k), dict)]


def staged_alloc(sel: dict | None) -> dict:
    """{desk key: budget fraction} from desk_select.json «stages.alloc» (30.10 ladder); {} when absent → equal parts as before"""
    try:
        al = ((sel or {}).get("stages") or {}).get("alloc") or {}
        return {str(k): float(v) for k, v in al.items() if isinstance(v, (int, float)) and 0 <= float(v) <= 1}
    except Exception:  # noqa: BLE001
        return {}


def desk_parts(ds: list, bud_usd: float, sel: dict | None) -> dict:
    """{desk key: its part of the futures budget in $}: a staged desk its stage share (5 % / 15 %), the rest shared equally by the
    other desks (the main desk, «Импульс BTC», «Сигналы», stage-3 desks); without the ladder every desk gets an equal part"""
    keys = [k for k, d in ds if not (d or {}).get("_hold_only") and not (d or {}).get("_share_of")]
    out = {k: 0.0 for k, d in ds if (d or {}).get("_hold_only")}      # 04.11: held positions only — no budget for new entries
    out.update({k: 0.0 for k, d in ds if (d or {}).get("_share_of")})
    al = staged_alloc(sel)
    if not al or not any(k in al for k in keys):
        out = {**out, **{k: bud_usd / max(1, len(keys)) for k in keys}}
        for k, d in ds:
            if (d or {}).get("_share_of") and not (d or {}).get("_hold_only"):
                out[k] = out.get(d["_share_of"], 0.0)
        return out
    used, rest = 0.0, []
    for k in keys:
        if k in al and al[k] <= 0:
            out[k] = 0.0
        elif k in al:
            out[k] = bud_usd * al[k]; used += al[k]
        else:
            rest.append(k)
    for k in rest:
        out[k] = bud_usd * max(0.0, 1 - used) / max(1, len(rest))
    for k, d in ds:                                    # 06.11: Ivan's desk shares the whale desk's part
        if (d or {}).get("_share_of") and not (d or {}).get("_hold_only"):
            out[k] = out.get(d["_share_of"], 0.0)
    return out


def _get_json(url: str):
    req = urllib.request.Request(url + f"?t={int(time.time())}", headers={"Cache-Control": "no-cache", "User-Agent": "cnq-okx-futures"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def fetch_sel(env=None) -> dict | None:
    """web/desk_select.json — the main desk the selector chose; None when missing, broken or unreachable (→ the default desk)"""
    try:
        d = _get_json(sel_src(env))
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001
        return None


def held_desks(st: dict | None) -> set:
    """the desks whose trades this account holds now (state «trades»: «<desk>:<id>»)"""
    return {str((m or {}).get("desk") or tid.split(":")[0]) for tid, m in ((st or {}).get("trades") or {}).items()}


def whales_src(env=None) -> str:
    """where web/whales_top.json is read: OKX_FUT_WHALES_SRC, else next to the desks' paper.json"""
    e = _env(env)
    if e.get("OKX_FUT_WHALES_SRC"):
        return e["OKX_FUT_WHALES_SRC"]
    src = desk_src(env)[0]
    return src[: -len("paper.json")] + "whales_top.json" if src.endswith("/paper.json") else SRC[: -len("paper.json")] + "whales_top.json"


def whales_desk(wtop, held_ids=(), now: int | None = None) -> dict | None:
    """«Киты» as a paper desk (whales_top.json → desk.paper): {name, equity, start_equity, open, closed}. A feed older than
    WHALES_STALE_MS keeps only the copies this account already holds (no new entries from a frozen feed); no «paper» → None."""
    d = ((wtop or {}).get("desk") or {}) if isinstance(wtop, dict) else {}
    p = d.get("paper")
    if not isinstance(p, dict) or not isinstance(p.get("open"), list):
        return None
    now = int(now or time.time() * 1000)
    out = {**p, "open": [t for t in p["open"] if isinstance(t, dict)]}
    if now - int(wtop.get("asof") or 0) > WHALES_STALE_MS:
        out["open"] = [t for t in out["open"] if f"{WHALES}:{t.get('id')}" in held_ids]
        out["stale"] = True
    return out


def fetch_desks(env=None, st: dict | None = None) -> list:
    src, forced = desk_src(env)
    paper = _get_json(src)
    sel = None if forced else fetch_sel(env)
    if isinstance(st, dict):
        st["sel"] = {"stages": {"alloc": staged_alloc(sel)}} if sel else None     # the ladder's shares for desk_parts() this pass
        st["ladder_risk_back"] = ((sel or {}).get("stages") or {}).get("whales_risk_back") if sel else None      # 06.11
    held = held_desks(st)
    held_w = WHALES in held or any(k in held for k in IVAN_KEYS)
    if not forced and (staged_alloc(sel).get(WHALES, 0) > 0 or held_w):     # 04.11: the whales copy desk
        try:
            wtop = _get_json(whales_src(env))
            # 04.11 22:35 (owner: «моментально копироваться»): the followed whales' positions are read HERE, every pass (~60 s,
            # cnq/execution/whale_live.py); whales_top.json only says whom to follow. OKX_WHALE_LIVE=off → the published desk.paper
            from . import whale_live
            if whale_live.enabled(env):
                wd = whale_live.step(wtop, env)
            else:
                wd = whales_desk(wtop, set(((st or {}).get("trades") or {}).keys()))
        except Exception as e:  # noqa: BLE001
            if held_w:                  # a held copy must never be closed because the file did not load: skip the whole pass
                raise RuntimeError(f"whales_top.json не загрузился, а позиция «Китов» открыта — проход пропущен: {e}") from e
            wd = None
        if wd is None and held_w:
            raise RuntimeError("whales_top.json без ленты стола «Китов», а позиция открыта — проход пропущен")
        if wd is not None:
            paper = {**paper, "profiles": {**(paper.get("profiles") or {}), WHALES: wd}}
    ds = pick_desks(paper, forced, sel, (st or {}).get("main"), held)
    return split_ivan(ds, held)


def split_ivan(ds: list, held=()) -> list:
    """06.11: the whale desk's copies of Ivan (whale «ivan:…») become a desk of their own — key IVAN, the same budget part as WHALES.
    17.11: the same for each test account («ivan2:…» → desk «ivan2», …)"""
    from ..agents.whale_study import ivan_key
    out = []
    for k, d in ds:
        if k != WHALES:
            out.append((k, d))
            continue
        opn = d.get("open") or []
        by = {key: [t for t in opn if ivan_key(t.get("whale")) == key] for key in IVAN_KEYS}
        out.append((k, {**d, "open": [t for t in opn if not ivan_key(t.get("whale"))]}))
        for key in IVAN_KEYS:
            if by[key] or key in held:
                out.append((key, {**d, "name": IVAN_NAMES[key], "open": by[key], "_share_of": WHALES}))
    return out


def ivan_margin(trades: dict) -> float:
    """17.11: the margin ($) the account holds in copies of ALL Ivan accounts (state «trades»: contracts × contract value × entry ÷ leverage)"""
    tot = 0.0
    for tid, m in (trades or {}).items():
        if str((m or {}).get("desk") or str(tid).split(":")[0]) in IVAN_KEYS:
            tot += (ms._f(m.get("c0")) or 0) * (ms._f(m.get("ct")) or 0) * (ms._f(m.get("entry")) or 0) / max(1.0, ms._f(m.get("lev")) or 1.0)
    return tot


# ── OKX: the swap calls (through the autopilot's signed client — no transfer, no withdrawal exists here) ──────────────────
class Ctx:
    """One futures pass over one account: config, mode, cached instruments / positions / stop orders."""

    def __init__(self, cl: ap.Okx, cfg: dict, env=None):
        self.cl, self.cfg, self.env = cl, cfg, env
        self.net = str(cfg.get("posMode") or "net_mode") != "long_short_mode"
        self.lead = str(cfg.get("roleType") or "0") == "1" or lead_forced(env)
        ti = cfg.get("traderInsts") or []
        self.lead_insts = set(ti if isinstance(ti, list) else [x for x in str(ti).split(",") if x])
        self._inst, self._pos, self._algos = {}, None, {}
        if self.lead and not self.lead_insts:          # no traderInsts in the config → the lead's own list
            try:
                self.lead_insts = {str(x.get("instId")) for x in self.get(ld.INSTS, {"instType": "SWAP"}) or []
                                   if str(x.get("enabled")).lower() == "true"}
            except ms.OkxError:
                pass

    def get(self, path, params=None, signed=True):
        return self.cl.call("GET", path, params, signed=signed)

    def post(self, path, body):
        d = self.cl.call("POST", path, body=body)
        for o in d if isinstance(d, list) else []:
            if isinstance(o, dict) and str(o.get("sCode", "0")) != "0":
                raise ap.OkxError(o.get("sCode"), o.get("sMsg") or "", path)
        return d

    def inst(self, inst_id: str) -> dict | None:
        if inst_id not in self._inst:
            try:
                d = self.get("/api/v5/public/instruments", {"instType": "SWAP", "instId": inst_id}, signed=False)
            except ms.OkxError:
                d = []
            x = d[0] if d else None
            ok = x and x.get("state") == "live" and (x.get("ctType") or "linear") == "linear"
            if inst_id.endswith("-USDC-SWAP"):        # margin and P/L in USDC; the contract counted in the coin itself
                ok = ok and x.get("settleCcy") == "USDC" and x.get("ctValCcy") == inst_id.split("-")[0] and ms._f(x.get("ctVal"))
            else:
                ok = ok and (x.get("settleCcy") or "USDT") == "USDT"
            self._inst[inst_id] = x if ok else None
        return self._inst[inst_id]

    def ticker(self, inst_id: str) -> dict | None:
        try:
            d = self.get("/api/v5/market/ticker", {"instId": inst_id}, signed=False)
        except ms.OkxError:
            return None
        return d[0] if d else None

    def positions(self, fresh: bool = False) -> dict:
        """{instId: {"long": bool, "sz": contracts, "upl", "notional", "avgPx"}} — open SWAP positions only."""
        if self._pos is None or fresh:
            out = {}
            for p in self.get("/api/v5/account/positions", {"instType": "SWAP"}):
                q = ms._f(p.get("pos")) or 0.0
                if not q:
                    continue
                side = p.get("posSide") or "net"
                out[p["instId"]] = {"long": (q > 0) if side == "net" else side == "long", "sz": abs(q), "upl": ms._f(p.get("upl")) or 0.0,
                                    "notional": abs(ms._f(p.get("notionalUsd")) or 0.0), "avgPx": ms._f(p.get("avgPx")),
                                    "markPx": ms._f(p.get("markPx")), "cTime": int(p.get("cTime") or 0)}
            self._pos = out
        return self._pos

    def algos(self, inst_id: str) -> list:
        """The pending stop / target orders on this instrument (attached ones appear here once the entry is filled)."""
        if inst_id not in self._algos:
            out = []
            for typ in ("conditional", "oco"):
                try:
                    out += [a for a in self.get("/api/v5/trade/orders-algo-pending", {"ordType": typ, "instType": "SWAP", "instId": inst_id})
                            if a.get("instId") == inst_id]
                except ms.OkxError:
                    pass
            self._algos[inst_id] = out
        return self._algos[inst_id]

    def forget(self, inst_id: str) -> None:
        self._algos.pop(inst_id, None)
        self._pos = None

    def subs(self, inst_id: str) -> list:
        try:
            return self.get("/api/v5/copytrading/current-subpositions", {"instType": "SWAP", "instId": inst_id})
        except ms.OkxError:
            return []

    def avail_usdt(self) -> float:
        return self.avail_ccy("USDT")

    def avail_ccy(self, ccy: str) -> float:
        try:
            return self.cl.avail(ccy)
        except ms.OkxError:
            return 0.0


def refuse(cfg: dict, cl: ap.Okx, env=None) -> str | None:
    """None when futures orders may go out on this account; otherwise why not (plain Russian)."""
    perm = ap.perm_of(cfg)
    if "withdraw" in perm:
        return ("У ключа OKX есть право ВЫВОДА — фьючерсы с таким ключом не работают. Удали ключ и создай новый: «Чтение» + «Торговля», "
                "без «Вывода».")
    if "trade" not in perm:
        return "У ключа OKX нет права «Торговля» — фьючерсы не могут ставить ордера."
    bad = ap.world_ok(cl, env)
    if bad:
        return bad
    lv = str(cfg.get("acctLv") or "")
    if lv == "1":
        return ("Субаккаунт в режиме «Спот» — на OKX в нём нет свопов. Переключи субаккаунт в режим «Фьючерсы» "
                "(Настройки → Режим счёта; без открытых ордеров и позиций).")
    if str(cfg.get("roleType") or "0") == "2":
        return ("На этом счёте включено копирование чужих сделок (copy trader) — автопилот фьючерсов здесь не работает: "
                "ведущий трейдер не должен ничего копировать. Останови копирование в OKX.")
    return None


def mode_text(cfg: dict) -> str:
    lv = str(cfg.get("acctLv") or "?")
    return {"1": "«Спот» (acctLv 1) — свопов нет", "2": "«Фьючерсы» (acctLv 2, Spot and futures) — подходит",
            "3": "«Мультивалютная маржа» (acctLv 3) — свопы есть, но для ведущего трейдера на споте нужен режим «Фьючерсы»",
            "4": "«Портфельная маржа» (acctLv 4) — свопы есть, но нужен режим «Фьючерсы»"}.get(lv, f"не прочитался (acctLv {lv})")


# ── helpers ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def target(t: dict) -> float | None:
    """The desk's final target: the last target with a non-zero part (one target with 100 % → that one)."""
    tps = [x for x in (t.get("tps") or []) if x]
    if not tps:
        return None
    parts = t.get("parts") or [1.0]
    nz = [i for i, p in enumerate(parts[:len(tps)]) if (p or 0) > 0]
    return float(tps[nz[-1] if nz else 0])


def _round_px(x: float, tick: float, down: bool) -> float:
    return ap.floor_to(x, tick) if down else ap.ceil_to(x, tick)


def _same(a, b, tick: float) -> bool:
    a, b = ms._f(a), ms._f(b)
    return a is not None and b is not None and abs(a - b) <= tick * 0.51 + 1e-12


def inst_of(sym: str) -> tuple[str, float]:
    base, mult = al.okx_base(sym)
    return f"{base}-USDT-SWAP", mult


def day_start(now: int) -> int:
    return now - now % DAY


def week_pnl(ctx: Ctx, now: int) -> float:
    """realised P/L of the last RISK_BACK_DAYS days (OKX positions history; fees and funding included) + the open losses"""
    start = now - RISK_BACK_DAYS * DAY
    try:
        hist = ctx.get("/api/v5/account/positions-history", {"instType": "SWAP", "limit": 100})
    except ms.OkxError:
        hist = []
    wins, mine = dca_wins(getattr(ctx, "env", None)), dca_insts(getattr(ctx, "env", None))        # 02.12: the DCA sleeve's own results stay out of the whale guards
    from . import okx_dca
    real = sum(ms._f(h.get("realizedPnl")) or 0.0 for h in hist if int(h.get("uTime") or 0) >= start and not okx_dca.is_dca_hist(h, wins))
    upl = sum(p["upl"] for i, p in ctx.positions().items() if i not in mine)
    return round(real + min(0.0, upl), 2)


def risk_now(cap: dict, wk: float, bud: float) -> tuple[float, str | None]:
    """(risk share per trade, why it was stepped back) — RISK_BACK while the 7-day result is below −RISK_BACK_DD of the budget"""
    if bud > 0 and wk < -RISK_BACK_DD * bud and cap["risk"] > RISK_BACK:
        return RISK_BACK, f"риск {cap['risk'] * 100:g}% → {RISK_BACK * 100:g}%: за {RISK_BACK_DAYS} дней {wk:+.2f}$ — хуже −{RISK_BACK_DD * 100:g}% бюджета"
    return cap["risk"], None


def day_open_px(ctx: Ctx, inst_id: str, start: int) -> float | None:
    """the price at 00:00 UTC (the open of today's 1Dutc candle) or None"""
    try:
        rows = ctx.get("/api/v5/market/candles", {"instId": inst_id, "bar": "1Dutc", "limit": "1"}, signed=False)
    except Exception:  # noqa: BLE001
        return None
    for r in rows or []:
        if isinstance(r, (list, tuple)) and len(r) > 1 and int(r[0]) == start:
            return ms._f(r[1])
    return None


def _today_part(pnl: float, px0, open_px, last_px) -> float:
    """the part of a position's P/L made since 00:00 UTC: pnl × (last − px0)/(last − open); unknown prices → the whole pnl"""
    if not px0 or not open_px or not last_px or abs(last_px - open_px) < 1e-12:
        return pnl
    return pnl * (last_px - px0) / (last_px - open_px)


def day_pnl(ctx: Ctx, now: int) -> float:
    """The futures result of the UTC day itself (owner 14.11, real money, «1»: the day stop counts only the loss made TODAY;
    the paper loss open copies carried into the day does not block new entries). = realised P/L of positions closed today
    (fees and funding included, OKX positions history) minus the part they had already made before 00:00 UTC + the change of
    the open positions since 00:00 UTC (the whole open P/L for those opened today). Counted only when negative. A price that
    does not read → that position counts whole (the old, stricter rule). The sub-account is the autopilot's own."""
    start = day_start(now)
    try:
        hist = ctx.get("/api/v5/account/positions-history", {"instType": "SWAP"})
    except ms.OkxError:
        hist = []
    px0s: dict = {}

    def px0(inst):
        if inst not in px0s:
            px0s[inst] = day_open_px(ctx, inst, start)
        return px0s[inst]

    real = 0.0
    from . import okx_dca
    wins, mine = dca_wins(getattr(ctx, "env", None)), dca_insts(getattr(ctx, "env", None))        # 02.12: the DCA sleeve's own results stay out of the whale day stop
    for h in hist:
        if int(h.get("uTime") or 0) < start or okx_dca.is_dca_hist(h, wins):
            continue
        r = ms._f(h.get("realizedPnl")) or 0.0
        if int(h.get("cTime") or start) < start:                    # opened before today: drop the part made before 00:00 UTC
            gross = ms._f(h.get("pnl"))
            if gross is not None:
                r -= gross - _today_part(gross, px0(h.get("instId")), ms._f(h.get("openAvgPx")), ms._f(h.get("closeAvgPx")))
        real += r
    upl = 0.0
    for inst, p in ctx.positions().items():
        if inst in mine:
            continue
        u = p["upl"]
        if p.get("cTime") and p["cTime"] < start:
            u = _today_part(u, px0(inst), p.get("avgPx"), p.get("markPx"))
        upl += u
    return round(real + min(0.0, upl), 2)


def account_total(cl: ap.Okx) -> float:
    """The whole account in dollars, as the spot plan counts it (trading + funding + Earn)."""
    return round(sum(r["usd"] for r in ms.assets(ms.read_raw(cl.fetch, cl.host))), 2)


def budget(cl: ap.Okx, st: dict, env=None, now: int | None = None, fresh: bool = False) -> dict:
    """{"usd", "share", "total", "how", …}, refreshed every 15 min.
    Owner's decision of 28.10 (real money, answered explicitly): the futures part = OKX_FUT_SHARE (0.15) of the STARTING capital
    (the start of «результат с начала» + net deposits / withdrawals, public_real flows) + the futures' own result (OKX's realized
    P/L of the swaps closed since the start, fees and funding included, + the open positions' P/L) — okx_alloc.fut_budget; never
    below the margin of the open positions. Spot results no longer move it, so the app's «перераспределение» line disappears.
    No known start (a demo key before its first live run) → the old rule, the share of the account now ("how": "account")."""
    now = int(now or time.time() * 1000)
    b = st.get("budget") or {}
    if not fresh and b.get("usd") and b.get("how") and now - int(b.get("t") or 0) < BUDGET_TTL:
        return dca_carve(ladder_hold(b, env), env)
    share = al.shares(env)["futures"]
    total = account_total(cl)
    own = own_capital(cl.fetch, cl.host, env)
    if own is None:
        b = {"t": now, "usd": round(total * share, 2), "share": share, "total": total, "how": "account"}
    elif own.get("realized") is None and b.get("how") == "own" and b.get("usd"):
        return b                                    # the history did not read: keep the last known budget, try again next time
    else:
        b = {"t": now, "usd": al.fut_budget(share, own["capital"], own.get("realized") or 0.0, own["upl"], own["margin"]),
             "share": share, "total": total, "how": "own", "capital": own["capital"], "realized": own.get("realized"),
             "upl": own["upl"], "margin": own["margin"], "since": own["since"]}
    st["budget"] = b
    return dca_carve(ladder_hold(b, env), env)


def dca_carve(b: dict, env=None) -> dict:
    """02.12 (owner 16:59, real money: «Подтверждаю, запускай реальный эксперимент DCA $250»): the DCA sleeve's own line — $250 +
    its realised + open P/L (cnq/execution/okx_dca.carve) — comes out of the futures budget, so the whale copies keep the rest and
    the sleeve's results never move their sizing. 0 while the owner's key «dca_real_1202» is absent."""
    try:
        from . import okx_dca
        c = okx_dca.carve(env)
    except Exception:  # noqa: BLE001
        return b
    if not c or not b.get("usd"):
        return b
    return {**b, "usd": round(max(0.0, float(b["usd"]) - c), 2), "dca_usd": c}


DCA_DEFER = "отложено: DCA держит монету в минусе — копия ждёт, пока бот закроется (без неттинга)"
DCA_DROP = "отложено: DCA держал монету, окно ушло"


def _dca_note(env, ev: dict) -> None:
    try:
        from . import okx_dca
        okx_dca.note(env, ev)
    except Exception:  # noqa: BLE001
        pass


def dca_insts(env=None) -> set:
    try:
        from . import okx_dca
        return okx_dca.bot_insts(env)
    except Exception:  # noqa: BLE001
        return set()


def dca_wins(env=None) -> list:
    try:
        from . import okx_dca
        return okx_dca.bot_windows(env)
    except Exception:  # noqa: BLE001
        return []


LADDER_MIN = 600.0


def ladder_hold(b: dict, env=None) -> dict:
    """20.11 (owner's ladder): while its limit buys rest on OKX, fut_usd ($500) of the futures budget is lent to the spot core ladder;
    20.11 23:43 (owner): + fut_cut_usd ($400) spent on the spot core for good. The futures keep at least their open margin + $300
    (fut_free_min; before it: LADDER_MIN $600). Risk %, stops and caps are unchanged (they scale with the budget as always)."""
    try:
        from . import okx_ladder, owner_overrides as ov
        o = ov.load(env=env)
        hold = okx_ladder.fut_hold(ap.load_state(env), o)
        mn = okx_ladder.fut_floor(o, b.get("margin")) if (b.get("margin") is not None or okx_ladder.core_cfg(o)) else LADDER_MIN
    except Exception:  # noqa: BLE001
        return b
    if not hold or not b.get("usd"):
        return b
    take = round(min(hold, max(0.0, float(b["usd"]) - mn)), 2)
    return {**b, "usd": round(float(b["usd"]) - take, 2), "ladder_usd": take} if take > 0 else b


def budget_text(b: dict) -> str:
    """the budget and where it comes from, in the owner's words"""
    if b.get("how") == "own":
        res = float(b.get("realized") or 0.0) + float(b.get("upl") or 0.0)
        return (f"{ap.usd(b['usd'])} = {al._p(b['share'])} стартового капитала {ap.usd(b['capital'])} + результат фьючерсов "
                f"{('+' if res >= 0 else '−') + ap.usd(abs(res))}" + (f" (не меньше маржи открытых позиций {ap.usd(b['margin'])})"
                                                                         if b.get("margin") else ""))
    return f"{ap.usd(b['usd'])} = {al._p(b['share'])} счёта {ap.usd(b['total'])}"


def own_capital(fetch, host: str, env=None) -> dict | None:
    """The inputs of the futures budget (owner's decision of 28.10): {"capital": the start + net flows, "since", "realized" (None
    when OKX's history did not read), "upl", "margin" of the open positions}; None without a known start. GET only."""
    from . import myspot_sub as sub, public_real as pr
    s0 = sub.start(env, fut_st=load_state(env))
    if not s0.get("t") or not s0.get("usd"):
        return None
    since = int(s0["t"])
    try:
        net = float(pr.flows_summary(pr.load_state(env), since).get("net_usd") or 0.0)
    except Exception:  # noqa: BLE001 — no flows known = none counted
        net = 0.0
    realized = pr.closed_stats(fetch, host, since)[1]
    pos = sub._positions(fetch, host)
    upl = sum(float(p.get("upl") or 0.0) for p in pos)
    margin = sum(float(p.get("margin") if p.get("margin") is not None else (p.get("notional") or 0.0) / (p.get("lev") or 1.0))
                 + float(p.get("upl") or 0.0) for p in pos)
    return {"capital": round(float(s0["usd"]) + net, 2), "since": since, "realized": realized, "upl": round(upl, 2),
            "margin": round(max(0.0, margin), 2)}


FINAL_SIZE_SKIPS = ("цена уже за стопом", "стоп ближе", "цена уже дошла до цели")


def _size_skip(why) -> bool:
    """a reason size() gives (budget / money / room / minimum) — such a skip is retried, never final"""
    w = str(why)
    return w.startswith(("доля этого стола", "меньше минимума OKX", "мало свободных")) or "предел плеча" in w


def size(t: dict, desk_eq: float, part: float, bud: float, cap: dict, inst: dict, px: float, mult: float, open_notional: float,
         avail: float, slip: float = 0.004) -> dict:
    """Contracts for one desk trade, or {"skip": why}. part = this desk's share of the budget (budget ÷ number of desks).
    Risk = the desk's risk share × part (as the system), never more than RISK_CAP of the whole budget, counted from the WORST price the IOC entry may
    fill at (price ± OKX_SLIP) to the rounded stop; then the leverage room (all positions' notional ≤ budget × leverage) and the
    free USDT can only make it smaller."""
    long = t.get("side") == "LONG"
    tick = float(inst["tickSz"])
    stop = _round_px(float(t.get("stop_now") or t["stop"]) / mult, tick, long)
    tp = target(t)
    tp = _round_px(tp / mult, tick, long) if tp else None
    if (long and px <= stop) or (not long and px >= stop):
        return {"skip": "цена уже за стопом сигнала"}
    if abs(px - stop) / px < MIN_STOP:
        return {"skip": "стоп ближе 0,2% к цене — сделку не повторяю"}
    if tp and ((long and px >= tp) or (not long and px <= tp)):
        return {"skip": "цена уже дошла до цели сигнала"}
    if part <= 0:
        return {"skip": "доля этого стола в бюджете фьючерсов сейчас 0% (решение владельца 04.11: весь бюджет — столу «Киты»)"}
    worst = ap.ceil_to(px * (1 + slip), tick) if long else ap.floor_to(px * (1 - slip), tick)
    d_risk = ms._f(t.get("risk_usd")) or (float(t.get("qty") or 0) * abs(float(t["entry"]) - float(t["stop"])))
    frac = d_risk / desk_eq if desk_eq and d_risk else cap["risk"]
    risk_usd = min(frac * part * RISK_MULT, cap["risk"] * bud)
    if t.get("copy_lev"):        # 06.11 (owner: copies 3–25 % of the desk's size): a whale copy has ONE rule — cap risk of its budget part
        frac, risk_usd = cap["risk"], cap["risk"] * min(part, bud)
    inst_max = int(float(inst.get("lever") or COPY_MAX_LEV))
    lev = max(1, min(cap["lev"], inst_max))
    room_lev = cap.get("room_lev", lev)             # 05.11: the whole sleeve's notional stays ≤ budget × ROOM_LEV (5×)
    lev_note = None
    if t.get("copy_lev"):                           # 05.11 (owner): a copy desk trades the copied trader's own leverage (≤ 20× backstop)
        lev = max(1, min(cap.get("copy_lev", COPY_MAX_LEV), inst_max, int(float(t["copy_lev"]))))
    liq_lev = max(1, int(LIQ_ROOM / (abs(worst - stop) / worst)))
    if lev > liq_lev:                               # the stop before liquidation, always
        lev_note = f"плечо {lev}× → {liq_lev}×: при {lev}× ликвидация наступила бы раньше стопа"
        lev = liq_lev
    coins = risk_usd / abs(worst - stop)
    capped = f"лимит риска {cap['risk'] * 100:g}% бюджета".replace(".", ",") if frac * part > cap["risk"] * bud else None
    room = bud * room_lev - open_notional
    if coins * worst > room:
        coins, capped = max(0.0, room) / worst, f"предел плеча {room_lev} на весь бюджет"
    if coins * worst > avail * 0.95 * lev:
        coins, capped = max(0.0, avail * 0.95 * lev) / worst, "мало свободных USDT"
    ct, lot, mn = float(inst["ctVal"]), float(inst["lotSz"]), float(inst["minSz"])
    sz = ap.floor_to(coins / ct, lot)
    if sz < mn or sz <= 0:
        return {"skip": f"меньше минимума OKX ({inst['minSz']} контр. ≈ {ap.usd(mn * ct * px)})" + (f" · {capped}" if capped else "")}
    coins = sz * ct
    r = coins * abs(worst - stop)
    return {"sz": ap.fmt(sz, inst["lotSz"]), "contracts": sz, "coins": coins, "notional": round(coins * px, 2), "lev": lev, "lev_note": lev_note,
            "margin": round(coins * worst / lev, 2), "risk_usd": round(r, 2), "risk_pct": round(r / bud * 100, 3) if bud else 0.0,
            "stop": stop, "tp": tp, "px": px, "worst": worst, "capped": capped, "desk_risk_pct": round(frac * 100, 2)}


# ── orders ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _cid(prefix: str, now: int, seq: int) -> str:
    return f"{prefix}{now // 1000}{seq:03d}"[:32]


def set_leverage(ctx: Ctx, inst_id: str, lev: int, long: bool) -> None:
    body = {"instId": inst_id, "lever": str(lev), "mgnMode": "isolated"}
    if not ctx.net:
        body["posSide"] = "long" if long else "short"
    ctx.post("/api/v5/account/set-leverage", body)


def entry_body(ctx: Ctx, inst_id: str, inst: dict, long: bool, s: dict, slip: float, cl_id: str, algo_id: str, bid: float, ask: float) -> dict:
    tick = float(inst["tickSz"])
    px = ap.ceil_to(ask * (1 + slip), tick) if long else ap.floor_to(bid * (1 - slip), tick)
    b = {"instId": inst_id, "tdMode": "isolated", "side": "buy" if long else "sell", "ordType": "ioc", "px": ap.fmt(px, inst["tickSz"]),
         "sz": s["sz"], "clOrdId": cl_id}
    if not ctx.net:
        b["posSide"] = "long" if long else "short"
    att = {"attachAlgoClOrdId": algo_id, "slTriggerPx": ap.fmt(s["stop"], inst["tickSz"]), "slOrdPx": "-1", "slTriggerPxType": "last"}
    if s.get("tp"):
        att.update({"tpTriggerPx": ap.fmt(s["tp"], inst["tickSz"]), "tpOrdPx": "-1", "tpTriggerPxType": "last"})
    b["attachAlgoOrds"] = [att]
    return b


def fill(ctx: Ctx, body: dict, sleep) -> dict:
    """Send one order and read its final state. A network error after sending is resolved by the client order id."""
    inst_id, cl_id = body["instId"], body["clOrdId"]
    try:
        oid = (ctx.post("/api/v5/trade/order", body) or [{}])[0].get("ordId")
    except (urllib.error.URLError, TimeoutError, OSError):
        sleep(1.0)
        d = ctx.get("/api/v5/trade/order", {"instId": inst_id, "clOrdId": cl_id})
        if not d:
            raise
        oid = d[0].get("ordId")
    s = {}
    for _ in range(5):
        try:
            d = ctx.get("/api/v5/trade/order", {"instId": inst_id, "ordId": oid})
            s = d[0] if d else {}
        except ms.OkxError:
            s = {}
        if s and s.get("state") not in ("live", "partially_filled"):
            break
        sleep(0.4)
    return {"ordId": oid, "state": s.get("state") or "unknown", "filled": ms._f(s.get("accFillSz")) or 0.0, "avg_px": ms._f(s.get("avgPx")) or 0.0}


def exit_body(ctx: Ctx, inst_id: str, long: bool, sz: str, cl_id: str) -> dict:
    """A reduce-only market close (one-way mode) / a close of the same side (hedge mode) — never an opening in the other direction."""
    b = {"instId": inst_id, "tdMode": "isolated", "side": "sell" if long else "buy", "ordType": "market", "sz": sz, "clOrdId": cl_id}
    if ctx.net:
        b["reduceOnly"] = True
    else:
        b["posSide"] = "long" if long else "short"
    return b


def cancel_algos(ctx: Ctx, inst_id: str) -> int:
    al_ = [{"instId": inst_id, "algoId": a["algoId"]} for a in ctx.algos(inst_id) if a.get("algoId")]
    if al_:
        try:
            ctx.post("/api/v5/trade/cancel-algos", al_)
        except ms.OkxError:
            return 0
    ctx.forget(inst_id)
    return len(al_)


def close(ctx: Ctx, m: dict, sz: float | None, now: int, seq: int, sleep, why: str, log_path=None) -> bool:
    """Close the whole position (sz None) or part of it. Lead: the lead sub-positions are closed (whole only)."""
    inst_id, long = m["inst"], m["side"] == "LONG"
    p = ctx.positions().get(inst_id)
    if not p or p["long"] != long:
        return False
    if ctx.lead and sz is None:
        n = 0
        for s in ctx.subs(inst_id):
            ctx.post("/api/v5/copytrading/close-subposition", {"instType": "SWAP", "subPosId": s["subPosId"], "ordType": "market"})
            n += 1
        if n:
            log({"ev": "close", "inst": inst_id, "lead": True, "subs": n, "why": why}, log_path)
            cancel_algos(ctx, inst_id)
            return True
    q = p["sz"] if sz is None else min(sz, p["sz"])
    f = fill(ctx, exit_body(ctx, inst_id, long, ap.fmt(q, m["lot"]), _cid("cnqfx", now, seq)), sleep)
    log({"ev": "close" if sz is None else "reduce", "inst": inst_id, "sz": q, "why": why, **f}, log_path)
    if sz is None or f["filled"] >= p["sz"] * 0.999:
        cancel_algos(ctx, inst_id)
    else:
        ctx.forget(inst_id)
    return f["filled"] > 0


def ensure_stop(ctx: Ctx, m: dict, size_now: float, log_path=None) -> str:
    """The position's stop on OKX equals the desk stop and covers the whole position: «ok», «amended» or «placed». Raises StopFailed."""
    inst_id, long, tick = m["inst"], m["side"] == "LONG", float(m["tick"])
    stop, tp = m["stop"], m.get("tp")
    if ctx.lead:
        subs = ctx.subs(inst_id)
        if subs:
            n = 0
            for s in subs:
                if not _same(s.get("slTriggerPx"), stop, tick) or (tp and not _same(s.get("tpTriggerPx"), tp, tick)):
                    body = {"instType": "SWAP", "subPosId": s["subPosId"], "slTriggerPx": ap.fmt(stop, m["tick"]), "slTriggerPxType": "last"}
                    if tp:
                        body.update({"tpTriggerPx": ap.fmt(tp, m["tick"]), "tpTriggerPxType": "last"})
                    try:
                        ctx.post("/api/v5/copytrading/algo-order", body)
                    except ms.OkxError as e:
                        raise StopFailed(f"lead stop: {e}") from e
                    n += 1
            return "amended" if n else "ok"
    mine = [a for a in ctx.algos(inst_id) if a.get("slTriggerPx")]

    def covers(a):          # the whole position, exactly: a bigger stop could open the other side if OKX did not treat it as reduce-only
        return str(a.get("closeFraction") or "") == "1" or abs((ms._f(a.get("sz")) or 0) - size_now) < float(m["lot"]) * 0.5

    if any(_same(a.get("slTriggerPx"), stop, tick) and covers(a) for a in mine):
        return "ok"
    if mine:
        a = mine[0]
        body = {"instId": inst_id, "algoId": a["algoId"], "newSlTriggerPx": ap.fmt(stop, m["tick"]), "newSlOrdPx": "-1",
                "newSlTriggerPxType": "last"}
        if tp and a.get("tpTriggerPx") and not _same(a.get("tpTriggerPx"), tp, tick):
            body.update({"newTpTriggerPx": ap.fmt(tp, m["tick"]), "newTpOrdPx": "-1", "newTpTriggerPxType": "last"})
        if not covers(a):
            body["newSz"] = ap.fmt(size_now, m["lot"])
        try:
            ctx.post("/api/v5/trade/amend-algos", body)
            ctx.forget(inst_id)
            log({"ev": "stop_amended", "inst": inst_id, "stop": stop, "sz": size_now}, log_path)
            return "amended"
        except ms.OkxError as e:
            log({"ev": "stop_amend_failed", "inst": inst_id, "error": str(e)[:160]}, log_path)
            cancel_algos(ctx, inst_id)
    body = {"instId": inst_id, "tdMode": "isolated", "side": "sell" if long else "buy", "ordType": "conditional", "closeFraction": "1",
            "slTriggerPx": ap.fmt(stop, m["tick"]), "slOrdPx": "-1", "slTriggerPxType": "last",
            "algoClOrdId": f"cnqfs{int(time.time())}"[:32]}
    if tp:
        body.update({"tpTriggerPx": ap.fmt(tp, m["tick"]), "tpOrdPx": "-1", "tpTriggerPxType": "last"})
    if ctx.net:
        body["reduceOnly"] = True
    else:
        body["posSide"] = "long" if long else "short"
    try:
        ctx.post("/api/v5/trade/order-algo", body)
    except ms.OkxError as e:
        raise StopFailed(str(e)) from e
    ctx.forget(inst_id)
    log({"ev": "stop_placed", "inst": inst_id, "stop": stop}, log_path)
    return "placed"


def fund_usdc(ctx: Ctx, s: dict, cl_id: str, sleep, log_path=None) -> str | None:
    """The isolated margin of a USDC swap entry (+ fee room) as free USDC: what is missing is bought on USDC-USDT (limit IOC within
    OKX_SLIP). None = enough USDC now; otherwise why not (the entry waits for the next cycle; unused USDC goes back by the sweep)."""
    need = s["margin"] * 1.01 + s["notional"] * 0.002
    have = ctx.avail_ccy("USDC")
    if have < need:
        fee = ap.taker_fee(ctx.cl, ctx.env)
        c = ap.convert(ctx.cl, "buy", (need - have) / (1 - fee), cl_id, sleep, ap.limits(ctx.env)["slip"])
        log({"ev": "usdc_in", "need": round(need - have, 2), **c, "note": "купил USDC на USDC-USDT под маржу свопа в USDC"}, log_path)
        have = ctx.avail_ccy("USDC")
    if have < need * 0.999:
        return f"USDC под маржу не докупился ({ap.usd(have)} из {ap.usd(need)}) — вход на следующем цикле"
    return None


# ── one pass ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def connect(env=None, opener=None, sleep=time.sleep) -> ap.Okx:
    return ap.connect(env, opener, ap.load_state(env), sleep)


def want_map(desks: list) -> dict:
    """{"<desk>:<trade id>": (trade, desk equity, desk key)} for every open trade of the CRYPTO NOVA futures desks."""
    out = {}
    for k, d in desks:
        eq = float(d.get("equity") or d.get("start_equity") or 10_000)
        for t in d.get("open") or []:
            if t.get("id") and t.get("symbol") and t.get("side") in ("LONG", "SHORT") and t.get("stop") and t.get("entry"):
                out[f"{k}:{t['id']}"] = (t, eq, k)
    return out


# 06.11 (owner: BTC long after Luckyboytt entered 32 h late, 2.9 % above the whale's entry): a whale copy is judged against the WHALE's
# entry — joined only while our price is at most WHALE_WORSE worse and at most WHALE_BETTER better than his entry (the desk's join window),
# whatever the copy's age; a copy whose whale's entry is unknown falls back to the desk rule below
WHALE_WORSE, WHALE_BETTER = 0.01, 0.03


def late(t: dict, px: float, mult: float, start: int, now: int, gap: float) -> str | None:
    """None when the trade may be joined now; otherwise why not. New = opened after the start and ≤ 45 min ago; an older one only
    while the price is at most `gap` worse than the desk's entry (higher for a long, lower for a short). A whale copy: the whale's
    entry and the −3 %…+1 % window decide (any age)."""
    o = int(t.get("opened") or 0)
    we = ms._f(t.get("whale_entry"))
    if t.get("copy_lev") and we:
        e = we / mult
        away = (px / e - 1) if t.get("side") == "LONG" else (1 - px / e)
        if -WHALE_BETTER <= away <= WHALE_WORSE:
            return None
        x = f"{away * 100:+.2f}".replace(".", ",")
        return (f"пропущено: цена {x}% от входа кита (окно −{WHALE_BETTER * 100:g}%…+{WHALE_WORSE * 100:g}%), копия стола открыта "
                f"{(now - o) / 3_600_000:.1f} ч назад")
    if o >= start and now - o <= FRESH_MS:
        return None
    entry = float(t["entry"]) / mult
    away = (px / entry - 1) if t.get("side") == "LONG" else (1 - px / entry)
    if away <= gap:
        return None
    x = f"{away * 100:.2f}".replace(".", ",")
    if o < start:
        return f"пропущено: сделка открыта раньше, цена ушла на {x}% от входа системы (порог {gap * 100:g}%)".replace(".", ",")
    return f"пропущено: сигнал открыт {(now - o) / 60_000:.0f} мин назад, цена ушла на {x}% от входа системы".replace(".", ",")


def decide(ctx: Ctx, t: dict, desk_eq: float, part: float, bud: float, cap: dict, pos: dict, avail: float, slip: float,
           start: int = 0, now: int = 0, gap: float = JOIN_GAP, busy: dict | None = None) -> dict:
    """Everything about one new desk trade: the order it gets or why it gets none ({"skip", "final"}). Used by step() AND by the
    plan, so the plan shows exactly what the window would place."""
    inst_id, mult = inst_of(str(t["symbol"]))
    long = t.get("side") == "LONG"
    base = {"inst": inst_id, "mult": mult, "long": long}
    if len(pos) >= cap["max_pos"]:
        return {**base, "skip": f"уже {len(pos)} открытых позиций — предел {cap['max_pos']}", "final": False}
    if inst_id in (pos if busy is None else busy):
        return {**base, "skip": BUSY, "final": False}
    if ctx.lead:
        base["copy"] = inst_id in ctx.lead_insts      # not yet a lead instrument → step() adds it before the entry (add_lead)
    inst = ctx.inst(inst_id)
    alt = inst_id[:-len("-USDT-SWAP")] + "-USDC-SWAP"
    if not inst and not ctx.lead and usdc_on(ctx.env) and ap.usdt_account(ctx.cl, ctx.env):
        ainst = ctx.inst(alt)                       # no USDT swap of this coin → its USDC-margined swap (22.10)
        if ainst:
            if alt in (pos if busy is None else busy):
                return {**base, "inst": alt, "skip": BUSY, "final": False}
            inst_id, inst = alt, ainst
            base = {**base, "inst": alt, "settle": "USDC"}
            avail = avail + ctx.avail_ccy("USDC")   # USDT turns into USDC margin right before the entry
    if not inst:
        return {**base, "skip": f"на OKX нет свопа {inst_id}" + (f" (и {alt})" if not ctx.lead and usdc_on(ctx.env) else ""), "final": True}
    tk = ctx.ticker(inst_id) or {}
    bid, ask = ms._f(tk.get("bidPx")) or ms._f(tk.get("last")), ms._f(tk.get("askPx")) or ms._f(tk.get("last"))
    px = ask if long else bid
    if not px:
        return {**base, "skip": "нет цены на OKX", "final": False}
    if abs(px * mult / float(t["entry"]) - 1) > PX_TOL:
        return {**base, "skip": f"цена {inst_id} отличается от входа сигнала больше чем на 15% — возможно, другой токен", "final": True}
    why = late(t, px, mult, start, now or int(time.time() * 1000), gap)
    if why:
        return {**base, "skip": why, "final": False, "late": True}
    sz = size(t, desk_eq, part, bud, cap, inst, px, mult, sum(p["notional"] for p in pos.values()), avail, slip)
    if long and not sz.get("skip"):          # 21.11 (owner «аккуратно»): net LONG notional ≤ 1× the budget while BTC is not bull
        room = long_room(ctx.env, bud, pos, btc_bull())
        if room is not None and sz["notional"] > room:
            return {**base, "skip": f"лимит лонгов: чистый лонг не больше {careful(ctx.env)['long_cap_x']:g}× бюджета, пока BTC не в росте "
                                    f"(свободно {ap.usd(max(0.0, room))}, нужно {ap.usd(sz['notional'])}) — решение владельца 21.11 «аккуратно»",
                    "final": False}
    if sz.get("skip"):
        # 06.11 bug fix (owner: «счёт не копирует новые позиции»): every size skip was FINAL — a trade skipped once for «доля 0%»
        # (the ladder rolled «Киты» back at 00:31 UTC), «меньше минимума», «мало USDT» or the leverage room was never tried again,
        # even after the share / money came back. Only the trade's own price facts are final now.
        return {**base, "skip": sz["skip"], "final": sz["skip"].startswith(FINAL_SIZE_SKIPS)}
    return {**base, "inst_info": inst, "bid": bid or px, "ask": ask or px, "s": sz}


def step(env=None, opener=None, desks: list | None = None, now: int | None = None, sleep=time.sleep, cl: ap.Okx | None = None,
         log_path: str | None = None, save: bool = True, force: bool = False) -> dict:
    """One futures pass: exits, stop / target / partial updates, then new entries. desks = [(key, desk)] (default: fetched)."""
    now = int(now or time.time() * 1000)
    res = {"opened": 0, "closed": 0, "reduced": 0, "stops": 0, "gone": 0, "errors": 0, "skipped": [], "why": None, "t": now}
    if not (enabled(env) or force):
        res["why"] = "фьючерсы выключены (OKX_FUTURES=off)"
        return res
    if ap.stopped(env):
        res["why"] = "включён стоп (--stop) — фьючерсы ничего не делают; позиции остаются со своими стопами на OKX"
        return res
    g = ap.lease.gate(env, now)                 # 22.10: never two autopilots on one account (okx_lease.py)
    if not g["ok"]:
        res["why"] = g["why"] + " · позиции остаются со своими стопами на OKX"
        return res
    st = load_state(env)
    st.setdefault("started", now)
    for k in ("trades", "skip", "tries", "done"):
        st.setdefault(k, {})
    cl = cl or connect(env, opener, sleep)
    cl.lease_deadline = ap.lease.deadline(g, now)
    cfg = cl.config()
    bad = refuse(cfg, cl, env)
    if bad:
        res["why"] = bad
        if st.get("last_refusal") != bad:
            log({"ev": "refused", "why": bad}, log_path)
        st["last_refusal"] = bad
        if save:
            save_state(st, env)
        return res
    st.pop("last_refusal", None)
    st.setdefault(start_key(cl, env), now)
    start = int(st[start_key(cl, env)])
    ctx = Ctx(cl, cfg, env)
    ds = desks if desks is not None else fetch_desks(env, st)
    if desks is None and ds and not desk_src(env)[1] and ds[0][0] in ph.MAIN_KEYS and st.get("main") != ds[0][0]:   # 28.10: main desk
        if st.get("main"):
            log({"ev": "desk_main", "from": st["main"], "to": ds[0][0], "note": "основной стол фьючерсов сменился (web/desk_select.json)"},
                log_path)
        st["main"] = ds[0][0]
    want = want_map(ds)
    # 04.11 (owner, real money: «Шорт по HYPE надо закрывать»): config/owner_overrides.json removes trades from what the desks want —
    # a held one then goes through the ordinary reduce-only desk close below, a new one is never opened
    ova = ov.active(ov.load(env=env), now, real=True)
    owner_why = {}
    for tid, (t, _, _) in list(want.items()):
        w = ov.blocked(ova, t.get("symbol"), t.get("side"), t.get("opened"))
        if w:
            owner_why[tid] = w
            want.pop(tid)
    for tid, m in st["trades"].items():          # a held position whose desk trade is gone anyway: still log the owner's reason
        if tid not in want and tid not in owner_why:
            w = ov.blocked(ova, m.get("inst"), m.get("side"), m.get("opened"))
            if w:
                owner_why[tid] = w
    slip = ap.limits(env)["slip"]
    seq = 0
    via_used = any(m.get("settle") == "USDC" for m in st["trades"].values())     # a USDC swap now or this pass → sweep at its end
    ctx.positions()

    # 1. the desk closed it → close here (reduce-only); or OKX already closed it (stop / target)
    for tid, m in list(st["trades"].items()):
        if tid in want:
            continue
        seq += 1
        try:
            if close(ctx, m, None, now, seq, sleep, owner_why.get(tid) or "сигнал закрыт", log_path):
                res["closed"] += 1
            else:
                cancel_algos(ctx, m["inst"])
                log({"ev": "gone", "id": tid, "inst": m["inst"], "note": "закрыта на OKX (стоп или цель)"}, log_path)
                res["gone"] += 1
            st["done"][tid] = st["trades"].pop(tid).get("inst")
        except Exception as e:  # noqa: BLE001
            res["errors"] += 1
            log({"ev": "close_error", "id": tid, "inst": m["inst"], "error": str(e)[:200]}, log_path)
    pos = ctx.positions(fresh=True)

    # 2. still open on the desk: partial exits, a moved stop / target, the stop really is on OKX
    for tid, m in list(st["trades"].items()):
        if tid not in want:
            continue
        t = want[tid][0]
        p = pos.get(m["inst"])
        if not p or p["long"] != (m["side"] == "LONG"):
            cancel_algos(ctx, m["inst"])
            log({"ev": "gone", "id": tid, "inst": m["inst"], "note": "закрыта на OKX (стоп или цель)"}, log_path)
            res["gone"] += 1
            st["done"][tid] = st["trades"].pop(tid).get("inst")
            continue
        try:
            size_now = p["sz"]
            q = float(t.get("qty") or 0)
            ql = float(t["qty_left"]) if t.get("qty_left") is not None else q
            ratio = ql / q if q > 0 else 1.0
            if ratio < 0.999 and not (ctx.lead and ctx.subs(m["inst"])):    # a lead position closes whole; an ordinary one in parts
                tgt = ap.floor_to(m["c0"] * ratio, float(m["lot"]))
                cut = size_now if tgt < float(m["min"]) else size_now - tgt
                if cut >= float(m["min"]) - 1e-12:
                    seq += 1
                    if close(ctx, m, None if cut >= size_now else cut, now, seq, sleep, "частичный выход по сигналу", log_path):
                        res["reduced"] += 1
                    pos = ctx.positions(fresh=True)
                    p = pos.get(m["inst"])
                    if not p:
                        st["done"][tid] = st["trades"].pop(tid).get("inst")
                        continue
                    size_now, m["chk"] = p["sz"], 0
            tick, long = float(m["tick"]), m["side"] == "LONG"
            ns = _round_px(float(t.get("stop_now") or t["stop"]) / m["mult"], tick, long)
            ntp = target(t)
            ntp = _round_px(ntp / m["mult"], tick, long) if ntp else None
            changed = not _same(ns, m["stop"], tick) or (ntp is not None and m.get("tp") is not None and not _same(ntp, m["tp"], tick))
            if changed:
                log({"ev": "desk_moved", "id": tid, "inst": m["inst"], "stop": ns, "tp": ntp, "old_stop": m["stop"]}, log_path)
                m["stop"], m["tp"] = ns, (ntp if ntp is not None else m.get("tp"))
            if changed or now - int(m.get("chk") or 0) >= VERIFY_MS:
                try:
                    r = ensure_stop(ctx, m, size_now, log_path)
                except StopFailed as e:
                    seq += 1
                    close(ctx, m, None, now, seq, sleep, "стоп-лосс не ставится — позиция закрыта", log_path)
                    log({"ev": "stop_failed_closed", "id": tid, "inst": m["inst"], "error": str(e)[:200]}, log_path)
                    res["errors"] += 1
                    st["done"][tid] = st["trades"].pop(tid).get("inst")
                    continue
                m["chk"] = now
                if r != "ok":
                    res["stops"] += 1
        except Exception as e:  # noqa: BLE001
            res["errors"] += 1
            log({"ev": "update_error", "id": tid, "inst": m["inst"], "error": str(e)[:200]}, log_path)

    # 3. new desk trades
    for k in ("skip", "tries", "done"):
        st[k] = {x: v for x, v in st[k].items() if x in want}
    st["skip"] = {x: v for x, v in st["skip"].items() if v != BUSY}     # legacy final «busy» skips are retried (05.11)
    st["skip"] = {x: v for x, v in st["skip"].items() if str(v).startswith(FINAL_SIZE_SKIPS) or not _size_skip(v)}   # 06.11: retried
    # 10.11 (owner, copy audit): the real sleeve opens ONLY copy signals — «whales:…» / «ivan:…»; anything else is rejected for good
    for tid in want:
        if not copy_sig(tid, env) and tid not in st["trades"] and tid not in st["skip"] and tid not in st["done"]:
            st["skip"][tid] = NOT_COPY
            log({"ev": "not_copy_signal", "id": tid, "why": NOT_COPY}, log_path)
    fresh = [(tid, w) for tid, w in want.items() if tid not in st["trades"] and tid not in st["skip"] and tid not in st["done"]
             and copy_sig(tid, env)
             and w[0].get("follow") is not False]      # 06.11: never a NEW entry for a whale no longer on the follow list
    # 03.12 16:42 (owner, real money, explicit): the staged re-entry «owner_entries_1203» — its own positions, apart from the copies
    try:
        from . import okx_owner_entry as OE
        ova_ = ov.load(env=env)
        if OE.cfg(ova_) or OE.cfg1204(ova_) or OE.cfg_rebound(ova_):   # 03.12 22:37: + 1204; 04.12: + rebound_1204
            res["owner_entry"] = OE.step(ctx, sys.modules[__name__], ap, st, ova_, OE.risk_base(ova_, budget(cl, st, env, now)), now, sleep,
                                         lambda e: log(e, log_path))
            OE.status(st, env, now)
        from . import okx_hack_short as HS               # 03.12 17:15: «Взлом → шорт» on the real account — OFF unless hack_short_1203 armed
        if HS.armed(ova_):
            res["hack_short"] = HS.step(ctx, sys.modules[__name__], ap, st, ova_, budget(cl, st, env, now)["usd"], now, sleep,
                                        lambda e: log(e, log_path), env)
            HS.status(st, env, now)
        try:                                            # 04.12 18:57 (owner): the real account at the switch to demo — read-only, once
            from . import real_snapshot as RSN, okx_dca as DCA_
            RSN.step(ctx, ova_, st, now, env, DCA_.load_state(env))
        except Exception as e:  # noqa: BLE001
            log({"ev": "real_snapshot_error", "error": str(e)[:200]}, log_path)
        try:                                            # 19.12: one instant owner alert per real close (bots, TP / SL, liquidation, by hand)
            from . import close_alerts as CA
            res["close_alerts"] = CA.step(ctx, now, env)
        except Exception as e:  # noqa: BLE001
            log({"ev": "close_alerts_error", "error": str(e)[:200]}, log_path)
        from . import cn_system as CN                   # 04.12 (owner 08:42): «система CRYPTO NOVA AI» — OFF unless cn_system_1204 armed
        kcn = CN.armed(ova_)
        if kcn:
            res["cn_system"] = CN.step(ctx, sys.modules[__name__], ap, st, ova_, float(budget(cl, st, env, now).get("total") or 0), now, sleep,
                                       lambda e: log(e, log_path), env)
            CN.evening(kcn, st, now)
            CN.status(st, env, now)
    except Exception as e:  # noqa: BLE001
        res["owner_entry"] = {"error": str(e)[:200]}
        log({"ev": "owner_entry_error", "error": str(e)[:200]}, log_path)
    if fresh:
        cap = caps(env)
        day = time.strftime("%Y-%m-%d", time.gmtime(now / 1000))
        bud = budget(cl, st, env, now)
        cap = with_risk_ladder(cap, st, env, bud["usd"], now, lambda e: log(e, log_path))     # 22.11 18:07: 1 → 1.5 → 2 %
        if st.get("day_stop") != day:
            dp = day_pnl(ctx, now)
            st["day_pnl"], st["day"] = dp, day
            if bud["usd"] > 0 and dp <= -cap["day_loss"] * bud["usd"]:
                st["day_stop"] = day
                log({"ev": "day_stop", "day_pnl": dp, "budget": bud["usd"]}, log_path)
        wk = week_pnl(ctx, now)                 # 05.11: the 7-day step-back of the risk per trade
        r_now, back = risk_now(cap, wk, bud["usd"])
        if not back and st.get("ladder_risk_back") and cap["risk"] > RISK_BACK:      # 06.11: the ladder's former rollback of «Киты»
            r_now, back = RISK_BACK, f"риск {cap['risk'] * 100:g}% → {RISK_BACK * 100:g}%: {st['ladder_risk_back']}"
        if back and st.get("risk_back") != day:
            log({"ev": "risk_back", "week_pnl": wk, "budget": bud["usd"], "risk": r_now, "why": back}, log_path)
            st["risk_back"] = day
        elif not back and st.get("risk_back"):
            log({"ev": "risk_restore", "week_pnl": wk, "budget": bud["usd"], "risk": r_now}, log_path)
            st.pop("risk_back", None)
        cap = {**cap, "risk": r_now}
        st["risk_now"] = r_now
        if st.get("day_stop") == day:
            # 14.11 (owner, explicit «да» for one trade): config/owner_overrides.json day_stop_ok lets a named trade through
            ok = [(tid, w) for tid, w in fresh if ov.day_stop_ok(ova, tid)]
            for tid, _ in ok:
                log({"ev": "day_stop_owner_ok", "id": tid, "day_pnl": st.get("day_pnl")}, log_path)
            res["skipped"] += [{"id": tid, "why": "дневной стоп: убыток дня ≥ 3% бюджета фьючерсов — новых входов до завтра (UTC)"}
                               for tid, _ in fresh if not ov.day_stop_ok(ova, tid)]
            fresh = ok
        pos = ctx.positions(fresh=True)
        avail = ctx.avail_usdt() if fresh else 0.0
        parts = desk_parts(ds, bud["usd"], st.get("sel"))
        try:                                   # 27.11 (owner «да»): no NEW real copy of a «хедж» trader; open ones run to their exit
            from ..agents import hedge_gate as HG
            ov_all, hfl = ov.load(env=env), HG.flags()
        except Exception:  # noqa: BLE001
            HG, ov_all, hfl = None, {}, {}
        for tid, (t, deq, dk) in sorted(fresh, key=lambda x: int(x[1][0].get("opened") or 0)):
            hg = HG.reason(t.get("whale"), ov_all, hfl) if HG else None
            if hg:
                res["skipped"].append({"id": tid, "inst": t.get("inst") or t.get("coin"), "why": hg})
                continue
            if t.get("side") == "LONG":               # 03.12 (owner key news_guard_1203, OFF until armed): a confirmed news shock
                try:
                    from ..agents import news_shock as NSG
                    gd = NSG.guard(env, ov.load(env=env), now)
                except Exception:  # noqa: BLE001
                    gd = None
                if gd:
                    res["skipped"].append({"id": tid, "inst": t.get("inst") or t.get("symbol"), "why": gd["why"] + " — новые лонги на паузе"})
                    continue
            part = parts.get(dk, bud["usd"] / max(1, len(ds)))
            # 02.12 20:29 (owner): a DCA bot holds this coin → in profit it gives way (closed ≥ $0 net), at a loss it keeps running
            # and the copy is deferred until the bot closes; then the usual whale window / hedge gate / day stop decide (never netted)
            ix = inst_of(str(t["symbol"]))[0]
            mine = dca_insts(env)
            dfr = st.setdefault("dca_deferred", {})
            if ix in mine:
                try:
                    from . import okx_dca
                    act, info = okx_dca.give_way(ctx, ix, now, sleep, env)
                except Exception as e:  # noqa: BLE001
                    act, info = "deferred", {"error": str(e)[:120]}
                if act == "closed":
                    ev = {"ev": "dca_closed_for_copy", "id": tid, "inst": ix, **info}
                    log(ev, log_path)
                    _dca_note(env, ev)
                    mine = dca_insts(env)
                elif act == "deferred":
                    if tid not in dfr:
                        dfr[tid] = {"t": now, "inst": ix, **{k: info.get(k) for k in ("px", "avg", "upl")}}
                        ev = {"ev": "dca_deferred", "id": tid, "inst": ix, "whale_entry": t.get("whale_entry") or t.get("entry"), **info}
                        log(ev, log_path)
                        _dca_note(env, ev)
                    res["skipped"].append({"id": tid, "inst": ix, "why": DCA_DEFER})
                    continue
                pos = ctx.positions(fresh=True)
            pos_w = {i: p for i, p in pos.items() if i not in mine}
            dcs = decide(ctx, t, deq, part, bud["usd"], cap, pos_w, avail, slip, start, now, join_gap(env), busy=pos)
            if tid in dfr and dcs.get("skip") and dcs.get("late"):
                why = DCA_DROP + " (" + dcs["skip"] + ")"
                st["skip"][tid] = why
                ev = {"ev": "dca_deferred_dropped", "id": tid, "inst": ix, "why": why}
                log(ev, log_path)
                _dca_note(env, ev)
                dfr.pop(tid, None)
                res["skipped"].append({"id": tid, "inst": ix, "why": why})
                continue
            if dcs.get("skip"):
                res["skipped"].append({"id": tid, "inst": dcs["inst"], "why": dcs["skip"]})
                if dcs["final"]:
                    st["skip"][tid] = dcs["skip"]
                    log({"ev": "skip", "id": tid, "inst": dcs["inst"], "why": dcs["skip"]}, log_path)
                continue
            inst_id, inst, s, long = dcs["inst"], dcs["inst_info"], dcs["s"], dcs["long"]
            # 17.11 (owner): every Ivan account is the same trader — their copies together hold ≤ IVAN_CAP of the futures budget
            # as margin (this copy included; a single copy while nothing of his is held keeps its usual size); not final:
            # re-checked every pass, the late-entry guard still applies
            if dk in IVAN_KEYS:                # 22.11 (owner 17:55): Ivan on probation — a pause of NEW copies only (risk-reducing)
                try:
                    from . import ivan_probation as IP
                    web_ = _env(env).get("CNQ_WEB_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web")
                    pw = IP.gate(st, ov.load(env=env), web_, bud["usd"], now, lambda e: log(e, log_path))
                except Exception:  # noqa: BLE001 — the guard never blocks the step; a broken guard pauses nothing
                    pw = None
                if pw:
                    res["skipped"].append({"id": tid, "inst": inst_id, "why": f"источник на проверке владельца: {pw} — новые копии на паузе до его решения"})
                    continue
            iv_held = ivan_margin(st["trades"]) if dk in IVAN_KEYS else 0.0      # nothing held → the first copy is sized as before
            if iv_held > 0 and bud["usd"] > 0 and iv_held + (ms._f(s.get("margin")) or 0) > IVAN_CAP * bud["usd"]:
                res["skipped"].append({"id": tid, "inst": inst_id,
                                       "why": f"у Ивана (все его счета вместе) уже {ivan_margin(st['trades']) / bud['usd'] * 100:.0f}% "
                                              f"бюджета фьючерсов — предел {IVAN_CAP * 100:.0f}% на одного трейдера"})
                continue
            seq += 1
            if dcs.get("settle") == "USDC":
                via_used = True
                why = fund_usdc(ctx, s, _cid("cnqfu", now, seq), sleep, log_path)
                if why:
                    st["tries"][tid] = st["tries"].get(tid, 0) + 1
                    res["skipped"].append({"id": tid, "inst": inst_id, "why": why})
                    log({"ev": "usdc_margin_short", "id": tid, "inst": inst_id, "note": why}, log_path)
                    if st["tries"][tid] >= MAX_TRIES:
                        st["skip"][tid] = why
                    continue
            if ctx.lead and not dcs.get("copy"):
                dcs["copy"] = add_lead(ctx, st, inst_id, now, log_path)   # 22.10: make it copyable first; refused → ordinary
            try:
                set_leverage(ctx, inst_id, s["lev"], long)
                body = entry_body(ctx, inst_id, inst, long, s, slip, _cid("cnqf", now, seq), _cid("cnqfs", now, seq), dcs["bid"], dcs["ask"])
                f = fill(ctx, body, sleep)
            except Exception as e:  # noqa: BLE001
                res["errors"] += 1
                st["tries"][tid] = st["tries"].get(tid, 0) + 1
                log({"ev": "open_error", "id": tid, "inst": inst_id, "error": str(e)[:200]}, log_path)
                if st["tries"][tid] >= MAX_TRIES:
                    st["skip"][tid] = f"OKX не принял ордер {MAX_TRIES} раза: {str(e)[:80]}"
                continue
            if f["filled"] <= 0:
                st["tries"][tid] = st["tries"].get(tid, 0) + 1
                log({"ev": "not_filled", "id": tid, "inst": inst_id, "px": body["px"]}, log_path)
                if st["tries"][tid] >= MAX_TRIES:
                    st["skip"][tid] = f"цена ушла: IOC-ордер не исполнился {MAX_TRIES} раза"
                continue
            real_risk = f["filled"] * float(inst["ctVal"]) * abs((f["avg_px"] or s["worst"]) - s["stop"])
            m = {"inst": inst_id, "sym": str(t["symbol"]), "desk": dk, "side": "LONG" if long else "SHORT", "c0": f["filled"],
                 **({"copy": bool(dcs.get("copy"))} if ctx.lead else {}),
                 **({"settle": "USDC"} if dcs.get("settle") == "USDC" else {}),
                 "stop": s["stop"], "tp": s.get("tp"), "mult": dcs["mult"], "lot": inst["lotSz"], "min": inst["minSz"],
                 "tick": inst["tickSz"], "ct": inst["ctVal"], "opened": now, "lev": s["lev"], "entry": f["avg_px"] or s["px"]}
            st["trades"][tid] = m
            ctx.forget(inst_id)
            log({"ev": "open", "id": tid, "inst": inst_id, "side": m["side"], "sz": f["filled"], "avg_px": f["avg_px"], "stop": s["stop"],
                 **({"copy": m["copy"]} if ctx.lead else {}),
                 "tp": s.get("tp"), "lev": s["lev"], "risk_usd": round(real_risk, 2), "risk_cap": round(bud["usd"] * cap["risk"], 2),
                 "budget": bud["usd"]}, log_path)
            pos = ctx.positions(fresh=True)
            try:
                ensure_stop(ctx, m, (pos.get(inst_id) or {}).get("sz") or f["filled"], log_path)
                m["chk"] = now
            except StopFailed as e:
                seq += 1
                close(ctx, m, None, now, seq, sleep, "стоп-лосс не поставился — позиция закрыта сразу", log_path)
                log({"ev": "stop_failed_closed", "id": tid, "inst": inst_id, "error": str(e)[:200]}, log_path)
                st["done"][tid] = (st["trades"].pop(tid, None) or {}).get("inst")
                res["errors"] += 1
                pos = ctx.positions(fresh=True)
                continue
            res["opened"] += 1
            if tid in st.get("dca_deferred") or {}:
                d0 = st["dca_deferred"].pop(tid)
                ev = {"ev": "dca_deferred_entered", "id": tid, "inst": inst_id, "avg_px": f["avg_px"], "deferred_px": d0.get("px"),
                      "waited_min": round((now - int(d0.get("t") or now)) / 60_000)}
                log(ev, log_path)
                _dca_note(env, ev)
            pos = ctx.positions(fresh=True)
            avail = ctx.avail_usdt()
    if via_used:
        ap.sweep(cl, env, _cid("cnqfb", now, seq + 1), sleep, log_path)      # freed / unused USDC back to USDT at the end of the pass
    try:                                         # owner's decision of 28.10: the budget the card and the app show stays current
        budget(cl, st, env, now)                 # (every 15 min; the first pass on this code moves it to 15 % + own result at once)
    except Exception:  # noqa: BLE001 — never fails the pass
        pass
    st["dca_deferred"] = {k: v for k, v in (st.get("dca_deferred") or {}).items() if k in want}
    st["last"] = {k: res[k] for k in ("t", "opened", "closed", "reduced", "stops", "gone", "errors")}
    st["last"]["skipped"] = len(res["skipped"])
    # 06.11 (owner: «счёт не копирует новые позиции»): the latest reason per skipped desk trade, published in public_real.json
    sk = {x["sig"]: x for x in st.get("copy_skips") or [] if isinstance(x, dict) and x.get("sig")}
    for tid, why in (st.get("skip") or {}).items():            # the standing final skips too (never retried) — visible as well
        sk.setdefault(str(tid), {"t": now, "sig": str(tid), "inst": None, "why": "окончательно: " + str(why)[:180]})
    for x in res["skipped"]:
        if x.get("id"):
            sk[str(x["id"])] = {"t": now, "sig": str(x["id"]), "inst": x.get("inst"), "why": str(x.get("why") or "")[:200]}
    held = set(st.get("trades") or {}) | set(st.get("done") or {})       # a trade we hold / held is no longer «not copied»
    st["copy_skips"] = sorted((x for x in sk.values() if x["sig"] not in held), key=lambda x: x["t"])[-30:]
    if save:
        save_state(st, env)
    return res


def add_lead(ctx: Ctx, st: dict, inst_id: str, now: int, log_path=None) -> bool:
    """Add one swap to the lead instruments (set-instruments, instType SWAP, the full list: current + this one) right before its
    entry. True = now a lead instrument (the entry is copied). A refusal is remembered for a day — the entry goes ordinary."""
    ref = st.setdefault("lead_refused", {})
    if now - int(ref.get(inst_id) or 0) < ld.DAY_MS:
        return False
    try:                                        # the list OKX has right now — the POST replaces it, so nothing may be missing
        cur = {str(x.get("instId")) for x in ctx.get(ld.INSTS, {"instType": "SWAP"}) or [] if str(x.get("enabled")).lower() == "true"}
    except ms.OkxError:
        cur = set()
    cur = cur or set(ctx.lead_insts)
    if not cur:                                 # the lead list is unreadable: a POST could replace it with one swap — never
        log({"ev": "lead_add", "inst": inst_id, "ok": False, "note": "список ведущего не прочитался — вход обычный, не копируется"}, log_path)
        return False
    if inst_id in cur:
        ctx.lead_insts = cur
        return True
    en, fails = ld.add_insts(ctx.cl, "SWAP", cur, {inst_id})
    ctx.lead_insts = en or ctx.lead_insts
    ok = inst_id in en and inst_id not in fails
    if not ok:
        ref[inst_id] = now
    log({"ev": "lead_add", "inst": inst_id, "ok": ok, **({"why": fails.get(inst_id)} if not ok else {}),
         "note": "инструмент добавлен в список ведущего — вход копируется" if ok else "OKX не добавил инструмент — вход обычный, не копируется"},
        log_path)
    return ok


def close_all(env=None, opener=None, now: int | None = None, sleep=time.sleep, cl=None, log_path=None) -> str:
    """--fut-close: every position the futures autopilot opened is closed now (reduce-only market), its stops cancelled. Works with
    the kill switch on (it only reduces risk); the key's world must still match the window's mode."""
    now = int(now or time.time() * 1000)
    st = load_state(env)
    trades = st.get("trades") or {}
    if not trades:
        return "Фьючерсы: открытых позиций автопилота нет."
    cl = cl or connect(env, opener, sleep)
    cfg = cl.config()
    bad = ap.world_ok(cl, env)
    if bad:
        return "Фьючерсы: " + bad
    ctx = Ctx(cl, cfg, env)
    n = 0
    for seq, (tid, m) in enumerate(list(trades.items()), 1):
        try:
            if close(ctx, m, None, now, seq, sleep, "закрыть всё (--fut-close)", log_path):
                n += 1
            else:
                cancel_algos(ctx, m["inst"])
            st.setdefault("done", {})[tid] = trades.pop(tid).get("inst")      # never re-opened, even if the desk still holds it
        except Exception as e:  # noqa: BLE001
            log({"ev": "close_error", "id": tid, "error": str(e)[:200]}, log_path)
    st["trades"] = trades
    save_state(st, env)
    left = f" Не удалось закрыть: {len(trades)} — проверь в приложении OKX." if trades else ""
    return f"Фьючерсы: закрыто позиций {n}.{left}"


# ── words for the owner ──────────────────────────────────────────────────────────────────────────────────────────────
def check_lines(cl: ap.Okx, cfg: dict, env=None) -> list[str]:
    """`--check`: is this account ready for the futures part (mode, permission, budget, leverage cap, lead status)."""
    cap = caps(env)
    out = [f"Фьючерсы: {'включены' if enabled(env) else 'ВЫКЛЮЧЕНЫ строкой OKX_FUTURES=off'}"]
    out.append("  режим счёта: " + mode_text(cfg) + " · позиции: " +
               ("в одну сторону (one-way), выходы только reduce-only" if str(cfg.get("posMode") or "net_mode") != "long_short_mode"
                else "лонг и шорт отдельно (hedge)"))
    if str(cfg.get("acctLv") or "") != "2":
        out.append("  !!! Нужен режим «Фьючерсы»: OKX → войти в субаккаунт → Настройки → Режим счёта → «Фьючерсы». Переключается, "
                   "только когда нет открытых ордеров и позиций; первый раз OKX может попросить пройти короткий тест.")
    role = str(cfg.get("roleType") or "0")
    out.append("  ведущий трейдер: " + {"1": "да (roleType 1) — стопы и выходы через позиции ведущего; своп не из списка ведущего добавляется "
               "в список перед входом (OKX откажет — обычный вход, не копируется)", "2": "НЕТ — на счёте включено "
               "копирование чужих сделок; автопилот фьючерсов здесь работать не будет"}.get(role, "нет")
               + (" · OKX_IS_LEAD=1 — режим ведущего включён вручную" if lead_forced(env) and role != "1" else ""))
    bad = refuse(cfg, cl, env)
    if bad:
        out.append("  ордера не пойдут: " + bad)
    try:
        b = budget(cl, {}, env, fresh=True)
        out.append(f"  бюджет фьючерсов: {budget_text(b)} · плечо не выше {cap['lev']}"
                   f" · риск на сделку не больше {ap.usd(b['usd'] * cap['risk'])} ({cap['risk'] * 100:g}%; сама сделка — с риском стола, как у системы) · дневной стоп {ap.usd(b['usd'] * cap['day_loss'])} (3%)"
                   f" · не больше {cap['max_pos']} позиций")
    except Exception as e:  # noqa: BLE001
        out.append(f"  бюджет фьючерсов не посчитан: {str(e)[:120]}")
    ctx = Ctx(cl, cfg, env)
    out.append("  свопы OKX: " + ("BTC-USDT-SWAP отвечает" if ctx.inst("BTC-USDT-SWAP") else "BTC-USDT-SWAP не ответил"))
    st = load_state(env)
    try:
        names = ", ".join(k for k, _ in fetch_desks(env, st))
    except Exception:  # noqa: BLE001
        names = "не загрузились"
    out.append(f"  сигналы: CRYPTO NOVA (столы {names}) · открыто автопилотом: {len(st.get('trades') or {})}"
               + (" · сегодня дневной стоп" if st.get("day_stop") == time.strftime("%Y-%m-%d", time.gmtime()) else ""))
    return out


def plan_lines(cl: ap.Okx, cfg: dict, env=None, desks: list | None = None, now: int | None = None) -> list[str]:
    """`--plan`: every desk trade, and the exact order the window would place for it now (the same decide() as step). Places nothing."""
    now = int(now or time.time() * 1000)
    st = load_state(env)
    cap = caps(env)
    L = ["ФЬЮЧЕРСЫ · CRYPTO NOVA (отобранные сигналы)" + ("" if enabled(env) else " — ВЫКЛЮЧЕНЫ (OKX_FUTURES=off), ниже только расчёт")]
    bad = refuse(cfg, cl, env)
    if bad:
        L.append("  ОРДЕРОВ НЕ БУДЕТ: " + bad)
    ctx = Ctx(cl, cfg, env)
    try:
        b = budget(cl, {}, env, now, fresh=True)
    except Exception as e:  # noqa: BLE001
        return L + [f"  бюджет не посчитан: {str(e)[:120]}"]
    try:
        ds = desks if desks is not None else fetch_desks(env, st)
    except Exception as e:  # noqa: BLE001
        return L + [f"  сигналы не загрузились: {str(e)[:120]} — новых позиций не будет"]
    parts = desk_parts(ds, b["usd"], fetch_sel(env) if desks is None else None)
    part = b["usd"] / max(1, len(ds))
    L.append(f"  бюджет {budget_text(b)} · столы: {', '.join(f'{k} {ap.usd(parts[k])}' for k, _ in ds) or 'нет'}"
             f" · плечо ≤ {cap['lev']} (изолированная маржа) · риск ≤ {ap.usd(b['usd'] * cap['risk'])} на сделку · дневной стоп "
             f"{ap.usd(b['usd'] * cap['day_loss'])} · до {cap['max_pos']} позиций · стоп-лосс у каждой позиции на OKX")
    want = want_map(ds)
    if not want:
        L.append("  У столов сейчас нет открытых сделок — позиций нет. Новые сигналы окно повторит в течение минуты.")
        return L
    pos = ctx.positions()
    start = int(st.get(start_key(cl, env)) or now)          # before the first live run: every open desk trade is «раньше»
    avail = ctx.avail_usdt()
    slip = ap.limits(env)["slip"]
    for tid, (t, deq, dk) in sorted(want.items(), key=lambda x: int(x[1][0].get("opened") or 0)):
        long = t.get("side") == "LONG"
        age = (now - int(t.get("opened") or 0)) / 60_000
        head = f"  [{dk}] {t['symbol']} {'ЛОНГ' if long else 'ШОРТ'} · сигнал открыт {age:.0f} мин назад по {float(t['entry']):.6g}"
        if tid in (st.get("trades") or {}):
            m = st["trades"][tid]
            L.append(f"{head} → уже ведём: {m['c0']:g} контр. {m['inst']}, стоп {m['stop']:g}" + (f", цель {m['tp']:g}" if m.get("tp") else "")
                     + ((" · копируется" if ctx.subs(m["inst"]) else " · не копируется (обычная позиция)") if ctx.lead else ""))
            continue
        if tid in (st.get("skip") or {}):
            L.append(f"{head} → пропущен: {st['skip'][tid]}")
            continue
        if tid in (st.get("done") or {}):
            L.append(f"{head} → уже закрыт на OKX (стоп или цель) — повторно не открываем")
            continue
        dcs = decide(ctx, t, deq, part, b["usd"], cap, pos, avail, slip, start, now, join_gap(env))
        if dcs.get("skip"):
            L.append(f"{head} → {dcs['skip'] if dcs.get('late') else 'не открываем: ' + dcs['skip']}")
            continue
        s = dcs["s"]
        L.append(f"{head} → ОРДЕР: {'купить' if long else 'продать'} {s['sz']} контр. {dcs['inst']} ≈ {ap.usd(s['notional'])}, "
                 f"лимит IOC не хуже {s['worst']:.6g}, плечо {s['lev']}, маржа {ap.usd(s['margin'])}, стоп-лосс {s['stop']:.6g}"
                 + (f", цель {s['tp']:.6g}" if s.get("tp") else "") + f" · риск {ap.usd(s['risk_usd'])} ({s['risk_pct']:g}% бюджета; "
                 f"у стола {s['desk_risk_pct']:g}%)" + (f" · урезано: {s['capped']}" if s.get("capped") else "")
                 + (" · через USDC: маржа USDT → USDC перед входом, после закрытия USDC → USDT" if dcs.get("settle") == "USDC" else "")
                 + ((" · копируется" if dcs.get("copy") else " · копируется после добавления инструмента в список ведущего "
                     "(если OKX откажет — обычный вход, не копируется)") if ctx.lead else ""))
    return L


def status(env=None) -> dict:
    """For the encrypted owner card: no network, no keys."""
    st = load_state(env)
    cap = caps(env)
    b = st.get("budget") or {}
    return {"enabled": enabled(env), "stopped": ap.stopped(env), "live": ap.live(env), "budget_usd": b.get("usd"), "share": b.get("share"),
            "lev": cap["lev"], "risk_pct": cap["risk"] * 100, "max_pos": cap["max_pos"], "day_loss_pct": cap["day_loss"] * 100,
            "day_pnl": st.get("day_pnl"), "day_stop": st.get("day_stop") == time.strftime("%Y-%m-%d", time.gmtime()),
            "open": [{"sym": m.get("sym"), "side": m.get("side"), "sz": m.get("c0"), "stop": m.get("stop"), "tp": m.get("tp"),
                      "lev": m.get("lev")} for m in (st.get("trades") or {}).values()],
            "last": st.get("last")}


def summary(r: dict) -> str | None:
    """One Russian line for the window when something happened."""
    if r.get("why"):
        return None
    parts = [f"{k} {r[v]}" for k, v in (("открыто", "opened"), ("закрыто", "closed"), ("частично", "reduced"),
                                          ("стопов обновлено", "stops"), ("закрыто биржей", "gone"), ("ошибок", "errors")) if r.get(v)]
    return ("Фьючерсы OKX: " + ", ".join(parts)) if parts else None
