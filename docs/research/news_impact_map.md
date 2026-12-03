# News impact map and the news-shock unit (03.12.2026)

Config: `config/news_impact_map.json` (read by `cnq/agents/news_shock.py`). The values are initial priors from well-known
episodes. Calibration on dated events: `scripts/research/news_impact_calib.py` (DeFiLlama hacks, 12.2024 → 11.2026, results in
the research-breakdown workflow).

| Category | Direction | Usual size | Duration | Coins hit hardest | Default response |
|---|---|---|---|---|---|
| security: cryptography / quantum | down | 5–12 % | 6–72 h | BTC, ETH, everything | no new longs; no DCA safety orders on longs; short only on a confirmed BTC level break |
| hack: exchange or bridge | down | 1–6 % | 2–24 h | the exchange or chain token, ETH for DeFi | ≥ $50M: no longs in that token / chain; smaller: nothing |
| exchange: insolvency / withdrawals halted | down | 5–25 % | 1–10 days | the exchange token, everything | no new longs, tighter stops, check our own exposure to that exchange |
| depeg: a stablecoin | down | 3–15 % | 6–72 h | the coin's chain, DeFi | no new longs; avoid that stablecoin |
| regulation: ban / lawsuit against a major venue | down | 2–8 % | 4–48 h | the named coins, exchange tokens | no longs in the named coins |
| flows: ETF approval / state reserve | up | 2–8 % | 4–72 h | BTC, ETH | no new shorts; follow a confirmed upside break |
| macro | either | 1–4 % | 1–24 h | BTC, high-beta alts | nothing automatic (the macro calendar handles scheduled releases) |

## The chain (every 2 minutes, server API thread `news-shock`)

```
sources (17 RSS/JSON + CryptoPanic if a key is set)
  → dedupe (link/title hash; the same story from another site within 12 h = not a new event, only its lag is recorded)
  → classify (keywords → the LLM for anything hit or from an official source: category, direction, severity 1–5, coins)
  → critical? (severity ≥ the category's threshold, usually 4)
      → analysis (BTC 24h low / high, 4h return, 1h ATR, OI change, the analyst's lean, the real positions)
      → decision object, in this order:
          a: pause longs (6 h) / no DCA long safety orders
          b: tighten the open longs
          c: a short only on a confirmed break, and only if BTC has NOT already moved > 1.5 × 1h ATR since the headline
             (otherwise «wait for a retest»)
      → execution: paper desks at once (the state file: «Ситуация сейчас» news input, the breakdown news variant);
        the real account gets a PROPOSAL in the owner alert (one «да» → news_guard_1203 armed)
      → owner alert (at once, and again when confirmed)
      → price confirmation (BTC ≤ −1.5 % within 15–60 min) or severity 5
          → «⚡ СРОЧНО» channel post: ≤ 1 per story, ≤ 3 a day, ≥ 30 min apart, channel lint
every step → data/news_shock/chain.jsonl with its timestamp (latency audit)
```

**Guard `news_guard_1203` (armed: false).** Once armed, it fires on a confirmed critical bearish shock and lasts 6 h from
confirmation. While it holds:
- no new LONG whale copies (skip reason «защитный режим…»);
- no new DCA long bots;
- the resting safety orders of the DCA long bots are cancelled and rebuilt (unfilled levels only) after the guard ends.
- Not implemented: the optional hedge short.
