"""Flash loans — can a small newcomer earn with them? (owner, 07.12). RESEARCH AND PAPER ONLY: no contract, no wallet, no key, no
funds; every number here comes from public event logs read through public RPC nodes, plus DefiLlama daily prices.

Descriptive, family «flashloan» (no rule is tested, so no BH; the ledger rows carry the numbers with verdict «описательно»).
1. Liquidations, last 90 days, Ethereum / Arbitrum / Base:
   • Aave v3 LiquidationCall (core pools; Ethereum also the Lido and EtherFi pools): count, debt repaid, bonus. Bonus = debt USD ×
     (median collateral/debt value ratio of that collateral/debt pair − 1); the median over many events cancels the intraday error
     of daily prices. Liquidator = the event's `liquidator` (the msg.sender, usually the bot's contract).
   • Compound v3 (Comet markets): AbsorbDebt (the protocol takes the position; the absorber earns nothing directly) and
     BuyCollateral (the buyer gets the collateral at a discount — that discount is the Compound «bonus», valued the same way).
   • Concentration: top-10 addresses' share of count and of bonus. A stratified receipt sample (top-10 and the rest) gives gas
     (incl. the L1 fee on Base), flash-loan funding, the tx position in its block, and whether a Chainlink AnswerUpdated landed
     earlier in the same block (an oracle back-run) or in the previous block.
   • Newcomer economics: per-tx net (bonus − gas − flash premium; swap slippage is not counted, so it is an upper bound) for the
     non-top-10 addresses, and each address's monthly net.
2. Flash loans as arbitrage funding: Aave v3 FlashLoan, Balancer v2 Vault FlashLoan, Morpho Blue FlashLoan (Ethereum, Base).
   Count, USD volume, borrowers, top-10 share. A receipt sample is classified liquidation / DEX arbitrage (≥ 2 swap events) /
   other (leverage, refinance, migration); the arb profit = the net ERC-20 inflow to the bot's addresses (tx sender, tx target,
   loan receiver) − gas. Native-ETH legs (incl. a coinbase bribe) are invisible in logs, so on Ethereum it is gross of bribes.
   Uniswap flash swaps and own-capital arbs (most L2 arbitrage) do not show up as flash loans — stated in the report.
3. Cross-DEX gaps, last 7 days, WETH/USDC: Uniswap v3 0.05 % / 0.30 % (/ 0.01 %) pools and SushiSwap v2 (Ethereum, Arbitrum) or
   Aerodrome v2 (Base). End-of-block price per pool; a gap = |p1/p2 − 1| above both pools' fees; how often one opens and how
   many blocks it lives (a gap closed in the very next block cannot be taken by a bot that reacts a block late).
Outputs: docs/research/flashloan.md, data/research/flashloan.json, ledger rows. Usage: flashloan_study.py [DAYS] [GAP_DAYS]"""
import datetime as dt
import json
import os
import random
import statistics
import sys
import time
import urllib.request
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from cnq.agents import research_loop as RL  # noqa: E402

FAMILY = "flashloan"
UA = {"User-Agent": "Mozilla/5.0 (research)", "Content-Type": "application/json"}
DAY = 86400
MORPHO_DAYS = 7
FLASH_DAYS = 21     # Aave / Balancer flash loans: the last 21 days, scaled to the window (liquidations: the whole window)
MIN_CONF = 0.9      # DefiLlama price confidence below this → the token counts as unpriced
OUTLIER = 5_000    # a flash-loan tx whose |net| exceeds this is set aside as a likely mispriced token (counted, not averaged)
random.seed(20261207)
LOG = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


# ---------- keccak-256 (pure Python; topics and selectors are computed, not pasted) ----------
_RC = [0x1, 0x8082, 0x800000000000808A, 0x8000000080008000, 0x808B, 0x80000001, 0x8000000080008081, 0x8000000000008009,
       0x8A, 0x88, 0x80008009, 0x8000000A, 0x8000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
       0x8000000000008002, 0x8000000000000080, 0x800A, 0x800000008000000A, 0x8000000080008081, 0x8000000000008080,
       0x80000001, 0x8000000080008008]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M = (1 << 64) - 1


def _rol(x, n):
    return ((x << n) | (x >> (64 - n))) & _M if n else x


def _f(A):
    for rc in _RC:
        C = [A[x][0] ^ A[x][1] ^ A[x][2] ^ A[x][3] ^ A[x][4] for x in range(5)]
        D = [C[(x - 1) % 5] ^ _rol(C[(x + 1) % 5], 1) for x in range(5)]
        A = [[A[x][y] ^ D[x] for y in range(5)] for x in range(5)]
        B = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                B[y][(2 * x + 3 * y) % 5] = _rol(A[x][y], _ROT[x][y])
        A = [[B[x][y] ^ ((~B[(x + 1) % 5][y]) & B[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
        A[0][0] ^= rc
    return A


def keccak(data: bytes) -> bytes:
    rate = 136
    p = bytearray(data) + b"\x01"
    while len(p) % rate:
        p.append(0)
    p[-1] |= 0x80
    A = [[0] * 5 for _ in range(5)]
    for off in range(0, len(p), rate):
        for i in range(rate // 8):
            A[i % 5][i // 5] ^= int.from_bytes(p[off + 8 * i: off + 8 * i + 8], "little")
        A = _f(A)
    return b"".join(A[i % 5][i // 5].to_bytes(8, "little") for i in range(4))


def topic(sig):
    return "0x" + keccak(sig.encode()).hex()


def sel(sig):
    return "0x" + keccak(sig.encode()).hex()[:8]


assert topic("Transfer(address,address,uint256)") == "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

T = {
    "liq": topic("LiquidationCall(address,address,address,uint256,uint256,address,bool)"),
    "aave_fl": topic("FlashLoan(address,address,address,uint256,uint8,uint256,uint16)"),
    "bal_fl": topic("FlashLoan(address,address,uint256,uint256)"),
    "morpho_fl": topic("FlashLoan(address,address,uint256)"),
    "uni3_flash": topic("Flash(address,address,uint256,uint256,uint256,uint256)"),
    "absorb_debt": topic("AbsorbDebt(address,address,uint256,uint256)"),
    "absorb_coll": topic("AbsorbCollateral(address,address,address,uint256,uint256)"),
    "buy_coll": topic("BuyCollateral(address,address,uint256,uint256)"),
    "transfer": topic("Transfer(address,address,uint256)"),
    "answer": topic("AnswerUpdated(int256,uint256,uint256)"),
    "uni2_swap": topic("Swap(address,uint256,uint256,uint256,uint256,address)"),
    "uni3_swap": topic("Swap(address,address,int256,int256,uint160,uint128,int24)"),
    "uni4_swap": topic("Swap(bytes32,address,int128,int128,uint160,uint128,int24,uint24)"),
    "aero_swap": topic("Swap(address,address,uint256,uint256,uint256,uint256)"),
    "bal_swap": topic("Swap(bytes32,address,address,uint256,uint256)"),
    "curve_x": topic("TokenExchange(address,int128,uint256,int128,uint256)"),
    "curve_xu": topic("TokenExchangeUnderlying(address,int128,uint256,int128,uint256)"),
    "curve_x2": topic("TokenExchange(address,uint256,uint256,uint256,uint256)"),
    "curve_x3": topic("TokenExchange(address,uint256,uint256,uint256,uint256,uint256,uint256)"),
    "sync2": topic("Sync(uint112,uint112)"),
    "sync_aero": topic("Sync(uint256,uint256)"),
}
SWAPS = {T[k] for k in ("uni2_swap", "uni3_swap", "uni4_swap", "aero_swap", "bal_swap", "curve_x", "curve_xu", "curve_x2", "curve_x3")}
LIQ_TOPICS = {T["liq"], T["absorb_debt"], T["absorb_coll"], T["buy_coll"]}
FL_TOPICS = {T["aave_fl"], T["bal_fl"], T["morpho_fl"], T["uni3_flash"]}

RPCS = {
    "ethereum": ["https://ethereum-rpc.publicnode.com", "https://eth.drpc.org", "https://eth.llamarpc.com", "https://1rpc.io/eth"],
    "arbitrum": ["https://arbitrum-one-rpc.publicnode.com", "https://arb1.arbitrum.io/rpc", "https://arbitrum.drpc.org"],
    "base": ["https://base-rpc.publicnode.com", "https://mainnet.base.org", "https://base.drpc.org", "https://base.llamarpc.com"],
}
CH_RU = {"ethereum": "Ethereum", "arbitrum": "Arbitrum", "base": "Base"}
LLAMA_CH = {"ethereum": "ethereum", "arbitrum": "arbitrum", "base": "base"}
AAVE = {
    "ethereum": ["0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2", "0x4e033931ad43597d96D6bcc25c280717730B58B1",
                 "0x0AA97c284e98396202b6A04024F5E2c65026F3c0"],
    "arbitrum": ["0x794a61358D6845594F94dc1DB02A252b5b4814aD"],
    "base": ["0xA238Dd80C259a72e81d7e4664a9801593F98d1c5"],
}
BALANCER = "0xBA12222222228d8Ba445958a75a0704d566BF2C8"
MORPHO = {"ethereum": "0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb", "base": "0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb"}
COMET_KNOWN = {
    "ethereum": ["0xc3d688B66703497DAA19211EEdff47f25384cdc3", "0xA17581A9E3356d9A858b789D68B4d866e593aE94"],
    "arbitrum": ["0x9c4ec768c28520B50860ea7a15bd7213a9fF58bf", "0x6f7D514bbD4aFf3BcD1140B7344b32f063dEe486"],
    "base": ["0xb125E6687d4313864e53df431d5425969c15Eb2F", "0x46e6b214b524310239732D51387075E0e70970bf"],
}
COMET_REPO = {"ethereum": ("mainnet", ["usdc", "weth", "usdt", "wsteth", "usds", "wbtc"]),
              "arbitrum": ("arbitrum", ["usdc", "usdc.e", "weth", "usdt"]),
              "base": ("base", ["usdc", "usdbc", "weth", "aero", "usds"])}
WETH = {"ethereum": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2", "arbitrum": "0x82aF49447D8a07e3bd95BD0d56f35241523fBab1",
        "base": "0x4200000000000000000000000000000000000006"}
USDC = {"ethereum": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48", "arbitrum": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831",
        "base": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"}
UNI3_FACTORY = {"ethereum": "0x1F98431c8aD98523631AE4a59f267346ea31F984", "arbitrum": "0x1F98431c8aD98523631AE4a59f267346ea31F984",
                "base": "0x33128a8fC17869897dcE68Ed026d694621f6FDfD"}
V2_FACTORY = {"ethereum": ("SushiSwap v2", "0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac", "pair"),
              "arbitrum": ("SushiSwap v2", "0xc35DADB65012eC5796536bD9864eD8773aBc74C4", "pair"),
              "base": ("Aerodrome v2", "0x420DD381b31aEf6683db6B902084cB0FFECe40Da", "aero")}


# ---------- RPC ----------
_ep = defaultdict(int)
CALLS = Counter()


def _post(url, body, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def rpc(chain, method, params, tries=8):
    err = None
    for k in range(tries):
        url = RPCS[chain][(_ep[chain]) % len(RPCS[chain])]
        try:
            CALLS[chain] += 1
            out = _post(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
            if "error" in out:
                raise RuntimeError(str(out["error"])[:200])
            return out.get("result")
        except Exception as e:  # noqa: BLE001
            err = e
            _ep[chain] += 1
            time.sleep(min(1 + k, 6))
    raise RuntimeError(f"{chain} {method}: {err}")


def rpc_batch(chain, reqs, size=20):
    """reqs: [(method, params)] → results in order (None where a call failed after the single-call retry)"""
    out = [None] * len(reqs)
    for i in range(0, len(reqs), size):
        part = reqs[i:i + size]
        ok = False
        for k in range(3):
            url = RPCS[chain][(_ep[chain]) % len(RPCS[chain])]
            try:
                CALLS[chain] += 1
                res = _post(url, [{"jsonrpc": "2.0", "id": j, "method": m, "params": p} for j, (m, p) in enumerate(part)])
                if not isinstance(res, list):
                    raise RuntimeError(str(res)[:200])
                byid = {r.get("id"): r for r in res}
                bad = 0
                for j in range(len(part)):
                    r = byid.get(j) or {}
                    if "result" in r and r["result"] is not None:
                        out[i + j] = r["result"]
                    else:
                        bad += 1
                ok = bad < len(part)
                if ok:
                    break
                raise RuntimeError("all failed")
            except Exception:  # noqa: BLE001
                _ep[chain] += 1
                time.sleep(1 + k)
        for j, (m, p) in enumerate(part):
            if out[i + j] is None:
                try:
                    out[i + j] = rpc(chain, m, p, tries=3)
                except Exception:  # noqa: BLE001
                    pass
    return out


def hexi(x):
    return int(x, 16) if isinstance(x, str) else int(x or 0)


def block_ts(chain, n):
    b = rpc(chain, "eth_getBlockByNumber", [hex(n), False])
    return hexi(b["timestamp"])


def block_at(chain, ts, hi):
    lo = 1
    while lo < hi:
        mid = (lo + hi) // 2
        if block_ts(chain, mid) < ts:
            lo = mid + 1
        else:
            hi = mid
    return lo


def get_logs(chain, addresses, topics0, b0, b1, label=""):
    """adaptive chunks: halve on any error (range / result-size limits differ per node), grow slowly on success"""
    out, b, step, t0 = [], b0, {"ethereum": 5000, "arbitrum": 200000, "base": 20000}[chain], time.time()
    fails, t_last, cap, ok_run = 0, time.time(), 10 ** 9, 0
    while b <= b1:
        e = min(b + step - 1, b1)
        try:
            CALLS[chain] += 1
            url = RPCS[chain][(_ep[chain]) % len(RPCS[chain])]
            res = _post(url, {"jsonrpc": "2.0", "id": 1, "method": "eth_getLogs",
                              "params": [{"fromBlock": hex(b), "toBlock": hex(e), "address": addresses, "topics": [topics0]}]}, timeout=90)
            if "error" in res:
                raise RuntimeError(str(res["error"])[:160])
            out.extend(res["result"])
            b = e + 1
            if time.time() - t_last > 300:
                t_last = time.time()
                say(f"    … {chain} {label}: {100 * (b - b0) / max(1, b1 - b0):.0f}%, {len(out)} logs, step {step}")
            fails = 0
            ok_run += 1
            if ok_run >= 10:                        # a failure is often transient: let the cap recover
                cap, ok_run = min(cap * 2, 10 ** 9), 0
            if len(res["result"]) < 3000:
                step = min(int(step * 1.4) + 1, cap)
        except Exception as ex:  # noqa: BLE001
            fails += 1
            ok_run = 0
            cap = max(int(step * 0.9), 50)       # never grow back past a range that already failed
            step = max(step // 2, 1)
            if fails % 3 == 0:
                _ep[chain] += 1
            if fails > 40:
                say(f"  ! {chain} {label}: getLogs gave up at block {b} ({ex})")
                break
            time.sleep(min(fails, 5))
    say(f"  {chain} {label}: {len(out)} logs, blocks {b0}–{b1}, {time.time() - t0:.0f}s")
    return out


def words(data):
    d = data[2:]
    return [int(d[i:i + 64], 16) for i in range(0, len(d), 64)]


def addr(t):
    return "0x" + t[-40:].lower()


def addr_i(x):
    return "0x" + format(x, "064x")[-40:]


def signed(x):
    return x - (1 << 256) if x >= 1 << 255 else x


# ---------- prices (DefiLlama, daily) ----------
PX = {}   # "chain:addr" → (decimals, symbol, [(ts, price)])
CUR = {}  # long-tail current prices "chain:addr" → (decimals, symbol, price)


def http_json(url, timeout=60):
    for k in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research)"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            if "404" in str(e):
                return None
            time.sleep(2 + 3 * k)
    return None


def load_prices(keys, t0, days):
    keys = [k for k in dict.fromkeys(keys) if k not in PX]
    for i in range(0, len(keys), 25):
        part = keys[i:i + 25]
        js = http_json(f"https://coins.llama.fi/chart/{','.join(part)}?start={int(t0) - DAY}&span={days + 3}&period=1d&searchWidth=600")
        for k, v in ((js or {}).get("coins") or {}).items():
            pts = sorted((int(p["timestamp"]), float(p["price"])) for p in v.get("prices") or [])
            if pts and float(v.get("confidence") or 1) >= MIN_CONF:
                PX[k.lower() if not k.startswith("coingecko") else k] = (v.get("decimals"), v.get("symbol") or "?", pts)
        time.sleep(0.5)


def load_current(keys):
    keys = [k for k in dict.fromkeys(keys) if k not in CUR and k not in PX]
    for i in range(0, len(keys), 60):
        js = http_json("https://coins.llama.fi/prices/current/" + ",".join(keys[i:i + 60]))
        for k, v in ((js or {}).get("coins") or {}).items():
            if float(v.get("confidence") or 0) < MIN_CONF:
                continue
            CUR[k.lower()] = (v.get("decimals"), v.get("symbol") or "?", float(v.get("price") or 0))
        time.sleep(0.5)


def key(chain, a):
    return f"{LLAMA_CH[chain]}:{a.lower()}"


def price(k, ts):
    if k in PX:
        pts = PX[k][2]
        best = min(pts, key=lambda p: abs(p[0] - ts))
        return best[1]
    if k in CUR:
        return CUR[k][2]
    return None


def decimals(k):
    for src in (PX, CUR):
        if k in src and src[k][0] is not None:
            return int(src[k][0])
    return None


def sym(k):
    for src in (PX, CUR):
        if k in src:
            return src[k][1]
    return k[-6:]


def usd(chain, token, raw, ts):
    k = key(chain, token)
    p, d = price(k, ts), decimals(k)
    if p is None or d is None:
        return None
    return raw / 10 ** d * p


def eth_usd(ts):
    return price("coingecko:ethereum", ts) or 0.0


# ---------- stats helpers ----------
def q(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    return xs[min(len(xs) - 1, max(0, int(round(p * (len(xs) - 1)))))]


def r2(x, n=2):
    return None if x is None else round(x, n)


def tmean(xs, cut=0.05):
    """mean with 5 % cut from each tail: one mispriced token must not set the monthly estimate"""
    xs = sorted(xs)
    k = int(len(xs) * cut)
    xs = xs[k:len(xs) - k] or xs
    return statistics.mean(xs) if xs else 0.0


def top_share(counter, k=10):
    tot = sum(counter.values())
    if not tot:
        return None
    return sum(v for _, v in counter.most_common(k)) / tot


def money(x):
    if x is None:
        return "—"
    a = abs(x)
    s = f"{a / 1e6:.2f} млн" if a >= 1e6 else f"{a / 1e3:.1f} тыс." if a >= 1e4 else f"{a:,.0f}".replace(",", " ") if a >= 100 else f"{a:.2f}"
    return ("−" if x < 0 else "") + "$" + s


def pct(x, n=0):
    return "—" if x is None else f"{x * 100:.{n}f}%"


# ---------- part 0: windows, contracts ----------
def comets(chain):
    found = {a.lower() for a in COMET_KNOWN[chain]}
    net, mk = COMET_REPO[chain]
    for m in mk:
        js = http_json(f"https://raw.githubusercontent.com/compound-finance/comet/main/deployments/{net}/{m}/roots.json", timeout=20)
        if js and js.get("comet"):
            found.add(js["comet"].lower())
    out = {}
    for c in sorted(found):
        try:
            base = addr(rpc(chain, "eth_call", [{"to": c, "data": sel("baseToken()")}, "latest"], tries=3))
            out[c] = base
        except Exception:  # noqa: BLE001
            pass
    return out


def scan_chain(chain, days):
    head = hexi(rpc(chain, "eth_blockNumber", []))
    t_head = block_ts(chain, head)
    t0 = t_head - days * DAY
    b0 = block_at(chain, t0, head)
    cm = comets(chain)
    say(f"{chain}: head {head}, window from block {b0}; comets {len(cm)}")
    logs = get_logs(chain, AAVE[chain] + list(cm), [T["liq"], T["absorb_debt"], T["absorb_coll"], T["buy_coll"]], b0, head, "liquidations")
    # 08.12: the first full run timed out on Ethereum's flash-loan logs — flash loans are read over the last FLASH_DAYS and scaled up
    fd = min(FLASH_DAYS, days)
    bf = block_at(chain, t_head - fd * DAY, head)
    logs += get_logs(chain, AAVE[chain] + [BALANCER], [T["aave_fl"], T["bal_fl"]], bf, head, f"Aave/Balancer flash loans ({fd} d)")
    morpho_scale = 1.0
    if chain in MORPHO:
        # Morpho Blue flash loans are a firehose of tiny bot loops (≈ 100k a day on Base): read the last MORPHO_DAYS and scale up
        md_ = min(MORPHO_DAYS, days)
        bm = block_at(chain, t_head - md_ * DAY, head)
        logs += get_logs(chain, [MORPHO[chain]], [T["morpho_fl"]], bm, head, f"Morpho flash loans ({md_} d)")
        morpho_scale = days / md_
    # block → timestamp: anchors + linear interpolation (day precision is all the prices need)
    anchors = sorted({b0, head} | {b0 + (head - b0) * i // 200 for i in range(201)})
    ts_res = rpc_batch(chain, [("eth_getBlockByNumber", [hex(b), False]) for b in anchors])
    A = [(b, hexi(r["timestamp"])) for b, r in zip(anchors, ts_res) if r]

    def ts_of(lg):
        if lg.get("blockTimestamp"):
            return hexi(lg["blockTimestamp"])
        n = hexi(lg["blockNumber"])
        for (x0, y0), (x1, y1) in zip(A, A[1:]):
            if x0 <= n <= x1:
                return y0 + (y1 - y0) * (n - x0) / max(1, x1 - x0)
        return A[-1][1]
    for lg in logs:
        lg["_ts"] = ts_of(lg)
    return {"chain": chain, "head": head, "b0": b0, "t0": t0, "t1": t_head, "comets": cm, "logs": logs, "morpho_scale": morpho_scale,
            "scale": {"Aave v3": days / fd, "Balancer v2": days / fd, "Morpho": morpho_scale}}


# ---------- part 1: liquidations ----------
def parse(S):
    chain, aave = S["chain"], {a.lower() for a in AAVE[S["chain"]]}
    liq, absorb, buys, fl = [], [], [], []
    for lg in S["logs"]:
        a, t0, ts = lg["address"].lower(), lg["topics"][0], lg["_ts"]
        tp, w = lg["topics"], words(lg["data"])
        base = {"tx": lg["transactionHash"], "block": hexi(lg["blockNumber"]), "ts": ts}
        if t0 == T["liq"] and a in aave:
            liq.append({**base, "proto": "aave", "market": a, "coll": addr(tp[1]), "debt": addr(tp[2]), "user": addr(tp[3]),
                        "debt_amt": w[0], "coll_amt": w[1], "who": addr_i(w[2])})
        elif t0 == T["absorb_debt"] and a in S["comets"]:
            absorb.append({**base, "market": a, "who": addr(tp[1]), "user": addr(tp[2]), "usd": w[1] / 1e8})
        elif t0 == T["buy_coll"] and a in S["comets"]:
            buys.append({**base, "proto": "compound", "market": a, "who": addr(tp[1]), "coll": addr(tp[2]),
                         "debt": S["comets"][a], "debt_amt": w[0], "coll_amt": w[1]})
        elif t0 == T["aave_fl"] and a in aave:
            fl.append({**base, "src": "Aave v3", "recv": addr(tp[1]), "who": addr_i(w[0]), "token": addr(tp[2]), "amt": w[1], "fee": w[3]})
        elif t0 == T["bal_fl"] and a == BALANCER.lower():
            fl.append({**base, "src": "Balancer v2", "recv": addr(tp[1]), "who": addr(tp[1]), "token": addr(tp[2]), "amt": w[0], "fee": w[1]})
        elif t0 == T["morpho_fl"] and chain in MORPHO and a == MORPHO[chain].lower():
            fl.append({**base, "src": "Morpho", "recv": addr(tp[1]), "who": addr(tp[1]), "token": addr(tp[2]), "amt": w[0], "fee": 0})
    return liq, absorb, buys, fl


def value_events(chain, evs):
    """debt USD and bonus USD per event; bonus via the median value ratio of its (collateral, debt) pair"""
    ratios = defaultdict(list)
    for e in evs:
        d = usd(chain, e["debt"], e["debt_amt"], e["ts"])
        c = usd(chain, e["coll"], e["coll_amt"], e["ts"])
        e["debt_usd"] = d
        if d and c and d > 1:
            r = c / d
            if 0.9 < r < 1.4:
                ratios[(e["market"], e["coll"], e["debt"])].append(r)
                ratios[(e["market"], e["coll"])].append(r)
    for e in evs:
        rs = ratios.get((e["market"], e["coll"], e["debt"])) or []
        if len(rs) < 5:
            rs = ratios.get((e["market"], e["coll"])) or rs
        med = statistics.median(rs) if rs else None
        e["bonus_rate"] = None if med is None else min(max(med - 1, 0.0), 0.25)
        e["bonus_usd"] = None if (e["bonus_rate"] is None or e["debt_usd"] is None) else e["debt_usd"] * e["bonus_rate"]


def receipts(chain, txs):
    res = rpc_batch(chain, [("eth_getTransactionReceipt", [h]) for h in txs])
    return dict(zip(txs, res))


def gas_usd(rc, ts):
    if not rc:
        return None
    wei = hexi(rc.get("gasUsed")) * hexi(rc.get("effectiveGasPrice") or "0x0") + hexi(rc.get("l1Fee") or "0x0")
    return wei / 1e18 * eth_usd(ts)


def oracle_check(chain, rcs):
    """for each receipt: was there an AnswerUpdated (Chainlink) earlier in the same block / in the previous block?"""
    items = [(h, rc) for h, rc in rcs.items() if rc]
    same = rpc_batch(chain, [("eth_getLogs", [{"blockHash": rc["blockHash"], "topics": [[T["answer"]]]}]) for _, rc in items])
    prev = rpc_batch(chain, [("eth_getLogs", [{"fromBlock": hex(hexi(rc["blockNumber"]) - 1), "toBlock": hex(hexi(rc["blockNumber"]) - 1),
                                               "topics": [[T["answer"]]]}]) for _, rc in items])
    out = {}
    for (h, rc), s, p in zip(items, same, prev):
        ti = hexi(rc["transactionIndex"])
        before = [hexi(x["transactionIndex"]) for x in (s or []) if hexi(x["transactionIndex"]) < ti]
        out[h] = {"same": bool(before), "right_after": bool(before) and max(before) >= ti - 1, "prev": bool(p),
                  "idx": ti, "checked": s is not None}
    return out


def liquidations(S, liq, buys, absorb):
    chain = S["chain"]
    res = {}
    months = (S["t1"] - S["t0"]) / DAY / 30.4
    for proto, evs in (("aave", liq), ("compound", buys)):
        if not evs:
            res[proto] = {"n": 0}
            continue
        value_events(chain, evs)
        by_cnt, by_bonus = Counter(), Counter()
        for e in evs:
            by_cnt[e["who"]] += 1
            by_bonus[e["who"]] += e["bonus_usd"] or 0
        top10 = {a for a, _ in by_bonus.most_common(10)}
        tx_ev = defaultdict(list)
        for e in evs:
            tx_ev[e["tx"]].append(e)
        txs = list(tx_ev)
        tops = [h for h in txs if tx_ev[h][0]["who"] in top10]
        rest = [h for h in txs if tx_ev[h][0]["who"] not in top10]
        sample = random.sample(tops, min(250, len(tops))) + random.sample(rest, min(450, len(rest)))
        rcs = receipts(chain, sample)
        orc = oracle_check(chain, rcs)
        rows = []
        for h in sample:
            rc = rcs.get(h)
            if not rc:
                continue
            ts = tx_ev[h][0]["ts"]
            g = gas_usd(rc, ts)
            topics = [lg["topics"][0] for lg in rc.get("logs", []) if lg.get("topics")]
            prem = 0.0
            for lg in rc.get("logs", []):
                if lg.get("topics") and lg["topics"][0] == T["aave_fl"]:
                    w = words(lg["data"])
                    prem += usd(chain, addr(lg["topics"][2]), w[3], ts) or 0
            bonus = sum(e["bonus_usd"] or 0 for e in tx_ev[h])
            o = orc.get(h, {})
            rows.append({"top": tx_ev[h][0]["who"] in top10, "gas": g, "bonus": bonus, "net": bonus - (g or 0) - prem,
                         "flash": any(t in FL_TOPICS for t in topics), "idx": hexi(rc["transactionIndex"]),
                         "same": o.get("same"), "right_after": o.get("right_after"), "prev": o.get("prev"),
                         "eoa_direct": (rc.get("to") or "").lower() == S["market_of"].get(h, "")})

        def grp(rs):
            if not rs:
                return {"n": 0}
            g = [r["gas"] for r in rs if r["gas"] is not None]
            return {"n": len(rs), "gas_med": r2(q(g, 0.5)), "gas_mean": r2(statistics.mean(g)) if g else None,
                    "bonus_med": r2(q([r["bonus"] for r in rs], 0.5)), "net_med": r2(q([r["net"] for r in rs], 0.5)),
                    "net_p25": r2(q([r["net"] for r in rs], 0.25)), "net_p75": r2(q([r["net"] for r in rs], 0.75)),
                    "net_mean": r2(statistics.mean(r["net"] for r in rs)), "neg_share": r2(sum(r["net"] <= 0 for r in rs) / len(rs), 3),
                    "flash_share": r2(sum(r["flash"] for r in rs) / len(rs), 3),
                    "same_block_oracle": r2(sum(bool(r["same"]) for r in rs) / len(rs), 3),
                    "right_after_oracle": r2(sum(bool(r["right_after"]) for r in rs) / len(rs), 3),
                    "prev_block_oracle": r2(sum(bool(r["prev"]) for r in rs) / len(rs), 3),
                    "top3_in_block": r2(sum(r["idx"] <= 2 for r in rs) / len(rs), 3)}
        gas_med_rest = grp([r for r in rows if not r["top"]]).get("gas_med") or grp(rows).get("gas_med") or 0
        # monthly net per non-top-10 address (all its events; gas = the sample's median per tx)
        per_addr = defaultdict(lambda: [0.0, set()])
        for e in evs:
            per_addr[e["who"]][0] += e["bonus_usd"] or 0
            per_addr[e["who"]][1].add(e["tx"])
        monthly = sorted((v[0] - len(v[1]) * gas_med_rest) / months for a, v in per_addr.items() if a not in top10)
        tot_bonus = sum(by_bonus.values())
        res[proto] = {
            "n": len(evs), "txs": len(txs), "liquidators": len(by_cnt), "debt_usd": r2(sum(e["debt_usd"] or 0 for e in evs), 0),
            "bonus_usd": r2(tot_bonus, 0), "unpriced": sum(e["bonus_usd"] is None for e in evs),
            "top10_share_n": r2(top_share(by_cnt), 3), "top10_share_bonus": r2(sum(by_bonus[a] for a in top10) / tot_bonus, 3) if tot_bonus else None,
            "top1_share_bonus": r2(by_bonus.most_common(1)[0][1] / tot_bonus, 3) if tot_bonus else None,
            "top10": [{"addr": a, "n": by_cnt[a], "bonus": r2(by_bonus[a], 0)} for a, _ in by_bonus.most_common(10)],
            "bonus_rest_usd": r2(sum(v for a, v in by_bonus.items() if a not in top10), 0),
            "sample_top": grp([r for r in rows if r["top"]]), "sample_rest": grp([r for r in rows if not r["top"]]),
            "rest_addrs": len(monthly), "rest_monthly_med": r2(q(monthly, 0.5)), "rest_monthly_p90": r2(q(monthly, 0.9)),
            "rest_monthly_pos": sum(m > 0 for m in monthly), "rest_monthly_100": sum(m >= 100 for m in monthly),
            "rest_monthly_1000": sum(m >= 1000 for m in monthly), "months": r2(months),
        }
        if proto == "compound":
            res[proto]["absorbs"] = len(absorb)
            res[proto]["absorb_usd"] = r2(sum(a["usd"] for a in absorb), 0)
            res[proto]["absorbers"] = len({a["who"] for a in absorb})
            res[proto]["absorb_top10_share"] = r2(top_share(Counter(a["who"] for a in absorb)), 3)
            ab_tx = {a["tx"] for a in absorb}
            res[proto]["buy_in_absorb_tx"] = r2(sum(1 for b in buys if b["tx"] in ab_tx) / len(buys), 3) if buys else None
    return res


# ---------- part 2: flash loans ----------
def flash(S, fl, liq_txs):
    chain = S["chain"]
    out = {"by_src": {}}
    for src in sorted({f["src"] for f in fl}):
        xs = [f for f in fl if f["src"] == src]
        vol = [usd(chain, f["token"], f["amt"], f["ts"]) for f in xs]
        c = Counter(f["recv"] for f in xs)
        k = S["scale"].get(src, 1.0)
        out["by_src"][src] = {"n": int(len(xs) * k), "scaled": k > 1, "txs": int(len({f["tx"] for f in xs}) * k), "vol_usd": r2(k * sum(v for v in vol if v), 0),
                              "vol_med": r2(q([v for v in vol if v], 0.5), 0), "unpriced": sum(v is None for v in vol),
                              "borrowers": len(c), "top10_share_n": r2(top_share(c), 3)}
    tx_fl = defaultdict(list)
    for f in fl:
        tx_fl[f["tx"]].append(f)
    txs = [h for h in tx_fl if h not in liq_txs]
    out["txs_total"] = len(tx_fl)
    out["txs_in_liquidations"] = len(tx_fl) - len(txs)
    by_src = defaultdict(list)
    for h in txs:
        by_src[tx_fl[h][0]["src"]].append(h)
    sample = []
    for src, hs in by_src.items():
        sample += random.sample(hs, min(400, len(hs)))
    rcs = receipts(chain, sample)
    # price the long tail at current prices (DefiLlama); the main tokens already have daily prices
    toks = set()
    for rc in rcs.values():
        for lg in (rc or {}).get("logs", []):
            if lg.get("topics") and lg["topics"][0] == T["transfer"] and len(lg["topics"]) == 3:
                toks.add(key(chain, lg["address"]))
    load_current(sorted(toks))
    rows = []
    for h in sample:
        rc = rcs.get(h)
        if not rc:
            continue
        ts = tx_fl[h][0]["ts"]
        logs = rc.get("logs", [])
        tps = [lg["topics"][0] for lg in logs if lg.get("topics")]
        swaps = sum(t in SWAPS for t in tps)
        bots = {(rc.get("from") or "").lower(), (rc.get("to") or "").lower()} | {f["recv"] for f in tx_fl[h]} | {f["who"] for f in tx_fl[h]}
        net = defaultdict(int)
        for lg in logs:
            tp = lg.get("topics") or []
            if len(tp) == 3 and tp[0] == T["transfer"] and lg.get("data", "0x") != "0x":
                fa, ta, v = addr(tp[1]), addr(tp[2]), words(lg["data"])[0]
                if ta in bots and fa not in bots:
                    net[lg["address"].lower()] += v
                elif fa in bots and ta not in bots:
                    net[lg["address"].lower()] -= v
        gross, unpriced = 0.0, 0
        for tok, v in net.items():
            u = usd(chain, tok, v, ts)
            if u is None:
                unpriced += 1
            elif abs(u) < 5e6:
                gross += u
        g = gas_usd(rc, ts) or 0
        kind = "liq" if any(t in LIQ_TOPICS for t in tps) else "arb" if swaps >= 2 else "other"
        rows.append({"kind": kind, "src": tx_fl[h][0]["src"], "from": (rc.get("from") or "").lower(), "gross": gross, "gas": g,
                     "net": gross - g, "swaps": swaps, "unpriced": unpriced, "ok": rc.get("status") == "0x1"})
    n = len(rows)
    out["outliers"] = sum(abs(r["net"]) > OUTLIER for r in rows)
    rows = [r for r in rows if abs(r["net"]) <= OUTLIER]
    arb = [r for r in rows if r["kind"] == "arb"]
    out["sample"] = n
    # per-source extrapolation (Morpho was read over a shorter window and is scaled up)
    est_n, est_net = 0.0, 0.0
    for src, hs in by_src.items():
        rs = [r for r in rows if r["src"] == src]
        a_ = [r for r in rs if r["kind"] == "arb"]
        if rs and a_:
            k = S["scale"].get(src, 1.0)
            m = len(hs) * k * len(a_) / len(rs)
            est_n += m
            est_net += m * tmean([r["net"] for r in a_])
    out["kind_share"] = {k: r2(sum(r["kind"] == k for r in rows) / n, 3) if n else None for k in ("arb", "liq", "other")}
    if arb:
        c = Counter(r["from"] for r in arb)
        out["arb"] = {"n": len(arb), "gross_med": r2(q([r["gross"] for r in arb], 0.5)), "net_med": r2(q([r["net"] for r in arb], 0.5)),
                      "net_mean": r2(tmean([r["net"] for r in arb])), "net_p90": r2(q([r["net"] for r in arb], 0.9)),
                      "gas_med": r2(q([r["gas"] for r in arb], 0.5)), "pos_share": r2(sum(r["net"] > 0 for r in arb) / len(arb), 3),
                      "senders": len(c), "top10_share": r2(top_share(c), 3), "top1_share": r2(c.most_common(1)[0][1] / len(arb), 3),
                      "est_txs_90d": int(est_n), "unpriced_share": r2(sum(r["unpriced"] > 0 for r in arb) / len(arb), 3),
                      "net_sum_sample": r2(sum(r["net"] for r in arb), 0),
                      "top10_net_share": r2(sum(v for a_, v in Counter({x: sum(r["net"] for r in arb if r["from"] == x) for x in c}).most_common(10))
                                            / sum(r["net"] for r in arb), 3) if sum(r["net"] for r in arb) > 0 else None}
        out["arb"]["est_net_month"] = r2(est_net / ((S["t1"] - S["t0"]) / DAY / 30.4), 0)
    return out


# ---------- part 3: cross-DEX gaps ----------
def word_addr(x):
    return addr(x) if x and len(x) >= 42 else None


def gaps(chain, days, gas_ref):
    head = hexi(rpc(chain, "eth_blockNumber", []))
    t1 = block_ts(chain, head)
    b0 = block_at(chain, t1 - days * DAY, head)
    secs = (t1 - block_ts(chain, b0)) / max(1, head - b0)
    a, b = sorted([WETH[chain].lower(), USDC[chain].lower()])
    pools = {}
    for fee in (100, 500, 3000):
        p = word_addr(rpc(chain, "eth_call", [{"to": UNI3_FACTORY[chain], "data": sel("getPool(address,address,uint24)") + a[2:].rjust(64, "0") + b[2:].rjust(64, "0") + hex(fee)[2:].rjust(64, "0")}, "latest"]))
        if p and int(p, 16):
            pools[p] = {"name": f"Uniswap v3 {fee / 10000:.2f}%", "fee": fee / 1e6, "kind": "v3"}
    nm, fac, how = V2_FACTORY[chain]
    try:
        if how == "pair":
            p = word_addr(rpc(chain, "eth_call", [{"to": fac, "data": sel("getPair(address,address)") + a[2:].rjust(64, "0") + b[2:].rjust(64, "0")}, "latest"]))
            fee = 0.003
        else:
            p = word_addr(rpc(chain, "eth_call", [{"to": fac, "data": sel("getPool(address,address,bool)") + a[2:].rjust(64, "0") + b[2:].rjust(64, "0") + "0" * 64}, "latest"]))
            fr = rpc(chain, "eth_call", [{"to": fac, "data": sel("getFee(address,bool)") + p[2:].rjust(64, "0") + "0" * 64}, "latest"])
            fee = hexi(fr) / 10000 if fr and hexi(fr) else 0.003
        if p and int(p, 16):
            pools[p] = {"name": nm, "fee": fee, "kind": "v2"}
    except Exception as e:  # noqa: BLE001
        say(f"  {chain}: v2 pool lookup failed ({e})")
    if len(pools) < 2:
        return {"error": "fewer than 2 pools"}
    logs = get_logs(chain, list(pools), [T["uni3_swap"], T["sync2"], T["sync_aero"]], b0, head, f"WETH/USDC pools ({len(pools)})")
    logs.sort(key=lambda lg: (hexi(lg["blockNumber"]), hexi(lg["logIndex"])))
    cur, prev_blk, depth = {}, None, {}
    usdc0 = USDC[chain].lower() == a
    pairs = [(x, y) for i, x in enumerate(pools) for y in list(pools)[i + 1:]]
    state = {pr: None for pr in pairs}   # pr → block where the current open gap opened
    opened = defaultdict(list)            # pr → durations in blocks
    over_blocks = Counter()
    gap_max = defaultdict(list)

    def close_block(n):
        for x, y in pairs:
            if x in cur and y in cur:
                g = abs(cur[x] / cur[y] - 1)
                thr = pools[x]["fee"] + pools[y]["fee"]
                if g > thr:
                    over_blocks[(x, y)] += 1
                    gap_max[(x, y)].append(g - thr)
                    if state[(x, y)] is None:
                        state[(x, y)] = n
                elif state[(x, y)] is not None:
                    opened[(x, y)].append(n - state[(x, y)])
                    state[(x, y)] = None
    for lg in logs:
        n = hexi(lg["blockNumber"])
        if prev_blk is not None and n != prev_blk:
            close_block(prev_blk)
        prev_blk = n
        p, w = lg["address"].lower(), words(lg["data"])
        if lg["topics"][0] == T["uni3_swap"] and len(w) >= 3:
            cur[p] = (w[2] / 2 ** 96) ** 2
        elif lg["topics"][0] in (T["sync2"], T["sync_aero"]) and len(w) >= 2 and w[0]:
            cur[p] = w[1] / w[0]
            depth[p] = 2 * (w[0] if usdc0 else w[1]) / 1e6
    if prev_blk is not None:
        close_block(prev_blk)
    out = {"days": days, "blocks": head - b0, "block_sec": r2(secs, 2), "swaps_logs": len(logs), "gas_ref_usd": gas_ref, "pairs": []}
    for pr in pairs:
        d = opened[pr]
        if not d and not over_blocks[pr]:
            out["pairs"].append({"a": pools[pr[0]]["name"], "b": pools[pr[1]]["name"], "fees": r2((pools[pr[0]]["fee"] + pools[pr[1]]["fee"]) * 100, 3), "opens": 0})
            continue
        gm = gap_max[pr]
        out["pairs"].append({
            "a": pools[pr[0]]["name"], "b": pools[pr[1]]["name"], "fees": r2((pools[pr[0]]["fee"] + pools[pr[1]]["fee"]) * 100, 3),
            "opens": len(d), "opens_per_day": r2(len(d) / days, 1), "blocks_over": over_blocks[pr],
            "closed_next_block": r2(sum(x <= 1 for x in d) / len(d), 3) if d else None,
            "lived_3plus": r2(sum(x >= 3 for x in d) / len(d), 3) if d else None,
            "dur_med_blocks": q(d, 0.5), "dur_med_sec": r2((q(d, 0.5) or 0) * secs, 1),
            "excess_med_bp": r2((q(gm, 0.5) or 0) * 1e4, 1), "excess_p90_bp": r2((q(gm, 0.9) or 0) * 1e4, 1),
            # the trade a gap of the median excess must carry just to pay one tx of gas
            "size_to_pay_gas_usd": r2(gas_ref / q(gm, 0.5), 0) if gas_ref and gm and q(gm, 0.5) else None})
        v2 = [x for x in pr if pools[x]["kind"] == "v2"]
        if v2 and depth.get(v2[0]) and gm:
            # a constant-product pool of total value V pushed back by a relative excess e yields ≈ V·e²/8 (before gas)
            V = depth[v2[0]]
            out["pairs"][-1].update({"v2_depth_usd": r2(V, 0), "v2_profit_med_usd": r2(V * q(gm, 0.5) ** 2 / 8, 2),
                                     "v2_profit_p90_usd": r2(V * q(gm, 0.9) ** 2 / 8, 2)})
    return out


# ---------- report ----------
def main(days=90, gap_days=7):
    t_start = time.time()
    R = {"generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "days": days, "chains": {}}
    for chain in ("ethereum", "arbitrum", "base"):
        say(f"=== {chain}")
        C = R["chains"][chain] = {}
        try:
            S = scan_chain(chain, days)
            liq, absorb, buys, fl = parse(S)
            S["market_of"] = {e["tx"]: e["market"] for e in liq + buys}
            keys = {key(chain, x) for e in liq + buys for x in (e["coll"], e["debt"])}
            keys |= {key(chain, x) for x in S["comets"].values()}
            tc = Counter(f["token"] for f in fl)
            keys |= {key(chain, t) for t, _ in tc.most_common(80)}
            load_prices(sorted(keys) + ["coingecko:ethereum"], S["t0"], days)
            load_current(sorted({key(chain, t) for t in tc}))
            say(f"  parsed: aave liq {len(liq)}, comet absorb {len(absorb)}, buys {len(buys)}, flash loans {len(fl)}; priced tokens {len(PX)}")
            C["window"] = {"from": dt.datetime.fromtimestamp(S["t0"], dt.timezone.utc).strftime("%Y-%m-%d"),
                           "to": dt.datetime.fromtimestamp(S["t1"], dt.timezone.utc).strftime("%Y-%m-%d"), "blocks": S["head"] - S["b0"],
                           "comets": len(S["comets"])}
            C["liq"] = liquidations(S, liq, buys, absorb)
            liq_txs = {e["tx"] for e in liq + buys} | {a["tx"] for a in absorb}
            C["flash"] = flash(S, fl, liq_txs)
            del S
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            C["error"] = str(e)[:300]
            say(f"  ! {chain} failed: {e}")
        try:
            gref = ((C.get("flash") or {}).get("arb") or {}).get("gas_med")
            C["gaps"] = gaps(chain, gap_days, gref)
        except Exception as e:  # noqa: BLE001
            C["gaps"] = {"error": str(e)[:300]}
            say(f"  ! {chain} gaps failed: {e}")
        say(f"  {chain} done, rpc calls {CALLS[chain]}, {time.time() - t_start:.0f}s")
    R["rpc_calls"] = dict(CALLS)
    os.makedirs("data/research", exist_ok=True)
    json.dump(R, open("data/research/flashloan.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ledger(R)
    report(R)


def ledger(R):
    tag = dt.date.today().strftime("%Y%m%d")
    rows = []
    for ch, C in R["chains"].items():
        for proto, nm in (("aave", "Aave v3"), ("compound", "Compound v3")):
            L = (C.get("liq") or {}).get(proto) or {}
            if not L.get("n"):
                continue
            sr = L.get("sample_rest") or {}
            rows.append({"id": f"fl{tag}_liq_{proto}_{ch}", "source": "owner", "family": FAMILY, "template": "flashloan_liq",
                         "date": R["generated"][:10], "title": f"ликвидации {nm} · {CH_RU[ch]} · {R['days']} дн. (описательно)",
                         "n": L["n"], "verdict": "описательно",
                         "params": {"bonus_usd": L.get("bonus_usd"), "top10_share_bonus": L.get("top10_share_bonus"),
                                    "liquidators": L.get("liquidators"), "rest_net_med_usd": sr.get("net_med"),
                                    "rest_gas_med_usd": sr.get("gas_med"), "rest_monthly_med_usd": L.get("rest_monthly_med"),
                                    "same_block_oracle_top": (L.get("sample_top") or {}).get("same_block_oracle")},
                         "note_ru": "владелец 07.12: флеш-кредиты, только исследование (без контрактов и ключей)"})
        F = C.get("flash") or {}
        if F.get("txs_total"):
            A = F.get("arb") or {}
            rows.append({"id": f"fl{tag}_flash_{ch}", "source": "owner", "family": FAMILY, "template": "flashloan_arb",
                         "date": R["generated"][:10], "title": f"флеш-кредиты Aave/Balancer/Morpho · {CH_RU[ch]} · {R['days']} дн. (описательно)",
                         "n": F["txs_total"], "verdict": "описательно",
                         "params": {"arb_share": (F.get("kind_share") or {}).get("arb"), "arb_net_med_usd": A.get("net_med"),
                                    "arb_top10_share": A.get("top10_share"), "arb_est_net_month_usd": A.get("est_net_month")},
                         "note_ru": "владелец 07.12: флеш-кредиты, только исследование (без контрактов и ключей)"})
        G = C.get("gaps") or {}
        if G.get("pairs"):
            rows.append({"id": f"fl{tag}_gaps_{ch}", "source": "owner", "family": FAMILY, "template": "flashloan_gaps",
                         "date": R["generated"][:10], "title": f"разрывы цен WETH/USDC между DEX · {CH_RU[ch]} · {G['days']} дн. (описательно)",
                         "n": sum(p.get("opens", 0) for p in G["pairs"]), "verdict": "описательно", "params": {"pairs": G["pairs"]},
                         "note_ru": "владелец 07.12: флеш-кредиты, только исследование (без контрактов и ключей)"})
    have = {r["id"] for r in RL.load()}
    RL.append([r for r in rows if r["id"] not in have])
    say(f"ledger: {len(rows)} rows")


def report(R):
    md = [f"# Флеш-кредиты: может ли новичок на них заработать (исследование, {R['generated']})", "",
          "Только чтение публичных данных: события из блокчейна через публичные RPC-узлы, дневные цены DefiLlama. Никаких контрактов, "
          "кошельков, ключей и денег. Семейство журнала «flashloan», описательно (правило не проверяется, BH не нужен). "
          f"Окно — последние {R['days']} дней; разрывы цен — последние дни, указано в таблице.", ""]
    md += ["## 1. Ликвидации", "",
           "| Сеть · протокол | Ликвидаций | Долг погашен | Бонус всего | Ликвидаторов | Топ-10: доля бонуса | Топ-1 | Бонус вне топ-10 |",
           "|---|---|---|---|---|---|---|---|"]
    for ch, C in R["chains"].items():
        for proto, nm in (("aave", "Aave v3"), ("compound", "Compound v3 (выкуп залога)")):
            L = (C.get("liq") or {}).get(proto) or {}
            if not L.get("n"):
                md.append(f"| {CH_RU[ch]} · {nm} | 0{' (ошибка: ' + C['error'] + ')' if C.get('error') else ''} | | | | | | |")
                continue
            md.append(f"| {CH_RU[ch]} · {nm} | {L['n']} | {money(L['debt_usd'])} | {money(L['bonus_usd'])} | {L['liquidators']} | "
                      f"{pct(L['top10_share_bonus'])} | {pct(L['top1_share_bonus'])} | {money(L['bonus_rest_usd'])} |")
    md += ["", "Бонус — разница между стоимостью полученного залога и погашенным долгом (до газа и до продажи залога). "
           "У Compound v3 позицию «поглощает» протокол (поглотитель ничего не получает), зарабатывает покупатель залога со скидкой.", "",
           "**Выборка транзакций: газ, скорость, чистыми** (до 250 сделок топ-10 и до 450 остальных на сеть·протокол)", "",
           "| Сеть · протокол | Кто | n | Газ, медиана | Бонус, медиана | Чистыми, медиана (p25…p75) | В минус | Флеш-кредит | В одном блоке с обновлением оракула | Сразу за ним | Позиция 0–2 в блоке |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for ch, C in R["chains"].items():
        for proto, nm in (("aave", "Aave"), ("compound", "Compound")):
            L = (C.get("liq") or {}).get(proto) or {}
            for who, k in (("топ-10", "sample_top"), ("остальные", "sample_rest")):
                s = L.get(k) or {}
                if not s.get("n"):
                    continue
                md.append(f"| {CH_RU[ch]} · {nm} | {who} | {s['n']} | {money(s['gas_med'])} | {money(s['bonus_med'])} | "
                          f"{money(s['net_med'])} ({money(s['net_p25'])}…{money(s['net_p75'])}) | {pct(s['neg_share'])} | {pct(s['flash_share'])} | "
                          f"{pct(s['same_block_oracle'])} | {pct(s['right_after_oracle'])} | {pct(s['top3_in_block'])} |")
    md += ["", "Чистыми = бонус − газ − комиссия флеш-кредита; проскальзывание при продаже залога не вычтено, поэтому это верхняя оценка. "
           "Неудачные (откатившиеся) попытки в логах не видны, их газ тоже не вычтен.", "",
           "**Сколько в месяц зарабатывает адрес вне топ-10** (весь бонус адреса − его транзакции × медианный газ, в месяц)", "",
           "| Сеть · протокол | Адресов вне топ-10 | Медиана в месяц | 90-й перцентиль | В плюсе | ≥ $100/мес | ≥ $1000/мес |", "|---|---|---|---|---|---|---|"]
    for ch, C in R["chains"].items():
        for proto, nm in (("aave", "Aave"), ("compound", "Compound")):
            L = (C.get("liq") or {}).get(proto) or {}
            if L.get("rest_addrs"):
                md.append(f"| {CH_RU[ch]} · {nm} | {L['rest_addrs']} | {money(L['rest_monthly_med'])} | {money(L['rest_monthly_p90'])} | "
                          f"{L['rest_monthly_pos']} | {L['rest_monthly_100']} | {L['rest_monthly_1000']} |")
    comp = [(ch, (C.get("liq") or {}).get("compound") or {}) for ch, C in R["chains"].items()]
    if any(L.get("absorbs") for _, L in comp):
        md += ["", "Compound v3, поглощения: " + "; ".join(
            f"{CH_RU[ch]} — {L['absorbs']} на {money(L['absorb_usd'])}, поглотителей {L['absorbers']}, топ-10 {pct(L['absorb_top10_share'])}, "
            f"выкуп в той же транзакции {pct(L.get('buy_in_absorb_tx'))}" for ch, L in comp if L.get("absorbs"))]
    md += ["", "## 2. Флеш-кредиты и арбитраж", "",
           "| Сеть | Источник | Кредитов | Объём | Медиана кредита | Заёмщиков | Топ-10 по числу |", "|---|---|---|---|---|---|---|"]
    for ch, C in R["chains"].items():
        for src, s in ((C.get("flash") or {}).get("by_src") or {}).items():
            md.append(f"| {CH_RU[ch]} | {src}{f' (прочитаны последние {MORPHO_DAYS if src == "Morpho" else FLASH_DAYS} дн., пересчитано на {R["days"]} дн.)' if s.get('scaled') else ''} | {s['n']} | {money(s['vol_usd'])} | {money(s['vol_med'])} | {s['borrowers']} | {pct(s['top10_share_n'])} |")
    md += ["", "| Сеть | Транзакций с флеш-кредитом (в окне чтения, без пересчёта) | Из них ликвидации | Выборка | Арбитраж / прочее | Арбитраж: прибыль до газа, медиана | Газ, медиана | Чистыми, медиана | Чистыми, среднее (без 5% хвостов) | В плюсе | Отправителей | Топ-10 | Топ-1 | ≈ арбитражей за окно | ≈ чистыми в месяц, все вместе |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for ch, C in R["chains"].items():
        F = C.get("flash") or {}
        if not F.get("txs_total"):
            continue
        A, K = F.get("arb") or {}, F.get("kind_share") or {}
        md.append(f"| {CH_RU[ch]} | {F['txs_total']} | {F['txs_in_liquidations']} | {F.get('sample')} | {pct(K.get('arb'))} / {pct(K.get('other'))} | "
                  f"{money(A.get('gross_med'))} | {money(A.get('gas_med'))} | {money(A.get('net_med'))} | {money(A.get('net_mean'))} | {pct(A.get('pos_share'))} | "
                  f"{A.get('senders', '—')} | {pct(A.get('top10_share'))} | {pct(A.get('top1_share'))} | {A.get('est_txs_90d', '—')} | {money(A.get('est_net_month'))} |")
    md += ["", "Арбитраж = в транзакции не меньше 2 обменов на DEX (Uniswap v2/v3/v4, Curve, Balancer, Aerodrome) и нет ликвидации. "
           "Прибыль = чистый приток токенов на адреса бота (отправитель, контракт, получатель кредита) по ценам DefiLlama. "
           "Переводы нативного ETH в логах не видны: на Ethereum взятка строителю блока обычно платится именно так, поэтому прибыль там завышена. "
           f"Транзакции с |чистыми| > ${OUTLIER:,} отложены как вероятная ошибка цены токена: " + ", ".join(f"{CH_RU[c]} {(C.get('flash') or {}).get('outliers', 0)}" for c, C in R["chains"].items()) + ". "
           "Не видны и флеш-свопы Uniswap и арбитраж на свои деньги — а это большая часть арбитража на L2.", "",
           "## 3. Разрывы цен между DEX (WETH/USDC)", "",
           "| Сеть | Пулы | Комиссии вместе | Открытий разрыва в день | Закрыт в следующем блоке | Прожил ≥ 3 блоков | Медиана жизни | Превышение над комиссиями, медиана / p90 | Сделка, чтобы окупить газ | Глубина v2-пула | Прибыль до газа на разрыв: медиана / p90 |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for ch, C in R["chains"].items():
        G = C.get("gaps") or {}
        if G.get("error"):
            md.append(f"| {CH_RU[ch]} | ошибка: {G['error']} | | | | | | | |")
            continue
        for p in G.get("pairs", []):
            if not p.get("opens"):
                md.append(f"| {CH_RU[ch]} | {p['a']} ↔ {p['b']} | {p['fees']}% | 0 | | | | | |")
                continue
            md.append(f"| {CH_RU[ch]} | {p['a']} ↔ {p['b']} | {p['fees']}% | {p['opens_per_day']} | {pct(p['closed_next_block'])} | {pct(p['lived_3plus'])} | "
                      f"{p['dur_med_blocks']} бл. ({p['dur_med_sec']} с) | {p['excess_med_bp']} / {p['excess_p90_bp']} б.п. | {money(p['size_to_pay_gas_usd'])} | "
                      f"{money(p.get('v2_depth_usd'))} | {money(p.get('v2_profit_med_usd'))} / {money(p.get('v2_profit_p90_usd'))} |")
    md += ["", "Цена пула — на конец блока (после последнего обмена). Разрыв «открыт», когда разница цен больше суммы комиссий двух пулов; "
           "«жизнь» — сколько блоков подряд он держался на конец блока. Сделка, чтобы окупить газ = медианный газ арбитража в этой сети / медианное превышение.", "",
           f"RPC-вызовов: {R.get('rpc_calls')}", ""]
    md += ["## 4. «Боты флеш-кредитов» с YouTube — что это на самом деле", "",
           "Это известная схема кражи, а не арбитраж. Зрителю дают Solidity-контракт, он сам разворачивает его в Remix и пополняет ETH "
           "«для газа и ликвидности»; адрес получателя спрятан (склеен из кусков строк или «хешей мемпула», либо подтягивается внешним "
           "импортом), и вызов start() / action() просто переводит весь баланс контракта на адрес мошенника. Флеш-кредита и арбитража "
           "внутри нет, «прибыль» в видео — постановка. Источники: SentinelOne Labs (Smart Contract Scams: Ethereum Drainers Pose as Trading "
           "Bots), arXiv 2310.12306 (Arbitrage Bot Scam In the Wild), предупреждение Remix (Remix in YouTube Crypto Scams), SlowMist.", ""]
    md += ["## Журнал прогона", "", "```"] + LOG[-60:] + ["```", ""]
    os.makedirs("docs/research", exist_ok=True)
    open("docs/research/flashloan.md", "w", encoding="utf-8").write("\n".join(md))
    say("report written")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(int(a[0]) if a else 90, int(a[1]) if len(a) > 1 else 7)
