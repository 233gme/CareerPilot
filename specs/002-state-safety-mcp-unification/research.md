# Research: State Safety and MCP Unification (Phase 0)

Все неизвестные Technical Context закрыты фактами аудита rev.C–rev.13 и кодовой базы; формальных NEEDS CLARIFICATION в спецификации 002 не осталось. Ниже — решения с обоснованиями и альтернативами.

## D1. Примитив блокировок на macOS/APFS

- **Decision**: `fcntl.flock(LOCK_EX|LOCK_NB)` на стабильных lock-файлах: глобальный `runs/.sweep.lock` и per-run `runs/.locks/<N>.lock`; per-run lock-файлы **не удаляются** (rev.10/11); порядок захвата global → per-run; ENOENT по per-run lock трактуется только под global lock.
- **Rationale**: flock — advisory-блокировка ядра macOS; освобождается автоматически при закрытии дескриптора и при смерти процесса (включая `kill -9`), не оставляет stale-состояния после краша; lock-файл без удаления даёт стабильный inode на всём жизненном цикле (rev.10: удаление lock-файлов недоказуемо безопасно).
- **Alternatives considered**: `O_CREAT|O_EXCL` lock-файл без удаления (то же свойство, но нет явного освобождения при краш-сценариях с держателем-процессом — flock надёжнее); блокировка каталога/dirfd (не защищает от удаления каталога — rev.5/6); age-based правила (отклонены контрпримером rev.10).
- **Проверка**: семантика flock на APFS подтверждается тестом на этапе реализации (research-факт: документированное поведение macOS; тест — acceptance-критерий, не предположение).

## D2. Shared Store Layer поверх существующих store-классов

- **Decision**: новый пакет `store-layer` оборачивает существующие `DedupStore`, `PendingStore`, `ScoreStore`, `ResolvedStore` без изменения их форматов и публичных методов: контекст `with global_lock(): store = reload_fresh(); ...; store.save()`; правило rev.13 — загрузка и сохранение каждого store'а в пределах одного удержания global lock; порядок pending-before-dedup сохраняется; атомарность записи каждого файла уже обеспечена tmp+`os.replace` внутри store'ов.
- **Rationale**: 195 существующих тестов остаются валидными (store-классы не меняются); слой добавляет только сериализацию и fresh-load, закрывая lost update и stale-overwrite (rev.13).
- **Alternatives considered**: переписать store'ы с внутренними блокировками (ломает существующие тесты и контракты, дублирует логику); централизованный daemon-писатель (лишний процесс, точка отказа); блокировка на уровне файла без fresh-load (не закрывает stale-overwrite).

## D3. CareerPilot Core: перенос оркестрации из `scripts/run_e2e.py`

- **Decision**: логика `cmd_fetch`, `cmd_report`, `_recovery_sweep`, ротация и карантин переносится в новый пакет `careerpilot-core` (модули `fetch.py`, `report.py`, `sweep.py`, `rotation.py`, `quarantine.py`); `scripts/run_e2e.py` становится тонким CLI-shim'ом (аргументы и поведение входа сохранены для cron-совместимости).
- **Rationale**: оркестрация сейчас вне пакетов (скрипт) — её нельзя переиспользовать из MCP-сервера и тестировать как библиотеку; перенос не меняет поведение, только место определения.
- **Alternatives considered**: оставить оркестрацию в скрипте и вызывать из MCP через subprocess (хрупко, дублирует состояние процессов); переписать оркестрацию с нуля (нарушает brownfield-правило «не переписывать существующее»).

## D4. Адаптеры: удаление MCP/HTTP-поверхности и записей в общие хранилища

- **Decision**: `upwork-mcp` → `adapter-upwork`, `linkedin-mcp` → `adapter-linkedin`; из обоих удаляются серверная поверхность (FastMCP-демон :8931, FastAPI :8932) и все записи в общие хранилища (`_apply_dedup` mark_seen+save в linkedin server.py:54–57; dedup mark_seen+save и `PendingStore.add` в upwork server.py:92–95, 108–109); платформенная логика поиска/деталей/фильтрации и proposals-вызовы к внешнему Upwork сохраняются как библиотеки.
- **Rationale**: FR-010/FR-008: независимая запись адаптеров в хранилища — активный путь потери кандидатов (mark_seen без pending-add исключает URL из повторной обработки); proposals — внешние write-операции, не общие хранилища, остаются.
- **Alternatives considered**: оставить демоны и сериализовать их через global lock (два писателя, сложность гейта); удалить proposals-инструменты (нарушает FR-008 паритет).

## D5. Единый MCP-сервер и паритет инструментов

- **Decision**: новый пакет `careerpilot-mcp` (FastMCP) регистрирует инструменты: существующие имена Upwork-набора без изменений (`upwork_search_jobs`, `upwork_filter_jobs`, `upwork_get_job_details`, `upwork_list_job_links`, `remote_ok_fetch`, `weworkremotely_fetch`, `all_remote_boards_fetch`, `upwork_get_my_profile`, `upwork_get_connects_balance`, `upwork_get_profile_stats`, `upwork_get_proposals`, `upwork_get_proposal_details`, `upwork_submit_proposal`, `upwork_withdraw_proposal`, `upwork_get_messages`) + новые LinkedIn-инструменты (`linkedin_search_jobs`, `linkedin_search_jobs_direct`, `linkedin_get_job_details`, `linkedin_filter_job`) по образцу HTTP-эндпоинтов :8932; таблица отображений и паритета — в `contracts/mcp-tools.md`. Решения аудита паритета (2026-12-16): заглушка `POST /upwork/search` не переносится (Upwork-поиск = `upwork_search_jobs`, Upwork Adapter); поле `filtered` исключено (всегда пусто); `GET /health` не создаётся как инструмент, probe `http_alive :8932` в `careerpilot.sh status` заменяется проверкой готовности нового MCP; dedup side-effect search-инструментов удалён (FR-010/Q3).
- **Rationale**: паритет SC-006 (100% существующих функций); имена Upwork-инструментов сохранены, чтобы потребители skills/агента не переписывались; LinkedIn-поверхность была HTTP (не MCP), поэтому для неё вводится MCP-именование по эндпоинтам.
- **Alternatives considered**: сохранить HTTP-эндпоинты LinkedIn как Compatibility-слой внутри нового процесса (удваивает поверхность; вариант B предполагает остановку старой поверхности); переименовать Upwork-инструменты (ломает внешних потребителей).

## D6. Миграция — вариант B (FR-012, 8 условий)

- **Decision**: порядок: (1) read-only инвентаризация (инструменты, зависимости, потребители, точки записи — включает факт отсутствия code-потребителей :8931/:8932 в репозитории и неизвестность внешних потребителей); (2) проверка совместимости с вызовами Hermes (ручной вызов инструментов после переключения на тестовом прогоне); (3) подготовка и репетиция отката (git revert миграционного коммита + `careerpilot.sh start` старого состава); (4) остановка старых MCP (`careerpilot.sh stop`), гейт: `pgrep`/`lsof` пусты; (5) пауза cron `90a786702564` (`cronjob` manage); (6) переключение; (7) при провале — откат; (8) конфигурация Hermes не меняется (MCP-серверы в `~/.hermes/config.yaml` закомментированы; подключение — отдельное одобрение пользователя).
- **Rationale**: решение пользователя Q3; гейты закрывают одновременную работу старых и новых процессов с хранилищами.
- **Alternatives considered**: параллельная работа на переходный период (вариант A — отклонён пользователем); миграция без паузы cron (гонка fetch-цикла с переключением).

## D7. Защита оценок при prune (FR-001/002)

- **Decision**: `ScoreStore.add()`-prune расширяется: удаляются только оценки URL, отсутствующих в active pending ∪ неразрешённом журнале (проверка через store-layer под global lock); лимит `MAX_SCORES=2000` сохраняется.
- **Rationale**: дефект C-аудита: prune отбрасывал старые по `scored_at` независимо от Pending/журнала.
- **Alternatives considered**: отключить prune (рост файла не ограничен); вынести активные оценки в отдельный файл (нарушает «один источник истины»).

## D8. Аудиторные события карантинного удаления (FR-013)

- **Decision**: в `resolved.json` вводится типизированное событие аудита (поле `type: "audit_quarantine_delete"` с `run_dir`, `urls`, `reasons`); дедуп-ключ записи — пара `(run_dir, url)`; фактический `ResolvedStore.add()` (дедуп по последнему событию status/match_percent; reason/run_dir в событие не входят) пер-ран идемпотентную аудит-семантику НЕ обеспечивает — расширение схемы и дедуп реализуются в этом функционале (техническое требование, не предположение).
- **Rationale**: решение пользователя по противоречию Q2; отдельное хранилище запрещено.
- **Alternatives considered**: отдельный audit-файл (запрещён решением); запись в Jobs-отчёты (не журнал, не идемпотентна).

## D9. Атомарная запись артефактов прогона

- **Decision**: `candidates.json` и `summary.json` пишутся tmp+`os.replace` (сейчас `run_e2e.py:262` — прямой `write_text`); stamp `.fetch_complete` хранит отпечаток `{dev, ino, size, mtime_ns}` заверяемого `candidates.json` (rev.3 token-stamp).
- **Rationale**: неатомарная запись + краш = повреждённый файл и невалидный stamp; отпечаток ловит перезапись по минутной коллизии.
- **Alternatives considered**: SHA-256 (чтение всей истории при каждом sweep — отклонено rev.3); токен внутри содержимого (не ловит внешнюю перезапись).

## D10. Стратегия тестирования и проверки блокировок

- **Decision**: слои: (1) unit — store-layer, маркеры, prune-защита, аудит-события, ротация/карантин по возрасту; (2) integration двухпроцессные — contention global/per-run lock через `subprocess` + `flock`, проверка отсутствия lost update и ENOENT-правила; (3) crash-injection — `kill -9` на каждой точке последовательности обновления store'ов и между записью аудит-события и удалением каталога, проверка восстановимости и отсутствия дублей событий; (4) APFS flock-verification — отдельный тест семантики EX/NB и авто-освобождения; (5) contract — паритет инструментов MCP против инвентаризации; (6) privacy-gate и существующие 195 тестов не нарушаются; все новые тесты работают на изолированном `CAREERPILOT_CONFIG_DIR`/`tmp_path`.
- **Rationale**: acceptance-критерии SC-001…SC-010 измеряемы именно этими слоями; macOS/APFS-специфика закрывается тестом (4).
- **Alternatives considered**: только unit (не покрывает гонки и краши); нагрузочные тесты (объёмы малы, не требуется).

## Противоречия спецификации и фактического кода (зафиксированы, спецификация НЕ изменялась)

1. FR-013: идемпотентная per-run аудит-запись отсутствует в `ResolvedStore.add()` (resolved.py:307+) — техническое требование к реализации (D8).
2. FR/инвариант маркеров: `candidates.json` пишется неатомарно (`run_e2e.py:262`) — исправляется в реализации (D9).
3. FR-010: адаптеры пишут в хранилища вне протокола (linkedin server.py:54–57; upwork server.py:92–95, 108–109) — устраняется в адаптер-рефакторинге (D4).
4. FR-008: «linkedin-mcp» фактически HTTP FastAPI, а не MCP-сервер — паритет определяется по эндпоинтам :8932 (D5); внешние потребители неизвестны — задача инвентаризации FR-012(1).
5. Конституция Spec Kit не ратифицирована (шаблон) — gate оценивался по правилам проекта (plan.md Constitution Check).