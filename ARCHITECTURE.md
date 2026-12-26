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
        -> overlay/radar/web_panel (--source, метка D)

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
- detector_settings.json: challenger_enabled (true/false) — состояние кнопки Challenger.
- --source у overlay/radar/web_panel (план): какой файл смотреть.
- .env — не трогать.

## Как добавить детектора
1. Обёртка: читает events_*.jsonl или pbsdk_trades_*.jsonl, пишет entities_live_<name>.json в формате clusters (bot_id, symbol, side, qty, interval, count, last_price, min_price, max_price, ms_str, waiting_price, debt_lots, detector).
2. Флаг в detector_settings.json.
3. --source у потребителей.
4. Метка D в overlay/radar.

## Проверка качества
Только в live, во время торговли. Офлайн-прогоны не используются для решений (только замер железа при необходимости). В overlay/radar кластеры challenger помечаются D; baseline без метки.

## Дедупликация и метка D
- На одном тикере и даже на одной стороне может быть несколько роботов — дедупликация 1-к-1 (жадная), не "если есть похожий — скрыть".
- Ключ группы: symbol + side. Внутри — сопоставление каждый с каждым.
- Близость: qty |a-b| <= max(1, 0.15*max(a,b)); interval |a-b|/max(a,b) <= 0.20. Расстояние = d_qty/qty + d_iv/iv.
- Жадное сопоставление по расстоянию; каждый кластер участвует не более одного раза.
- Дедупликация на стороне challenger (читает entities_live.json, пишет только уникальные в entities_live_interval.json + лог совпадений challenger_matches.jsonl).
- Метка D — только у уникальных кластеров challenger (найденных улучшенным алгоритмом). Baseline без метки. После внедрения алгоритма метка снимается.
- В оверлее D — один символ (места мало), цвет для заметности. В радаре — полное поле detector.

## Отображение (UI)
- overlay: компактно, содержимое ячеек по центру (горизонтально и вертикально), одинаковые отступы; метка D только у challenger; после внедрения — без метки.
- radar: полная информация по кластеру (все поля), без усложнения кода.
- Защита от устаревших данных: overlay/radar не показывают entities_live_interval.json, если updated_ms старше 10 сек.

## Пульт: кнопки
- Start All — поднимает всё, чего не хватает: мост + python-скрипты (snapshot, aggregator, overlay, MAX bot) + challenger (если enabled и файл есть).
- STOP Scripts — гасит только python-скрипты (включая challenger). Мост не трогает.
- Bridge: Start — поднимает только мост (если не запущен).
- Bridge: Stop — останавливает только мост (с подтверждением).
- Radar — открывает окно радара.
- Overlay: Toggle — включает/выключает overlay.
- Challenger: ON/OFF — включает/выключает challenger, состояние в detector_settings.json.
- STOP Scripts и Start All мост не убивают; мост управляется только Bridge: Start / Bridge: Stop.

## Что не трогать
Мост (PbSdkConsole.exe, connectors/bridge/*), .env, core/* без нужды, поисковое ядро без решения.

## Текущее состояние
Ветка clean-no-ethalon, checkpoint-B (2612aba). Удалены: эталон (aniscan, competitor, T-Widgets), TG-бот, старый GUI, мёртвые core-модули, 11 мёртвых tools, тесты, чистильщики, tune_settings. Оставлено намеренно: detectors/, modules/, ai_solution_v1/, connectors/bridge/backend.py, core/robot_detector.py, research/.

## Открытые вопросы
- Гибрид (union) детекторов.
- Примеры логики коллег (research/colleagues/).
## Известные блокеры
- 2026-12-21: мост PbSdkConsole не авторизуется (`Auth failed`, сервер: `Unsupported client version`).
  Причина: CScalp обновлён до 2.12.137.0, а PbSdk в проекте — 0.1.32 (сборка клиента 2.12.101.0).
  Поддержка CScalp сообщила: обновлённый PbSdk ещё не выпущен, точной даты нет; GitHub-репозиторий cscalp-sdk/cscalp-sdk временно закрыт на техработы.
  Следим за каналом https://t.me/cscalpofficial.
  Пока SDK не выйдет: мост не работает, лента/стакан не пишутся, entities_aggregator без новых данных.
  Не зависят от моста: раздвижка MTLR (MOEX ISS), фандинг (ISS).
## Формат ms_str (2026-12-21)
- ms_str — целые миллисекунды со знаком: `+120 -50 skip` (0 = идеальный ритм). Единый формат для aggregator (baseline) и challenger (interval).
- Порог отображения в radar: |x| ≤ 70 → зелёный; ≤ 300 → жёлтый; > 300 или skip → красный.
## Challenger (v13.7) — что сделано без моста (2026-12-22)
- tools/reader.py: читает pbsdk_trades_*.jsonl (tail) -> data/events_*.jsonl + reader_state.json.
- tools/detector_interval.py: обёртка над detectors/interval_robot.py (v13.7).
  - история пишется в data/challenger_history.jsonl (не в robots_history.jsonl);
  - ms_str в миллисекундах (единый формат с aggregator);
  - склейка дробных сделок 60 мс, опция --merge-ms N (0=выкл);
  - waiting_price + debt_lots по лимиту цены (как у aggregator);
  - дедупликация 1-к-1 против data/entities_live.json (жадная, symbol+side, допуски qty ±15%, interval ±20%);
  - пишет data/entities_live_interval.json (только уникальные, detector="interval") + data/challenger_matches.jsonl.
- detectors/interval_robot.py: добавлено поле ms_str в get_active_snapshot (по intervals_ms, мс).
- tools/entities_aggregator.py: get_ms_str теперь возвращает мс (было секунды — исправлено).
- UI: overlay/radar/web_panel — --source baseline|challenger|both (по умолчанию baseline), метка D (interval), в radar .MS красится числом (<=70 зел, <=300 жёлт, >300/skip красн).
- start_all.ps1: кнопка Challenger: ON/OFF, состояние в detector_settings.json.

### TODO для challenger (после live)
- Пред-проверка merge: если сделка уже совпадает с активным роботом — не склеивать (как у коллеги).
- Настройка порогов (min_repeats, interval_tolerance и т.п.) — только по live.
- Отдельные детекторы: разнолот [РЛ], [БЛ], [СП], [КБ], обновляшки, айсберги.

## Очистка старых данных
- tools/cleanup_old.py: белый список (pbsdk_trades_*, tbank_trades_*, orderbook_*, events_*), возраст > N дней; по умолчанию dry-run; чёрный список — истории, positions, funding, entities_live, bridge_state, конфиги. Вкладка «Очистка» в оболочке.

## Источники данных (bridge / tbank)
- Мост (bridge): PbSdkConsole.exe -> data/pbsdk_trades_*.jsonl, orderbook_*.jsonl. Нужен для торговли/позиций (bridge_state.json).
- Источник (tbank): connectors/tbank/stream_client.py -> data/tbank_trades_*.jsonl (лента T-Invest, без CScalp).
- Переключатель: detector_settings.json -> active_source ("bridge"|"tbank"); кнопка «Источник: Мост/T-Банк» (bridge_controller.set_active_source).
- Детекторы (entities_aggregator, detector_interval) читают активный файл по active_source.
- Мост при tbank не останавливается (торговля/позиции); его лента детекторами игнорируется.


## Оболочка (tools/shell.py)
- Окно «Приблуда — панель управления», тёмная тема, вкладки: Пульт, Фандинг, Очистка, Арбитраж, Радар, Оверлей, Веб, Инструкция.
- Инфополоса (над вкладками): мост (ок/не отвечает/битый), Мечел (спред MTLR–MTLRP, порог 3 ₽). Цвет: обычный / жёлтый / красный.
- Трей pystray: крестик → в трей; меню «Показать»/«Выход».
- Кнопки «Пульт»: ▶ Запустить всё (при tbank поднимает stream), ⏹ Остановить скрипты (мост не трогает), Мост: старт/стоп, Кандидат: ВКЛ/ВЫКЛ, Источник: Мост/T-Банк, Источник: старт/стоп.
- Фандинг: все вечники + мои позиции; ⟳ Обновить → funding_scraper.py (ISS SWAPRATE, 64 вечника); гистограмма +/- по дням.
- Очистка: ручная (см. ниже) + секция бэкапов конфигов.
- Арбитраж: arb_pairs.json, PairTracker (спред+EMA+отклонение), сигнал |dev|≥threshold; ⟳ + Авто 5с; макс/мин спред за день, число выходов, время посл. выхода; кнопка «Скачать» (CSV).
- Оверлей: встроен через tools/overlay_panel.py; полоски — Toplevel поверх.
- Веб: web_panel.py subprocess, LAN URL, выбор источника, QR (segno), кнопки браузеров (Chrome/Edge/Яндекс).
- Иконка: assets/ (ico+jpg) для ярлыка «Приблуда».
- Скачивание: все кнопки «Скачать» пишут в папку «Загрузки» пользователя (winreg User Shell Folders → fallback ~\Downloads).


## T-Bank Stream
- connectors/tbank/stream_client.py: лента T-Invest (t_tech.invest), пишет data/tbank_trades_*.jsonl (формат = pbsdk_trades).
- Запуск/стоп: bridge_controller.start_tbank/stop_tbank (idempotent).
- В T-Invest нет позиций/баланса (только токен на чтение) — позиции/баланс/торговля через мост.

