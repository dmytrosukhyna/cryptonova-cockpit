"""04.12: «новостной импульс» — the PAPER short after exhaustion (stocks excluded, one event per coin per 14 days, inbox on entry / exit)."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
H = 3_600_000
NOW = 1_796_400_000_000 // (4 * H) * (4 * H)


def tick(c, last, op, vol=1e6):
    return {"instId": f"{c}-USDT-SWAP", "last": str(last), "open24h": str(op), "volCcy24h": str(vol)}


def test_event_exclusions_and_cooldown():
    from cnq.agents import pump_desk as PD
    st, box = {}, []
    tk = [tick("BTC", 50000, 50500), tick("STRK", 0.13, 0.10), tick("NVDA", 260, 200), tick("ETH", 1600, 1590)]
    out = PD.step(st, NOW, tk, lambda c: [], box.append)
    assert out["events"] == ["STRK"] and any("STRK +30%" in x for x in box)                    # NVDA (a stock) never
    out = PD.step(st, NOW + 5 * 24 * H, tk, lambda c: [], box.append)
    assert out["events"] == []                                                                  # ≤ 1 event per coin per 14 days
    tk_up = [tick("BTC", 52000, 50000), tick("SOL", 90, 70)]                                    # BTC +4 % → not a «narrative» pump
    assert PD.step({}, NOW, tk_up, lambda c: [], box.append)["events"] == []


def test_exhaustion_short_and_its_exit_on_paper():
    from cnq.agents import pump_desk as PD
    t_ev = NOW - 12 * H
    rows = [(t_ev - (40 - i) * H, 0.13, 0.131, 0.129, 0.13) for i in range(40)]
    for j in range(8):                                     # two full 4h bars after the event: the second closes below the first's low
        t = t_ev + j * H
        lo, cl = (0.128, 0.129) if j < 4 else (0.12, 0.121)
        rows.append((t, 0.13, 0.132, lo, cl))
    st = {"events": {"STRK": t_ev}}
    box = []
    tk = [tick("BTC", 50000, 50500), tick("STRK", 0.121, 0.13)]
    out = PD.step(st, NOW, tk, lambda c: rows, box.append)
    assert len(out["opened"]) == 1 and out["opened"][0]["stop"] > 0.132 and "шорт STRK" in box[-1] and "Только бумага" in box[-1]
    n = len(st["open"])
    PD.step(st, NOW + H, tk, lambda c: rows, box.append)
    assert len(st["open"]) == n                                                                  # one short per event
    out = PD.step(st, NOW + 73 * H, [tick("BTC", 50000, 50500), tick("STRK", 0.11, 0.12)], lambda c: rows, box.append)
    assert out["closed"] and out["closed"][0]["why"] == "3 дня" and out["closed"][0]["R"] > 0 and "закрыт" in box[-1]


def test_api_tick_writes_the_inbox_queue(tmp_path):
    import json
    from cnq.api import velocity as V
    vw = V.Velocity(str(tmp_path / "velocity"))
    vw.tick_pump(now=NOW, tickers=[tick("BTC", 50000, 50500), tick("STRK", 0.13, 0.10)], candles=lambda c: [])
    q = [json.loads(x) for x in open(tmp_path / "inbox_queue.jsonl", encoding="utf-8")]
    assert q and q[0]["source"] == "новостной импульс"
