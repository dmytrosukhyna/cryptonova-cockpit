"""The virtual account «CRYPTO NOVA AI» (owner 04.12.2026 18:57: «продолжать… только на демо счете»). PAPER: it never trades.
Seeded once from the real account at the switch (/var/lib/cnq-okx/data/real_snapshot.json, cnq/execution/real_snapshot.py) and the
public record so far (web/public_real.json: the curve, the closed trades). Every 15 min on live OKX prices:
  • spot — the snapshot's quantities marked to the last price (nothing sold: the virtual book keeps holding, as the real plan did);
  • USDT — the snapshot's cash;
  • the DCA pilot — the snapshot's open DCA positions marked to market until their take-profit price trades (then closed there, fees
    0.05 % a side), and the DCA sleeve continues as the paper desk d1 does: $250 × (d1 equity now / d1 equity at the switch);
  • every paper desk (cnq/agents/strategy_board.collect: levels, QM, DCA d2–d4, the protected DCA, the experiments, the hack / breakdown
    / situation desks, …) counts as a $250 sleeve from the switch on: its closed result ÷ its start × $250 (or its per-trade % × $250).
Published as web/virtual_account.json (GitHub contents API, every 30 min). Every page that shows it must carry the badge
«виртуальный счёт с 04.12» — a demo is never presented as real (standing rule)."""
from __future__ import annotations

import base64
import json
import os
import threading
import time

EVERY_S = 900
PUB_MS = 30 * 60_000
BADGE = "демо · виртуальный счёт с 04.12"
NAME = "CRYPTO NOVA AI · демо"   # 04.12 19:27: a separate demo desk; the real account stays real
FEE = 0.0005


def okx_tickers() -> dict:
    from cnq.agents import levels_desk as LD
    out = {}
    for typ in ("SPOT", "SWAP"):
        for r in LD._http("/api/v5/market/tickers", instType=typ) or []:
            iid = str(r.get("instId", ""))
            if iid.endswith("-USDT") or iid.endswith("-USDT-SWAP"):
                try:
                    out[iid] = float(r["last"])
                except (KeyError, TypeError, ValueError):
                    pass
    return out


def seed(snap: dict, public: dict | None, d1_eq: float | None) -> dict:
    spot = {c: {"qty": float(x["qty"]), "avg_px": x.get("avg_px")} for c, x in (snap.get("coins") or {}).items() if c != "USDT" and x.get("qty")}
    usdt = float(((snap.get("coins") or {}).get("USDT") or {}).get("qty") or 0.0)
    dca = [{"inst": p["inst"], "side": p.get("side") or "long", "avg_px": p.get("avg_px"),
            "margin": p.get("margin"), "lev": p.get("lev"), "tp": next((o.get("px") for o in snap.get("swap_orders") or []
                                                                         if o.get("inst") == p["inst"] and o.get("reduce_only")), None)}
           for p in snap.get("swaps") or []]
    return {"name": NAME, "badge": BADGE, "since": int(snap["t"]), "start_usd": snap.get("total_usd"), "spot": spot, "usdt": usdt,
            "dca_open": dca, "dca_realized": 0.0, "dca_budget": 250.0, "d1_eq0": d1_eq,
            "history": {"curve": (public or {}).get("curve") or [], "closed": (public or {}).get("closed") or [],
                        "start_usd_real": (public or {}).get("start_usd"), "since_real": (public or {}).get("since")},
            "curve": []}


DESK_ALLOC = 250.0          # 04.12 (coordinator): every paper desk counts as a $250 sleeve of the demo account (the DCA pilot's size)
SKIP = ("real", "dca_d1")   # the real account itself; d1 is already the DCA sleeve


def desks_usd(D: dict, since: int) -> tuple[float, dict]:
    """strategy_board.collect → each desk's closed result since the switch, as a $250 sleeve: $ result ÷ its start × 250, or the sum of
    its per-trade % × 250 / 100 when the desk keeps percentages only"""
    tot, by = 0.0, {}
    for k, (name, tr, start) in (D or {}).items():
        if k in SKIP:
            continue
        xs = [x for x in tr if x["t"] >= since]
        if not xs:
            continue
        if all(x["usd"] is not None for x in xs) and start:
            u = sum(x["usd"] for x in xs) / float(start) * DESK_ALLOC
        else:
            u = sum((x["pct"] or 0.0) for x in xs) / 100 * DESK_ALLOC
        by[name] = round(u, 2)
        tot += u
    return round(tot, 2), by


def mark(v: dict, px: dict, d1_eq: float | None, now: int, desks: dict | None = None) -> dict:
    spot_usd = sum(x["qty"] * px.get(f"{c}-USDT", 0.0) for c, x in v["spot"].items())
    dca_open_usd = 0.0
    for p in list(v["dca_open"]):
        last = px.get(p["inst"])
        if not last or not p.get("avg_px") or not p.get("margin"):
            continue
        lg = str(p.get("side")) in ("long", "net")
        notional = float(p["margin"]) * float(p.get("lev") or 1)
        r = (last / float(p["avg_px"]) - 1) * (1 if lg else -1)
        if p.get("tp") and ((lg and last >= float(p["tp"])) or (not lg and last <= float(p["tp"]))):
            pnl = notional * (abs(float(p["tp"]) / float(p["avg_px"]) - 1)) - notional * 2 * FEE
            v["dca_realized"] += pnl
            v["dca_open"].remove(p)
            continue
        dca_open_usd += notional * r
    d1 = (v["dca_budget"] * (float(d1_eq) / float(v["d1_eq0"]) - 1)) if d1_eq and v.get("d1_eq0") else 0.0
    dk, dk_by = desks_usd(desks or {}, int(v["since"]))
    eq = spot_usd + v["usdt"] + dca_open_usd + v["dca_realized"] + d1 + dk
    v["equity_usd"] = round(eq, 2)
    v["parts"] = {"spot_usd": round(spot_usd, 2), "usdt_usd": round(v["usdt"], 2), "dca_open_usd": round(dca_open_usd, 2),
                  "dca_realized_usd": round(v["dca_realized"], 2), "dca_desk_usd": round(d1, 2),
                  "desks_usd": dk, "desks": dict(sorted(dk_by.items(), key=lambda x: -abs(x[1]))[:30])}
    v["curve"] = (v["curve"] + [[now, round(eq, 2)]])[-3000:]
    v["asof"] = now
    return v


def public_doc(v: dict) -> dict:
    """what web/virtual_account.json shows — the badge always; no quantities or cost basis (the app shows USD and shares)"""
    eq = v.get("equity_usd") or 0.0
    spot = [{"sym": c, "usd": None} for c in v["spot"]]
    return {"name": NAME, "badge": BADGE, "is_demo": True, "since": v["since"], "start_usd": v.get("start_usd"), "equity_usd": eq,
            "pnl_usd": round(eq - (v.get("start_usd") or eq), 2), "parts": v.get("parts"), "curve": v["curve"][-1000:], "asof": v.get("asof"),
            "spot_coins": [s["sym"] for s in spot], "history_real": {"note_ru": "до 04.12 — реальный счёт (история)", **v["history"]},
            "note_ru": "Демо-счёт: те же стратегии на живых ценах с комиссиями, без реальных сделок. Здесь стратегии доказываются, прежде чем вернуться к реальным деньгам."}


class Virtual:
    def __init__(self, data_dir: str, web_dir: str, dca_dir: str | None = None, env=None):
        self.dir, self.web, self.dca_dir = data_dir, web_dir, dca_dir
        os.makedirs(self.dir, exist_ok=True)
        self.env = os.environ if env is None else env
        self.last_err = None

    def _read(self, p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def d1_eq(self):
        d = self._read(os.path.join(self.dca_dir or "", "dca_desk.json")) or {}
        return (((d.get("desks") or {}).get("d1") or {}).get("honest") or {}).get("equity")

    def tick(self, now=None, px=None):
        now = int(now or time.time() * 1000)
        p = os.path.join(self.dir, "virtual.json")
        v = self._read(p)
        try:
            if v is None:
                snap = self._read(os.path.join(self.env.get("CNQ_OKX_HOME") or "/var/lib/cnq-okx", "data", "real_snapshot.json"))
                if not snap:
                    return None                           # the autopilot has not taken the snapshot yet
                v = seed(snap, self._read(os.path.join(self.web, "public_real.json")), self.d1_eq())
            try:
                from cnq.agents import strategy_board as SB
                D = SB.collect(self.web, os.path.dirname(self.dir))
            except Exception:  # noqa: BLE001
                D = {}
            v = mark(v, px if px is not None else okx_tickers(), self.d1_eq(), now, D)
            with open(p + ".tmp", "w", encoding="utf-8") as f:
                json.dump(v, f, ensure_ascii=False)
            os.replace(p + ".tmp", p)
            if px is None and now - int(v.get("pub_t") or 0) >= PUB_MS:
                self.publish(public_doc(v), now)
                v["pub_t"] = now
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(v, f, ensure_ascii=False)
            self.last_err = None
            return v
        except Exception as e:  # noqa: BLE001
            self.last_err = f"{type(e).__name__}: {str(e)[:80]}"
            return None

    def publish(self, doc: dict, now: int) -> bool:
        from cnq.execution import ivan_watch
        tok, repo = self.env.get("CNQ_GH_TOKEN", ""), self.env.get("CNQ_GH_REPO") or ivan_watch.DEFAULT_REPO
        if not tok:
            return False
        url = f"https://api.github.com/repos/{repo}/contents/web/virtual_account.json"
        hdr = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "User-Agent": "cnq-virtual"}
        return bool(ivan_watch.put_contents(url, hdr, base64.b64encode(json.dumps(doc, ensure_ascii=False).encode()).decode(),
                                            f"virtual account {time.strftime('%Y-%m-%d %H:%M', time.gmtime(now / 1000))}"))

    def start(self):
        def loop():
            while True:
                self.tick()
                time.sleep(EVERY_S)
        threading.Thread(target=loop, daemon=True, name="virtual").start()
