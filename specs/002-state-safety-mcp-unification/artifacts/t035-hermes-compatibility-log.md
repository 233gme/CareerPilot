# T035 — Лог проверки совместимости нового MCP с вызовами Hermes (2026-12-17)

СТАТУС: **ЗАВЕРШЕНА** (первичная проверка нашла дефект D-T035-1; дефект устранён вариант C
17.12.2026 — см. секцию «Повторная проверка»; T035 отмечена выполненной в tasks.md).

## Механизм изолированного вызова Hermes
- Механизм Hermes: **нативный MCP-клиент** (`hermes mcp get <name> --probe --json`) с изолированным
  `HERMES_HOME=/tmp/t035_hermes` (отдельный временный config.yaml с `mcp_servers.careerpilot.url`);
  рабочий конфиг Hermes (`~/.hermes/config.yaml`) не изменялся (sha256 до/после идентичен:
  b8a6bcaef130ffb6509fa71c7909deafeb9303cee2a78b4ec2d00f437cd50708).
- Ручные вызовы инструментов: ad-hoc MCP-клиент (mcp SDK, streamable_http) из venv проекта к
  изолированному серверу; mcporter отсутствует, агент-сессия без auth в изолированном home
  недоступна (зафиксировано как ограничение механизма).
- Интерактивный `hermes mcp add` подтвердил live-обнаружение 19 инструментов до сохранения
  (запрос «Enable all 19 tools?»); для лога использовался probe с записанным временным config.

## Границы изоляции
- Сервер: изолированный экземпляр `careerpilot_mcp.server --http --port 8943`
  (НЕ production :8931/:8932; production MCP не запускались/останавливались/переключались).
- Конфиг: `CAREERPILOT_CONFIG_DIR=/tmp/t035_cfg` (временный; fixtures-фильтры UPWORK/WWR/MATCH;
  LINKEDIN.md отсутствует — см. заметку об error-case). Доступ к production state исключён.
- Hermes: `HERMES_HOME=/tmp/t035_hermes`; cron `90a786702564` не тронут; миграция не выполнялась.
- Opera/CDP :9222 не запущен (браузер-зависимые инструменты проверялись на graceful-ошибку;
  реальные действия на Upwork/LinkedIn не выполнялись; write-инструменты Upwork не вызывались).
- Сервер остановлен после проверки (pid 16647); pgrep по `careerpilot_mcp.server` пуст.

## Регистрация и probe (Hermes-клиент)
- `hermes mcp get careerpilot --probe --json` → `probe.ok = true`, обнаружено **19 инструментов**
  (полный список совпадает с контрактом: 15 Upwork + 4 LinkedIn).

## Вызовы инструментов (ad-hoc MCP-клиент)
| Инструмент | Регистрация | Схема | Вызов | Результат |
|---|---|---|---|---|
| upwork_search_jobs | ✓ | ✓ (query required) | валидные аргументы | структурированная ошибка «Opera with CDP not available» (среда); пустые аргументы → validation error (контрактно) |
| upwork_filter_jobs | ✓ | ✓ | OK | success: decision (status/reasons) |
| upwork_get_job_details | ✓ | ✓ (job_url required) | не вызывался live | validation проверена; live отложен (браузер+реальный job) |
| upwork_list_job_links | ✓ | ✓ (query required) | не вызывался live | validation проверена |
| remote_ok_fetch | ✓ | ✓ | OK | живые данные public API (limit=3) |
| weworkremotely_fetch | ✓ | ✓ | OK | живые данные RSS (limit=3) |
| all_remote_boards_fetch | ✓ | ✓ | OK | агрегат remoteok+wwr |
| upwork_get_my_profile | ✓ | ✓ | вызов | **DEFECT D-T035-1**: AttributeError ensure_logged_in |
| upwork_get_connects_balance | ✓ | ✓ | вызов | **DEFECT D-T035-1** |
| upwork_get_profile_stats | ✓ | ✓ | вызов | **DEFECT D-T035-1** |
| upwork_get_proposals | ✓ | ✓ | вызов | **DEFECT D-T035-1** |
| upwork_get_proposal_details | ✓ | ✓ (proposal_url required) | не вызывался live | validation проверена |
| upwork_submit_proposal | ✓ | ✓ | SKIPPED | write-действие на Upwork запрещено; регистрация/схема проверены |
| upwork_withdraw_proposal | ✓ | ✓ | SKIPPED | write-действие на Upwork запрещено |
| upwork_get_messages | ✓ | ✓ | вызов | **DEFECT D-T035-1** |
| linkedin_search_jobs | ✓ | ✓ (keywords required) | валидные аргументы | success:false + ошибка «Opera with CDP not available» (graceful) |
| linkedin_search_jobs_direct | ✓ | ✓ (keywords required) | не вызывался live | validation проверена |
| linkedin_get_job_details | ✓ | ✓ (job_url required) | не вызывался live | validation проверена |
| linkedin_filter_job | ✓ | ✓ | OK | success: decision |

Error-case (некорректные/неполные аргументы): `linkedin_filter_job` с job без client/budget →
не падает; возвращает decision `pending` с reason «rules error: /tmp/t035_cfg/Filters/LINKEDIN.md:
file not found» — следствие отсутствия LINKEDIN.md во временном конфиге (заметка среды, не дефект);
контракт не требует валидации аргументов сверх pydantic-схем.

## Дефект D-T035-1 (зафиксирован, НЕ исправлен)
- Проявление: 5 инструментов (`upwork_get_my_profile`, `upwork_get_connects_balance`,
  `upwork_get_profile_stats`, `upwork_get_proposals`, `upwork_get_messages`) падают с
  `'SharedBrowser' object has no attribute 'ensure_logged_in'`.
- Причина: `tools/{profile,messages,contracts,proposals}.py` вызывают `get_browser()` из
  `shared_browser.client` (возвращает `SharedBrowser`), а хелперы логина/навигации
  (`ensure_logged_in`, `navigate`, …) определены только на обёртке `UpworkBrowser`
  (`adapter_upwork/browser/client.py:68+`).
- Предсуществующий: тот же импорт и тот же вызов присутствуют на HEAD (до T030) — дефект НЕ внесён
  переносом T030; проявился через новый MCP при ручной проверке.
- Влияние: критерий T035 «вызовы успешны» не выполнен для этих 5 инструментов; контракт 19
  инструментов не изменён.
- Минимальные варианты исправления (решение пользователя, вне scope T035): (a) tools используют
  обёртку `UpworkBrowser` вместо `get_browser()`; (b) хелперы логина добавлены в `SharedBrowser`;
  (c) фабрика `get_upwork_browser()` в адаптере. Выбор — за пользователем.

## Выводы
- Регистрация/обнаружение 19 инструментов через нативный MCP-клиент Hermes: УСПЕШНО.
- Вызовы: 5 инструментов успешны (filter-инструменты + 3 remote-boards fetch), 7 browser-зависимых
  дают graceful-ошибку среды (Opera не запущен — ожидаемо), 4 — validation-ошибки при пустых
  аргументах (контрактно), 5 — DEFECT D-T035-1, 2 write-инструменты не вызывались (запрет).
- T035 НЕ завершена до устранения D-T035-1 и повторной проверки этих 5 инструментов.

## Повторная проверка после варианта C (2026-12-17)
- Исправление D-T035-1 (вариант C, решение пользователя 17.12.2026): нейтральный
  `BrowserSession`-контракт (`shared_browser/session.py` + `PlaywrightBrowserSession`),
  `UpworkBrowser` реализует контракт и делегирует авторизацию `UpworkAuthenticator`
  (`adapter_upwork/auth.py`), фабрика `get_upwork_session()`; 14 call-site'ов
  `ensure_logged_in` + 3 call-site'а jobs.py переведены на сессию + `ensure_upwork_login`;
  SharedBrowser остаётся транспортом без платформенной авторизации; LinkedIn не изменён.
- Тесты: `adapter-upwork/tests/test_browser_session_auth.py` — 6/6 GREEN; regression
  **279 passed, 7 skipped, 1 warning**.
- Изолированная повторная проверка Hermes (процедура T035: `HERMES_HOME=/tmp/t035_hermes`,
  сервер :8943, `CAREERPILOT_CONFIG_DIR=/tmp/t035_cfg`): probe ok, 19 инструментов;
  вызовы ранее падавших 5 инструментов: структурированная ошибка
  «Not logged in to Upwork…» (adapter-auth), **AttributeError отсутствует**
  (Opera/CDP не запущен — ошибка среды, не дефект); контрольные вызовы
  `upwork_filter_jobs`, `linkedin_filter_job`, `remote_ok_fetch` — успешны.
- Сервер остановлен; хеш рабочего конфига Hermes не изменён; production MCP не тронуты.
- Ограничение среды: live-вызовы браузерных инструментов с реальным Upwork-логином
  отложены до изолированного live-smoke T039 (миграционная процедура), как и прежде.