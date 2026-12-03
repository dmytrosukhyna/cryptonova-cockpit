# Каталог технического анализа (программа исследований)

Владелец 03.12.2026 15:37 / 15:38: проверить весь теханализ — что работает, что нет; плюс «дикие» эксперименты. **Только бумага.**
Реальные деньги — только после «да» владельца на конкретное предложение.

Источник правды — `config/ta_catalog.json` (определение, источник, статус каждого метода). Статусы обновляет ежедневный прогон
`research-ta` (скрипт `scripts/research/ta_lab.py` → `scripts/research/ta_update.py`), итог для отчёта — `web/research_ta.json`.

## Стандарт проверки

- Данные: последние 2 года, Binance USDT-M (архив лаборатории), BTC/ETH/SOL + монеты лаборатории; таймфреймы 4h / 1h / 15m.
- Вход — открытие следующей свечи; стоп — из определения; выходы: 2R (≤ 48 свечей), 24 свечи, противоположная граница.
- Издержки: тейкер 0,05% + проскальзывание 0,05% на сторону (альты — 0,10%).
- t-статистика по средним за каждую свечу (сделки разных монет в одну свечу — одно наблюдение), поправка Бонферрони на пакет.
- Walk-forward: подбор 6 месяцев → проверка следующих 3; отдельно последние 6 и 3 месяца.
- Режимы BTC (дневки, на день до входа): рост (цена > EMA50, EMA50 растёт), падение, боковик, высокая волатильность (ATR% в верхних 20% за год).
- Статусы: **работает** (проходит поправку, WF > 0, последние 6 мес > 0) · **работает в режиме** (ячейка режима проходит поправку × 4, её 6 мес > 0) · **умер** (WF ≤ 0, ничего не прошло) · **неясно**.

## Wyckoff — первым (объективные определения)

- **Wyckoff: торговый диапазон (TR)** — S = min low, R = max high of the last 40 bars before t (excl. the last 2); TR valid when 3 ≤ (R−S)/ATR14 ≤ 12 and each edge has ≥ 2 touches within 0.5 ATR. Context: the 60-bar return before the TR > +8% → distribution candidate, < −8% → accumulation candidate.
- **Wyckoff: фазы A–E** — A: the TR's first climax bar (volume ≥ 2× the 20-bar mean and range ≥ 1.5 ATR) stops the trend; B: time inside the TR; C: a spring / UTAD; D: SOS / SOW and LPS / LPSY; E: the trend out of the TR. Descriptive labels — the events below are what is traded.
- **Wyckoff: spring → лонг** — In a valid TR: low < S − 0.1 ATR and close > S; volume variants: any / ≤ 1.5× mean (a quiet spring); context: any / accumulation only. Long at the next open, stop = the spring low − 0.2 ATR, exits 2R / 24 bars / the opposite edge.
- **Wyckoff: UTAD → шорт** — Mirror of the spring: high > R + 0.1 ATR and close < R; volume and context (distribution) variants. Short at the next open, stop = the high + 0.2 ATR.
- **Wyckoff: SOS / LPS → лонг-продолжение** — SOS: close > R + 0.1 ATR with volume ≥ 1.5× mean → long; LPS: within 12 bars after a SOS a bar with low ≤ R + 0.5 ATR, low ≥ R − 0.5 ATR, close > open → long; stop = R − 1 ATR.
- **Wyckoff: SOW / LPSY → шорт** — SOW: close < S − 0.1 ATR with volume ≥ 1.5× mean → short; LPSY: within 12 bars after a SOW a rally with high ≥ S − 0.5 ATR, high ≤ S + 0.5 ATR, close < open → short; stop = S + 1 ATR.
- **Wyckoff: усилие против результата** — Volume ≥ 2× the 20-bar mean but range ≤ 0.7 ATR (absorption): in the TR's upper third → bearish, lower third → bullish; traded the next bar, stop 1.5 ATR.
- **Wyckoff: накопление vs распределение** — Prior trend (60-bar return) and the volume on down bars vs up bars inside the TR: uptrend + down-volume > up-volume → distribution; downtrend + up-volume > down-volume → accumulation. Used as the context filter of the events above.

## «Дикий» генератор

Каждый день — заранее зарегистрированный пакет (seed = дата, ≤ 60 спецификаций): AND / NOT двух сигналов в окне k свечей, инверсия,
сдвиг во времени, кросс-актив (сигнал BTC → сделка в альте), фильтр режима, «против толпы» (3 свечи в одну сторону с ростом объёма →
наоборот). Поправка на пакет; выжившие (проходят поправку, последние 6 и 3 мес > 0) — в очередь на бумагу с родословной
(`web/research_ta.json` → `paper_queue`), остальные — в архив с причиной.

## Методы

| id | метод | семейство | ТФ | статус | пакет |
|---|---|---|---|---|---|
| `wy_range` | Wyckoff: торговый диапазон (TR) | wyckoff | 4h, 1h, 15m | untested | 1 |
| `wy_phases` | Wyckoff: фазы A–E | wyckoff | 4h, 1h, 15m | untested | 1 |
| `wy_spring` | Wyckoff: spring → лонг | wyckoff | 4h, 1h, 15m | untested | 1 |
| `wy_utad` | Wyckoff: UTAD → шорт | wyckoff | 4h, 1h, 15m | untested | 1 |
| `wy_sos_lps` | Wyckoff: SOS / LPS → лонг-продолжение | wyckoff | 4h, 1h, 15m | untested | 1 |
| `wy_sow_lpsy` | Wyckoff: SOW / LPSY → шорт | wyckoff | 4h, 1h, 15m | untested | 1 |
| `wy_effort` | Wyckoff: усилие против результата | wyckoff | 4h, 1h, 15m | untested | 1 |
| `wy_acc_dist` | Wyckoff: накопление vs распределение | wyckoff | 4h, 1h, 15m | untested | 1 |
| `smc_bos` | SMC: BOS (продолжение) | smc | 4h, 1h, 15m | untested | 1 |
| `smc_choch` | SMC: CHoCH (смена характера) | smc | 4h, 1h, 15m | untested | 1 |
| `smc_sweep` | SMC: снятие ликвидности (sweep) | smc | 4h, 1h, 15m | untested | 1 |
| `smc_ob` | SMC: ордер-блок | smc | 4h, 1h, 15m | untested | — |
| `smc_fvg` | SMC: FVG (имбаланс) | smc | 4h, 1h, 15m | untested | — |
| `pat_desc_tri` | Нисходящий треугольник | patterns | 4h | untested | 1 |
| `pat_asc_tri` | Восходящий треугольник | patterns | 4h | untested | 1 |
| `pat_weak_sup` | Поддержка слабеет | patterns | 4h | untested | 1 |
| `pat_hs` | Голова и плечи | patterns | 4h, 1h, 15m | untested | — |
| `pat_double` | Двойная вершина / дно | patterns | 4h, 1h, 15m | untested | — |
| `pat_flag` | Флаг / вымпел | patterns | 4h, 1h, 15m | untested | — |
| `pat_wedge` | Клин | patterns | 4h, 1h, 15m | untested | — |
| `ind_donchian` | Канал Дончиана 20 | indicators | 4h, 1h, 15m | untested | 1 |
| `ind_supertrend` | SuperTrend (10, 3) | indicators | 4h, 1h, 15m | untested | 1 |
| `ind_ema_cross` | EMA 20/50 | indicators | 4h, 1h, 15m | untested | 1 |
| `ind_rsi` | RSI 14 (30/70) и RSI2 | indicators | 4h, 1h, 15m | untested | — |
| `ind_rsi_div` | Дивергенции RSI / MACD | indicators | 4h, 1h, 15m | untested | — |
| `ind_macd` | MACD (12,26,9) | indicators | 4h, 1h, 15m | untested | — |
| `ind_adx` | ADX / DMI | indicators | 4h, 1h, 15m | untested | — |
| `ind_bb` | Полосы Боллинджера | indicators | 4h, 1h, 15m | untested | — |
| `ind_keltner` | Канал Кельтнера | indicators | 4h, 1h, 15m | untested | — |
| `ind_ichimoku` | Ишимоку | indicators | 4h, 1h, 15m | untested | — |
| `ind_pivots` | Пивот-уровни (дневные) | indicators | 4h, 1h, 15m | untested | — |
| `ind_vwap` | VWAP и anchored VWAP | indicators | 4h, 1h, 15m | untested | — |
| `ind_volprofile` | Профиль объёма / VSA | indicators | 4h, 1h, 15m | untested | — |
| `ind_candles` | Свечные модели | indicators | 4h, 1h, 15m | untested | — |
| `ind_fib` | Фибоначчи / Эллиотт | indicators | 4h, 1h, 15m | untested | — |
| `ind_mtf` | Мульти-таймфрейм | indicators | 4h, 1h, 15m | untested | — |
| `ind_sessions` | Поведение сессий | indicators | 4h, 1h, 15m | untested | — |
