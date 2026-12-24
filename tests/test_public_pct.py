"""24.12 (owner: «отображать не с цифрами результаты на собственном портфеле, а только в процентах… и на споте, и на фьючах»,
«с 01.01.27, чтобы по-честному было»): web/public_real.json is percent-only from a new public start (01.01.2027 00:00 Kyiv), every
$ field the app reads is notional (a $10 000 base), the real dollars go only to the encrypted owner file. Made-up numbers only;
OKX and GitHub are never called."""
import base64
import json
import os
import re
import sqlite3
import tempfile

from cnq.agents import app_home
from cnq.execution import ivan_watch
from cnq.execution import public_real as PR
from test_public_home import T0, _cases

H = 3_600_000
S = PR.PUBLIC_START


def _full(t, eq, pnl, fut, curve, fut_curve, flows=(), closed=(), closed_n=10, fut_realized=40.0):
    """a full (owner) doc in the writer's shape — real dollars"""
    d = {k: None for k in PR.KEYS}
    d.update({"exchange": "OKX", "since": T0, "start_usd": 10276.07, "equity_usd": eq, "pnl_usd": pnl, "pnl_pct": -13.0, "today_usd": 80.4,
              "today_pct": 1.5, "spot": [{"sym": "BTC", "share": 25.0, "usd": round(eq * 0.25, 2), "copy": None, "copy_reason": None, "copy_pct": None}],
              "usdt_pct": 75.0, "usdt_usd": round(eq * 0.75, 2),
              "alloc": {k: (round(eq * 0.1, 2) if k.endswith("_usd") else 10.0) for k in PR.sub.ALLOC_KEYS},
              "futures": [{"inst": "BTC-USDT-SWAP", "side": "short", "entry": 47803.4, "stop": None, "target": None, "upnl_pct": -0.8,
                           "upnl_usd": -1.6, "copy": True, "copy_reason": None, "mark": 48191.6, "lev": 5.0, "opened": t - H, "sig": None}],
              "closed_n": closed_n, "curve": curve, "asof": t, "stale": False, "copiers": 0, "copy_url": None,
              "spot_pnl_usd": None if fut is None else round(pnl - fut, 2), "fut_pnl_usd": fut, "closed": list(closed), "fut_curve": fut_curve,
              "actions": [{"t": t - H, "kind": "spot_buy", "sym": "BTC", "side": None, "usd": 240.0, "px": 48000.0, "sig": None}],
              "flows": {"in_usd": sum(u for _t, u in flows if u > 0), "out_usd": 0.0, "net_usd": sum(u for _t, u in flows), "n": len(flows),
                        "last_t": flows[-1][0] if flows else None, "events": [list(e) for e in flows], "by": {}, "checked_t": t},
              "copy_skips": [], "spot_stops": [], "spot_orders": None, "label_ru": "Реальный счёт CRYPTO NOVA AI · с 21.11.2026",
              "start_label_ru": "стартовый капитал ≈ $10 000", "fut_realized_usd": fut_realized, "stopped_ru": None})
    return PR.clean(d)


def _money_strings(*vals):
    return {f"{v:.2f}".rstrip("0").rstrip(".") for v in vals}


def test_before_the_start_the_public_file_has_no_numbers():
    t = S - 2 * H
    full = _full(t, 5549.27, -1186.5, -355.94, [[T0, 0.0], [t, -1186.5]], [[T0, 0.0], [t, -355.94]])
    st = {}
    assert PR.update_base(full, st, t, S) is None and "pub_base" not in st
    pub = PR.clean_public(PR.public_view(full, None, S))
    assert pub["pending"] is True and pub["pending_ru"] == "Новый публичный отсчёт — с 1 января 2027" == pub["label_ru"]
    for k in ("start_usd", "equity_usd", "pnl_usd", "pnl_pct", "today_usd", "today_pct", "spot_pnl_usd", "fut_pnl_usd", "fut_realized_usd"):
        assert pub[k] is None, k
    assert pub["pct"] == {"total": None, "spot": None, "futures": None, "today": None}
    assert pub["curve"] == [] and pub["fut_curve"] == [] and pub["curve_pct"] == [] and pub["closed"] == [] and pub["actions"] == []
    assert pub["since"] == S and pub["notional_base"] == 10000.0
    # rows keep only their share: on the notional $10 000 (25 % of the account → $2 500), never the real $1 387
    assert pub["spot"][0]["usd"] == 2500.0 and pub["usdt_usd"] == 7500.0
    text = json.dumps(pub)
    for real in _money_strings(5549.27, 1387.32, 4161.95, 1186.5, 355.94, 10276.07, 80.4):
        assert real not in text, real


def test_the_base_is_recorded_once_and_the_result_is_percent_with_a_deposit_left_out():
    t0, t1, tf = S + 7 * 60_000, S + 10 * H, S + 5 * H
    st = {}
    full0 = _full(t0, 5000.0, -1000.0, 50.0, [[T0, 0.0], [t0, -1000.0]], [[T0, 0.0], [t0, 50.0]], closed_n=10, fut_realized=40.0)
    b = PR.update_base(full0, st, t0, S)
    assert b == st["pub_base"] and b["t"] == t0 and b["eq"] == 5000.0 and b["res"] == -1000.0 and b["fut"] == 50.0 and b["closed_n"] == 10
    pub0 = PR.public_view(full0, b, S)
    assert pub0["pending"] is False and pub0["since"] == t0 and pub0["pct"]["total"] == 0.0 and pub0["equity_usd"] == 10000.0
    assert pub0["label_ru"] == "Публичный портфель CRYPTO NOVA AI · с 01.01.2027"
    # 10 h later: a $1 000 deposit at t0 + 5 h (not a result), +$100 earned, of it futures +$30
    closed = [{"inst": "APT-USDT-SWAP", "side": "long", "open_px": 1.0, "close_px": 1.01, "move_pct": 1.0, "pnl_usd": 2.0, "lev": 5.0,
               "opened": t0 - 2 * H, "closed": t0 - H, "partial": False},              # before the base: not public
              {"inst": "OP-USDT-SWAP", "side": "long", "open_px": 1.0, "close_px": 1.01, "move_pct": 1.0, "pnl_usd": 6.1, "lev": 5.0,
               "opened": t0 + H, "closed": t0 + 2 * H, "partial": False}]
    full1 = _full(t1, 6100.0, -900.0, 80.0, [[T0, 0.0], [t0, -1000.0], [t1, -900.0]], [[T0, 0.0], [t0, 50.0], [t1, 80.0]],
                  flows=[(tf, 1000.0)], closed=closed, closed_n=13, fut_realized=60.0)
    assert PR.update_base(full1, st, t1, S)["t"] == t0                               # never moved
    pub = PR.clean_public(PR.public_view(full1, st["pub_base"], S))
    cap = 5000.0 + 1000.0 * (t1 - tf) / (t1 - t0)                                     # Modified Dietz: 5 500
    P, Pf = 100.0 / cap, 30.0 / cap
    assert pub["pct"]["total"] == round(P * 100, 2) == 1.82 and pub["pct"]["futures"] == round(Pf * 100, 2)
    assert abs(pub["pct"]["spot"] - (P - Pf) * 100) <= 0.011 and round(pub["pct"]["spot"] + pub["pct"]["futures"], 2) == pub["pct"]["total"]
    assert pub["equity_usd"] == round(10000 * (1 + P), 2) and pub["pnl_usd"] == round(10000 * P, 2) and pub["start_usd"] == 10000.0
    assert pub["fut_pnl_usd"] == round(10000 * Pf, 2) and pub["spot_pnl_usd"] == round(10000 * (P - Pf), 2)
    assert pub["fut_realized_usd"] == round(10000 * 20.0 / cap, 2)
    assert pub["curve_pct"][0] == [t0, 0.0] and pub["curve_pct"][-1] == [t1, round(P * 100, 2)] and pub["curve"][-1] == [t1, round(10000 * P, 2)]
    assert pub["fut_curve"][-1] == [t1, round(10000 * Pf, 2)]
    assert pub["closed_n"] == 3 and [c["inst"] for c in pub["closed"]] == ["OP-USDT-SWAP"]       # counted from the public start
    assert pub["flows"]["n"] == 1 and pub["flows"]["events"] == [] and pub["flows"]["net_usd"] == 0.0   # the deposit: not a result, no $
    k = pub["equity_usd"] / 6100.0
    assert pub["spot"][0]["usd"] == round(1525.0 * k, 2) and pub["closed"][0]["pnl_usd"] == round(6.1 * k, 2)
    text = json.dumps(pub)
    for real in _money_strings(6100.0, 5000.0, 1525.0, 4575.0, 900.0, 1000.0, 6.1, 240.0, 10276.07):
        assert not re.search(r"(?<![\d.])" + re.escape(real) + r"(?![\d])", text), real
    assert "≈ $" not in text and pub["start_label_ru"] is None


def test_publish_sends_the_percent_file_and_the_real_dollars_only_encrypted():
    t0 = S + 60_000
    full = _full(t0, 5549.27, -1186.5, -355.94, [[T0, 0.0], [t0, -1186.5]], [[T0, 0.0], [t0, -355.94]])
    st = {}
    PR.update_base(full, st, t0, S)
    puts = {}

    def http(method, url, headers, data):
        if method == "GET":
            return 404, None
        puts[url.rsplit("/contents/", 1)[1]] = json.loads(base64.b64decode(json.loads(data)["content"]))
        return 201, {}
    env = {"MYSPOT_PASS": "a long owner pass phrase"}
    assert PR.publish(full, "tok", "o/r", http=http, base=st["pub_base"], env=env, start=S)
    pub, blob = puts["web/public_real.json"], puts["web/public_real.owner.enc.json"]
    assert pub["notional_base"] == 10000.0 and pub["equity_usd"] == 10000.0 and "5549.27" not in json.dumps(pub)
    assert set(blob) <= ivan_watch.BLOB_KEYS and "5549" not in json.dumps(blob)
    own = ivan_watch.decrypt(blob, env["MYSPOT_PASS"])
    assert own["equity_usd"] == 5549.27 and own["pnl_usd"] == -1186.5 and own["pub_base"]["eq"] == 5549.27
    # the owner's tools read the real dollars back (load_full), the public readers get the percent file
    d = tempfile.mkdtemp()
    json.dump(pub, open(os.path.join(d, "public_real.json"), "w"))
    json.dump(blob, open(os.path.join(d, "public_real.owner.enc.json"), "w"))
    no_state = {"OKX_PUBLIC_STATE": os.path.join(d, "none.json")}
    assert PR.load_full(d, {**env, **no_state})["equity_usd"] == 5549.27
    assert PR.load_full(d, no_state)["notional_base"] == 10000.0                      # no passphrase → the public file
    puts.clear()
    assert PR.publish(full, "tok", "o/r", http=http, base=st["pub_base"], env={}, start=S)
    assert list(puts) == ["web/public_real.json"]                                    # no passphrase → no owner file, never plain


def _app_dir(pub):
    d = tempfile.mkdtemp()
    c = _cases()[0]
    for name, obj in (("paper.json", {**c["paper"], "profile_list": [{"key": "bal", "risk": 0.01, "max_open": 4}]}),
                      ("portfolio.json", {"portfolios": {"ideas": c["ideas"]}}), ("public_real.json", pub)):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            json.dump(obj, f)
    return d


def test_app_home_and_the_voice_report_speak_in_percent_only():
    t0, t1 = S + 60_000, S + 30 * H
    full0 = _full(t0, 5000.0, -1000.0, 50.0, [[T0, 0.0], [t0, -1000.0]], [[T0, 0.0], [t0, 50.0]])
    st = {}
    b = PR.update_base(full0, st, t0, S)
    full1 = _full(t1, 5110.0, -890.0, 80.0, [[T0, 0.0], [t0, -1000.0], [t1 - H, -900.0], [t1, -890.0]],
                  [[T0, 0.0], [t0, 50.0], [t1 - H, 75.0], [t1, 80.0]])
    pub = PR.public_view(full1, b, S)
    doc = app_home.run(sqlite3.connect(":memory:"), _app_dir(pub), now=t1 + 60_000)
    pp = doc["public_portfolio"]
    assert pp["pct"] == pub["pct"] and pp["pct"]["total"] == 2.2 and pp["notional_base"] == 10000.0
    assert pp["spot"]["pct"] == pub["pct"]["spot"] and pp["futures"]["pct"] == pub["pct"]["futures"]    # contributions: they add up
    assert re.findall(r"\$\s?[\d\u00a0 ]+\d", pp["note"]) == ["$10\u00a0000"] and "условные" in pp["note"] and "процент" in pp["note"] and pp["flows_note"] is None and pp["moved"] is None
    assert "$" not in pp["spot"]["base_note"] and doc["public_pending"] is None
    text = doc["report"]["text"]
    acct = text.split("Биткоин")[0]                                 # the account's sentences (a coin price may be in $ — it is not the account)
    assert "Публичный портфель CRYPTO\u00a0NOVA\u00a0AI с 1 января: плюс 2,2 процента" in acct and "доллар" not in acct and "$" not in text
    assert "у каждой стоп на бирже" not in text and "общий стоп" in text
    for real in ("5\u00a0110", "5110", "890", "1\u00a0000"):
        assert real not in acct, real
    # before the start: no numbers, the pending line
    pend = PR.public_view(full0, None, S)
    doc = app_home.run(sqlite3.connect(":memory:"), _app_dir({**pend, "asof": S - H}), now=S - H)
    assert doc["public_portfolio"] is None and doc["public_pending"]["label"] == "Новый публичный отсчёт — с 1 января 2027"
    assert "Новый публичный отсчёт" in doc["report"]["text"] and "доллар" not in doc["report"]["text"].split("Биткоин")[0]
    assert "real" not in (doc.get("public") or {})
