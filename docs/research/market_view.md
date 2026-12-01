# Направление рынка — текущий склон

Аналитик «Направление рынка» (запланированная задача, каждые 4 ч). Оценка пишется в журнал data/market_view/ДАТА.jsonl **до** результата;
счёт попаданий — docs/research/market_view_score.md. Данные бирж — workflow `research-market-view` (OKX, Hyperliquid, Deribit;
Binance отвечает 451 и Bybit 403 с раннеров GitHub — их нет).

## Сейчас — 01.12.2026 03:30 UTC, BTC $60 310

| Срок | Склон | Уверенность |
|---|---|---|
| 24 ч | нейтрально (без изменений) | 50 |
| 72 ч | шорт (было 53) | 52 |

**Отскок дошёл до 60k, но на закрытии шортов.** Ноябрь закрыт на 59.62k (худший месяц с 2022); в 02 UTC BTC вышел выше 60k (максимум 60.53k),
сейчас 60.31k: +1.1% за 4 ч, ≈+2.5% от минимума 57.87k. ETH $1 698, SOL $73.7. Страх 19→12, доминация ≈57.7%, капитализация рынка −1.1% за сутки.
Азия: акции на паузе, доллар у максимума ≈20 месяцев, доходности растут, в фокусе риск повышения ставки ФРС
([Business Recorder/Reuters](https://www.brecorder.com/news/40451497/asia-stocks-pause-dollar-supported-as-ai-fed-risks-in-focus),
[piQ](https://piqmarkets.com/story/asian-stocks-mixed-as-treasury-yields-rise-and-dollar-holds-near-20-month-high)).
BTC расходится с ростом акций США на фоне рекордных $5.78 млрд оттоков ETF за ноябрь
([InvestorIdeas](https://www.investorideas.com/news/2026/cryptocurrency/11301-bitcoin-diverges-from-us-equity-rally-amid-record-5-78b-monthly-etf-outflows-ahead-of-december-fed-decision.asp));
Strategy вышла из индексов MSCI — ≈$2.8 млрд пассивных продаж MSTR ([COINOTAG](https://en.coinotag.com/strategy-msci-exit-2-8-billion-bitcoin-test));
события недели ([crypto.news](https://crypto.news/5-events-that-could-move-bitcoin-price-this-week/)).
48 ч: сегодня ISM производство и JOLTS (15:00 UTC), Хуанг (Nvidia) в Конгрессе; 02.12 ADP. Дальше NFP 04.12, ФРС 8–9.12.

Причины:
1. **24 ч → нейтрально 50.** Снова ликвидированы шорты ($0.92M BTC на OKX против $13k лонгов), тейкеры слегка в покупку (51.1% за 4 ч).
   Но фандинг OKX вернулся в плюс (+2.1e-5) при почти плоском OI (+0.5% за 4 ч) — рост идёт на закрытии шортов, а не на новых покупках.
   Впереди ISM и JOLTS — сильные данные усиливают ставки на повышение ставки.
2. **72 ч → шорт 52.** Режим медвежий (ниже SMA50 ≈72.5k и SMA200 ≈71.5k), доллар и доходности растут перед ФРС 9.12, рекордные оттоки ETF.
   Отскок пока ниже записанного уровня 60.7k; доля лонг-аккаунтов OKX 2.95→2.88 — толпа чуть разгружается, это ослабляет склон.
3. **Против/сомнения:** спот-стакан OKX с перевесом продаж (±1% −0.08, ±2% −0.12); путовый скью 10% вырос 11.5→14.0 на росте цены — хеджи
   дорожают; крайний страх (12) сам по себе на истории не сигнал. Уровни: выше 60.7k — нейтраль на оба срока; ниже 59.3k — шорт 55 на 72 ч;
   ниже 58.0k — шорт 56 на оба срока.

Данных Binance/Bybit нет (451/403 с раннеров GitHub), потоков на биржи нет. Уверенность < 70 — уведомление не отправлялось.

**Счёт попаданий:** 24 ч — 26 из 57 (46%); новый исход — «нейтрально 50» 30.11 03:30 при ходе −0.18% (верно). Ход по направлению +0.29% в среднем
(20 оценок). 72 ч — 35 из 45 (78%); новый исход — «шорт 55» 28.11 03:28 при ходе +0.56% (неверно). Оценок ≥ 70 не было.
Соседние оценки перекрываются — до ~30 независимых дней выводов нет.

## Проверка на истории (20.11, 21.11; перепроверки 26.11, 27.11 и 29.11) — ни одно правило не прошло

Полностью: [market_view_history.md](market_view_history.md), скрипт `scripts/research/market_view_history.py` (8 правил записаны до прогона 20.11; R9 добавлено 21.11, тестов стало 18).
BTC/ETH 2023-01…2026-11 (data.binance.vision), сделка от закрытия дня на 24/72 ч, издержки 0.10% + фандинг, только независимые эпизоды,
две половины (2023–24 / 2025–26), поправка на 18 тестов (p·18).

| Признак | Итог |
|---|---|
| Экстремум фандинга (R1, против толпы) | нет: знак меняется между половинами; шорт при дорогом фандинге −0.8%/−1.4% |
| Рост OI на падении цены (R2, шорт) | нет: 36–38 эпизодов, на 72 ч −0.2%, попаданий 36% — продолжения пролива не даёт |
| Ликвидационный каскад (R3) | мало случаев (16), вывода нет |
| Дисбаланс стакана ±1% (R4) | нет: обе половины в минусе |
| Перекос long/short по счетам (R5) | ближе всех: BTC 72 ч +2.4% / +0.6% по половинам, p·18 = 0.03, но ETH ≈ 0 → **не прошло**. Вся сила — в стороне «толпа в шортах → лонг» (28 эпизодов, 86% попаданий); сторона «толпа в лонгах → шорт» ничего не даёт. Найдено после просмотра — только запись вперёд |
| Режим SMA50/200 (R6) | нет |
| Падение S&P 500 ≥ 2% (R7, шорт) | нет, скорее наоборот: 14 эпизодов, шорт на следующий день −1.4% (24 ч) и −1.5% (72 ч), попаданий 36%. После таких дней BTC чаще отскакивал, хотя и сильные проливы (≤ −5% за 72 ч) были в 21% случаев против 8% обычно — растёт размах в обе стороны. Важно для сегодня: S&P 19.11 −2.0% |
| Сумма голосов ≥ 2 (R8, «сильный склон») | нет: 72 ч +1.8% в 2023–24, −0.1% в 2025–26, ETH −0.15% |
| Выкупленный пролив (R9, 21.11: минимум дня ≤ −5% от закрытия, возврат ≥ 60% → лонг; зеркально для пика → шорт) | нет: 21 эпизод (14/7), 24 ч +0.48% / −0.59% по половинам, 72 ч −1.25% / +0.66%; лонг-сторона (12) на 72 ч −0.02%, ETH −0.48%. Идея появилась после ночи 21.11 — проверена один раз, подгонки порогов не было |

Вывод: «пролив можно было предусмотреть» по этим публичным признакам на истории не подтверждается — ДЕМО-стол «Направление рынка (тест)»
не создаётся. Склон остаётся наблюдением; его будут судить по живому счёту.

**Перепроверка 26.11** (те же 9 правил, пороги не менялись, данные до 24.11): по-прежнему **не прошло ни одно**. R5 без изменений
(p·18 = 0.03, ETH ≈ 0); R8 на 72 ч +1.7% / −0.04% по половинам; R9 — 22 эпизода, лонг-сторона не появилась. Сигналы на 24.11: только R5 = шорт
(толпа в лонгах) — сторона, которая на истории ничего не давала. Небольшое изменение R2 (эпизодов в 2023–24 стало 17 вместо 19) —
причину по логам не установил (вероятно, обновились дневные данные); на вывод не влияет.

**Фильтр стороны для копий** (не брать лонг-копии в сильный шорт-склон R8) — **на свежих данных знак сменился, но вывода нет.**
Наш стол: лонг-копий в такие дни теперь 7, в сумме −36.7% без плеча (−5.2% в среднем, 1 из 7 в плюсе) — фильтр добавил бы +36.7 п.п.
Отслеживаемые трейдеры (29 789 сделок с 04.11): лонги в дни шорт-склона −0.36% в среднем (1 029 сделок, 60% в плюсе) — фильтр добавил бы
+374 п.п.; 21.11 по тем же данным было −245 п.п. (фильтр вреден). Разворот дала одна неделя пролива 22–25.11: окно с 04.11 — один медвежий
режим, несколько независимых дней, а само правило R8 на истории не прошло. Это не основание менять реальные правила; веду запись вперёд —
судить не раньше ~30 независимых дней и при условии, что знак устойчив в обеих половинах окна.

**Перепроверка 27.11** (те же 9 правил и пороги, данные до 25.11): **не прошло ни одно**. R5 72 ч без изменений (+2.4% / +0.6%, p·18 = 0.03,
ETH ≈ 0); R8 72 ч +1.7% / +0.07%; R2 — 38 эпизодов (+2 за пролив 22–25.11), 72 ч −0.8% / +0.3%. Сигналы на 25.11: только R5 = шорт (толпа
в лонгах). Фильтр стороны: стол — те же 7 лонг-копий (−36.7%); трейдеры — 1 040 лонгов в дни шорт-склона, −0.33% в среднем, эффект фильтра
+347 п.п. (вчера +374, 21.11 −245). По режиму R6 фильтр по-прежнему вреден (−160 п.п.). Вывод прежний: неустойчиво, только запись вперёд.

**Перепроверка 29.11** (те же 9 правил и пороги, данные до 27.11; 28.11 ежедневный прогон пропущен): **не прошло ни одно**. R5 72 ч без изменений
(+2.4% / +0.6%, p·18 = 0.03, ETH ≈ 0); R8 72 ч +1.7% / +0.07%; R9 — 23 эпизода, 72 ч −1.25% / +0.55%. Сигналы на 27.11: только R5 = шорт
(толпа в лонгах). Фильтр стороны: стол — те же 7 лонг-копий (−36.7%); трейдеры (30 525 сделок) — 1 045 лонгов в дни шорт-склона, −0.30% в среднем,
эффект фильтра +312 п.п. (27.11 +347, 26.11 +374, 21.11 −245) — эффект третий замер подряд слабеет. По режиму R6 фильтр вреден (−160 п.п.).
Вывод прежний: неустойчиво, ДЕМО-стол не создаётся, только запись вперёд.

## Счёт попаданий

Журнал начат 19.11 23:45 UTC. Разрешено на 24 ч: 26 из 57 верно (46%); средний ход по направлению +0.29% (20 оценок лонг/шорт). 72 ч: 35 из 45
верно (78%); 4 направленные оценки — в среднем +1.08% по направлению. Оценок с уверенностью ≥ 70 не было.
Почти все промахи — «нейтрально» при ходе больше полосы; правило не меняется задним числом. До ~30 независимых дней выводов нет.
Таблица — [market_view_score.md](market_view_score.md).

## Что нужно от владельца

Пока ничего. Реальные правила (размер, стопы, стороны копий) не меняются: ни правило направления, ни фильтр стороны проверку не прошли.

Источники 01.12 03:30: [Business Recorder/Reuters — Азия на паузе, доллар](https://www.brecorder.com/news/40451497/asia-stocks-pause-dollar-supported-as-ai-fed-risks-in-focus), [piQ — доллар у максимума 20 мес.](https://piqmarkets.com/story/asian-stocks-mixed-as-treasury-yields-rise-and-dollar-holds-near-20-month-high), [InvestorIdeas — оттоки ETF $5.78 млрд](https://www.investorideas.com/news/2026/cryptocurrency/11301-bitcoin-diverges-from-us-equity-rally-amid-record-5-78b-monthly-etf-outflows-ahead-of-december-fed-decision.asp), [COINOTAG — Strategy и MSCI](https://en.coinotag.com/strategy-msci-exit-2-8-billion-bitcoin-test), [crypto.news — события недели](https://crypto.news/5-events-that-could-move-bitcoin-price-this-week/).

Источники 30.11 19:30: [Bitcoin.com — BTC ниже $59K, MSCI](https://news.bitcoin.com/market-updates/bitcoin-slips-below-59k-strategy-msci-exit-deepens-demand-concerns/), [FinScans — $2.8 млрд пассивных продаж MSTR](https://finscans.com/news/2026/11/30/strategy-faces-28b-passive-selloff-as-bitcoin-nears-monthly), [Eurasia Business News — акции и доходности 30.11](https://eurasiabusinessnews.com/2026/11/30/stock-market-today-november-30-2026-tech-stocks-keep-regaining-ground/), [Eurasia Business News — крипто 30.11](https://eurasiabusinessnews.com/2026/11/30/crypto-market-today-november-30-2026-bitcoin-ends-its-worst-month-since-2022-below-60000/), [Cointelegraph — Strategy 852 500 BTC](https://cointelegraph.com/news/strategy-buy-1195-bitcoin-msci-index-removal).

Источники 30.11 11:30: [TokenPost — BTC около $60 000, страх 19](https://tokenpost.com/news/investing/64948), [SquawkNews — брифинг 30.11](https://squawknews.com/brief/livecast/2026-11-30), [Wisevoter — доходности растут](https://wisevoter.com/world/2026/11/30/treasury-yields-rise-asia-risk-sentiment-improves), [KuCoin — разбор ночи BTC](https://www.kucoin.com/news/insight/BTC/6b0ce201fe5fdf0007d5fa77).

Источники 30.11 07:30: [KuCoin — дневной отчёт 30.11, MSCI и оттоки ETF](https://www.kucoin.com/news/articles/crypto-daily-market-report-november-30-2026), [NordFX — Market Pulse 30.11](https://nordfx.com/market-news/market-pulse-november-30-2026), [CryptoTicker — выборы в Испании](https://cryptoticker.io/en/crypto-news-feijoo-spain-election-187-seats), [Analytics Insight — капитализация $2.09 трлн](https://www.analyticsinsight.net/price-analysis/crypto-prices-today-global-market-cap-hits-usd-209-trillion-as-bitcoin-dominance-climbs-to-576).

Источники 30.11 03:30: [TokenPost — BTC выше $60 000](https://www.tokenpost.com/news/investing/64698), [TokenPost — снимок рынка 30.11](https://tokenpost.com/news/investing/64704), [Briefs — Азия открывается ростом](https://www.briefs.co/news/asia-set-to-open-higher-as-ai-revival-lifts-stocks-and-nudge/), [Archyde — ставки на повышение ФРС](https://www.archyde.com/gold-bitcoin-fall-as-fed-rate-hike-odds-drive-cash-shift/), [KuCoin — USD1 до $0.94](https://www.kucoin.com/news/flash/usd1-stablecoin-depreciates-to-0-94-amid-defi-lending-concerns).

Источники 29.11 23:30: [CNBC — фьючерсы США вечером в воскресенье](https://www.cnbc.com/2026/11/29/stock-market-today-live-updates.html), [CNBC — World Liberty винит Binance](https://www.cnbc.com/2026/11/28/trump-world-liberty-wlfi-token-binance.html), [The Block — WLFI на рекордном минимуме](https://www.theblock.co/news/defi/2026-11-28-wlfi-plunges-to-record-low-as-trump-backed-project-props-up-loan-on-protocol-co-founded-by-its-cto-447602), [BitcoinWorld — BTC ниже $59K](https://bitcoinworld.co.in/bitcoin-below-59k-wlfi-record-low/), [crypto.news — BTC −26% за ноябрь](https://crypto.news/bitcoin-monthly-price-etf-outflows-november-2026/).

Источники 29.11 19:30: [Washington Post — WLFI −50% за ночь](https://www.washingtonpost.com/business/2026/11/28/trump-backed-crypto-token-plunges-by-more-than-50-percent-overnight/), [Forbes — страхи «момента FTX»](https://www.forbes.com/sites/digital-assets/2026/11/29/donald-trumps-crypto-empire-is-suddenly-crashing-down-adding-to-bitcoin-price-crash-panic/), [CryptoPotato — World Liberty отрицает роль в закрытии фьючерсов](https://cryptopotato.com/world-liberty-breaks-silence-after-wlfi-crash-denies-role-in-binance-futures-closures/), [TokenPost — BTC +2.3% за 4 ч](https://tokenpost.com/news/investing/64578), [crypto.news — обзор рынка, WLFI](https://crypto.news/crypto-market-watch-bitcoin-wlfi-rain-bitway/).

Источники 29.11 15:30: [The Company Chronicle — BTC у $58 900, ETH $1 634](https://thecompanychronicle.com/story/crypto-prices-today-november-29-2026), [CoinCodex — обзор рынка 29.11](https://coincodex.com/article/96153/daily-market-update-for-november-29-2026), [KuCoin — BTC держится ниже $60 000](https://www.kucoin.com/news/insight/BTC/6b0c0a9cfe5fdf0007d5e591), [OPEC — квоты без изменений](https://www.opec.org/pr-detail/2033620-1-november-2026.html).

Источники 29.11 11:30: [KuCoin — восьмая падающая неделя, −30%](https://www.kucoin.com/news/flash/btc-faces-eight-week-losing-streak-drops-30), [Crypto Briefing — BTC у $58 500, ончейн-сброс](https://cryptobriefing.com/bitcoin-58500-on-chain-indicators-reset/), [CryptoTicker — недельное закрытие](https://cryptoticker.io/en/bitcoin-price-59500-eighth-losing-week-weekly-close), [Morningstar — изъятия из крипто-ETF](https://www.morningstar.com/funds/crypto-etfs-saw-record-withdrawals-bitcoin-collapsed-november).

Источники 29.11 07:35: [FinanceFeeds — ФРС, золото, неделя NFP](https://financefeeds.com/gold-price-today-3653-sunday-week-ahead-6-percent-november-loss-payrolls-4-december-bull-3742-bear-3567/), [The Edge — календарь 29.11–5.12](https://edgeconsultancykw.com/week-ahead-29-november-5-december-2026/), [Morningstar — рекордные изъятия из крипто-ETF в ноябре](https://www.morningstar.com/funds/crypto-etfs-saw-record-withdrawals-bitcoin-collapsed-november).

Источники 29.11 03:30: [Investing.com — BTC около $59 000, оттоки ETF восьмой день](https://investing.com/news/cryptocurrency-news/bitcoin-price-today-falls-below-60k-as-whales-buy-dip-etf-outflows-mount-5054180),
[investingLive — ОПЕК+ держит квоты](https://investinglive.com/commodities/opec-holds-december-targets-steady-for-third-month-as-hormuz-disruption-persists/).

Источники 28.11 23:30: [Cointelegraph — худший ноябрь за 7 лет](https://cointelegraph.com/news/bitcoin-likely-on-track-worst-november-in-7-years-analysts),
[OKX Orbit — BTC снова ниже ключевых уровней](https://www.okx.com/en-us/orbit/insight/94006862792576).

Источники 28.11 07:26: [crypto.news — BTC −26% за ноябрь, оттоки ETF $5.78 млрд](https://crypto.news/bitcoin-monthly-price-etf-outflows-november-2026/),
[CryptoTicker — ETH −4% до $1 659, индекс страха 10](https://cryptoticker.io/en/crypto-news-ether-4-percent-fear-greed-10),
[The Block — оттоки спотовых BTC-ETF за ноябрь](https://www.theblock.co/post/380847/spot-bitcoin-etf-outflow-november).

Источники 28.11 03:28: [The Block — оттоки спотовых BTC-ETF за ноябрь $3.5 млрд](https://www.theblock.co/post/380847/spot-bitcoin-etf-outflow-november),
[CoinMarketCap — крупнейший месячный отток с февраля](https://coinmarketcap.com/academy/article/bitcoin-etf-outflows-hit-dollar348b-in-novembers-largest-exit-since-february),
[COINOTAG — индекс страха 12](https://en.coinotag.com/fear-and-greed-index-rebounds-12-extreme-fear).

Источники 27.11 19:28: [Yahoo Finance — BTC ниже $60 000 впервые с июля](https://finance.yahoo.com/markets/crypto/articles/bitcoin-falls-below-60-000-181900131.html),
[TokenPost — часовые ликвидации около $200M](https://www.tokenpost.com/news/investing/63728),
[Yahoo Finance — акции закрыли праздничную неделю ростом](https://finance.yahoo.com/markets/live/stock-market-today-firday-november-27-dow-sp-500-nasdaq-black-friday-holiday-091152065.html),
[Capwolf — трейдеры смотрят на $55k](https://capwolf.com/bitcoin-price-slips-below-60k-as-traders-watch-55k/).

Источники 27.11 15:28: [EconoTimes — BTC ниже $60 000, лонг-ликвидации $182M](https://econotimes.com/Bitcoin-Slides-Below-60-000-as-Long-Position-Liquidations-Reach-182-Million-1781189),
[TokenPost — BTC ниже $59 000 после открытия США](https://www.tokenpost.com/news/investing/63731),
[Yahoo Finance — акции растут в Black Friday, нефть, доходности](https://finance.yahoo.com/markets/live/stock-market-today-firday-november-27-dow-sp-500-nasdaq-black-friday-holiday-091152065.html),
[TradingView/Crypto Briefing — открытые публичные ключи: рекорд 7.12 млн BTC](https://www.tradingview.com/news/cryptobriefing:98def15ec094b:0-bitcoin-public-key-exposure-climbs-to-a-record-7-12-million-btc/).

Источники 27.11 07:26: [CoinDesk — $7 млрд опционов BTC истекают в пятницу](https://www.coindesk.com/markets/2026/11/26/usd7-billion-of-bitcoin-options-expire-friday-and-the-biggest-bets-look-starkly-different-from-october),
[Mitrade — WTI около $85, золото у $3 500 перед Black Friday](https://mitrade.com/au/insights/daily-market-outlook/news-today/market-news-today-australia-27-nov-2026),
[Business Recorder — акции нашли опору, доллар к третьему месячному росту](https://www.brecorder.com/news/40450988/shares-find-footing-after-bruising-month-dollar-set-for-third-monthly-gain),
[FinScans — опционный рынок BTC перед экспирацией стал медвежьим](https://finscans.com/news/2026/11/26/bitcoin-options-market-flips-bearish-ahead-of-7-billion).

Источники 27.11 03:26: [CryptoSlate — экспирация хеджей BTC за час до открытия ETF в Black Friday](https://cryptoslate.com/bitcoin-hedges-could-expire-an-hour-before-etf-trading-resumes-on-black-friday/),
[TMGM — передышка на День благодарения перед экспирацией $7 млрд](https://www.tmgm.com/en/analysis/market-news/article/crypto-market-pulse-thanksgiving-breather-arrives-as-7-billion-bitcoin-options-expiry-looms-202611261146),
[Crypto Economy — трейдеры наращивают медвежьи ставки перед экспирацией](https://crypto-economy.com/bitcoin-options-face-7b-expiry/),
[FXStreet — Ethereum: Ethlabs за Glamsterdam](https://fxstreet.com/cryptocurrencies/news/ethereum-price-forecast-ethlabs-recommends-proceeding-with-glamsterdam-202611270301),
[Yahoo Finance — Ормузский пролив](https://finance.yahoo.com/markets/commodities/articles/markets-shudder-strait-hormuz-starts-231324915.html).
