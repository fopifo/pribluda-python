# HANDOFF — pribluda-python

Скринер торговых роботов MOEX (скальпер).
Репозиторий: https://github.com/fopifo/pribluda-python.git

## Ветка и состояние
- Ветка: `clean-no-ethalon`
- Точка отсчёта: `103738f` «Точка отсчёта» (main / origin/main)
- Последний коммит: `de61b0b` — feat(paper): positions, PnL (gross/net), commission, equity/drawdown per account, trades/events/equity/sessions.jsonl

## Что сделано
### Этап A — убраны живые ссылки на эталоны
- `bot.py` (MAX-бот): удалён `tw_watchdog` (константы 48–50, функция 420–448, регистрация 976). Остальное живо: фандинг, мост, торговля, спреды, спуф, меню.
- `gui/tabs/stats/stats_tab.py`: убран `COMP` (`competitor_history.jsonl`).
- `start_all.ps1`: убраны служба TW Server, вкладки bridge.html (8765) / aniscan.ru, чтение `tw_robots_*` / `aniscan_robots_*`, строка `Robots: TW=...`; исправлены `$.CommandLine`→`$_.CommandLine`, `$.ProcessId`→`$_.ProcessId`; `Open-ChromeTabs` оставлен только под `status.tbank.ru`.

### Этап B — удалено мёртвое
- Блок 1 (коммит `23cd7b9`, 24 файла, 3017 удалений): эталонные данные и скрипты — `tools/aniscan_*`, `tools/tw_server.py`, `tw_ws_probe.py`, `clean_tw_robots.py`, `check_ethalon.py`, `check_min_qty_vs_ref.py`; `research/compare_aniscan_*`, `tw_compare.py`, `tw_fn_summary.py`, `replay_etalon_tape.py`, `research/t-widgets/`, `research/aniscan/`.
- Блок 2: удалены `integrations/tg_bot/` (TG-бот) и `modules/leader_monitor.py` (окно «Поводыри рынка» — мёртвое). `integrations/funding_iss.py` оставлен — используется только старым GUI.

### Paper engine (`tools/paper_engine.py`) — коммит `de61b0b`
- `open_position(rid, qty, price, reason)` → `(True, None)`
- `close_position(rid, price, reason)` → `(True, None)`
- `account_equity(acc)` → {equity, capital, realized, unrealized, peak, drawdown_rub, drawdown_pct, max_drawdown_pct}
- `append_equity_snapshot(acc)`
- PnL gross/net, комиссия; логи в trades/events/equity/sessions.jsonl.
- Проверка: open 100 → equity 35000.0; close 101 → equity 34998.74, realized −1.26 (комиссия), drawdown_rub 1.26, drawdown_pct 0.004.

## Живое (не трогать)
- Мост: `bridge_src/.../PbSdkConsole.exe`, `connectors/bridge/*`, `core/*` — неприкосновенно.
- Детекторы: `detectors/*`, `modules/*`.
- `tools/snapshot_positions.py`, `tools/entities_aggregator.py`, `tools/overlay.py`, `tools/radar.py`.
- `bot.py` — MAX-бот. `.env` — не трогать.
- Live-данные: `pbsdk_trades_*`, `orderbook_*`, `entities_live.json`, `robots_history.jsonl`, `positions_*`.

## Мёртвое (удалить в этапе B)
- `gui/` целиком (старый GUI с вкладками) + `integrations/funding_iss.py`.
- Эталонные тесты: `tests/test_interval_robot.py` (8 падений — устарел под v13.7: report_min_repeats=8 vs min_repeats=2), `tests/test_volume_spike.py` — удалить/переписать.
- `ai_solution_v1/` и `pipeline_validate.py` — офлайн-контур (ссылались на aniscan; данные удалены) — решить.
- Прочий мусор по списку пользователя.

## Принципы изоляции
- Мост — отдельный процесс; не трогать его файлы и порядок запуска.
- Оверлей, радар, MAX-бот, новый GUI — отдельные процессы, не роняют друг друга.
- `start_all.ps1` (пульт) — всё запускается через него; потом переделать. Ранее были баги (строка 124 с литеральными `r`n, `$.CommandLine`) — частично исправлено.

## Тесты
`python -m pytest tests/ -q` → `8 failed, 24 passed`; все 8 — `tests/test_interval_robot.py` (не наши: расхождение версии детектора и тестов).

## Следующие шаги
1. Этап B, блок 3: удалить `gui/` + `funding_iss.py`; проверить, что `main.py` не тянет `gui/`.
2. Решить по `test_interval_robot.py`, `test_volume_spike.py`.
3. Решить по `ai_solution_v1/` / `pipeline_validate.py`.
4. Развитие paper engine: интеграция с детекторами, стопы/тейки, несколько позиций, статистика/дашборд, unit-тесты.
5. Улучшение поиска роботов (главная цель), MAX-бот, радар/оверлей; изоляция моста.

## Как продолжить в новом чате
«Прочитай HANDOFF.md и PROJECT_NOTES.md. Ветка clean-no-ethalon, последний коммит de61b0b (paper_engine). Продолжаем с этапа B, блок 3: удалить gui/ и funding_iss.py, проверить main.py. Работаем по одной команде: блокнот → код → запуск → хвост.»
- Автообновление по воздуху (tools/auto_update.py + start_all.bat): автоматическая проверка и загрузка свежих файлов из ветки clean-no-ethalon при запуске без перезаписи .env и data/.

- **Живая проверка статуса торгов Мосбиржи (tools/shell.py):** инфополоса раз в минуту запрашивает реальный статус торгов (TRADINGSTATUS) через MOEX ISS (будни с 07:00, ДСВД выходного дня с 10:00, клиринги и ночь); когда биржа закрыта, выводится нейтральное сообщение «торги закрыты (Мосбиржа)».
