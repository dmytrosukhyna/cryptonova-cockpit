# Macro events × market expectation (03.12.2026)

Research only. Script `scripts/research/macro_expectations.py`; the rules were fixed in its docstring before the first result.
Workflow `research-macro-exp.yml`; the final run is 46992149144.

Two runs before it produced no results:
- the first failed because FRED and Python's numpy were missing on the runner;
- the second had no 2-year yield (the Treasury CSV did not answer either), so it fell back to the T-note future.

The fixes changed data sources only. One was a bug: when the day before the meeting falls in the previous month, there is no
futures expectation (2023-02-01). No result had been seen before these fixes.

## Data

- **Events: 212.**
  - FOMC: 72 meetings, 2018-01 → 2026-10, including 2 emergency cuts in March 2020 (kept apart).
  - CPI: 70 releases, 2021-01 → now.
  - NFP: 70 releases, 2021-01 → now.
- **The Fed's action:** the change in the upper target from the NY Fed (FRED does not answer from GitHub runners).
- **The expectation:** fed funds futures, front month (ZQ=F), and the effective rate (EFFR) the day before. Used only when the
  meeting falls in the first two thirds of its month and the day before is in the same month. 40 meetings qualify.
- **The tone (surprise):** the 2-year yield change on the event day. It is derived from the 2-year T-note future (ZT=F, yield ≈
  −Δprice / 1.9). More than +5 bp is hawkish, less than −5 bp is dovish, anything between is in line.
- **Prices:**
  - BTC and ETH: Binance 1h from 2017-12.
  - ES, NQ, gold, DXY: Yahoo, daily for the full history; hourly only for the last 730 days.

What we could not get:
- **CME FedWatch history:** no public archive.
- **Analyst consensus for CPI and NFP:** no reachable archive. The surprise is therefore the market's own 2-year reaction, not
  «actual − consensus». The naive «vs trend» proxy from the BLS API (no key) covered only 12 of the core-CPI months and 34 of the
  payroll months, so it is shown as context only.
- **CPI / NFP before 2021:** no verified release times in our dataset.
- **The 30-minute 2-year move:** not available historically, so the daily change is used.

## Results

- **Cells tested:** 880 (event split × window × asset), all counted.
- **The correction:** Bonferroni |t| ≥ 4.03. 4 cells pass. 3 of them hold the same sign in both halves.

| Cell | n | Mean | Hit rate | t | Halves |
|---|---|---|---|---|---|
| CPI dovish → gold, event day | 19 | +1.07 % | 84 % | 4.5 | both + |
| CPI dovish → DXY, event day | 19 | −0.67 % | 11 % positive | −4.2 | both − |
| NFP hawkish → DXY, event day | 22 | +0.36 % | 82 % | 4.4 | both + |
| FOMC dovish → DXY, event day | 15 | −0.49 % | 13 % positive | −5.2 | not split (n < 16) |

**These are NOT tradable edges.** The tone is measured on the same day as the move: rates down mechanically means the dollar down
and gold up. The day's direction is only known at the day's close. **No paper desk is proposed.**

**Crypto: no cell passes the correction.**
- **Strongest crypto cell:** CPI dovish → BTC over +1h: +1.5 % (n 19, hit 79 %, t 3.4). ETH: +2.2 % (t 3.5).
  - The sign holds in both halves.
  - It is below the correction.
  - It needs the yield reaction in real time at 08:31 ET, which we do not have historically.
  - A candidate to watch forward, not a rule.
- **FOMC by action** (BTC over +24h):
  - hike: n 16, +0.7 %, t 0.6;
  - hold: n 45, ±0;
  - cut: n 9, anecdotal.
  - The action alone tells nothing.
- **Expected vs surprise:** the futures expectation matched the action at all 40 meetings where it could be measured. The Fed does
  not surprise on the action; the surprise is the tone.
- **«Buy the rumour, sell the news»:** no reversal.
  - Correlation of the 72h move before with the 72h move after: FOMC BTC +0.14; CPI +0.09; NFP −0.26.
  - After a run-up of more than 2 % before an FOMC meeting, BTC over the next 72h averaged +0.5 % (t 0.4).
- **By regime:** hiking 2022–23 (n 26), holding, cutting (n 17). Nothing passes. The strongest is the dollar on hiking-regime FOMC
  days: −0.26 % (t −3.1).

## Applied to this week and next

**FOMC on 09.12.2026**

- **Pricing on 02.12** (computed from the futures, no FedWatch):
  - December ZQ at 95.825 (average 4.175 %);
  - effective rate (EFFR) 3.89 %, upper target 4.00 %;
  - implied change about +38 bp.
- **Reading:** the market prices a hike. A 25 bp hike is fully priced, with room for more; the year-end funding premium can push
  this number up, so «+38 bp» is not a probability of 50 bp.
- **Regime:** hiking (+25 bp in September 2026).
- **Historical cell «expected hike»** (n 16, 2018 and 2022–23):

| Asset | Window | Mean | Median | Hit rate | t | Halves |
|---|---|---|---|---|---|---|
| BTC | +24h | +0.7 % | −0.2 % | 44 % | 0.6 | +1.8 / −0.5 |
| ETH | +24h | +1.7 % | — | — | 1.1 | — |
| ES | +3 days | −0.7 % | — | — | −0.9 | — |
| DXY | event day | −0.34 % | — | 19 % positive | −3.0 | both − |

- **Tone splits:** hike + dovish has n 6 and hike + hawkish has n 2, so both are anecdotal only.
- **What history says, honestly:** there is no direction for crypto from an expected hike. The tone (the 2-year yield's reaction) is
  what moves things, and it is not known in advance.

**NFP on 04.12 and CPI on 10.12**

- Unconditionally, BTC over +24h:
  - NFP: −0.1 % (t −0.2);
  - CPI: +0.5 % (t 1.1).
- Before CPI, BTC over the 4 hours ahead: +0.3 % (n 70, t 2.9; halves +0.5 / +0.2). Below the correction.
- Watch item only: a dovish CPI (the 2-year down more than 5 bp) has historically come with BTC up within the hour. Not proven.

## Verdict

No edge for a desk. The only cells that pass the correction are the same-day dollar and gold moves, which are the definition of
«rates down» rather than a prediction. Nothing touches the real account.
