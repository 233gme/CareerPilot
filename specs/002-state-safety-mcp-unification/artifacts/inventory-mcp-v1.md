# Inventory v2 — старые MCP-серверы: инструменты, схемы, side-effects (US3 этап 1, 2026-12-17)

Read-only. Источники: `packages/upwork-mcp/src/upwork_mcp/server.py` (FastMCP :8931, 23 инструмента),
`packages/linkedin-mcp/src/server.py` (FastAPI :8932, 5 endpoints), `scripts/careerpilot.sh`, cron `90a786702564`.
Контракт нового набора: `contracts/mcp-tools.md` (15 Upwork + 4 LinkedIn).

## Upwork-сервер (:8931, streamable-HTTP /stdio)

| Инструмент | Вход | Выход | Назначение | Зависимости | Адаптер | Side-effects | Хранилища |
|---|---|---|---|---|---|---|---|
| `upwork_search_jobs` | query, category, budget_min/max, experience_level, job_type, limit, dedup | list[dict] | поиск | browser, tools.jobs | adapter-upwork | dedup=True: mark_seen+save | dead_urls (WRITE в старом; read-only в новом) |
| `upwork_filter_jobs` | job dict | dict (decision) | hard-фильтр+Match | filtering.engine | adapter-upwork | pending=True: PendingStore.add | pending (WRITE в старом; НЕТ в новом) |
| `upwork_get_job_details` | job_url | dict | детали | browser, tools.jobs | adapter-upwork | нет | нет |
| `upwork_list_job_links` | query, job_type, limit | list[dict] | ссылки | browser, tools.jobs | adapter-upwork | нет | нет |
| `remote_ok_fetch` | limit, tags, filter_jobs | list[dict] | RemoteOK | tools.remote_boards | adapter-upwork | filter_jobs: PendingStore.add (через filter_fetched_jobs) | pending (WRITE в старом; НЕТ в новом) |
| `weworkremotely_fetch` | limit, category, filter_jobs | list[dict] | WWR RSS | tools.remote_boards | adapter-upwork | то же | pending (WRITE в старом; НЕТ в новом) |
| `all_remote_boards_fetch` | limit, tags | dict[str,list] | оба борда | tools.remote_boards | adapter-upwork | нет | нет |
| `upwork_get_my_profile` | — | dict | профиль | browser, tools.profile | adapter-upwork | нет | нет |
| `upwork_get_connects_balance` | — | dict | connects | browser, tools.profile | adapter-upwork | нет | нет |
| `upwork_get_profile_stats` | — | dict | статистика | browser, tools.profile | adapter-upwork | нет | нет |
| `upwork_get_proposals` | status, limit | list[dict] | proposals | browser, tools.proposals | adapter-upwork | нет | нет |
| `upwork_get_proposal_details` | proposal_url | dict | детали proposal | browser, tools.proposals | adapter-upwork | нет | нет |
| `upwork_submit_proposal` | job_url, cover_letter, rate, bid, answers | dict | отправка (write-операция платформы) | browser, tools.proposals | adapter-upwork | внешняя write-операция Upwork | нет |
| `upwork_withdraw_proposal` | proposal_url | dict | отзыв | browser, tools.proposals | adapter-upwork | внешняя write-операция | нет |
| `upwork_get_messages` | room_id, unread_only, limit | list[dict] | inbox | browser, tools.messages | adapter-upwork | нет | нет |
| `upwork_get_conversation` | room_id, limit | dict | переписка | tools.messages | НЕТ в контракте | нет | нет |
| `upwork_send_message` | room_id, message | dict | отправка сообщения | tools.messages | НЕТ в контракте | внешняя write-операция | нет |
| `upwork_get_unread_count` | — | dict | unread | tools.messages | НЕТ в контракте | нет | нет |
| `upwork_get_contracts` | status, limit | list[dict] | контракты | tools.contracts | НЕТ в контракте | нет | нет |
| `upwork_get_contract_details` | contract_url | dict | детали контракта | tools.contracts | НЕТ в контракте | нет | нет |
| `upwork_get_work_diary` | contract_url, week_offset | dict | work diary | tools.contracts | НЕТ в контракте | нет | нет |
| `upwork_check_session` | — | dict | сессия | browser.auth | НЕТ в контракте | нет | нет |
| `upwork_close_session` | — | dict | закрыть браузер | browser.client | НЕТ в контракте | нет | нет |

## LinkedIn-сервер (:8932, HTTP)

| Endpoint | Вход | Выход | Назначение | Side-effects | Новый инструмент |
|---|---|---|---|---|---|
| `GET /health` | — | {status} | probe | нет | НЕ создаётся (readiness в careerpilot.sh status) |
| `POST /jobs/search` | SearchRequest | SearchResponse(+`filtered`) | пагинированный поиск | _apply_dedup: mark_seen+save | `linkedin_search_jobs` (CHANGED: без dedup-write, без `filtered`) |
| `POST /jobs/search-direct` | SearchRequest | SearchResponse(+`filtered`) | одностраничный | то же | `linkedin_search_jobs_direct` (CHANGED) |
| `POST /jobs/details` | JobDetailsParams | {success,data} | детали | нет | `linkedin_get_job_details` (FULL) |
| `POST /jobs/filter` | FilterRequest | {success,data} | hard-фильтр | нет | `linkedin_filter_job` (FULL) |
| `POST /upwork/search` | SearchUpworkRequest | success=false | заглушка | нет | ИСКЛЮЧЕН (решение аудита 2026-12-16) |

## Потребители и запуск
- `scripts/careerpilot.sh start/stop/status`: запуск :8931/:8932, readiness-probe; status теперь показывает readiness единого MCP (замена `http_alive :8932`).
- cron `90a786702564` (every 90m): `run_e2e fetch/report` — не MCP-потребитель, но использует те же хранилища.
- Внешние потребители :8931/:8932: UNVERIFIED (гейт T034).

## T033 — Инвентаризация внешних потребителей старых MCP (2026-12-17)

Формат записи: `| Потребитель | Источник (доказательство) | Сервер | Назначение | Активность | Статус |`

### Внутренние потребители (репозиторий) — инвентаризированы полностью
| Потребитель | Источник (доказательство) | Сервер | Назначение | Активность | Статус |
|---|---|---|---|---|---|
| `scripts/careerpilot.sh` | grep :8931/:8932 в скрипте (start/stop/status) | оба (:8931, :8932) | запуск/остановка/пробы старых MCP | процесс не запущен; порты не слушаются | активный point of launch; не используется сейчас |
| `SKILLS.md:41-58` | grep по документу | оба | команды запуска/проб (документация) | нет runtime-активности | документ |
| `specs/001-*` (contracts/checklists/research) | grep по спекам | оба | исторические контракты/валидации | нет | документ/история |
| cron `90a786702564` | `~/.hermes/cron/jobs.json`: промпт содержит `run_e2e`, Opera; **НЕ** содержит 8931/8932/careerpilot.sh | ни один | плановый прогон через repo-скрипты (run_e2e → core → адаптеры) | paused | не потребитель старых MCP-поверхностей |
| Hermes-агент (сессии) | `manage_connections status`: `mcp_servers: []`; конфиг Hermes без ссылок 8931/8932 | ни один | — | — | не потребитель |

### Внешние потребители — проверенный доступный scope
| Потребитель | Источник (доказательство) | Сервер | Назначение | Активность | Статус |
|---|---|---|---|---|---|
| VS Code MCP-клиент | `~/Library/Application Support/Code/User/mcp.json` существует, но **пуст** | — | — | нет | не потребитель |
| Прочие клиентские конфиги | `~/.cursor/mcp.json`, `~/.codeium/mcp_config.json`, `~/.windsurf/mcp.json`, `~/.config/claude/mcp.json` — отсутствуют | — | — | нет | не потребители |
| Прочие зарегистрированные MCP-серверы Hermes | `manage_connections status`: `mcp_servers: []`; все connectors не подключены и не относятся к CareerPilot | — | — | нет | не потребители |
| Активные процессы/соединения | `pgrep` по `upwork_mcp|linkedin_mcp` — пусто; `lsof -iTCP:8931,8932 -sTCP:LISTEN` — пусто | оба | — | нет | потребители отсутствуют в текущем состоянии машины |

### Ограничения инвентаризации (зафиксированный пробел)
- Невозможно подтвердить отсутствие потребителей на **других устройствах/аккаунтах/сетях**: сетевое сканирование вне scope read-only аудита; поскольку на данной машине порты не слушаются, внешние потребители могли бы обращаться только к ней при запущенных серверах (сейчас не запущены).
- Не проверены: launchd/иные планировщики помимо cron; браузерные расширения/Opera-side потребители; приложения с нетипичными путями MCP-конфигов; история запросов за пределами текущей конфигурации (логи не анализировались).
- Вывод: внутри доступного scope внешних потребителей НЕТ; пробел «внешние потребители на недоступных для аудита устройствах/аккаунтах не исключены» зафиксирован → гейт T034 (явное решение пользователя) ДО автоматического переключения.

### Критерии достаточных доказательств
- **Существование потребителя** (достаточно одного): (a) ссылка в конфигурации (MCP-клиент, Hermes-конфиг, cron-промпт, скрипт) на порт/имя сервера; (b) живой процесс или LISTEN/ESTABLISHED-соединение на :8931/:8932; (c) лог/телеметрия с запросами к поверхностям.
- **Отсутствие в scope**: все перечисленные доступные locations проверены + нет процессов + нет LISTEN + нет cron-ссылок → «потребителей в доступном scope нет».
- **Абсолютное отсутствие** недоказуемо → фиксируется пробел и гейт T034; T033 считается выполненной при полной инвентаризации internal-потребителей ИЛИ зафиксированном пробеле (критерий tasks.md).

### Расширенная проверка (2026-12-17) — по решению пользователя не принимать риск неизвестных внешних потребителей
Формат: `| Источник | Проверенный путь | Ссылки на legacy MCP | Доказательство | Ограничения |`

| Источник | Проверенный путь | Ссылки | Доказательство | Ограничения |
|---|---|---|---|---|
| launchd: пользовательские LaunchAgents | `~/Library/LaunchAgents` (com.google.GoogleUpdater.wake, com.macpaw.CleanMyMac4.Updater) | нет | grep `careerpilot\|upwork\|linkedin\|8931\|8932` пусто | бинарный анализ plists не выполнялся |
| launchd: системные Agents/Daemons | `/Library/LaunchAgents` (zoom), `/Library/LaunchDaemons` (docker, zoom, cleanmymac) | нет | тот же grep пусто | — |
| launchd: активные jobs | `launchctl list \| grep -i career\|upwork\|linkedin` | нет | пусто | — |
| Прочие планировщики | `crontab -l` (no crontab), `atq` (пусто), hermes cron (`~/.hermes/cron/jobs.json`) | нет | crontab/at пусты; cron-промпт без 8931/8932 | — |
| MCP-клиенты: VS Code | `~/Library/Application Support/Code/User/mcp.json` | нет | файл пуст | — |
| MCP-клиенты: LM Studio | `~/.lmstudio/mcp.json` | нет | grep портов/имён пуст (конфиг не изменялся) | — |
| MCP-клиенты: Claude desktop / прочие | `~/Library/Application Support/Claude/claude_desktop_config.json` — нет файла; bounded find `*mcp*.json` в Application Support и home | нет | найдены только два файла выше | каталоги глубже find-scope не исследовались |
| Браузеры/Opera | `~/Library/Application Support/com.operasoftware.Opera` (Preferences, Local State) | нет | grep 8931/8932 пусто; Opera используется только как CDP-браузер | расширения Opera не исследовались |
| Логи/история обращений | `~/Library/Logs`, `logs/` репозитория (нет), hermes-логи | нет портовых ссылок | grep `:8931\|:8932\|port…893[12]` пусто; единственные совпадения «8931/8932» в логах CleanMyMac — случайные дробные числа (`0.138931 sec`) | системные логи и Opera debug-логи не анализировались |
| Прочие локальные проекты/скрипты | `~/I` вне CareerPilot; vault `Agent/` без `_archive` | нет | grep по py/sh/json/md/ts/js пусто | dotfiles и каталоги вне home не исследовались |

Вывод расширенной проверки: в доступном локальном scope потребители :8931/:8932 отсутствуют; риск неизвестных внешних потребителей (другие устройства/сети/расширения) остаётся недоказуемо-неисключённым и по решению пользователя НЕ принимается — это усиливает гейт T034 (любое переключение только по явному решению пользователя; legacy сохраняется до отдельного решения). T034 не закрыта и не изменена.

### T034 — дополнительная инвентаризация (2026-12-17, READ-ONLY)
Формат: `| Источник | Область проверки | Метод | Результат | Ограничения |`

| Источник | Область проверки | Метод | Результат | Ограничения |
|---|---|---|---|---|
| Расширения Opera и профиль браузера | `…/com.operasoftware.Opera/Default/Extensions` (4 манифеста), `Default/` leveldb-логи (Session Storage, Extension Scripts, Platform Notifications, Site Characteristics) | grep manifest.json; `strings`+grep по `*.log` | Ссылок на 8931/8932/careerpilot/upwork/linkedin нет | Внутреннее содержимое расширений кроме манифестов не анализировалось; бинарные данные профиля не анализировались |
| Opera debug-логи и системные логи | find `*.log` в каталоге Opera; `~/Library/Logs`; unified log (predicate 8931/8932, последние 30 мин) | find + strings grep + bounded `log show` | Портовых ссылок нет; найденные Opera `*.log` — служебные leveldb, не debug-логи | Unified log ограничен окном 30 мин; старые/архивные логи не анализировались |
| Глубокие каталоги и dotfiles | dotfiles home; find `*mcp*.json/yaml` maxdepth 6 в Application Support/Preferences/.config (без кэшей/node_modules); Desktop/Documents по кодовым расширениям | grep/find | Найдены доп. mcp.json (VS Code sync `lastSyncmcp.json`, agent-host computer-use plugin) — ссылок нет; в dotfiles/Desktop/Documents ссылок нет | Каталоги вне home не проверялись |
| Бинарное содержимое launchd-plists | все plists `~/Library/LaunchAgents`, `/Library/LaunchAgents`, `/Library/LaunchDaemons` | `strings` + grep | Ссылок нет | — |
| Прочие локальные каталоги | `~/.config`, `/usr/local/etc`, `/opt/homebrew/etc` | grep | Ссылок нет | Системные каталоги вне перечисленных не проверялись |

Вывод T034: в дополнительном scope потребители :8931/:8932 не обнаружены. Инвентаризация считается завершённой в доступном локальном scope; при этом отсутствие найденных ссылок НЕ трактуется как доказательство отсутствия всех возможных потребителей (другие устройства/сети/история не анализировались). T034 автоматически не закрывается — требуется явное решение пользователя. **Решение пользователя ACCEPT (2026-12-17) зафиксировано в `artifacts/migration-procedure-v1.md`; T034 отмечена выполненной в `tasks.md`.**

## Итог паритета нового набора
Новый единый MCP: 19 инструментов (15 Upwork + 4 LinkedIn) == contracts/mcp-tools.md.
8 Upwork-инструментов старого сервера (conversation, send_message, unread_count, contracts×2,
work_diary, check/close session) НЕ входят в контракт и НЕ перенесены.
**Решение пользователя (2026-12-17): EXCLUDE.** Их реализации сохранены в `packages/adapter-upwork`
(`tools/messages.py`, `tools/contracts.py`, `browser/auth.py`, `browser/client.py`) без изменений —
исключение из контракта не означает удаление библиотечной функциональности; отправка сообщений и
управление контрактами не входят в текущий scope CareerPilot. Удаление legacy-пакетов (T042) не
лишает эти функции. SC-006 считается выполненным при паритете 19 инструментов контракта.