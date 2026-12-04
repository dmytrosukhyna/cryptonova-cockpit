"""Backlog 355 runner for research-analyze (okx15m.npz from research-data). The rules, windows and verdict are the
pre-registered ones in scripts/research/reclaim355.py — unchanged; only the data source differs: OKX USDT perpetuals 15m
(fetch_history.py) instead of the Binance lab archive, because the lab workflow route was not available to the session.
Usage: python scripts/reclaim355_okx.py okx15m.npz --md results.md"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "research"))
import reclaim355 as R  # noqa: E402


def convert(src: str, dst: str) -> None:
    z = np.load(src, allow_pickle=True)
    syms = [str(s) for s in z["syms"]]
    keep = [syms.index(c) for c in R.COINS]
    P = np.stack([np.stack([z[k][i] for k in ("open", "high", "low", "close", "volume_quote")]) for i in keep])
    np.savez(dst, T=z["times"].astype(np.int64), coins=np.array(list(R.COINS)), P=P.astype(np.float64))


def main(argv):
    src = argv[1]
    md = argv[argv.index("--md") + 1] if "--md" in argv else "results.md"
    convert(src, "lab355.npz")
    R.main("lab355.npz", "reclaim355.json")
    rep = json.load(open("reclaim355.json"))
    lines = ["# Backlog 355 — downtrend BTC reclaim long: BTC vs ETH/SOL (OKX 15m)", "", f"verdict: **{rep['verdict']}**", "",
             "| set | n | BTC R | ETH R | SOL R | (ETH+SOL)/2 − BTC | t | ETH−BTC | SOL−BTC | win BTC/ETH/SOL |", "|---|---|---|---|---|---|---|---|---|---|"]
    for k in ("main_down_24h", "main_H1", "main_H2", "check_not_down_24h", "check_down_48h"):
        s = rep[k]
        if not s.get("n"):
            lines.append(f"| {k} | 0 |||||||||")
            continue
        lines.append(f"| {k} | {s['n']} | {s['BTC_R']} | {s['ETH_R']} | {s['SOL_R']} | {s['diff_R']} | {s['t']} | {s['ETH_minus_BTC']} | "
                     f"{s['SOL_minus_BTC']} | {s['win_BTC']}/{s['win_ETH']}/{s['win_SOL']} |")
    lines += ["", f"median stop %: {rep['median_stop_pct']}", f"data_end: {rep['data_end']}"]
    open(md, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(sys.argv)
