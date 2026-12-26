"""02.12 (owner 16:59, real money, explicit): the real DCA pilot on OKX — $250, 5 bots × $50, isolated ×5 — on a FAKE OKX only."""
import json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import okx_fake as F  # noqa: E402

M15 = 900_000


class RestingFake(F.FakeOkx):
    """limit orders rest on the book (pending) instead of filling at once; IOC / market fill as in the fake"""
    def __call__(self, method, url, headers, body):
        import urllib.parse
        path = urllib.parse.urlsplit(url).path
        b = json.loads(body) if body else {}
        if path == "/api/v5/trade/order" and method == "POST" and b.get("ordType") == "limit":
            self.orders.append(b)
            oid = f"o{len(self.orders)}"
            self.pend.append({"ordId": oid, "clOrdId": b.get("clOrdId"), "instId": b["instId"], "px": b["px"], "sz": b["sz"],
                              "side": b["side"], "reduceOnly": str(b.get("reduceOnly", False)).lower()})
            b["_filled"] = 0.0
            return {"code": "0", "msg": "", "data": [{"ordId": oid, "clOrdId": b.get("clOrdId"), "sCode": "0", "sMsg": ""}]}
        if path == "/api/v5/trade/cancel-order":
            self.pend = [o for o in self.pend if o["ordId"] != b.get("ordId")]
        return super().__call__(method, url, headers, body)


def _setup(armed=True, whale=None, **kw):
    tmp = tempfile.mkdtemp()
    e = F.env(tmp, OKX_DCA_STATE=os.path.join(tmp, "dca.json"), CNQ_DATA_DIR=tmp)
    ov = {"dca_real_1202": {"armed": armed, "date": "2026-12-02", "reason": "владелец 02.12 16:59", "budget": 250}}
    json.dump(ov, open(e["CNQ_OWNER_OVERRIDES"], "w"))
    if whale:
        json.dump({"trades": {"W1": {"inst": whale, "side": "LONG"}}}, open(e["OKX_FUT_STATE"], "w"))
    fk = RestingFake(**kw)
    from cnq.execution import okx_autopilot as ap
    cl = ap.Okx("k", "s", "p", demo=True, opener=fk, sleep=F.nosleep)
    return e, ov, fk, cl, tmp


def _rows(now, drop=None, coin_px=200.0):
    bar_t = now // M15 * M15 - M15
    rows = [[bar_t - (59 - i) * M15, coin_px, coin_px * 1.001, coin_px * 0.999, coin_px, 1000.0] for i in range(60)]
    if drop:
        rows[-1][3] = rows[-1][4] = coin_px * (1 - drop)
    return rows


def test_ladder_fits_okx_minimums_and_stays_within_50_dollars():
    from cnq.execution import okx_dca as D
    btc = {"ctVal": "0.01", "lotSz": "0.01", "minSz": "0.01", "tickSz": "0.1"}
    k, L = D.fit(btc, 60000.0)
    usd = D.ladder_usd(btc, L)
    assert k == 5 and sum(usd) <= 50.0 + 1e-9 and all(s >= 0.01 for _, s in L)
    coarse = {"ctVal": "100", "lotSz": "1", "minSz": "1", "tickSz": "0.0001"}            # 100 coins of $0.5 a contract
    f = D.fit(coarse, 0.5)
    assert f is None or f[0] < 5                                                         # K is lowered (or the coin unusable)


def test_log_mode_places_nothing_and_reports_the_plan():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=False)
    now = F.NOW
    r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l.jsonl"),
               candles_fn=lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0)))
    assert r["mode"] == "log" and r["opened"] and r["opened"][0]["dry"] and not [o for o in fk.orders]
    st = json.load(open(os.path.join(tmp, "dca_real.json")))
    assert st["mode"] == "log" and st["fit"]["SOL"]["k"] == 5 and sum(st["fit"]["SOL"]["ladder_usd"]) <= 50.0


def test_armed_opens_ladder_tp_then_so_fill_replaces_tp_and_liquidation_alerts():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True)
    now = F.NOW
    lp = os.path.join(tmp, "l.jsonl")
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=lp, candles_fn=cf)
    assert [o["inst"] for o in r["opened"]] == ["SOL-USDT-SWAP"]
    ent = [o for o in fk.orders if o["ordType"] == "ioc"][0]
    assert ent["tdMode"] == "isolated" and ent["side"] == "buy" and any(x["lever"] == "5" for x in fk.levers)
    sos = [o for o in fk.orders if o["ordType"] == "limit" and not o.get("reduceOnly")]
    tps = [o for o in fk.orders if o["ordType"] == "limit" and o.get("reduceOnly")]
    assert len(sos) == 5 and len(tps) == 1 and all(float(o["px"]) < 200.5 for o in sos)
    st = D.load_state(e)
    b = st["bots"]["SOL-USDT-SWAP"]
    margin = sum(float(s) * 1 * p / 5 for p, s in b["ladder"])
    assert margin <= 50.5
    # a safety order fills: the position grows → the take profit is re-placed for the whole size
    fk.pos["SOL-USDT-SWAP"] += float(b["ladder"][1][1])
    r = D.step(e, cl=cl, now=now + 60_000, ov=ov, sleep=F.nosleep, log_path=lp, candles_fn=cf)
    assert r["fills"] and len([o for o in fk.orders if o["ordType"] == "limit" and o.get("reduceOnly")]) == 2
    # liquidation: the position is gone, OKX's history says type 3
    fk.pos.pop("SOL-USDT-SWAP")
    fk.hist = [{"instId": "SOL-USDT-SWAP", "type": "3", "realizedPnl": "-30.1", "uTime": str(now + 100_000), "cTime": str(now)}]
    r = D.step(e, cl=cl, now=now + 120_000, ov=ov, sleep=F.nosleep, log_path=lp, candles_fn=lambda i: [])
    st = D.load_state(e)
    assert r["closed"][0]["why"] == "ликвидация" and st["realized"] == -30.1 and "ликвидация" in st["alerts"][-1]["text"]
    assert not [o for o in fk.pend if o["instId"] == "SOL-USDT-SWAP"]                     # its orders cancelled
    assert any('"dca_liquidation"' in ln for ln in open(lp))


def test_sleeve_kill_closes_everything_and_disarms():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True)
    now = F.NOW
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    st = D.load_state(e)
    st["realized"] = -251.0
    D.save_state(st, e)
    r = D.step(e, cl=cl, now=now + 60_000, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    st = D.load_state(e)
    assert r["mode"] == "killed" and st["killed"] and not st["bots"] and "SOL-USDT-SWAP" not in fk.pos
    assert not D.armed(ov, st)
    n = len(fk.orders)
    D.step(e, cl=cl, now=now + 16 * M15, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"),
           candles_fn=lambda i: _rows(now + 16 * M15, 0.06, F.PX.get(i.split("-")[0], 1.0)))
    assert len(fk.orders) == n                                                            # never re-opens after the kill


def test_whale_coin_skipped_and_whale_first_yield_and_budget_carve():
    from cnq.execution import okx_dca as D, okx_futures as FU
    e, ov, fk, cl, tmp = _setup(armed=True, whale="SOL-USDT-SWAP")
    now = F.NOW
    cf = lambda i: _rows(now, 0.06 if i.split("-")[0] in ("SOL", "ETH") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    assert [o["inst"] for o in r["opened"]] == ["ETH-USDT-SWAP"]                         # SOL is the whale's
    ctx = FU.Ctx(cl, cl.config(), e)
    assert D.yield_inst(ctx, "ETH-USDT-SWAP", now + 1000, F.nosleep, e, os.path.join(tmp, "l"))
    assert "ETH-USDT-SWAP" not in fk.pos and not D.load_state(e)["bots"]
    st = D.load_state(e)
    st["realized"], st["upl"] = -40.0, -10.0
    D.save_state(st, e)
    assert D.carve(e, ov) == 200.0
    b = FU.dca_carve({"usd": 564.0}, e)
    assert b["usd"] == 364.0 and b["dca_usd"] == 200.0
    assert D.carve(e, {}) == 0.0                                                          # no key → no carve
    e2, ov2, _, _, _ = _setup(armed=False)
    assert D.carve(e2, ov2) == 0.0                                                        # log mode, never traded → no carve


def test_no_key_does_nothing_and_never_reads_the_desk_allow_list():
    from cnq.execution import okx_dca as D
    import inspect
    r = D.step({}, cl=object(), now=F.NOW, ov={})
    assert r["why"] and r["mode"] is None
    assert "OKX_FUT_ALLOW_DESKS" not in inspect.getsource(D).split('"""', 2)[2]


def test_lead_account_zero_followers_allows_lead_coins_soft_tp_closes_through_subpositions():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True, role="1", lead_insts=["SOL-USDT-SWAP", "ETH-USDT-SWAP"])
    now = F.NOW
    lp = os.path.join(tmp, "l")
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=lp, candles_fn=cf)
    st = D.load_state(e)
    assert st["followers"] == 0 and [o["inst"] for o in r["opened"]] == ["SOL-USDT-SWAP"]
    b = st["bots"]["SOL-USDT-SWAP"]
    assert b["soft"] and not [o for o in fk.orders if o.get("reduceOnly")]                # no TP order: watched instead
    F.PX["SOL"] = b["tp"] * 1.001
    try:
        fk.hist = [{"instId": "SOL-USDT-SWAP", "type": "2", "realizedPnl": "0.4", "uTime": str(now + 70_000), "cTime": str(now)}]
        r = D.step(e, cl=cl, now=now + 60_000, ov=ov, sleep=F.nosleep, log_path=lp, candles_fn=lambda i: [])
    finally:
        F.PX["SOL"] = 200.0
    assert r["closed"][0]["why"] == "тейк" and any(c[0] == "close" for c in fk.lead_calls) and not D.load_state(e)["bots"]


def test_followers_appear_pause_new_bots_and_alert_until_the_owner_resumes():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True, role="1", lead_insts=["SOL-USDT-SWAP"])
    now = F.NOW
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    orig = D.followers
    D.followers = lambda ctx: 3
    try:
        r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
        st = D.load_state(e)
        assert st["fol_pause"]["n"] == 3 and "подписчики" in st["alerts"][-1]["text"]
        assert "SOL-USDT-SWAP" not in [o["inst"] for o in r["opened"]]
        D.followers = lambda ctx: None                                                    # unknown → still no lead coins
        st["fol_t"] = 0
        D.save_state(st, e)
        D.step(e, cl=cl, now=now + 3_700_000, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
        assert D.load_state(e)["fol_pause"]                                               # stays until the owner says so
    finally:
        D.followers = orig


# ── 02.12 20:29 (owner): a whale copy on a coin a DCA bot holds ─────────────────────────────────────────────────────────────
class UplFake(RestingFake):
    upl = {}

    def __call__(self, method, url, headers, body):
        import urllib.parse
        r = super().__call__(method, url, headers, body)
        if urllib.parse.urlsplit(url).path == "/api/v5/account/positions":
            for p in r["data"]:
                p["upl"] = str(self.upl.get(p["instId"], 0.0))
        return r


def _whale_case(upl):
    from cnq.execution import okx_dca as D, okx_autopilot as ap
    e, ov, _, _, tmp = _setup(armed=True)
    fk = UplFake(balances={"USDT": 100000.0})
    fk.upl = {"SOL-USDT-SWAP": upl}
    fk.pos["SOL-USDT-SWAP"] = 0.5                                                          # the DCA bot's long, 0.5 SOL contracts
    D.save_state({"bots": {"SOL-USDT-SWAP": {"inst": "SOL-USDT-SWAP", "side": "L", "opened": F.NOW - 3_600_000, "entry": 200.0, "sz": 0.5,
                                             "filled": 1, "ladder": [[200.0, 0.5]], "so_ids": []}}, "realized": 0.0}, e)
    t = F.trade("W1", "SOL", entry=200.0, stop=190.0, tp=230.0, risk=50.0)
    t.update({"copy_lev": 5, "whale_entry": 200.0})
    cl = ap.connect(e, fk, {}, F.nosleep)
    return e, fk, t, cl, tmp


def test_dca_in_profit_gives_way_and_the_copy_opens():
    from cnq.execution import okx_dca as D, okx_futures as FU
    e, fk, t, cl, tmp = _whale_case(upl=5.0)
    r = FU.step(e, desks=F.desks(t), now=F.NOW, sleep=F.nosleep, cl=cl, log_path=os.path.join(tmp, "f"))
    assert r["opened"] == 1 and not D.load_state(e)["bots"]
    ev = [json.loads(x) for x in open(os.path.join(tmp, "f"))]
    assert any(x["ev"] == "dca_closed_for_copy" and x["upl"] == 5.0 for x in ev)
    assert D.load_state(e)["events"][-1]["ev"] == "dca_closed_for_copy"


def test_dca_at_a_loss_keeps_running_and_the_copy_is_deferred_never_netted():
    from cnq.execution import okx_dca as D, okx_futures as FU
    e, fk, t, cl, tmp = _whale_case(upl=-3.0)
    n = len(fk.orders)
    r = FU.step(e, desks=F.desks(t), now=F.NOW, sleep=F.nosleep, cl=cl, log_path=os.path.join(tmp, "f"))
    assert r["opened"] == 0 and any(x["why"] == FU.DCA_DEFER for x in r["skipped"]) and len(fk.orders) == n
    assert "SOL-USDT-SWAP" in D.load_state(e)["bots"] and fk.pos["SOL-USDT-SWAP"] == 0.5
    assert "bal:W1" in FU.load_state(e)["dca_deferred"] and D.load_state(e)["events"][-1]["ev"] == "dca_deferred"


def test_deferred_copy_enters_after_the_bot_closes_while_in_the_window():
    from cnq.execution import okx_dca as D, okx_futures as FU
    e, fk, t, cl, tmp = _whale_case(upl=-3.0)
    FU.step(e, desks=F.desks(t), now=F.NOW, sleep=F.nosleep, cl=cl, log_path=os.path.join(tmp, "f"))
    fk.pos.pop("SOL-USDT-SWAP")                                                            # the bot reached its take profit
    D.save_state({**D.load_state(e), "bots": {}}, e)
    r = FU.step(e, desks=F.desks(t), now=F.NOW + 60_000, sleep=F.nosleep, cl=cl, log_path=os.path.join(tmp, "f"))
    assert r["opened"] == 1 and "bal:W1" not in FU.load_state(e)["dca_deferred"]
    assert D.load_state(e)["events"][-1]["ev"] == "dca_deferred_entered"


def test_deferred_copy_is_dropped_when_the_window_is_gone():
    from cnq.execution import okx_dca as D, okx_futures as FU
    e, fk, t, cl, tmp = _whale_case(upl=-3.0)
    FU.step(e, desks=F.desks(t), now=F.NOW, sleep=F.nosleep, cl=cl, log_path=os.path.join(tmp, "f"))
    fk.pos.pop("SOL-USDT-SWAP")
    D.save_state({**D.load_state(e), "bots": {}}, e)
    F.PX["SOL"] = 210.0                                                                    # +5 % past the whale's entry
    try:
        r = FU.step(e, desks=F.desks(t), now=F.NOW + 60_000, sleep=F.nosleep, cl=cl, log_path=os.path.join(tmp, "f"))
    finally:
        F.PX["SOL"] = 200.0
    st = FU.load_state(e)
    assert r["opened"] == 0 and st["skip"]["bal:W1"].startswith(FU.DCA_DROP) and "bal:W1" not in st["dca_deferred"]
    assert D.load_state(e)["events"][-1]["ev"] == "dca_deferred_dropped"


def test_restart_mid_ladder_rebuilds_once_without_duplicates():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True)
    now = F.NOW
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    st = D.load_state(e)
    st["bots"]["SOL-USDT-SWAP"]["ladder_ok"] = False                                       # as if the process died mid-ladder
    D.save_state(st, e)
    D.step(e, cl=cl, now=now + 60_000, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=lambda i: [])
    sol = [o for o in fk.pend if o["instId"] == "SOL-USDT-SWAP"]
    assert len([o for o in sol if o["reduceOnly"] == "false"]) == 5 and D.load_state(e)["bots"]["SOL-USDT-SWAP"]["ladder_ok"]
    D.step(e, cl=cl, now=now + 120_000, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=lambda i: [])
    assert len([o for o in fk.pend if o["instId"] == "SOL-USDT-SWAP" and o["reduceOnly"] == "false"]) == 5


def test_whale_reserve_and_sleeve_line_block_new_bots():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True, balances={"USDT": 300.0})
    json.dump({"budget": {"usd": 564.0, "how": "own", "t": F.NOW}, "trades": {}}, open(e["OKX_FUT_STATE"], "w"))
    now = F.NOW
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    st = D.load_state(e)
    assert not r["opened"] and st["skips"]["SOL"].startswith("резерв копий")               # $300 free < $314 reserve + ladder
    e2, ov2, fk2, cl2, tmp2 = _setup(armed=True)
    cs = ("BTC", "ETH", "XRP", "LINK")
    for c in cs:
        fk2.pos[f"{c}-USDT-SWAP"] = 1.0
    st2 = {"bots": {f"{c}-USDT-SWAP": {"inst": f"{c}-USDT-SWAP", "side": "L", "ladder_usd_total": 50.0, "sz": 1.0, "entry": F.PX[c],
                                       "ladder": [[F.PX[c], 1.0]], "ladder_ok": True} for c in cs}, "realized": -60.0}
    D.save_state(st2, e2)
    D.step(e2, cl=cl2, now=now, ov=ov2, sleep=F.nosleep, log_path=os.path.join(tmp2, "l"), candles_fn=cf)
    assert D.load_state(e2)["skips"]["SOL"].startswith("лимит рукава")                     # 4 × $50 + $50 > $190 left


def test_reserve_free_only_while_copies_paused_and_key_says_so():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True)
    json.dump({"budget": {"usd": 564.0, "how": "own", "t": F.NOW}, "trades": {}}, open(e["OKX_FUT_STATE"], "w"))
    ov = dict(ov)
    k = dict(ov[D.KEY])
    assert D.whale_reserve(None, e, {}, ov) > 0                                             # no flag → the reserve stays
    k["reserve_free_when_copies_paused"] = True
    ov[D.KEY] = k
    assert D.whale_reserve(None, e, {}, ov) > 0                                             # flag, copies not paused → stays
    ov["fut_pause_1203"] = {"on": True}
    assert D.whale_reserve(None, e, {}, ov) == 0.0                                          # flag + pause → 0
    ov["fut_pause_1203"] = {"on": False}
    assert D.whale_reserve(None, e, {}, ov) > 0


def test_dca_losses_never_reach_the_whale_day_stop():
    from cnq.execution import okx_dca as D, okx_futures as FU
    e, ov, fk, cl, tmp = _setup(armed=True)
    D.save_state({"bots": {"SOL-USDT-SWAP": {"inst": "SOL-USDT-SWAP", "side": "L", "opened": F.NOW - 1000}},
                  "closed": [{"inst": "ETH-USDT-SWAP", "opened": F.NOW - 50_000, "closed": F.NOW - 10_000}]}, e)
    fk.pos["SOL-USDT-SWAP"] = 1.0
    fk.hist = [{"instId": "ETH-USDT-SWAP", "realizedPnl": "-40", "uTime": str(F.NOW - 10_000), "cTime": str(F.NOW - 50_000)}]
    ctx = FU.Ctx(cl, cl.config(), e)
    assert FU.day_pnl(ctx, F.NOW) == 0.0 and FU.week_pnl(ctx, F.NOW) == 0.0


def test_fixed_working_size_sweeps_profit_never_refills_and_alerts():
    from cnq.execution import okx_dca as D
    st = {"realized": 300.0}
    assert D.ledger(st, 250.0) == {"cash": 250.0, "swept": 300.0}
    st["realized"] = 200.0                                                                 # a $100 loss after the sweep
    assert D.ledger(st, 250.0) == {"cash": 150.0, "swept": 300.0}                          # not refilled from the swept total
    assert D.working({}) == 250.0 and D.working({"dca_real_1202": {"working_usd": 500}}) == 500.0
    assert D.working({"dca_real_1202": {"working_usd": 5000}}) == 250.0                    # not a step → the base size
    e, ov, fk, cl, tmp = _setup(armed=True)
    D.save_state({"bots": {}, "realized": 520.0}, e)
    D.step(e, cl=cl, now=F.NOW, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=lambda i: [])
    s = D.load_state(e)
    assert s["swept"] == 520.0 and s["cash"] == 250.0 and s["swept_alerts"] == [250.0, 500.0]
    assert "вернул свой бюджет" in s["alerts"][0]["text"] and D.carve(e, ov) == 250.0
    doc = json.load(open(os.path.join(tmp, "dca_real.json")))
    assert doc["returned_ru"] == "бюджет возвращён: 208%" and doc["line"]["working"] == 250.0


def test_close_without_history_is_pending_then_resolved_and_regime_side_gate():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True)
    now = F.NOW
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    fk.pos.pop("SOL-USDT-SWAP")                                                            # closed, OKX history not there yet
    D.step(e, cl=cl, now=now + 60_000, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=lambda i: [])
    st = D.load_state(e)
    assert st["closed"][-1]["pending"] and st["line"]["trades"] == 0
    fk.hist = [{"instId": "SOL-USDT-SWAP", "type": "2", "realizedPnl": "0.31", "uTime": str(now + 70_000), "cTime": str(now)}]
    D.step(e, cl=cl, now=now + 120_000, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=lambda i: [])
    st = D.load_state(e)
    assert not st["closed"][-1]["pending"] and st["realized"] == 0.31 and st["line"]["win_pct"] == 100.0
    # S6: with the owner's key «regime_side» and BTC in a 4h downtrend, a long signal opens nothing
    e2, ov2, fk2, cl2, tmp2 = _setup(armed=True)
    ov2["dca_real_1202"]["regime_side"] = True
    orig = D.btc_regime
    D.btc_regime = lambda ctx: -1
    try:
        r = D.step(e2, cl=cl2, now=now, ov=ov2, sleep=F.nosleep, log_path=os.path.join(tmp2, "l"), candles_fn=cf)
    finally:
        D.btc_regime = orig
    assert not r["opened"] and D.load_state(e2)["skips"]["SOL"].startswith("режим BTC 4ч вниз")


def _key_1206(ov):
    ov["dca_real_1202"].update({"budget": 100, "working_usd": 100, "bots": 2, "kill_loss": 50, "kill_equity": 50, "long_only": True,
                                "range_floor": 40700, "sleeve_start": "2026-12-06T10:40:00+02:00"})


def test_1206_sleeve_100_two_bots_kill_50_and_a_fresh_ledger():
    """06.12 10:40 (owner «Да»): $100, 2 bots × $50, kill at a $50 loss or $50 equity; the old pilot's P/L does not count"""
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True)
    _key_1206(ov)
    assert D.working(ov) == 100 and D.n_bots(ov) == 2 and D.kill_levels(ov) == (50.0, 50.0)
    st = {"realized": -14.7, "swept": 3.0, "killed": {"t": 1}}
    D.save_state(st, e)
    now = F.NOW
    st0 = D.load_state(e)
    st0["range"] = {"t": now, "bar": now, "close": 42_000.0}
    D.save_state(st0, e)
    cf = lambda i: _rows(now, 0.06, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731 — every coin signals a long
    r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    st = D.load_state(e)
    assert r["mode"] == "real" and not st.get("killed") and st["sleeve_base"] == {"realized": -14.7, "swept": 3.0}
    assert st["cash"] == 100.0 and len(r["opened"]) <= 2
    for b in st["bots"].values():
        assert b["ladder_usd_total"] <= 50.5
    st["realized"] = -14.7 - 50.0                                          # a $50 loss inside the new sleeve
    D.save_state(st, e)
    r = D.step(e, cl=cl, now=now + 60_000, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    st = D.load_state(e)
    assert r["mode"] == "killed" and st["killed"] and "убыток ≥ 50$" in st["alerts"][-1]["text"]


def test_1206_range_guard_blocks_new_bots_and_safety_orders_below_40700():
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True)
    _key_1206(ov)
    now = F.NOW
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    st = D.load_state(e)
    st["range"] = {"t": now, "bar": now, "close": 42_000.0}
    D.save_state(st, e)
    r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    assert [o["inst"] for o in r["opened"]] == ["SOL-USDT-SWAP"]
    assert D.load_state(e)["bots"]["SOL-USDT-SWAP"]["so_ids"]
    # BTC's last closed 4h candle at 40 500: resting safety orders cancelled, the take profit stays, no new bot
    st = D.load_state(e)
    st["range"] = {"t": now + 60_000, "bar": now, "close": 40_500.0}
    D.save_state(st, e)
    cf2 = lambda i: _rows(now + 16 * M15, 0.06, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    r = D.step(e, cl=cl, now=now + 16 * M15, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf2)
    st = D.load_state(e)
    b = st["bots"]["SOL-USDT-SWAP"]
    assert not r["opened"] and not b["so_ids"] and b.get("tp_id")
    assert any("ниже коридора 40 700" in a["text"] for a in st["alerts"])
    assert all(o["reduceOnly"] == "true" for o in fk.pend if o["instId"] == "SOL-USDT-SWAP")
    # back above: the alert says so and the ladder is rebuilt
    st["range"] = {"t": now + 32 * M15, "bar": now, "close": 41_000.0}
    D.save_state(st, e)
    D.step(e, cl=cl, now=now + 32 * M15, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=lambda i: [])
    D.step(e, cl=cl, now=now + 32 * M15 + 60_000, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=lambda i: [])   # rebuilt next pass
    st = D.load_state(e)
    assert any("снова закрыл 4ч свечу выше 40 700" in a["text"] for a in st["alerts"]) and st["bots"]["SOL-USDT-SWAP"]["so_ids"]


def test_rules_key_switches_new_bots_to_d3_and_open_bots_keep_their_own():
    """07.12 (prepared, not armed): «rules»: "d3" on the key → new bots take d3's ladder (TP 1 %, 7 safety orders 2 % apart, ×1.3);
    an unknown name or no key → d1; a bot stores its rules, so its TP is re-placed with the rules it was opened with"""
    from cnq.execution import okx_dca as D
    assert D.rules(None) == {"name": "d1", "tp": 0.006, "k": 5, "step": 0.015, "mult": 1.5}
    assert D.rules({"rules": "zz"})["name"] == "d1"
    R3 = D.rules({"rules": "d3"})
    assert (R3["tp"], R3["k"], R3["step"], R3["mult"]) == (0.01, 7, 0.02, 1.3)
    btc = {"ctVal": "0.01", "lotSz": "0.01", "minSz": "0.01", "tickSz": "0.1"}
    f = D.fit(btc, 60000.0, True, 50.0, R3)
    assert f and sum(D.ladder_usd(btc, f[1])) <= 50.0 + 1e-9
    k, L = D.fit(btc, 60000.0, True, 500.0, R3)
    assert k == 7 and abs(L[1][0] / L[0][0] - 0.98) < 1e-9 and abs(L[7][0] / L[0][0] - (1 - 0.14)) < 1e-9
    e, ov, fk, cl, tmp = _setup(armed=True)
    ov["dca_real_1202"]["rules"] = "d3"
    now = F.NOW
    cf = lambda i: _rows(now, 0.06 if i.startswith("SOL") else None, F.PX.get(i.split("-")[0], 1.0))  # noqa: E731
    r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l.jsonl"), candles_fn=cf)
    assert [o["inst"] for o in r["opened"]] == ["SOL-USDT-SWAP"]
    b = D.load_state(e)["bots"]["SOL-USDT-SWAP"]
    assert b["rules"] == "d3" and b["tp_pct"] == 0.01 and abs(b["tp"] / b["entry"] - 1.01) < 0.002
    assert abs(b["ladder"][1][0] / b["ladder"][0][0] - 0.98) < 1e-6
    # an old (d1) bot keeps 0.6 % even after the switch
    old = {"inst": "X", "side": "L", "soft": True}
    D._place_tp(cl, old, {"tickSz": "0.0001", "lotSz": "1", "ctVal": "1", "minSz": "1"}, 100.0, 1, now, 1)
    assert abs(old["tp"] - 100.6) < 1e-9


# ── 24.12: the trend filter «btc_coin_ema200_4h» (research dca_improve «trend_coin»), OFF unless the key says so ─────────────────
def _trend_run(trend, filt=True, drop_all=False, short=False):
    """trend: {coin: +1 / −1 / 0 / None} served instead of OKX's 4h candles; every listed coin's 15m bar signals"""
    from cnq.execution import okx_dca as D
    e, ov, fk, cl, tmp = _setup(armed=True)
    if filt:
        ov["dca_real_1202"]["trend_filter"] = "btc_coin_ema200_4h"
    now = F.NOW

    def cf(i):
        px = F.PX.get(i.split("-")[0], 1.0)
        if not i.startswith("SOL"):
            return _rows(now, None, px)
        rows = _rows(now, 0.06, px)
        if short:                                        # a spike up: RSI ≥ 75 and above the upper band
            rows[-1][2] = rows[-1][4] = px * 1.06
            rows[-1][3] = px * 0.999
        return rows
    orig = D.trend_4h
    calls = []
    D.trend_4h = lambda ctx, inst: calls.append(inst) or trend.get(inst.split("-")[0])
    try:
        r = D.step(e, cl=cl, now=now, ov=ov, sleep=F.nosleep, log_path=os.path.join(tmp, "l"), candles_fn=cf)
    finally:
        D.trend_4h = orig
    return r, D.load_state(e), calls


def test_trend_filter_off_by_default_opens_without_reading_4h():
    r, st, calls = _trend_run({"BTC": -1, "SOL": -1}, filt=False)
    assert [o["inst"] for o in r["opened"]] == ["SOL-USDT-SWAP"] and calls == []


def test_trend_filter_on_blocks_a_long_in_a_downtrend():
    r, st, _ = _trend_run({"BTC": -1, "SOL": 0})
    assert not r["opened"] and "BTC ниже падающей EMA200" in st["skips"]["SOL"] and "лонги нельзя" in st["skips"]["SOL"]
    r, st, _ = _trend_run({"BTC": 0, "SOL": -1})                                # the coin's own downtrend blocks too
    assert not r["opened"] and "SOL ниже падающей EMA200" in st["skips"]["SOL"]


def test_trend_filter_on_lets_a_long_through_when_neither_is_falling():
    r, st, _ = _trend_run({"BTC": 1, "SOL": 0})
    assert [o["inst"] for o in r["opened"]] == ["SOL-USDT-SWAP"]


def test_trend_filter_on_blocks_a_short_in_an_uptrend():
    from cnq.execution import okx_dca as D
    rows = _rows(F.NOW, None, 200.0)
    rows[-1][2] = rows[-1][4] = 212.0
    assert D.signal_from(rows) == "S"
    r, st, _ = _trend_run({"BTC": 1, "SOL": 0}, short=True)
    assert not r["opened"] and "BTC выше растущей EMA200" in st["skips"]["SOL"] and "шорты нельзя" in st["skips"]["SOL"]
    r, st, _ = _trend_run({"BTC": -1, "SOL": -1}, short=True)                   # a short in a downtrend is allowed
    assert [o["inst"] for o in r["opened"]] == ["SOL-USDT-SWAP"] and r["opened"][0]["side"] == "S"


def test_trend_filter_fails_closed_without_data():
    r, st, _ = _trend_run({"BTC": 1, "SOL": None})
    assert not r["opened"] and "нет данных по SOL" in st["skips"]["SOL"]
    r, st, _ = _trend_run({"SOL": 1})
    assert not r["opened"] and "нет данных по BTC" in st["skips"]["SOL"]


def test_trend_rule_matches_the_research_ema_and_6_bar_slope():
    from cnq.execution import okx_dca as D
    up = [100 + i * 0.1 for i in range(300)]
    dn = [130 - i * 0.1 for i in range(300)]
    assert D.trend_from_closes(up) == 1 and D.trend_from_closes(dn) == -1
    assert D.trend_from_closes(up[:100]) is None                                # too few bars → None (the gate fails closed)
    dip = up[:-1] + [up[-2] - 30]                                                # below the EMA, but the EMA still rises vs 6 bars
    assert D.trend_from_closes(dip) == 0
    # the research's EMA (seeded with the first value)
    import numpy as np
    xs = list(np.cumsum(np.random.default_rng(1).normal(0, 1, 400)) + 500)
    a = 2 / 201
    e, ref = None, []
    for x in xs:
        e = x if e is None else e + a * (x - e)
        ref.append(e)
    assert max(abs(p - q) for p, q in zip(D.ema_series(xs, 200), ref)) < 1e-9


def test_closes_4h_pages_back_and_keeps_closed_bars_only():
    from cnq.execution import okx_dca as D
    H = D.H4
    bars = [[str(1_000_000 * H + i * H), "0", "0", "0", str(100 + i), "0", "0", "0", "1"] for i in range(500)]
    bars[-1][8] = "0"                                                            # the live bar is not confirmed

    class Ctx:
        def get(self, path, q, signed=False):
            if path.endswith("/market/candles"):
                return list(reversed(bars[-300:]))
            after = int(q["after"])
            older = [b for b in bars if int(b[0]) < after]
            return list(reversed(older[-100:]))
    c = D.closes_4h(Ctx(), "BTC-USDT-SWAP")
    assert len(c) == 499 and c[0] == 100 and c[-1] == 598                       # 300 + 2 pages, the open bar dropped


def test_adl_close_is_labelled_not_take_profit():
    """26.12 (п. 424): OKX positions-history type 5/6 = auto-deleveraging — the close is labelled ADL, not «тейк»; 3/4 stay liquidation"""
    from cnq.execution import okx_dca as D
    tmp = tempfile.mkdtemp()
    log_path = os.path.join(tmp, "l.jsonl")

    class Ctx:
        def __init__(self, typ):
            self.typ = typ

        def get(self, path, params=None, signed=True):
            return [{"instId": "ETH-USDT-SWAP", "uTime": "2000", "realizedPnl": "3.5", "type": self.typ}]

    for typ, want in (("6", "автосокращение биржи (ADL)"), ("5", "автосокращение биржи (ADL)"), ("3", "ликвидация"), ("2", "тейк")):
        st = {"bots": {"ETH-USDT-SWAP": {"side": "S", "opened": 1000}}}
        ev = D._finish(Ctx(typ), st, "ETH-USDT-SWAP", st["bots"]["ETH-USDT-SWAP"], 3000, "тейк", log_path)
        assert ev["why"] == want and ev["pnl"] == 3.5 and not st["bots"]
        assert (ev["ev"] == "dca_liquidation") == (typ == "3")
