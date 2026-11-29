# Направление рынка — текущий склон

Аналитик «Направление рынка» (запланированная задача, каждые 4 ч). Оценка пишется в журнал data/market_view/ДАТА.jsonl **до** результата;
счёт попаданий — docs/research/market_view_score.md. Данные бирж — workflow `research-market-view` (OKX, Hyperliquid, Deribit;
Binance отвечает 451 и Bybit 403 с раннеров GitHub — их нет).

## Сейчас — 29.11.2026 03:30 UTC, BTC $59 320

| Срок | Склон | Уверенность |
|---|---|---|
| 24 ч | нейтрально (без изменений) | 50 |
| 72 ч | шорт (без изменений) | 54 |

**Ночь на воскресенье — самый узкий коридор недели.** За 4 ч BTC 59.13–59.43k, закрытие 02 UTC $59.35k, объёмы $1–3M/ч.
За 24 ч BTC −1.1% (60.03k → 59.35k, диапазон 58.94–60.09k), ETH $1 645, SOL $70.5; капитализация рынка −3.5%, доминация BTC 57.7%.
Страх 11 (9-й день крайнего страха). Рынки США закрыты; новых макро-, геополитических и регуляторных шоков за 4 ч в поиске не найдено.
Фон прежний — оттоки BTC-ETF восьмой день подряд, ноябрь ≈ −25%
([Investing.com](https://investing.com/news/cryptocurrency-news/bitcoin-price-today-falls-below-60k-as-whales-buy-dip-etf-outflows-mount-5054180),
[Cointelegraph](https://cointelegraph.com/news/bitcoin-likely-on-track-worst-november-in-7-years-analysts)); ОПЕК+ 29.11 — квоты, по ожиданиям, без изменений
([investingLive](https://investinglive.com/commodities/opec-holds-december-targets-steady-for-third-month-as-hormuz-disruption-persists/)).
48 ч: ОПЕК+ 29.11, закрытие месячной свечи 30.11, ISM 1.12; NFP ~5 дн, ФРС ~10 дн; срок финансирования правительства США 11.12.

Причины:
1. **24 ч → нейтрально 50.** Тейкеры BTC 49.8% (ETH/SOL ~52%), ликвидации ничтожные ($0.03M лонгов); фандинг OKX BTC остыл 6.1 → 2.3e-5,
   Hyperliquid ~0. Направленных аргументов на сутки нет; 24-часовые склоны в живом счёте верны в 44% — честнее нейтраль.
2. **72 ч → шорт 54.** Медвежий режим (ниже SMA50 ≈73.4k и SMA200 ≈71.7k), $60k не возвращена. OI BTC за 4 ч +0.69% при стоящей цене,
   L/S счетов OKX растёт 2.97 → 3.13 (ETH 3.89) — толпа добирает лонги в боковике. Путовый скью 10% растёт третий замер (13.7 → 16.3 → 17.0),
   DVOL 54.7 (сутки назад 51.9), базис OKX −0.06%. Закрытие месяца и ISM — повод для движения. (Сторона R5 «толпа в лонгах» на истории не работала — вес малый.)
3. **Против:** страх 11; спот-стакан OKX перевешен покупками (BTC +20% в ±1–2%, SOL +23%); минимум 58.94k держится двое суток.
   Уровни: ниже 58.8k склон на 72 ч усиливается (цель 57.3k); закрепление выше 60.4k ослабляет, выше 61.1k — отмена.

Данных Binance/Bybit нет (451/403 с раннеров GitHub), потоков на биржи нет. Каскада нет. Уверенность < 70 — уведомление не отправлялось.

**Счёт попаданий:** 24 ч — 20 из 45 (44%); новый исход — «нейтрально» 28.11 03:28 при ходе −0.91% (верно). Ход по направлению +0.34% в среднем
(16 оценок). 72 ч — 26 из 33 (79%); новый исход — «нейтрально» 26.11 03:30 при ходе −2.28% (верно). Оценок ≥ 70 не было.
Соседние оценки перекрываются — до ~30 независимых дней выводов нет.

## Проверка на истории (20.11, 21.11; перепроверки 26.11 и 27.11) — ни одно правило не прошло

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

## Счёт попаданий

Журнал начат 19.11 23:45 UTC. Разрешено на 24 ч: 20 из 45 верно (44%); средний ход по направлению +0.34% (16 оценок лонг/шорт). 72 ч: 26 из 33
верно (79%). Оценок с уверенностью ≥ 70 не было.
Почти все промахи — «нейтрально» при ходе больше полосы; правило не меняется задним числом. До ~30 независимых дней выводов нет.
Таблица — [market_view_score.md](market_view_score.md).

## Что нужно от владельца

Пока ничего. Реальные правила (размер, стопы, стороны копий) не меняются: ни правило направления, ни фильтр стороны проверку не прошли.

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
