"""Backlog 362 — «Ситуация сейчас» long on the 24h-high breakout: is a WIDER stop (and a «не в спаде» gate) enough?
Pre-registered 05.12.2026 09:20 Kyiv, before any result. Same data and trigger as backlog 361 (scripts/research361_okx.py, run_S):
two consecutive closed BTC 1h bars close above the high of the 24 bars before them → long BTC, ETH, SOL at the next 1h open;
stop = entry − k × ATR(coin, 1h, 14) with k = (|BTC close − level| + B × ATR_BTC) / ATR_BTC. 361 used B = 0.5 (the live desk).
Exits as in 361: S1 = the stop or 24 h; S2 = the stop or the first BTC 1h close below its EMA20, cap 72 h. Cost 0.1 % of entry.
Window: entries 01.12.2024 → data end; halves split at 01.12.2025; «спад» = BTC 4h EMA20 < EMA50 at the entry.

The 4 pre-registered variants (BTC+ETH+SOL pooled), all with the gate «не в спаде» (no entry while BTC 4h EMA20 < EMA50):
  V1 = B 1.0, S1   V2 = B 1.5, S1   V3 = B 1.0, S2   V4 = B 1.5, S2
Accept a variant only if: mean R after costs > 0 in BOTH halves, n ≥ 50 and t ≥ 2.24 (Bonferroni for 4 variants, one-sided 2.5 %).
Otherwise the verdict is «лонговую ветку в спаде отключить на бумаге» (the backlog item). Reported for context only (not tested):
the same 4 without the gate, and B 0.5 (361 baseline) with the gate. Paper desks only; nothing real changes.
Usage: python scripts/research362_okx.py okx15m.npz --md results.md"""
from __future__ import annotations

import json
import sys

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from research361_okx import H, START, atr_simple, bars, ema_series, regime_fn, stat  # noqa: E402

T_CRIT = 2.24


def run_S(z, down, B, gate, coins=("BTC", "ETH", "SOL")):
    Bc = {c: bars(z, c, 4) for c in coins}
    b = Bc["BTC"]
    tb = b[:, 0]
    e20 = ema_series(b[:, 4], 20)
    res = {"S1": {c: [] for c in coins}, "S2": {c: [] for c in coins}}
    busy = {"S1": 0, "S2": 0}
    for i in range(26, len(b) - 1):
        hi = b[i - 25:i - 1, 2].max()
        if not (b[i - 1, 4] > hi and b[i, 4] > hi):
            continue
        if not (b[i - 1, 0] == b[i, 0] - H and b[i - 25, 0] == b[i, 0] - 25 * H):
            continue
        te = b[i, 0] + H
        if te < START or (gate and down(te)):       # the gate acts live: a skipped entry blocks nothing
            continue
        ab = atr_simple(b, i, 14)
        if ab <= 0:
            continue
        k = (abs(b[i, 4] - hi) + B * ab) / ab
        for v in ("S1", "S2"):
            if te < busy[v]:
                continue
            exits = []
            for c in coins:
                bc = Bc[c]
                jc = np.searchsorted(bc[:, 0], te)
                if jc >= len(bc) or bc[jc, 0] != te:
                    continue
                e = bc[jc, 1]
                a = atr_simple(bc, jc - 1, 14)
                if a <= 0:
                    continue
                stop = e - k * a
                risk = e - stop
                cap = te + (24 if v == "S1" else 72) * H
                ex, tx, j = None, None, jc
                while j < len(bc) and bc[j, 0] < cap:
                    if bc[j, 3] <= stop:
                        ex, tx = stop, bc[j, 0] + H
                        break
                    if v == "S2":
                        jb = np.searchsorted(tb, bc[j, 0])
                        if jb < len(b) and tb[jb] == bc[j, 0] and b[jb, 4] < e20[jb]:
                            ex, tx = bc[j, 4], bc[j, 0] + H
                            break
                    j += 1
                if ex is None:
                    if j >= len(bc):
                        continue
                    ex, tx = bc[j - 1, 4], cap
                R = (ex - e) / risk - 0.001 * e / risk
                res[v][c].append({"t": int(te), "R": float(R), "c": 0.001 * e / risk, "down": down(te), "stop_pct": 100 * risk / e})
                exits.append(tx)
            if exits:
                busy[v] = max(exits)
    return res


def accept(s):
    if s.get("n", 0) < 50 or s.get("t") is None:
        return "мало сделок"
    ok = s["R"] > 0 and (s["H1"] or 0) > 0 and (s["H2"] or 0) > 0 and s["t"] >= T_CRIT
    return "ПРИНЯТ" if ok else "не прошёл"


def main(argv):
    z = np.load(argv[1], allow_pickle=True)
    md = argv[argv.index("--md") + 1] if "--md" in argv else "results.md"
    down = regime_fn(bars(z, "BTC", 16))
    rep = {}
    for B in (0.5, 1.0, 1.5):
        rg, rn = run_S(z, down, B, True), run_S(z, down, B, False)
        for v in ("S1", "S2"):
            rep[f"B{B}_{v}_gate"] = stat(sum(rg[v].values(), []))
            rep[f"B{B}_{v}_nogate"] = stat(sum(rn[v].values(), []))
            for c, tr in rg[v].items():
                rep[f"B{B}_{v}_gate_{c}"] = stat(tr)
    pre = {"V1": "B1.0_S1_gate", "V2": "B1.5_S1_gate", "V3": "B1.0_S2_gate", "V4": "B1.5_S2_gate"}
    rep["verdicts"] = {v: accept(rep[k]) for v, k in pre.items()}
    rep["data_end"] = int(z["times"][-1])
    json.dump(rep, open("research362.json", "w"), ensure_ascii=False, indent=1)
    L = ["# Backlog 362 — wider stop + «не в спаде» gate (OKX 15m, BTC+ETH+SOL)", "",
         "| set | n | R | gross | t | win | H1 (n) | H2 (n) | down (n) | not down (n) | stop med % | ΣR | verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, s in rep.items():
        if not isinstance(s, dict) or "n" not in s:
            continue
        if not s["n"]:
            L.append(f"| {k} | 0 ||||||||||||")
            continue
        tag = next((v for v, kk in pre.items() if kk == k), "")
        L.append(f"| {tag} {k} | {s['n']} | {s['R']} | {s['gross']} | {s['t']} | {s['win']} | {s['H1']} ({s['nH1']}) | {s['H2']} ({s['nH2']}) | "
                 f"{s['down']} ({s['n_down']}) | {s['not_down']} ({s['n_not_down']}) | {s['stop_med']} | {s['sum_R']} | "
                 f"{accept(s) if tag else ''} |")
    L += ["", "verdicts: " + json.dumps(rep["verdicts"], ensure_ascii=False), f"data_end: {rep['data_end']}"]
    open(md, "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv)
