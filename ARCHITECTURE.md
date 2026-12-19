# ARCHITECTURE.md — Приблуда на python

> Правило: любой коммит, меняющий потоки данных, форматы файлов или состав процессов, обязан обновить этот файл в том же коммите.

## Назначение
Поиск торговых роботов по ленте MOEX. Мост PbSdk — неприкосновенен. MAX-бот — отдельная ветка (мост, фандинг, торговля, спреды).

## Железо
i7-2630QM (4 ядра/8 потоков, 2.0 GHz), 8 ГБ RAM, Windows 10, SSD 224 ГБ.
Лимиты: baseline-детектор всегда; challenger — по требованию/на подмножестве тикеров; Chrome не запускать; читатель — один процесс.

## Потоки данных (сейчас)
PbSdkConsole.exe (мост) -> data/pbsdk_trades_*.jsonl, data/orderbook_*.jsonl
  -> tools/entities_aggregator.py -> data/entities_live.json
     -> tools/overlay.py, tools/radar.py, tools/web_panel.py
  -> ai_solution_v1/* (офлайн), tools/morning_report.py, tools/check_all.py, research/*
MAX-бот (bot.py) читает bridge_state.json и пишет trade_commands.jsonl.

## Потоки данных (цель)
PbSdkConsole.exe -> файлы моста
  -> tools/reader.py (отдельный процесс): пишет data/events_*.jsonl + reader_state.json
     -> entities_aggregator (baseline) -> data/entities_live.json
     -> detector_interval (challenger) -> data/entities_live_interval.json
        -> overlay/radar/web_panel (--source, метка DET)

## Компоненты
- Мост: bridge_src/.../PbSdkConsole.exe, connectors/bridge/*. Не трогать.
- Читатель (план): tools/reader.py. Один процесс.
- Детекторы: baseline — tools/entities_aggregator.py (сейчас показывает); challenger — detectors/interval_robot.py (v13.7), обёртка tools/detector_interval.py (план); офлайн — ai_solution_v1/* (не в live).
- Потребители: tools/overlay.py, tools/radar.py, tools/web_panel.py.
- MAX-бот: bot.py (мост, фандинг, торговля, спреды).
- Лаунчер: start_all.bat -> start_all.vbs -> start_all.ps1.
- Утилиты: snapshot_positions, morning_report, check_all, pulse_check, system_health_check, inventory, make_dump, alor_*, set_tolerance, end_of_day, iss_quotes_sync, funding_scraper.

## Файлы данных
- data/pbsdk_trades_YYYY-MM-DD.jsonl — лента (мост).
- data/orderbook_YYYY-MM-DD.jsonl — стакан (мост).
- data/entities_live.json — кластеры baseline.
- data/entities_live_interval.json — кластеры challenger (план).
- data/events_YYYY-MM-DD.jsonl — нормализованные события (план).
- data/bridge_state.json, trade_commands.jsonl, spoof_live.jsonl, robots_history.jsonl, positions_*.json, funding_*.json, overlay_layout.json.
- output/ — отчёты, логи.

## Переключатели
- detector_settings.json (план): какие детекторы запускать (aggregator/interval/both).
- --source у overlay/radar/web_panel (план): какой файл смотреть.
- .env — не трогать.

## Как добавить детектора
1. Обёртка: читает events_*.jsonl или pbsdk_trades_*.jsonl, пишет entities_live_<name>.json в формате clusters (bot_id, symbol, side, qty, interval, count, last_price, min_price, max_price, ms_str, waiting_price, debt_lots, detector).
2. Флаг в detector_settings.json.
3. --source у потребителей.
4. Метка DET в overlay/radar.

## Проверка качества
Только в live, во время торговли. Офлайн-прогоны не используются для решений (только замер железа при необходимости). В overlay/radar каждый кластер помечается детектором: agg / int / both.

## Что не трогать
Мост (PbSdkConsole.exe, connectors/bridge/*), .env, core/* без нужды, поисковое ядро без решения.

## Текущее состояние
Ветка clean-no-ethalon, checkpoint-B (2612aba). Удалены: эталон (aniscan, competitor, T-Widgets), TG-бот, старый GUI, мёртвые core-модули, 11 мёртвых tools, тесты, чистильщики, tune_settings. Оставлено намеренно: detectors/, modules/, ai_solution_v1/, connectors/bridge/backend.py, core/robot_detector.py, research/.

## Открытые вопросы
- Гибрид (union) детекторов.
- Примеры логики коллег (research/colleagues/).
- Метки DET в overlay/radar.