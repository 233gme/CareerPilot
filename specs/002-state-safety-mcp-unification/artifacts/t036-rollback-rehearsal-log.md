# T036 — Лог изолированной репетиции rollback (2026-12-17)

СТАТУС: **УСПЕШНА** — последовательность исполнима целиком в изоляции; production не затронут;
временные копии удалены; commit не создан. T036 отмечена `[X]` в tasks.md.

## Изолированная среда
- Каталоги: `/tmp/t036_env/` (копии пакетов `packages/upwork-mcp` и `packages/linkedin-mcp` из
  текущего Git working tree), `/tmp/t036_cfg/` (временный `CAREERPILOT_CONFIG_DIR`: Filters-
  fixtures UPWORK/WWR/MATCH + пустые stores pending/scores/dead_urls/resolved + runs/),
  `/tmp/t036_cron_tick.log` (лог cron-эквивалента).
- Порты: новый MCP изолированно **:8951**; старый upwork MCP **:8952**; старый linkedin **:8953**.
  :8931/:8932 и production-порты readiness не использовались.
- Запуск копий: `PYTHONPATH=<копия>/src` перед venv проекта (проверено: `upwork_mcp.server.__file__`
  и `server.__file__`/`linkedin_mcp.tools.jobs.__file__` указывают на `/tmp/t036_env/...`).
- State-данные: только необходимые — пустые эквиваленты stores + fixtures-фильтры; production
  state не копировался и не читался.

## Последовательность и результаты
| Этап | Действие | Результат |
|---|---|---|
| S1 | Запуск изолированного нового MCP :8951 (`careerpilot_mcp.server --http --port 8951`, `CAREERPILOT_CONFIG_DIR=/tmp/t036_cfg`) | readiness: `list_tools()` = **19 инструментов** |
| S2 | Остановка ТОЛЬКО изолированного нового MCP (kill pid 21014) | `pgrep careerpilot_mcp.server` пуст |
| S3 | Восстановление старого стека из копий: upwork MCP `:8952` (`python -m upwork_mcp.server --http --port 8952`), linkedin `:8953` (uvicorn на `server.app` из копии) | readiness: старый upwork MCP `list_tools()` = **23 инструмента**; linkedin `/health` = **HTTP 200** |
| S4 | Восстановление прежних интерфейсов старого стека | linkedin routes: `/health, /jobs/details, /jobs/filter, /jobs/search, /jobs/search-direct, /upwork/search` (полный старый набор); старый upwork MCP- surface на :8952 |
| S5 | Восстановление изолированного cron-эквивалента (one-shot tick: sleep 3 → probe `/health` → лог → exit; настоящий cron НЕ регистрировался) | `/tmp/t036_cron_tick.log`: `cron-tick linkedin /health=200`, `cron-tick isolated scheduler ok (real cron NOT registered)` |
| S6 | Проверка работоспособности восстановленного старого стека | POST `:8953/jobs/filter` → `{"success":true,...}` (decision; reason «LINKEDIN.md not found» — среда: фикстура отсутствует в временном конфиге, endpoint работоспособен); вызов `upwork_filter_jobs` через старый MCP :8952 → `isError=False`, decision |
| S7 | Удаление временной среды и копий | `rm -rf /tmp/t036_env /tmp/t036_cfg /tmp/t036_cron_tick.log`; каталоги отсутствуют; изолированные процессы остановлены; порты 8951/8952/8953 свободны |

## Доказательства работоспособности старого стека
- Старый upwork MCP: 23 инструмента зарегистрированы; вызов `upwork_filter_jobs` успешен.
- Старый linkedin HTTP: `/health` 200; полный набор старых routes в `/openapi.json`;
  `/jobs/filter` возвращает decision.
- Cron-эквивалент: тик выполнен и залогирован изолированно.

## Неизменность production
- `~/.hermes/config.yaml`: sha256 до/после идентичен (зафиксирован в `/tmp/t036_cfg_hash_before.txt`,
  diff пуст).
- Production old MCP (:8931/:8932) не запускались/останавливались: `pgrep` пуст до и после.
- Production state: не читался и не изменялся (временный конфиг — пустые stores).
- Рабочий репозиторий: изменения в `packages/upwork-mcp|linkedin-mcp` равны baseline T030
  (18 files, 100 insertions / 2690 deletions — shims/pyproject); T036 не добавлял правок в repo
  (копии жили в /tmp).
- Git commit не создан; `git revert` не выполнялся.

## Блокеры
Не обнаружены: все этапы выполнены безопасно и достоверно; имитация не использовалась
(реальные процессы, реальные интерфейсы, реальные вызовы).

## Ограничение среды
- Opera/CDP не запускался: браузер-зависимые вызовы старого стека не проверялись в этом тике
  (проверены MCP-surface и HTTP-интерфейсы + чистые filter-вызовы); live-браузерные вызовы
  остаются в зоне T039 (изолированный live-smoke).

## Подтверждение завершения фоновых сессий (post-rehearsal)
- Три фоновые сессии изолированных процессов завершились штатно по команде S7: proc_c60d46380294
  (новый MCP :8951) — exit 143 (SIGTERM); proc_eb1a8f9c8a8b (старый upwork :8952) — exit -15;
  proc_5d009bd59f05 (старый linkedin :8953) — exit -15. В логах uvicorn/MCP виден
  `ClosedResourceError` при shutdown — следствие обрыва клиентского соединения при kill,
  не дефект репетиции; graceful shutdown всех трёх процессов завершён («Application shutdown
  complete»).