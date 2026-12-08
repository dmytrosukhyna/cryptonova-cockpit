# CRYPTO NOVA cockpit — read first

**Цены и свечи — только из файлов репозитория (web/candles.json, web/markets.json, web/public_real.json; фигуры — web/patterns.json; факторы — web/factors.json). Никогда не вызывать WebFetch/curl к биржам (okx.com, binance.com и т.п.) из сессии — это запросы разрешений владельцу. Если файл старше 20 минут — написать "данные старые (возраст N мин)" и всё равно использовать последнюю цену, не выдумывать.**

Every session starts here. **The single source of truth for what trades real money, what is paper, and who does what is
[docs/SYSTEM_MAP.md](docs/SYSTEM_MAP.md).** If a report or memory contradicts it, check the live state named there and trust that.

- Real money: whale copies (paused) + the real DCA pilot (`dca_real_1202`, since 02.12.2026) + the «Уровни» sleeve (`cn_system_1204`, since 08.12.2026) + spot (no sells). There IS own trading (DCA, levels).
- Paper: the Уровни desk itself (its new entries are mirrored by the real sleeve), the levels lab, Gerchik, QM, DCA d1–d4, k547/k526/k21, weekend, the factory, the scout B column, «Пробой вниз · шорт», «Пробой BTC → альты», «Ситуация сейчас», «Импульс BTC → рынок». Server watchdogs: news shock (2 min), price velocity (1 min).
- Real-risk changes need the owner's explicit yes (a key in config/owner_overrides.json). Public framing: «система CRYPTO NOVA AI».
- Tests: `python3 tests/run.py`. Never commit secrets. No pushes during posting slots (08–10, 11–13, 15–17, 21:30–23:00 Kyiv).
