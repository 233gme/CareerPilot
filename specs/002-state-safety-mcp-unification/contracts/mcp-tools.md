# Contract: Unified CareerPilot MCP Tool Surface

Единый FastMCP-сервер `packages/careerpilot-mcp` предоставляет инструменты Hermes. Паритет — SC-006/FR-008: 100% функций обеих платформ, за исключением решений аудита паритета LinkedIn от 2026-12-16 (ниже).

## Решения аудита паритета LinkedIn (2026-12-16)

1. `POST /upwork/search` — неработающая устаревшая заглушка (всегда `success=false`, error "upwork-mcp server required"); **не переносится** в LinkedIn-набор; Upwork-поиск относится к Upwork Adapter (существующий инструмент `upwork_search_jobs`).
2. Поле `filtered` в ответе поиска — всегда пусто, функциональности не несёт; **исключено** из нового MCP-контракта.
3. `GET /health` — **не создаётся** как MCP-инструмент; `http_alive :8932` в `careerpilot.sh status` заменяется проверкой готовности нового CareerPilot MCP с учётом выбранного транспорта.
4. Изменение контракта search-инструментов: dedup side-effect (запись `dead_urls.json` через `_apply_dedup`) **удалён** — инструменты не пишут в общие хранилища (FR-010/Q3); дедуп-ответственность перенесена в core/pipeline.

## Решение пользователя об исключении восьми legacy Upwork-инструментов (2026-12-17)

Исключены из MCP-контракта (**EXCLUDE**), не регистрируются в `careerpilot-mcp`:
`upwork_get_conversation`, `upwork_send_message`, `upwork_get_unread_count`,
`upwork_get_contracts`, `upwork_get_contract_details`, `upwork_get_work_diary`,
`upwork_check_session`, `upwork_close_session`.

Правила фиксации:
1. MCP-контракт остаётся на 19 инструментах (15 Upwork + 4 LinkedIn); SC-006 считается выполненным при подтверждённом паритете этих 19 инструментов.
2. Реализации восьми инструментов в `packages/adapter-upwork` (`tools/messages.py`, `tools/contracts.py`, `browser/auth.py`, `browser/client.py`) НЕ удаляются и НЕ изменяются: исключение из контракта не означает удаление библиотечной функциональности; повторный ввод в контракт возможен только отдельным решением пользователя.
3. Отправка сообщений (`upwork_send_message`) и управление контрактами/work diary не входят в текущий scope CareerPilot; сессии Chrome (`check/close_session`) устарели относительно стека Opera CDP (`ensure_opera.py`).
4. Удаление legacy-пакетов (T042) не лишает эти функции: код остаётся в адаптере вне MCP-реестра.

## Upwork-набор (имена сохранены без изменений)

| Инструмент | Источник (существующий) | Назначение |
|------------|------------------------|------------|
| `upwork_search_jobs` | upwork-mcp server.py:63 | поиск вакансий Upwork |
| `upwork_filter_jobs` | server.py:101 | hard-фильтры + Match; pending НЕ добавляется сервером (добавляет core при fetch) |
| `upwork_get_job_details` | server.py:114 | детали вакансии |
| `upwork_list_job_links` | server.py:127 | список ссылок |
| `remote_ok_fetch` | server.py:150 | RemoteOK |
| `weworkremotely_fetch` | server.py:170 | WeWorkRemotely |
| `all_remote_boards_fetch` | server.py:190 | оба remote-борда |
| `upwork_get_my_profile` | server.py:207 | профиль |
| `upwork_get_connects_balance` | server.py:217 | баланс connects |
| `upwork_get_profile_stats` | server.py:226 | статистика профиля |
| `upwork_get_proposals` | server.py:240 | список proposals |
| `upwork_get_proposal_details` | server.py:255 | детали proposal |
| `upwork_submit_proposal` | server.py:266 | отправка proposal (внешняя write-операция) |
| `upwork_withdraw_proposal` | server.py:291 | отзыв proposal |
| `upwork_get_messages` | server.py:307 | сообщения |

## LinkedIn-набор (4 инструмента; MCP-именование по эндпоинтам :8932)

| Инструмент | Источник (существующий HTTP) | Назначение |
|------------|------------------------------|------------|
| `linkedin_search_jobs` | POST /jobs/search | пагинированный поиск (guest API) |
| `linkedin_search_jobs_direct` | POST /jobs/search-direct | одностраничный поиск |
| `linkedin_get_job_details` | POST /jobs/details | детали вакансии |
| `linkedin_filter_job` | POST /jobs/filter | hard-фильтр одной вакансии |

## Таблица паритета старых LinkedIn endpoints → новые инструменты

| Старый endpoint | Новый MCP tool | Статус | Решение / изменение контракта |
|-----------------|----------------|--------|-------------------------------|
| `GET /health` | — | MISSING (заменён) | не создаётся как инструмент; probe в `careerpilot.sh status` заменяется проверкой готовности нового MCP |
| `POST /jobs/search` | `linkedin_search_jobs` | CHANGED | параметры сохранены; dedup side-effect удалён; поле `filtered` исключено |
| `POST /jobs/search-direct` | `linkedin_search_jobs_direct` | CHANGED | параметры сохранены; dedup side-effect удалён; поле `filtered` исключено |
| `POST /jobs/details` | `linkedin_get_job_details` | FULL | без изменений контракта |
| `POST /jobs/filter` | `linkedin_filter_job` | FULL | без изменений контракта |
| `POST /upwork/search` | — | исключён | неработающая заглушка; Upwork-поиск = `upwork_search_jobs` (Upwork Adapter) |

Итог паритета: 6 старых endpoints — FULL 2, CHANGED 2, MISSING/заменён 1, исключён 1; PARTIAL 0, UNKNOWN 0.

## Правила

- Инструменты не пишут в общие хранилища напрямую: запись очереди/seen выполняется только core через store-layer под global lock (FR-010); `upwork_filter_jobs`/`linkedin_filter_job` возвращают решение без side-effects в хранилища.
- Сигнатуры существующих инструментов Upwork сохраняются (паритет вызовов); параметры LinkedIn-инструментов соответствуют полям существующих Pydantic-моделей (`SearchRequest` без результата-`filtered`, `JobDetailsParams`, `FilterRequest`).
- Семантика ошибок сохраняется: сбой источника возвращает результат с `success=false`/error, без необработанного исключения (паритет поведения «HTTP 200 + success=false» старого API).
- Операционный readiness нового MCP обеспечивается проверкой в `careerpilot.sh status` (замена `http_alive :8932`), а не MCP-инструментом.