# Направление рынка — текущий склон

Аналитик «Направление рынка» (запланированная задача, каждые 4 ч). Оценка пишется в журнал data/market_view/ДАТА.jsonl **до** результата;
счёт попаданий — docs/research/market_view_score.md. Данные бирж — workflow `research-market-view` (OKX, Hyperliquid, Deribit;
Binance отвечает 451 и Bybit 403 с раннеров GitHub — их нет).

## Сейчас — 16.12.2026 11:29 UTC (13:29 Киев), BTC $43 795 — ОТСКОК ФРС ОТДАН, НОВЫЙ МИНИМУМ; ТОЛПА ДОКУПАЕТ ПАДЕНИЕ

Цена — web/candles.json (asof 11:17 UTC, возраст ~12 мин): BTC $43 795, ETH $1 371.5, SOL $55.28; снимок OKX 11:26 UTC — BTC $43 968.
Деривативы — свежий снимок `research-market-view` 11:26 UTC. Аналитик не запускался с 09.12 11:31 UTC — пропуск 7 дней (запуски не стартовали); оценки 09.12 разрешены в счёте.

| Срок | Склон | Уверенность |
|---|---|---|
| 24 ч | **шорт** (09.12 было лонг 52) | 54 |
| 72 ч | **шорт** (09.12 было нейтрально 50) | 55 |

**Что было за неделю.** После ФРС 09.12 BTC выскочил до **51 100** и закрыл день на 50 435, но 10.12 (CPI) отдал всё до 46 920; 11–13.12 боковик
46.9–48.7k, с 14.12 — новая волна вниз: 47.6k → 45.7k → 44.3k, сегодня минимум **43 366** в 09:00 UTC (вчера 43 678). За сутки BTC −2.2%,
за 7 дней −13%, за 28 дней −31%. ETH $1 371 (ETH/BTC +3.4% за неделю — держится лучше), SOL $55.3. Рынок $1.66 трлн (**−3.4%** за сутки), доминация
BTC 52.9%, **страх 6** (третья неделя ≤ 9). Ширина: за сутки выросли 54 из 146 монет топ-150, медиана −0.05%. Режим — спад: дневные SMA50/SMA200
62 272 / 69 327 (цена −30% от SMA200), 4ч SMA50 47 188 (−7.2%). Фигуры (web/patterns.json): у BTC и ETH активных флагов нет; SOL 4ч — восходящий
треугольник, цена у линии минимумов 54.96 (её пробой ломает фигуру), старые пробои вниз SOL 4ч/1д. Сторож скорости: T2 «резкое падение BTC» —
сервер в 11:44 Киев сменил прогноз на «падение, 20%»; новостного шока нет.

**Деривативы (11:26 UTC):** падение **с продавцом и без выноса шортов**: тейкеры OKX BTC за 4 ч — **47% покупок** (сутки 49%), OI **−1.0% за 4 ч,
−2.4% за сутки** — выходят лонги. Но толпа докупает: L/S счетов **2.72** (сутки назад 2.40), фандинг стал **плюсовым +0.0046%** (7-дн. ≈0),
базис −0.05%. Отскок от 43.4k снял шорты: ликвидировано $0.83 млн шортов против $0.23 млн лонгов BTC за 4 ч; у SOL наоборот — $0.64 млн лонгов.
Спотовый стакан OKX: ±1% покупателей на 9% больше, **±2% — на 35% больше** (опора снизу). ETH: фандинг +0.0067%, OI −2.5% за 4 ч / −5% за сутки,
тейкеры 45%, L/S 3.63. **Deribit:** перекос путов 10% вырос до **19.9** (09.12 — 13.8), DVOL 75.1, put/call по OI 0.82. Hyperliquid: премия BTC −0.06%.
ETF BTC: **−$251 млн за 15.12, −$601 млн за 5 дней**; премия Coinbase **−0.14%** (продают в США), Кореи +2.1%. Стейблкоины +$0.52 млрд за сутки.

**Толпа vs крупные (web/crowd.json, ~11:21 UTC):** Толпа BTC: 75% счетов в лонге (+1.1 п.п. за сутки), крупные — 67% позиций в лонге; 70-й процентиль за 30 дней. Информация, не сигнал.

**Макро и новости.** Фьючерсы S&P **+1.35%**, Nasdaq **+1.9%** — крипта сегодня не идёт за акциями; VIX 24.6, Nikkei −1.1%; **DXY 106.3** (+0.35%,
+1.5% за 5 дней — крепкий доллар), US10Y 4.84%, US2Y 4.67%, иена 162.1, Brent $82.8, золото $3 670 (−1.8%) (web/macro.json 11:09 UTC).
Заголовки: «BTC сполз к $44k — распродажа акций, налоговые продажи под конец года, оттоки ETF» ([The Block](https://www.theblock.co/news/markets/2026-12-15-bitcoin-slides-44000-etf-outflows-455411)),
«ниже $44k — давят доллар и оттоки ETF» ([TokenPost](https://www.tokenpost.com/news/investing/75385)), «на споте до $43 760» ([TokenPost](https://www.tokenpost.com/news/investing/76540)),
«у недавних минимумов, распродажа углубляется» ([Seeking Alpha](https://seekingalpha.com/news/4682426-bitcoin-hovers-near-recent-lows-as-crypto-selloff-deepens)),
«все 70 экономистов ждут повышения Банком Японии в декабре» ([investingLive](https://investinglive.com/central-banks/all-70-economists-expect-a-boj-hike-this-month-but-dovish-board-picks-could-slow-2027)).

**События 48–72 ч:** ЕЦБ 17.12 13:15 UTC (на BTC на истории не влияет), **Банк Японии 18.12 ~03:00 UTC** — в цене повышение; после 4 из 5 повышений
2024–2026 BTC следующие 3 дня был слабее обычного в среднем на 2% (случаев мало). PCE и ВВП США — 23.12.

**Почему так.** На сутки — шорт 54: новый минимум под вчерашним, продают тейкеры, OI падает вместе с ценой, а толпа не капитулирует — наоборот,
наращивает лонги при плюсовом фандинге: топлива для резкого выноса шортов мало, а лонги под 43.4k — цель. На 3 дня — шорт 55: спад, недельные
оттоки ETF, отрицательная премия Coinbase, крепнущий доллар и Банк Японии. Выше 55 не иду: крайний страх, рост акций и плотные заявки в стакане
могут дать резкий отскок, а на истории направление на 1–3 дня угадывается немногим лучше монетки (счёт ниже).

**Карта заранее:** 4ч-закрытие выше **45 250** → 24 ч нейтрально 50; выше **46 200** → 24 ч лонг 53, 72 ч нейтрально; ниже **42 900** (минимум 06.12)
→ 24 ч и 72 ч шорт 56, следующая опора **40 790** (дно 05.12). Сопротивления: 44 600, 45 250, 46 200, 47 300.

## Ранее — 09.12.2026 11:31 UTC (13:31 Киев), BTC $48 510 — ВЫШЛИ ИЗ КОРИДОРА, ПРИШЁЛ ПОКУПАТЕЛЬ; ДО ФРС ~7.5 Ч

Цена — web/candles.json (asof 11:26 UTC, возраст ~5 мин): BTC $48 513, ETH $1 446, SOL $60.43; снимок OKX 11:27 UTC — BTC $48 540.
Деривативы — свежий снимок `research-market-view` 11:27 UTC.

| Срок | Склон | Уверенность |
|---|---|---|
| 24 ч | **лонг** (было нейтрально 50) | 52 |
| 72 ч | **нейтрально** (было шорт 52) | 50 |

**Что случилось за 4 ч.** Утренний рывок не откатили: BTC держится над потолком коридора 48 250, а в 10:15 UTC проколол вверх до **49 272**
(+1.6% за 15 минут) и вернулся к ~48.5k. За 4 ч BTC +1.9%, за сутки +2.0%; ETH +2.1% за 4 ч ($1 446), SOL +1.6% ($60.4). Рынок $1.75 трлн
(−1.7% за сутки — сутки назад альты стояли выше), доминация BTC **55.7%** (+1 п.п.), **страх 5** (10-й день ≤ 9). Ширина слабая: за сутки
выросли 52 из 146 монет топ-150, медиана −0.32%. Режим — спад: дневные SMA50/SMA200 ~67.8k/70.5k (цена −30%), SMA50 4ч 50 919 (−4.7%),
SMA20 4ч 46 861 (цена выше на 3.5%). Фигуры (web/patterns.json): новых флагов нет; BTC 4ч поддержка 58 731 и ETH 1д 2 356 — старые пробои вниз,
цели выше цены; цель ETH 4ч (1 451) почти достигнута. Новостного шока и тревог сторожа скорости в docs/inbox нет; прогноз сервера в 10:15 Киев
сменился на «рост, 22%».

**Деривативы (11:27 UTC):** рост стал **настоящим**: тейкеры OKX BTC за 4 ч — **54.7% покупок** (было 49%), OI **+3.1% за 4 ч** при фандинге
**−0.0015%** (ниже 7-дн. +0.0008%) и базисе −0.05% — растёт на открытии позиций, а шорты платят и сидят в минусе. Прокол до 49.3k сбросил
лонги: ликвидировано $0.29 млн лонгов против $0.05 млн шортов. L/S 1.76 (было 1.82). Спотовый стакан OKX ±1% — покупателей на 22% больше,
±2% — ровно. ETH: фандинг −0.0025%, OI +1.5% за 4 ч, тейкеры 54%, L/S 3.04; SOL: фандинг −0.0009%, ликвидировано шортов $0.39 млн.
**Deribit:** перекос путов 10% упал до **13.8** (было 18.4) — страх снижения в опционах уходит, DVOL 74.5, put/call по объёму 1.06.
Hyperliquid: фандинг BTC минусовой, премия −0.03%. ETF BTC: **+$418 млн за 08.12** (после оттоков), за 5 дней −$429 млн; премия Coinbase
−0.05%, Кореи +2.1%. Стейблкоины: +$1.8 млрд за сутки.

**Толпа vs крупные (web/crowd.json, ~11:18 UTC):** Толпа BTC: 63% счетов в лонге (-3.7 п.п. за сутки), крупные — 61% позиций в лонге; 0-й процентиль за 30 дней. Информация, не сигнал.

**Макро и новости.** Фьючерсы S&P **−0.5%**, Nasdaq **−0.9%**, Nikkei −1.1%, VIX **22.7 (+4%)**; DXY 104.77, US10Y 5.00%, US2Y 4.83%,
иена 161.3, Brent $88.1 (−2.9%), золото $3 803 (web/macro.json 11:20 UTC). Крипта растёт против акций. Сегодня ФРС: в цене повышение на 0.25
([Journal Arta](https://journalarta.com/en/2026/12/07/fed-set-to-raise-rates-december-9-next-move-unclear/)); заголовки дня — «BTC держит
$47k против распродажи на Уолл-стрит» ([Crypto Economy](https://crypto-economy.com/bitcoin-defies-wall-street-sell-off-holds-47k)),
«BTC отбился до $48 700 — крупные покупают перед вердиктом ФРС» ([CoinCentral](https://coincentral.com/bitcoin-btc-price-fights-back-to-48700-as-whales-buy-the-dip-before-fed-verdict/)),
«GameStop продала все биткоины» ([Investing.com](https://www.investing.com/news/cryptocurrency-news/bitcoin-steadies-at-47k-with-fed-rate-hike-in-focus-gamestop-dumps-all-its-coins-5075286)),
«$49k на фоне ФРС и квантовых страхов?» ([cryptonews.net](https://cryptonews.net/news/bitcoin/33843641/)). Квантовая тема — без шока:
Ethereum Foundation ставит на квантовую и ИИ-защиту, апгрейд — I кв. 2027 (docs/inbox, 13:16 Киев).

**События 48–72 ч:** ФРС 09.12 19:00 UTC (~7.5 ч; пресс-конференция 19:30; в первый час BTC обычно ±0.7%, в каждом третьем случае >1%),
CPI США 10.12 13:30 UTC (~26 ч), экспирация Deribit 11.12, PPI 15.12.

**Почему так.** На сутки — лонг 52 (было нейтрально 50): сработала моя же заранее записанная граница «выше 48 250 — лонг», и рост теперь не
только на ликвидациях — тейкеры покупают 55%, OI растёт при минусовом фандинге, ETF дал первый приток, перекос путов сжался. Ставлю 52, а не 53:
через 7.5 ч ФРС, и ежедневная проверка п. 394 показала, что выход над максимумом суток в спаде сам по себе роста не обещает (BTC −0.85% на 72 ч).
На 3 дня — нейтрально 50 (было шорт 52), по той же карте: спад и оттоки ETF за неделю против минусового фандинга, страха 5 и толпы на 0-м процентиле —
перевеса нет.

**Сломать картину:** 4ч-закрытие ниже 48 000 — сутки нейтрально; ниже 47 100 — сутки шорт 53, 72 ч шорт 52; 4ч-закрытие выше 49 300 — сутки
лонг 55. Уровни: поддержка 48 250 / 47 600 / 47 100 / 46 800; сопротивление 49 270 / 50 000 / 50 900 (4ч SMA50).

**Счёт:** на сутки 53 из 107 верно (50% — монетка; направленные — в среднем +2.4% по направлению); на 3 дня 63 из 95 (66%, +6.1%).
Новое разрешённое: 08.12 11:36 «сутки нейтрально 50» — BTC +1.69%, ✗ (порог 1.5%); 06.12 11:39 «3 дня шорт 51» — BTC +7.84%, ✗.
На сутки оценка по-прежнему на уровне монетки — уверенность выше 55 не ставлю.

## Ежедневная проверка 09.12 — «пробой максимума суток в нисходящем рынке»: продолжение или откат? (п. 394)

Вопрос — сегодняшний собственный довод аналитика (BTC закрывается выше максимума прошлых 24 ч, оставаясь на −30% под дневной SMA200).
Правила записаны в `scripts/research/range_break_bear.py` до прогона (09.12 07:45 UTC): событие — закрытие часа выше максимума предыдущих 24 ч;
режим DOWN — цена ниже средней 720 часовых закрытий (≈ 30 дней), ALL — без фильтра; выборки с паузой 24 ч; лонг/откат на 24 / 72 ч,
издержки 0.10 %, 4 двусторонние проверки с поправкой ×4, знак одинаковый в обеих половинах 2 лет и у ETH, n ≥ 30.
Прогон — workflow `research-range-break` (данные бирж только в GitHub Actions). **Итог (run 48257108255, данные по 07.12): ни одна из 4 проверок не прошла.** В спаде пробой максимума суток у BTC был 116 раз: лонг на 72 ч **−0.85%** нетто (база спада −0.49%, хуже на 0.36 п.п.), минус в обеих половинах (−0.49% / −1.27%), в плюсе 43%, p·4 = 0.053 — на грани, но мимо; ETH (122 случая) −1.03%. **В 80% случаев цена за сутки закрывалась обратно под пробитым максимумом.** На сутки — около нуля (−0.26%). Вывод для оценки: сегодняшний выход над 48 163 сам по себе роста не обещает — это поддерживает шорт на 72 ч, но не добавляет уверенности (преимущество над простым дрейфом спада мало). Отчёт docs/research/range_break_bear_2026-12-09.md; на ДЕМО ничего.

## Ежедневная проверка 08.12 — «цена глубоко под 4ч-SMA50»: спад продолжается или цена возвращается? (п. 384)

Вопрос — сегодняшний собственный довод аналитика (72 ч шорт держится на режиме спада: BTC −9.8% от SMA50 4ч). Правила записаны
в `scripts/research/deep_below_sma.py` до прогона (08.12 07:35 UTC): признак — закрытие часа ≤ −8 / −12 % от средней 200 часовых закрытий;
выборки с паузой 72 ч; лонг/шорт на 24 / 72 ч, издержки 0.10 %, 4 двусторонние проверки с поправкой ×4, знак одинаковый в обеих половинах
2 лет и на ETH. Запуск — workflow `research-deep-below-sma`; результат — docs/research/deep_below_sma_2026-12-08.md.
**Итог:** ни одна из 4 проверок не прошла (run 48015536511, данные по 06.12). Цена ≤ −8 % от 4ч-SMA50 у BTC встречалась 21 раз (с паузой 72 ч): лонг на 72 ч −0.2 % нетто (база −0.2 %), в плюсе 62 %; на 24 ч +0.6 %. Половины расходятся: до 12.2025 (рост) такие провалы выкупали (+2.8 % за 72 ч, n 11), в 2026 (спад) — продолжали вниз (−3.5 %, n 10); ETH (41 случай) — около нуля. В половине случаев (52 %) за 72 ч был новый минимум на 3 % ниже. Глубже −12 % — 7 случаев, отскок чаще (+1.5 % за сутки), но это мало.
Вывод для склона: «цена далеко под средней» сама по себе направления не даёт — ни в шорт, ни в отскок. 72-часовой шорт держится не на этом, а на ФРС/доходностях и оттоке из ETF; признак остаётся описанием режима, не доводом. Только наблюдение — на ДЕМО-стол нечего переносить.

## Ежедневная проверка 07.12 — «отскок +12 / +18 % от капитуляции»: продолжение или откат? (п. 380)

Вопрос — сегодняшний собственный довод аналитика (BTC уже +18% от минимума 05.12; склон на сутки — лонг). Правила записаны
в `scripts/research/capit_rebound.py` до прогона (07.12 07:40 UTC): контекст — минимум закрытий 72 ч ≤ 85 % максимума предыдущих 7 дней;
событие — первое закрытие часа ≥ +12 / +18 % к этому минимуму; лонг на 24 / 72 ч, издержки 0.10 %, 4 двусторонние проверки
(продолжение или откат) с поправкой ×4, знак одинаковый в обеих половинах 2 лет и на ETH; описательно — медиана отката за 72 ч и доля
возвратов к уровню +6 %. Запуск — workflow `research-capit-rebound` (данные бирж только в GitHub Actions); результат —
docs/research/capit_rebound_2026-12-07.md.
**Итог:** ни одна из 4 проверок не прошла (run 47776610748, данные по 05.12) — у BTC всего 3 таких отскока (+18%: 1), выводов нет. Но все случаи в одну сторону: после +12% от капитуляционного дна BTC за 72 ч −2.6% нетто (0 из 3 в плюсе, медиана отката внутри 72 ч −9%, в 2 из 3 цена возвращалась к уровню +6% от дна); ETH — 11 случаев, 24 ч −3.0%, 72 ч −3.6%.
Вывод для склона: «уже +18% от дна» на истории 2 лет чаще означало откат, чем продолжение — это наблюдение, не правило (мало случаев), но довод против 72-часового лонга 52; оценка 07:29 записана до результата и не меняется, в следующих запусках вес довода «отскок сильный» снижен. Прошедшего нет — на ДЕМО-стол ничего не идёт.

## Ежедневная проверка 06.12 — «пробой последнего понижающегося максимума после глубокой просадки»: продолжение или ловушка?

Вопрос — сегодняшний собственный довод аналитика (в 03:31 склон на сутки снят с шорта из-за пробоя лесенки). Правила записаны
в `scripts/research/lower_high_break.py` до прогона (06.12 07:50 UTC): контекст — минимум закрытий 48 ч ≤ 85 % максимума предыдущих 7 дней;
событие — первое закрытие часа выше максимума предыдущих 12 / 24 ч; лонг на 24 / 72 ч, издержки 0.10 %, 4 проверки с поправкой ×4,
обе половины 2 лет > 0, ETH > 0; описательно — выходные против будней и доля ложных пробоев (закрытие ниже минимума часа пробоя за 24 ч).
Запуск — workflow `research-lower-high` (данные бирж только в GitHub Actions); результат — docs/research/lower_high_break_2026-12-06.md.
**Итог (run 47625681482, данные по 04.12): ни одна из 4 проверок не прошла.** У BTC мало случаев (W12: 11, W24: 7). Пробой максимума 12 ч после просадки −15%: за 72 ч **−1.3%** нетто (хуже базы на 1.1 п.п., отрицательно в обеих половинах), в 64% случаев за сутки цена закрывалась ниже минимума часа пробоя — ложный пробой чаще, чем нет. ETH (38 случаев) −1.4% за 72 ч. Выходные пробои на сутки лучше будних (+2.3% против −2.0%, 5 и 6 случаев) — шум.
Вывод для склона: «лесенка сломана» — не довод за рост; снятие шорта на сутки в 03:31 опиралось на признак, который на истории не работал. Нейтрально на сутки остаётся из-за остальных доводов (шорты в альтах, уходящий опционный страх), вес пробоя в следующих запусках — ноль. Прошедшего нет — на ДЕМО-стол ничего не идёт.

## Ежедневная проверка 05.12 — «после пролива минимум не обновляется 8 ч»: отскок или пауза?

Вопрос — сегодняшний собственный довод аналитика. Правила записаны в `scripts/research/post_flush_stabilization.py` до прогона
(05.12 07:45 UTC): событие — BTC −6% / −8% за 24 ч (1h, 12.2024 → 12.2026); S1 — лонг сразу; S2 — лонг после 8 ч без нового минимума;
S3 — S2 + OI ниже на 10%+ (плечо вычищено); сроки 24/72 ч, издержки 0.10%, 12 проверок с поправкой ×12, обе половины периода > 0,
ETH > 0. Запуск — workflow `research-post-flush` (данные бирж только в GitHub Actions); результат — docs/research/post_flush_2026-12-05.md.

**Итог (run 47496880490, данные по 03.12): ни одна из 12 проверок не прошла.**
- «8 ч без нового минимума» (S2, пролив −6%) — **не признак отскока**: 22 случая, на 72 ч −0.2% (2025–26: −2.9%), в 45% случаев минимум
  за 3 дня переписывали. То есть сегодняшнее затишье само по себе ничего не обещает.
- Покупка сразу после пролива −8% за 24 ч (S1_T8): 9 случаев, все 9 в плюсе за 72 ч, в среднем +5.6% — но случаев меньше порога 15,
  на ETH слабее (+0.75%). Наблюдение, не правило.
- S3 (затишье + вычищенное плечо): 1–2 случая — вывода нет.
Вывод для склона: довод «минимум держится» в 24-часовом лонге 55 опирается на нечто, что на истории не работало; в следующих запусках
вес этого довода снижен. Прошедшего нет — на ДЕМО-стол ничего не идёт.

## Проверка на истории (20.11, 21.11; перепроверки 26.11, 27.11, 29.11, 04.12 и 06.12) — ни одно правило не прошло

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

**Перепроверка 06.12** (те же 9 правил и пороги, данные до 04.12, run 07:33 UTC): **не прошло ни одно**. R5 72 ч без изменений (+2.4% / +0.6%,
p·18 = 0.027, ETH −0.1% — валит проверку ETH); R8 24 ч — 125 эпизодов, 72 ч +1.7% / −0.1%. Сигналы на 04.12: R2, R5, R6, R8 — шорт
(сигнал R5 «толпа в лонгах» тогда был на стороне шорта; сейчас L/S падает). Вывод прежний: ДЕМО-стол не создаётся.

## Счёт попаданий

Журнал начат 19.11 23:45 UTC. Разрешено на 24 ч: 54 из 112 верно (48%); средний ход по направлению +2.05% (54 оценки лонг/шорт). 72 ч: 73 из 112
верно (65%); 62 направленных — в среднем +4.91% по направлению. Оценок с уверенностью ≥ 70 не было. За этот запуск (после пропуска 09.12→16.12) разрешились
все ждавшие оценки 06.12–09.12: на 24 ч 1 из 5 (шорт 08.12 15:31 и 09.12 03:27 — ✗ перед рывком ФРС до 51.1k, лонг 09.12 11:31 — ✗), на 72 ч 11 из 17
(шорт-склоны 07–09.12 в основном ✓ на откате после ФРС). Правило не меняется задним числом.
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
