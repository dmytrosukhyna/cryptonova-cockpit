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
    e = F.env(tmp, OKX_DCA_STATE=os.path.join(tmp, "dca.json"), CNQ_DATA_DIR=tmp, CNQ_LIVE_TRADING="yes")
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
