"""Backlog 353 (from 352, 03.12): does «after a fast BTC breakdown — 6 h without new LONG DCA bots and without new long safety orders»
make the DCA bots safer? Research / paper only; nothing here trades.

PRE-REGISTERED (written into this file before the first run; nothing changed after seeing results):
Data: the safety lab's archive lab.npz (Binance USDT-M 15m, 2022-11-20 → 2026-11-30). Engine: dca_safety_lab.sim (= cnq/agents/dca_desk.py
  open_bot / step_bot / close_bot, fees 0.05 %, funding 0.01 %/8h, isolated, adverse extreme first). Entries: d1 RSI(14) 25/75 + Bollinger
  on 15m, longs and shorts, only the 16 coins of the real pilot (ETH SOL XRP DOGE ADA LINK LTC BNB DOT NEAR BCH TRX SUI APT ARB OP).
Breakdown flag BD (BTC, CLOSED bars only, exactly the 352/353 definition):
  (a) a closed 1h bar with close/open − 1 ≤ −2 % AND close < the lowest low of the previous 24 hours, or
  (b) a closed 15m bar with close/open − 1 ≤ −1.2 % AND close < the lowest low of the previous 6 h (24 bars).
  Rule BD6: for 6 h after the flag bar's close — no new LONG bots and no long safety-order fills (shorts untouched, open bots kept).
Configs: P = the real pilot (5 bots × $50, ×5, TP 0.6 %, 5 SO step 1.5 % ×1.5, no stop); D = d1 (20 × $250, the same bot) as a check.
Variants: A raw; B = A + BD6; C = A + S6 (BTC closed-4h EMA20 > EMA50 → longs only, else shorts only); E = C + BD6.
Windows (a fresh desk each): W0 2022-11-20 → 2024-12-01 (reported apart), H1 2024-12-01 → 2025-12-01, H2 2025-12-01 → the end.
«BD6 helps» (P config; B vs A, and separately E vs C) = in BOTH H1 and H2: liquidations ≤, max equity drawdown ≤, end equity ≥ that of
  the variant without BD6 minus 1 % of the start; AND strictly fewer liquidations or a lower drawdown in at least one of them.
  The D config and W0 are reported as a check (agreement in sign), not part of the verdict. One test, no search.
Also reported: in A, the long bots opened within 6 h after a flag (count, closed P&L, liquidations) against all other long bots.
Passing earns only the paper d-desks; the real DCA pilot is the owner's decision.
Usage: dca_bd353.py lab.npz OUT.json"""
from __future__ import annotations

import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
from cnq.agents import dca_desk as DD  # noqa: E402
import dca_safety_lab as L1  # noqa: E402

M15, HOUR, DAY = 900_000, 3_600_000, 86_400_000
PILOT = ["ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "LTC", "BNB", "DOT", "NEAR", "BCH", "TRX", "SUI", "APT", "ARB", "OP"]
WIN = {"W0": ("2022-11-20", "2024-12-01"), "H1": ("2024-12-01", "2025-12-01"), "H2": ("2025-12-01", "2099-01-01")}
DD.VARIANTS["p5"] = dict(DD.VARIANTS["d1"], n=5, budget=50.0, name="pilot 5 × $50")
CFG = {"P": "p5", "D": "d1"}


def bd_flag(D):
    T, P = D["T"], D["P"].astype(np.float64)
    b = list(D["coins"]).index("BTC")
    o, h, l, c = P[b, 0], P[b, 1], P[b, 2], P[b, 3]
    n = len(T)
    flag = np.zeros(n, dtype=bool)
    # (b) 15m
    lo6 = np.full(n, np.nan)
    for i in range(24, n):
        lo6[i] = np.nanmin(l[i - 24:i])
    with np.errstate(all="ignore"):
        flag |= np.nan_to_num((c / o - 1 <= -0.012) & (c < lo6), nan=False).astype(bool)
    # (a) 1h: hours aligned to the archive's clock (T[0] checked to sit on an hour)
    off = int(((HOUR - (int(T[0]) % HOUR)) % HOUR) // M15)
    m = (n - off) // 4
    X = slice(off, off + 4 * m)
    ho = o[X].reshape(m, 4)[:, 0]
    hh = np.nanmax(h[X].reshape(m, 4), 1)
    hl = np.nanmin(l[X].reshape(m, 4), 1)
    hc = c[X].reshape(m, 4)[:, 3]
    lo24 = np.full(m, np.nan)
    for j in range(24, m):
        lo24[j] = np.nanmin(hl[j - 24:j])
    with np.errstate(all="ignore"):
        fa = np.nan_to_num((hc / ho - 1 <= -0.02) & (hc < lo24), nan=False).astype(bool)
    for j in np.nonzero(fa)[0]:
        flag[off + 4 * j + 3] = True                            # known at the close of the hour's last 15m bar
    _ = hh
    act = np.zeros(n, dtype=bool)                               # active for 6 h (24 bars) after the flag bar's close
    for i in np.nonzero(flag)[0]:
        act[i:i + 24] = True
    return flag, act


def crash_dd(T, eq, i0):
    out = {}
    for d in L1.CRASHES:
        t0 = L1.ms(d)
        a = int(np.searchsorted(T, t0)) - 1 - i0
        bnd = int(np.searchsorted(T, t0 + 3 * DAY)) - i0
        if a < 0 or a >= len(eq):
            continue
        seg = eq[a:bnd]
        if not np.isfinite(eq[a]):
            out[d] = -100.0
            continue
        lo = np.nanmin(seg) if np.any(np.isfinite(seg)) else 0
        out[d] = round(float(lo / eq[a] - 1) * 100, 1)
    return out


def run(path, outp):
    t0 = time.time()
    D = dict(np.load(path, allow_pickle=True))
    T = D["T"]
    coins = list(D["coins"])
    n, K = len(T), D["P"].shape[0]
    f = L1.features(D)
    print(f"features {time.time() - t0:.0f}s", flush=True)
    flag, act = bd_flag(D)
    tix = {int(T[i]) + M15: i for i in range(n)}
    keep = {coins.index(c) for c in PILOT if c in coins}
    import dca_backtest as BT
    S = np.stack([BT.signals(D["P"][j].astype(np.float64), DD.VARIANTS["d1"]) for j in range(K)])
    by_i = {}
    for j, i in zip(*np.nonzero(S)):
        if int(j) in keep:
            by_i.setdefault(int(i), []).append((int(j), int(S[j, i])))
    for i in by_i:
        by_i[i].sort()
    sig = (S, by_i)
    orig_step = DD.step_bot
    state = {"on": False}

    def step(b, cfg, bar, t, opts=None):                         # long SO block for 6 h after a flag (state at the previous close)
        if state["on"] and b["side"] == "L":
            i = tix.get(t)
            if i is not None and i > 0 and act[i - 1]:
                opts = dict(opts or {}, so_block=True)
        return orig_step(b, cfg, bar, t, opts)
    DD.step_bot = step
    base_c = {k: v[0] for k, v in L1.LAYERS.items()}
    base_c["S2h"] = 0
    res = {"flags": int(flag.sum()), "flag_hours_active_pct": round(float(act.mean()) * 100, 2),
           "flags_by_window": {}, "runs": {}, "longs_after_flag": {}}
    for w, (a_, b_) in WIN.items():
        i0, i1 = max(40, int(np.searchsorted(T, L1.ms(a_)))), int(np.searchsorted(T, L1.ms(b_)))
        res["flags_by_window"][w] = int(flag[i0:i1].sum())
        for cf, base in CFG.items():
            for v in ("A", "B", "C", "E"):
                c = dict(base_c, base=base, S6="on" if v in ("C", "E") else "off")
                E_, X, XK, aL, aS, kL, kS = L1.gates(c, f, n, K)
                if v in ("B", "E"):
                    aL = aL & ~act
                state["on"] = v in ("B", "E")
                st, eq, ex = L1.sim(D, f, c, sig, i0, i1, (E_, X, XK, aL, aS, kL, kS))
                m = L1.metrics(D, st, eq, ex, i0, i1, 0)
                m["crash"] = crash_dd(T, eq, i0)
                m["start"] = st["start"]
                lg = [x for x in st["closed"] if x["side"] == "L"]
                if v == "A":
                    def aft(x):
                        i = tix.get(int(x["t"]))                # opened at the close of bar i, gated by act[i]
                        return i is not None and bool(act[i])
                    ins = [x for x in lg if aft(x)]
                    outs = [x for x in lg if not aft(x)]
                    res["longs_after_flag"][f"{cf}:{w}"] = {
                        k: {"n": len(xs), "usd": round(sum(x["usd"] for x in xs), 1),
                            "mean_pct": round(float(np.mean([x["pct"] for x in xs])), 2) if xs else None,
                            "liq": sum(1 for x in xs if x["why"] == "ликвидация")} for k, xs in (("after_flag", ins), ("other", outs))}
                res["runs"][f"{cf}:{v}:{w}"] = m
                h = m["hon"]
                print(f"{cf}:{v}:{w} end {h['end']} (start {st['start']:.0f}) dd {h['dd']} liq {h['liq']} blow {h['blow']} trades "
                      f"{m['adv']['trades']} crash {m['crash']} [{time.time() - t0:.0f}s]", flush=True)
    DD.step_bot = orig_step

    def helps(x, y):                                             # x = with BD6, y = without
        ok, strict = True, False
        for w in ("H1", "H2"):
            a, b = res["runs"][f"P:{x}:{w}"]["hon"], res["runs"][f"P:{y}:{w}"]["hon"]
            st0 = res["runs"][f"P:{y}:{w}"]["start"]
            ok &= a["liq"] <= b["liq"] and a["dd"] <= b["dd"] and a["end"] >= b["end"] - 0.01 * st0
            strict |= a["liq"] < b["liq"] or a["dd"] < b["dd"]
        return bool(ok and strict)
    res["verdict"] = {"B_vs_A": helps("B", "A"), "E_vs_C": helps("E", "C")}
    print("VERDICT", res["verdict"], flush=True)
    print("FLAGS", res["flags"], res["flag_hours_active_pct"], res["flags_by_window"], flush=True)
    for k, v in res["longs_after_flag"].items():
        print("LONGS", k, json.dumps(v, ensure_ascii=False), flush=True)
    for k, v in res["runs"].items():
        h = v["hon"]
        print("RUN", k, v["adv"], h["cagr"], f"{h['mpos']}/{h['mtot']}", h["worst_m"], flush=True)
    with open(outp, "w") as fh:
        json.dump(res, fh, ensure_ascii=False, default=str)


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2])
