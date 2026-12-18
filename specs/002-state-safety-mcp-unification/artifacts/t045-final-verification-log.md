# T045 — Финальный регресс и отчёт (2026-12-17)

СТАТУС: **ВЫПОЛНЕН ЧАСТИЧНО — BLOCKER F1**; T045 остаётся открытой (`[ ]`) до решения
пользователя по F1. Все остальные обязательные проверки подтверждены.

## 1. Предварительные проверки
- T042/T043/T046 — `[X]` подтверждены; Git baseline сохранён (54 записи, `/tmp/t045_git_before.txt`).
- Production baseline до проверок: MCP :8933 LISTEN (PID 23392/обёртка 23133); cron
  `90a786702564` `[active]`, schedule `interval 90m`, prompt sha256 `a77a4648b9a4304b`;
  :8931/:8932 свободны.

## 2. Regression suite
- Команда: `uv run pytest -q -rs` → **276 passed, 10 skipped, 0 failed** (идентично T042/T046).
- Причины skips (все ожидаемые): 4× privacy-гейт opt-in (`CAREERPILOT_PRIVACY_GATE != 1`);
  6× legacy-паритет/shim-тесты skip (legacy-пакеты удалены в T042 / исключены из workspace в
  T046 — сравнение со старым сервером невозможно; паритет подтверждён в T024/T025 и изолированно
  в T035/T038). Новых регрессий нет.
- Архитектурные проверки: `scripts/test_store_layer_centralization.py` +
  `scripts/test_run_e2e_shim.py` — в составе suite green; `packages/adapter-upwork/tests/
  test_no_old_mcp_import.py` green (skip только shim-тест).
- Privacy: `CAREERPILOT_PRIVACY_GATE=1 pytest scripts/test_privacy_scan.py` → 4 passed;
  `bash scripts/check_privacy.sh` → **rc 0**.

## 3. Quickstart 1–8 (по отдельности)
| # | Сценарий | Проверка | Результат |
|---|---|---|---|
| 1 | Базовый suite | полный regression | 276/10/0 — green |
| 2 | Защита оценок при prune (SC-003) | `pytest packages/filtering/tests/test_scores.py -k prune` | 1 passed |
| 3 | Двухпроцессный contention (SC-002) | `pytest packages/store-layer/tests -q` | 30 passed |
| 4 | Crash-injection (SC-001/007) | `pytest scripts/test_runs_lifecycle.py -q` | 16 passed (вкл. crash-точки) |
| 5 | Карантин и ротация (SC-005/009/010) | тот же lifecycle-набор | 16 passed |
| 6 | Recovery sweep (SC-004) | тот же lifecycle-набор | 16 passed |
| 7 | Паритет MCP (SC-006/007) | `pytest .../test_tools_parity.py .../test_parity*.py -q` | 6 passed, 5 skipped (legacy absent); изолированный прогон T035/T038: 19 tools, вызовы ok |
| 8 | Миграционный гейт (SC-008/FR-012) | inventory 0 вне store-layer (centralization-test), Hermes-совместимость (T035), репетиция отката (T036), остановка старых + пауза cron (T037), readiness-замена `careerpilot_mcp_alive` в `careerpilot.sh:26,90`, переключение (T038), Hermes config не изменялся | **BLOCKER F1** (см. ниже) |

Ограничения сценариев: live-браузерные вызовы ( Opera CDP) не выполнялись (запрет реальных
действий); сценарий 7 паритет со СТАРЫМ сервером недоступен после T042 (skip задокументирован).

## 4. Production state и hashes
- MCP :8933: процесс жив (PID 23392), readiness `initialize` ok, **19 tools** == контракт
  (проверка 12:21 UTC, без перезапуска).
- Cron: `[active]`, schedule `interval 90m`, prompt sha `a77a4648b9a4304b` — неизменен.
- :8931/:8932 — свободны; старые процессы отсутствуют.
- Production state-файлы: **hydrated** (cron-прогон после возобновления T041: run `2026-12-17_14-05`
  local, записи 11:13–11:14 UTC — легитимная production-активность, не действие аудита);
  JSON валиден во всех четырёх файлах (`pending/scores/dead_urls/resolved` — parse ok);
  runs-каталог: 33 прогона.
- **Baseline T001 (хеши): НЕ ПОДТВЕРЖДЁН как «без изменений» и не ожидаемо** — state легитимно
  изменён cron-прогоном после T038/T041; сравнение с baseline T001 теряет смысл как проверка
  «неизменности». Целостность подтверждена иначе: валидность JSON + согласованность mtime с
  cron-прогоном. Гидратация файлов аудitom не выполнялась (файлы уже были hydrated cron'ом;
  выполнены только metadata-чтение, хеширование и parse).

## 5. BLOCKER F1 (причина открытой T045)
- `scripts/careerpilot.sh` `cmd_start` (строки ~40–52) всё ещё запускает legacy-пакеты:
  `uv run python -m upwork_mcp.server --http --port $UPWORK_PORT` и
  `packages/linkedin-mcp/src/server.py` — после удаления T042 команда `careerpilot.sh start`
  нерабочая (ModuleNotFoundError / missing path). Это устаревшая ссылка на удалённые пакеты в
  runtime-скрипте; сценарий 8 Quickstart включает `careerpilot.sh start` в последовательность
  репетиции → команда неконсистентна с текущей архитектурой.
- Связанное замечание F2: privacy-скан T043 покрывал `packages/*/src` и `scripts/*.py`, но не
  `*.sh` — пробел сканирования, покрывающий именно F1.
- Исправление (переписать `cmd_start` на запуск единого MCP, обновить комментарии/строки 4/22) —
  изменение кода вне scope проверки T045; требуется отдельное разрешение пользователя.

## 6. Изменённые файлы и Git
- Новый: этот лог; `tasks.md`: Notes-строка о статусе T045 и блокере F1 (задача остаётся `[ ]`).
- Код/тесты/конфигурации не изменялись; commit/push нет; production MCP/cron/Hermes config не
  тронуты; fetch/scoring/report не выполнялись; `_archive` не тронут; read-only режим подтверждён
  (записаны только лог и статус задачи).