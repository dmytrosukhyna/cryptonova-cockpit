# Направление рынка — текущий склон

Аналитик «Направление рынка» (запланированная задача, каждые 4 ч). Оценка пишется в журнал data/market_view/ДАТА.jsonl **до** результата;
счёт попаданий — docs/research/market_view_score.md. Данные бирж — workflow `research-market-view` (OKX, Hyperliquid, Deribit;
Binance отвечает 451 и Bybit 403 с раннеров GitHub — их нет).

## Сейчас — 04.12.2026 19:34 UTC (21:34 Киев), BTC $49 640 — ДНО $50 000 ПРОБИТО, МИНИМУМ $48 850

Цена — web/candles.json asof 19:18 UTC (возраст 15 мин): BTC $49 640.8, ETH $1 562.73, SOL $63.19; снимок OKX 19:28 — BTC $49 529.

| Срок | Склон | Уверенность |
|---|---|---|
| 24 ч | **шорт** (было 57) | 58 |
| 72 ч | **шорт** (было 56) | 57 |

**Что случилось за 4 ч.** Всплеск после слабой занятости США ($52 736) превратился в пролив: час 17:00 UTC — до $50 069, час 18:00 закрылся
$48 975, минимум $48 850 в 19:00. Минимум двух лет $50 068 и круглые $50 000 пробиты; от пика после NFP −7.4% за ~6 ч, за 24 ч −5.5%.
Сейчас отскок к $49.5–49.6k. Свеча 4ч 16–20 UTC ещё не закрыта (открытие $51 118). SOL −7.0% за сутки ($62.3 минимум), ETH держится лучше
(−2.4%, ETH/BTC +13% за неделю). Рынок −6.3% за сутки, доминация BTC 54.5%, страх 6 (вчера 13). Сработал стоп спота BTC ядра (20:07 Киев,
блок в docs/inbox). Режим «спад» (SMA50/200 д ≈71k).

Фигуры (web/patterns.json): SOL 4ч «поддержка слабеет» 69.87 — пробой вниз, цель 65.44 пройдена (62.3). ETH 1д 2 356 пробита давно.
По BTC активных фигур нет.

Деривативы (OKX, Deribit, Hyperliquid): фандинг BTC 0.01% (неделя 0.0044%) — лонги не сброшены, L/S счетов 3.64 (сутки назад 3.90),
OI −1.7% за 4 ч (−3.6% за сутки). Тейкеры-покупатели 46.6% за 4 ч — давят продавцы. Ликвидации за 4 ч: BTC шорты $0.75M против лонгов $0.33M
(отскок от дна уже выбил шорты), SOL лонги $0.66M. Стакан BTC: ±1% продажи сильнее ($5.2M против $3.1M), ±2% покупки $9.3M против $5.6M
(стена $23M, что стояла днём, снята/съедена). Опционы: DVOL 80 (сутки назад 68) — паника, путы 10% дороже колов на 27 пунктов (днём 35),
путы/колы по объёму 1.1. Премия Hyperliquid −0.02%. Потоки: ETF за 04.12 пока 0 (5 дней −$1.26 млрд), стейблкоины −$1.32 млрд за сутки,
Coinbase −0.13%, Корея +3.9%.

Макро: занятость США за ноябрь −6 тыс. (13:30 UTC), доходности 10-летних ушли ниже 5.09% — для риска это поддержка, но крипта её продала.
Свежих данных по закрытию акций США поиск не дал. Крипто-повод дня — «квантовый» страх: Standard Chartered вдвое снизил цели по BTC до 2030
(ИИ и квантовый риск), деньги перетекают в «квантово-устойчивые» монеты (ZEC +27%). Впереди выходные (тонкий рынок); ФРС 9.12, CPI 10.12.

Причины:
1. **24 ч → шорт 58.** Ключевой уровень сломан, продавцы ведут (тейкеры 53%), а толпа всё ещё 3.6 к 1 в лонгах при фандинге выше недельного —
   есть кого ликвидировать ниже. По правилу прошлого запуска закрытие 4ч ниже $50 000 давало 60; свеча закроется в 20:00 UTC, поэтому пока 58.
2. **72 ч → шорт 57.** Отток денег (ETF, стейблкоины, Coinbase) и новый фундаментальный повод (Standard Chartered) не исчезнут за выходные.
3. **Против:** страх 6, DVOL +12 пунктов за сутки — похоже на капитуляцию; за 4 ч шортов ликвидировано больше, чем лонгов, отскок от $48 850
   уже идёт; путы подешевели относительно колов (перекос 35 → 27). Поэтому не выше 58. Уверенность < 70 — на истории такие признаки преимущества не дали.
4. **Уровни на следующий запуск:** закрытие 4ч ниже $48 800 — шорт 62 на 24 ч; закрытие 4ч выше $50 800 (возврат над старым дном —
   ложный пробой) — нейтрально 50 на 24 ч, шорт 54 на 72 ч.

Новые исходы: оценка 03.12 19:28 «24 ч шорт 52» — верно (−5.5%). Счёт: 24 ч 39/79 (49%), 72 ч 45/67 (67%).

Новости за 4 ч:
- [The Block: Standard Chartered вдвое снизил цели по биткоину до 2030 из-за ИИ и квантового риска](https://www.theblock.co/news/markets/2026-12-04-standard-chartered-bitcoin-price-targets-revised-ai-quantum-risks-450663)
- [Fortune: биткоин спотыкается, Zcash +27% на квантово-устойчивом апгрейде](https://fortune.com/2026/12/04/bitcoin-zcash-surges-quantum-resistant-upgrade)
- [CNBC: биткоину нужно успеть подготовиться к квантовой угрозе](https://www.cnbc.com/2026/12/04/bitcoin-faces-a-race-against-time-to-prepare-for-quantum-threat.html)
- [TechStartups: биткоин упал до $48 900 на страхе квантовых вычислений](https://techstartups.com/2026/12/04/is-bitcoin-going-to-zero-bitcoin-crashes-to-48900-as-quantum-computing-fears-intensify)
- [CNBC: занятость в ноябре −6 тыс., безработица 4%](https://www.cnbc.com/2026/12/04/jobs-report-november-2026-.html)

## Проверка на истории (20.11, 21.11; перепроверки 26.11, 27.11, 29.11 и 04.12) — ни одно правило не прошло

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

**Перепроверка 01.12** (те же 9 правил и пороги, данные до 29.11): **не прошло ни одно**. R5 72 ч без изменений (+2.4% / +0.6%, p·18 = 0.03,
ETH ≈ 0); R8 72 ч +1.7% / +0.07%; R2 — 39 эпизодов на 24 ч, 72 ч −0.8% / +0.3%. Сигналы на 29.11: только R5 = шорт (толпа в лонгах).
Фильтр стороны: стол — те же 7 лонг-копий (−36.7%); трейдеры — 1 048 лонгов в дни шорт-склона, −0.30% в среднем, эффект фильтра +314 п.п.
(29.11 +312) — новых дней шорт-склона R8 не было, оценка стоит. По режиму R6 фильтр вреден (−160 п.п.). Вывод прежний: ДЕМО-стол не создаётся.

**Перепроверка 02.12** (те же 9 правил и пороги, данные до 30.11): **не прошло ни одно**. R5 72 ч без изменений (+2.4% / +0.6%, p·18 = 0.03,
ETH −0.1%); R8 24 ч — 127 эпизодов (+3 новых дня шорт-склона в конце ноября), 72 ч +1.7% / **−0.1%** (было +0.07%) — во второй половине
«сильный склон» теперь чуть в минусе. Сигналы на 30.11: только R5 = шорт (толпа в лонгах). Фильтр стороны: новые дни шорт-склона R8 добавили
сделки — стол: 19 лонг-копий в такие дни, −51.8% без плеча (−2.7% в среднем, 37% в плюсе), было 7 и −36.7%; трейдеры: 2 265 лонгов, −0.31%
в среднем (62% в плюсе), эффект фильтра +697 п.п. (было +314). Эффект вырос за счёт одного пролива конца ноября — те же несколько независимых
дней одного медвежьего режима, а само правило R8 на истории не прошло (и во второй половине отрицательно). По режиму R6 фильтр вреден (−160 п.п.).
Вывод прежний: ДЕМО-стол не создаётся, реальные правила не меняются, только запись вперёд.

## Счёт попаданий

Журнал начат 19.11 23:45 UTC. Разрешено на 24 ч: 38 из 78 верно (49%); средний ход по направлению +1.56% (28 оценок лонг/шорт). 72 ч: 45 из 66
верно (68%); 22 направленные оценки — в среднем +3.10% по направлению. Оценок с уверенностью ≥ 70 не было.
Промахи — «нейтрально» при ходе больше полосы (в т.ч. 02.12 07:30 и 11:30 перед проливом 03.12) и шорт-склоны перед отскоком 30.11–01.12; правило не меняется задним числом.
До ~30 независимых дней выводов нет. Таблица — [market_view_score.md](market_view_score.md).

## Что нужно от владельца

Пока ничего. Реальные правила (размер, стопы, стороны копий) не меняются: ни правило направления, ни фильтр стороны проверку не прошли.

Источники 03.12 11:35: [CoinDesk — BTC ниже $53 000, реализованная цена, NSA](https://www.coindesk.com/markets/2026/12/03/live-updates-bitcoin-nosedives-below-usd53-000-as-quantum-fears-grip-crypto), [CoinDesk — призыв ускорить постквантовое шифрование, BTC $52 000](https://www.coindesk.com/markets/2026/12/03/u-s-government-urges-faster-move-to-quantum-resistant-encryption-bitcoin-crashes-to-usd52-000), [Blockonomi — ликвидации $1.76 млрд](https://blockonomi.com/bitcoin-price-falls-below-53000-as-crypto-liquidations-exceed-1-7-billion/), [MarketSpeaker — золото и серебро растут](https://marketspeaker.com/briefs/gold-silver-rally-bitcoin-selloff-december-3/), [CryptoTimes — хроника обвала](https://www.cryptotimes.io/2026/12/03/crypto-markets-live-bitcoin-price-crashes-below-53k/).

Источники 03.12 07:35: [CoinAlertNews — заявление ONCD/NSA/CISA, ликвидации](https://coinalertnews.com/news/2026/12/03/bitcoin-crashes-encryption-alert), [TokenPost — $225 млн ликвидаций за час](https://www.tokenpost.com/news/investing/67534), [GlobalEye24 — BTC $57K, Metaplanet, старые монеты](https://globaleye24.com/news/bitcoin-falls-to-57-000-as-cryptography-fears-hit-crypto-4172), [crypto.news — приток ETF +$190 млн, киты](https://crypto.news/why-bitcoin-price-down-today-etf-inflows-whale-selling/), [IC Markets — фьючерсы США, доходности, нефть 03.12](https://icmarkets.com.au/blog/dow-extends-winning-streak-as-u-s-futures-retreat-3rd-december-2026-ic-markets), [Forbes — паника и пост Маска](https://www.forbes.com/sites/digital-assets/2026/12/03/significant-threat-panic-suddenly-sweeps-bitcoin-and-crypto-as-elon-musk-issues-very-important-nsa-update-warning/).

Источники 02.12 23:30: [US News America — закрытие США 02.12](https://usnewsamerica.com/dow-rises-0-6-as-sp-500-and-nasdaq-end-three-day-gain-streak-on-december-2/), [Bitcoin.com — BTC ниже $60K, Nvidia, ETF](https://news.bitcoin.com/market-updates/bitcoin-price-slips-below-60k-nvidia-ceo-grilling-fuels-market-jitters/), [Al Jazeera — Иран грозит экспорту нефти](https://www.aljazeera.com/news/2026/12/2/iran-threatens-gulf-oil-exports-as-trump-says-hes-not-looking-for-a-deal), [Al Jazeera — танкер в Ормузе](https://www.aljazeera.com/news/liveblog/2026/12/2/iran-war-live-saudi-arabia-qatar-sign-defence-pact-for-joint-coordination), [FinScans — оттоки ETF $4.2 млрд](https://finscans.com/news/2026/12/02/bitcoin-etf-outflows-hit-42-billion-over-10-day-streak-as).

Источники 02.12 07:30: [KuCoin — отчёт 02.12 (Иран/Ормуз, ликвидации, ISM)](https://www.kucoin.com/news/articles/crypto-daily-market-report-december-2-2026), [Bloomberg — умер Уоррен Баффет](https://www.bloomberg.com/news/articles/2026-12-01/warren-buffett-oracle-to-generations-of-investors-dies-at-96), [CoinDesk — девятый день оттоков ETF](https://www.coindesk.com/markets/2026/12/01/bitcoin-bounces-above-usd61-000-after-worst-month-since-2022-as-etf-outflows-hit-ninth-day), [MarketAlleys — брифинг 02.12](https://www.marketalleys.com/post/marketalleys-daily-brief-2026-12-02), [Wisevoter — ликвидации $188M](https://wisevoter.com/world/2026/12/02/crypto-liquidations-188-million-24-hours).

Источники 02.12 03:29: [CryptoBriefing — оттоки ETF $6.2 млрд](https://cryptobriefing.com/bitcoin-etf-outflows-need-buyers/), [crypto.news — уровень $62.2K](https://crypto.news/bitcoin-etf-outflows-december-outlook/), [VistaP — Nasdaq +1.3%, 10-летние выше 5%](https://vistapglobal.com/wall-street-opens-december-higher-as-ai-rebound-lifts-the-nasdaq-1-3-and-the-10-year-yield-tops-5-amd-ant-be-cbrs-eprx-hood-modd-nvda-pltr-ser-spcx-tsla/), [Motley Fool — рынок 01.12](https://www.fool.com/coverage/stock-market-today/2026/12/01/stock-market-today-dec-1-stocks-roar-back-after-a-brutal-november-is-wall-street-setting-up-for-a-december-rally/), [CryptoDaily — 2026 к году оттоков](https://cryptodaily.co.uk/2026/12/us-btc-etfs-shed-502m-in-2026-on-track-for-their-first-year-of-net-outflows).

Источники 01.12 23:35: [Cointelegraph — рекордные оттоки ETF за ноябрь](https://cointelegraph.com/markets/btc-etf-november-worst-month-6-2-billion-outflow), [CryptoDaily — 2026 к первому году чистых оттоков](https://cryptodaily.co.uk/2026/12/us-btc-etfs-shed-502m-in-2026-on-track-for-their-first-year-of-net-outflows), [FXStreet — BTC под давлением в начале декабря](https://www.fxstreet.com/cryptocurrencies/news/bitcoin-price-forecast-btc-enters-december-under-pressure-after-november-etf-outflows-hit-620-billion-202612010906), [KSAT/AP — Азия смешанно](https://www.ksat.com/business/2026/12/01/asian-shares-are-mixed-after-technology-stocks-led-gains-on-wall-street/), [HDFC Sky — Nasdaq +1.45%](https://hdfcsky.com/news/nasdaq-rises-1-45percent-as-ai-rebound-drives-us-markets-higher-at-close-december-1-2026).

Источники 01.12 19:35: [HDFC Sky — Nasdaq +1.45%](https://hdfcsky.com/news/nasdaq-rises-1-45percent-as-ai-rebound-drives-us-markets-higher-at-close-december-1-2026), [Yahoo Finance — нефть, акции 01.12](https://finance.yahoo.com/markets/live/stock-market-today-tuesday-december-1-dow-sp-500-nasdaq-nvidia-jensen-huang-151344304.html), [24/7 Wall St — 95% на повышение](https://247wallst.com/investing/2026/12/01/sp-500-spx-looks-to-snap-3-month-losing-streak-but-a-95-chance-of-a-fed-rate-hike-threatens-the-rally/), [24/7 Wall St — декабрь и январь](https://247wallst.com/investing/2026/12/01/traders-now-see-the-fed-hiking-rates-in-december-and-again-in-january/), [CoinDesk — отскок и оттоки ETF](https://www.coindesk.com/markets/2026/12/01/bitcoin-bounces-above-usd61-000-after-worst-month-since-2022-as-etf-outflows-hit-ninth-day).

Источники 01.12 11:35: [CNBC — доходности перед JOLTS](https://www.cnbc.com/2026/12/01/treasury-yields-bonds-fed.html), [Saxo — Alphabet тянет Nasdaq](https://www.home.saxo/content/articles/macro/market-quick-take---alphabet-lifts-the-nasdaq-as-kospi-extends-its-rally---1-december-2026-01122026), [XTB — утренний обзор 01.12](https://www.xtb.com/en/market-analysis/morning-briefing-stocks-ride-a-wave-of-gains-a-green-december-on-wall-street-01-12-2026), [FXStreet — декабрьская «полоса ФРС»](https://www.fxstreet.com/analysis/gold-bitcoin-and-oil-navigating-the-december-fed-gauntlet-after-a-bruising-november-202612010924), [crypto.news — шорт-сквиз к $62.2K](https://crypto.news/bitcoin-price-etf-outflows-short-squeeze-recovery/).

Источники 01.12 07:30: [The Currency Analytics — оттоки ETF $6.2 млрд](https://thecurrencyanalytics.com/bitcoin/spot-bitcoin-etfs-bleed-6-2-billion-record-311730), [crypto.news — BTC вернул $60K, шорт-сквиз](https://crypto.news/bitcoin-price-etf-outflows-short-squeeze-recovery/), [crypto.news — цель $62.2K](https://crypto.news/bitcoin-etf-outflows-december-outlook/), [FinScans — DXY 104.4 перед ISM и JOLTS](https://finscans.com/news/2026/12/01/us-dollar-index-holds-near-10440-ahead-of-ism-and-jolts), [Newsquawk — Европа открывается ростом](https://www.newsquawk.com/headlines/european-equity-pre-market-summary---1st-december-2026-european-bourses-set-for-a-firmer-open).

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
