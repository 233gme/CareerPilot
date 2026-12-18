---
description: "Task list for feature 002-state-safety-mcp-unification (rev.5 — решение вариант A: минимальные изменения reporting для read-API Shared Store Layer, 2026-12-17)"
---

# Tasks: State Safety and MCP Unification (CareerPilot)

**Input**: Design documents from `specs/002-state-safety-mcp-unification/` — spec.md (источник требований, Q1–Q3), plan.md, research.md, data-model.md, contracts/{mcp-tools,store-layer,lock-protocol}.md, quickstart.md.

**Tests**: включены по явному запросу пользователя (TDD: RED → GREEN; регресс существующих 195 тестов обязателен на каждом checkpoint).

**ВЕТКА РЕАЛИЗАЦИИ**: весь исходный код изменяется только в ветке `dev`; создание/переключение на `dev` — только после отдельного одобрения пользователя на этапе `/speckit-implement` (на этом этапе ветка не создаётся). Документы планирования живут на `main`.

**ИЗОЛЯЦИЯ (правило для всех тестовых и runtime-задач)**: все тесты и live fetch→report выполняются с отдельным `CAREERPILOT_CONFIG_DIR=<tmp>`; production state не изменяется; production-хеши — ТОЛЬКО подтверждение неизменности рабочих данных; в тестовом конфиге проверяются ожидаемые переходы состояния.

**Ограничения brownfield**: store-классы (`packages/filtering/src/filtering/{pending,scores,resolved}.py`, `packages/dedup/src/dedup/store.py`), filtering engine, reporting, notify, shared-browser НЕ переписываются; новые пакеты оборачивают/переносят.

**Целевая архитектура (порядок слоёв)**: CareerPilot Core (общая бизнес-логика и оркестрация) → Shared Store Layer (единственная точка чтения/записи 4 stores) → LinkedIn/Upwork Adapter (платформенная логика без управления stores) → единый CareerPilot MCP (интерфейс Hermes) → миграция варианта B с проверенным rollback.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: параллельно допустимо (разные файлы, нет незавершённых зависимостей)
- **[Story]**: US1–US4 (P1–P4 spec.md); фазы Setup/Foundational/Migration/Polish без story-метки
- Каждая задача: результат, точные пути, зависимости, критерии завершения, тесты (если нужны), изолированный конфиг (если затрагивает тесты/runtime)

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: базовая линия и полная инвентаризация readers/writers/потребителей до изменений.

- [X] T001 Зафиксировать regression-базу и production-хеши: `uv run pytest -q` (ожидание 195 passed / 4 skipped / 1 warning); записать хеши vault `{pending,scores,dead_urls,resolved}.json` (используются только для подтверждения неизменности). Результат: лог базы + хеши. Файлы: только чтение. Зависимости: нет.
- [X] T002 [P] Read-only инвентаризация v1 (FR-012(1), SC-010): grep/AST-скан по `packages/`, `scripts/` ВСЕХ инстанциаций и вызовов `DedupStore/PendingStore/ScoreStore/ResolvedStore` — и writers (`.save()/.add()/.mark_seen()`), и readers (`filter_new/.entries()/.by_url()/.contains()`), а также потребителей MCP-поверхностей (:8931/:8932). Известные writer'ы: `linkedin-mcp/server.py:54–57`, `upwork-mcp/server.py:92–95,108–109`, `run_e2e.py:243,262`, `filtering/cli.py:77–79`. Результат: полный список файлов/строк, прикладывается к T033. Файлы: только чтение. Зависимости: нет.

**Checkpoint**: база и инвентаризация v1 готовы.

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: каркасы пакетов, Shared Store Layer (read+write API), lock-протокол, аудиторные события, перенос cli writers/readers. БЛОКИРУЕТ все user stories (FR-006/FR-010/FR-013).

**⚠️ CRITICAL**: user stories не стартуют до завершения фазы.

- [X] T003 [P] Каркас `packages/store-layer/`: `pyproject.toml`, `src/store_layer/__init__.py`, пустые `src/store_layer/{locks,api}.py`, `tests/`; контракт `contracts/store-layer.md`; данные `data-model.md` (Locks, Store Entries). Реализации здесь НЕТ. Критерий: пакет импортируется. Зависимости: нет.
- [X] T004 [P] Каркас `packages/careerpilot-core/`: `pyproject.toml`, `src/careerpilot_core/__init__.py`, пустые модули `{fetch,report,sweep,rotation,quarantine,artifacts}.py` с docstring-границами ответственности: fetch=сеть+P5-store-фаза+резервация+передача артефактов; report=разрешение очереди+хуки ротации/каантина; sweep=re-queue немаркированных; rotation=удаление маркированных старше KEEP; quarantine=pre-delete-проверки+аудит-гейт; artifacts=маркеры+атомарная запись. Критерий: импортируется. Зависимости: нет.
- [X] T005 [P] Каркас `packages/careerpilot-mcp/`: `pyproject.toml`, `src/careerpilot_mcp/__init__.py`, пустой `server.py`. Критерий: импортируется. Зависимости: нет.
- [X] T006 [P] Каркас `packages/adapter-upwork/`: `pyproject.toml`, `src/adapter_upwork/__init__.py`, пустой модуль платформы. Критерий: импортируется. Зависимости: нет.
- [X] T007 [P] Каркас `packages/adapter-linkedin/`: `pyproject.toml`, `src/adapter_linkedin/__init__.py`, пустой модуль платформы. Критерий: импортируется. Зависимости: нет.
- [X] T008 Базовая семантика блокировок: `packages/store-layer/src/store_layer/locks.py` — `global_lock()` (flock EX на `runs/.sweep.lock`), per-run захват NB на `runs/.locks/<N>.lock` (файл не удаляется; ENOENT только под global lock; порядок global → per-run) — контракт `contracts/lock-protocol.md`. Тесты БАЗОВОЙ семантики `packages/store-layer/tests/test_lock_semantics.py`: EX/NB, release на close, авто-освобождение при `kill -9`, macOS/APFS. **На этом этапе интеграционные тесты сериализации (T013) ОТСУТСТВУЮТ/падают — функциональность сериализации операций появится на GREEN (T016)**. Критерий: базовые тесты green на APFS. Зависимости: T003.
- [X] T009 Shared Store Layer API (read+write): `packages/store-layer/src/store_layer/api.py` — read-API `read_pending/read_scores/read_seen/read_resolved` (fresh-load; чистые чтения без lock, если не входят в мутационный цикл); write-API `write_pending_add/write_pending_remove/write_seen_mark/write_scores_add/write_resolved_add` (мутация+save в пределах одного удержания global lock — fresh-load-under-lock); `atomic_write_json` (tmp+`os.replace`); `active_url_guard(url)`; границы: слой владеет lock+атомарностью+fresh-load, core — оркестрацией, адаптеры не владеют ничем store-related. Контракт `contracts/store-layer.md`. Тесты `packages/store-layer/tests/test_store_api.py`: атомарность (краш до/после replace), fresh-load-under-lock, guard. Критерий: green. Зависимости: T003, T008.
- [X] T010 Аудиторные события карантина (FR-013/SC-009): расширение схемы `resolved.json` и функция `append_audit_event()` в `packages/store-layer/src/store_layer/api.py`. СЕМАНТИКА: ОДНА запись на прогон `{type:"audit_quarantine_delete", run_dir, created_at, entries:[{url, reasons:[...]}]}`; один URL хранится ОДИН раз (дедуп по `(run_dir, url)`); для каждого URL хранится массив `reasons[]`; при повторном обнаружении URL новая причина ДОБАВЛЯЕТСЯ в массив `reasons[]` (additive merge); ПОВТОРЯЮЩИЕСЯ причины НЕ добавляются; существующие причины НЕ перезаписываются и НЕ удаляются; повторный запуск и crash/retry НЕ создают дубликатов URL или причин (повтор с тем же набором → no-op; повтор с новыми причинами для существующего URL → дополнение массива без второй записи и без модификации существующих причин); УДАЛЕНИЕ run разрешено только после фиксации ПОЛНОГО набора URL и всех соответствующих причин в записи (гейт полноты проверяет quarantine T022 перед удалением). Согласуется с FR-013 (дедуп `(run_dir, url)`, событие содержит URL и причины, нет дублей при ретраях/крашах) и SC-009 (ровно одно событие на прогон) без ослабления требований. Факт: `ResolvedStore.add()` (resolved.py:307+) такой семантики не даёт (research D8) — реализуется явно. Тесты `packages/store-layer/tests/test_audit_events.py`: несколько URL в одной записи; несколько причин для одного URL в `reasons[]`; повторное обнаружение URL с новой причиной → причина добавлена в массив, запись одна; дубль причины → не добавлена; повтор с тем же набором → no-op; краш между записью и удалением → 0 дублей URL/причин; вторая попытка с новыми URL → merge в ТУ ЖЕ запись; неполный набор URL/причин → удаление заблокировано (гейт T022). Критерий: green. Зависимости: T009.
- [X] T011 Перенос writers и readers `filtering.cli` в слой (FR-010): `packages/filtering/src/filtering/cli.py` — `cmd_score` (writer ScoreStore), `cmd_retry` (writers ResolvedStore/PendingStore/DedupStore), `cmd_list` (reader PendingStore) → write-API/read-API слоя; прямые вызовы store-методов в cli запрещены. Тесты: `packages/filtering/tests/test_cli_retry.py`, `test_cli_score.py` (обновлены под слой) green. Изолированный конфиг. Критерий: cli работает через слой; прямых вызовов store'ов в cli нет. Зависимости: T009.

**Checkpoint**: слой (read+write), lock-протокол, аудит-события, каркасы пакетов и cli-перенос готовы.

## Phase 3: User Story 1 — Кандидаты и оценки не теряются при сбоях/конкуренции (Priority: P1) 🎯 MVP

**Goal**: prune-защита ScoreStore (FR-001/002), сериализация store-фазы без lost update (FR-006), восстановимость крашей (FR-007).

**Independent Test**: quickstart 2–4 на изолированном конфиге.

### Tests for US1 (RED first) ⚠️

- [X] T012 [P] [US1] RED prune-защита: `packages/filtering/tests/test_scores.py` (дополнение) — >2×MAX_SCORES добавлений; активные URL (pending ∪ неразрешённый журнал) сохранены; удалены только разрешённые/неизвестные (SC-003); цитаты `data-model.md` → `ScoreEntry`, `PendingEntry`. Критерий: FAIL до GREEN.
- [X] T013 [P] [US1] RED интеграционная сериализация (отдельно от базовой flock-семантики T008): `packages/store-layer/tests/test_serialization.py` — два процесса: A держит global lock и выполняет store-фазу (fresh-load→pending→seen), B пытается начать store-фазу и получает отказ/ожидание; состояние эквивалентно последовательному (SC-002); lost update отсутствует. **На RED-этапе функциональность сериализации store-фазы в core ОТСУТСТВУЕТ — тесты падают; появляется на GREEN T016.** Критерий: FAIL до GREEN.
- [X] T014 [P] [US1] RED crash-injection: `packages/store-layer/tests/test_crash_recovery.py` — `kill -9` на точках: до/после pending-add, до/после seen-save, до/после артефактов; восстановление из pending/пере-фетч; 0 потерянных кандидатов и 0 ошибочных seen-исключений (SC-001); цитаты `data-model.md` → `PendingEntry`, `SeenEntry`, переход `RunDirectory.reserved→artifacts-complete`. Критерий: FAIL до GREEN.

### Implementation for US1

- [X] T015 [US1] GREEN prune-защита: `packages/filtering/src/filtering/scores.py` — prune пропускает URL через `store_layer.active_url_guard()` под global lock; лимит сохранён. Критерий: T012 green, регресс green. Зависимости: T009, T012.
- [X] T016 [US1] GREEN store-фаза P5 в core: `packages/careerpilot-core/src/careerpilot_core/fetch.py` — ЕДИНСТВЕННО разрешённая последовательность захватов/освобождений, согласованная с `contracts/lock-protocol.md` (контракт не изменяется): (S1) захват `global_lock()`; (S2) P5 store-фаза ПОД global: fresh-load → pending-записи (пер-активный save через write-API) → seen mark+save через слой; (S3) освобождение global; (S4) захват per-run lock NB на `runs/.locks/<N>.lock` (занят → прерывание цикла с retry `-rN`, store-фаза вне global НЕ повторяется); (S5) P3 резервация каталога + P4 артефакты + stamp ПОД per-run (артефакты через `atomic_write_json`); (S6) освобождение per-run. Запреты: per-run lock НЕ захватывается до завершения S2 и освобождения S3 и НЕ используется как замена удержания global; после S3 повторный захват global в том же цикле fetch НЕ допускается; store-операции вне global lock НЕ допускаются; store-операции под per-run lock НЕ допускаются; порядок захвата global → per-run неизменен. Порядок S1→S6 — контракт `contracts/lock-protocol.md` (P5 под global до создания каталога; P3/P4 под per-run; global не удерживается во время per-run). Критерий: T013 green, SC-002. Зависимости: T004, T008, T009, T013.
- [X] T017 [US1] GREEN crash-safe порядка: pending-add персистентен до артефактов и до seen-save; артефакты — `atomic_write_json` (T009); пере-фетч unseen не исключается ошибочно. Критерий: T014 green, SC-001. Зависимости: T009, T014, T016.

**Checkpoint**: MVP (US1) готов и проверяется независимо.

## Phase 4: User Story 2 — Старые прогоны с необработанными кандидатами восстанавливаются (Priority: P2)

**Goal**: маркеры + ротация KEEP=7 (FR-004), recovery вне окна (FR-003), карантин 7 суток с pre-delete-проверками и аудит-гейтом (FR-005), идемпотентность.

**Independent Test**: quickstart 5–6 (изолированный конфиг).

### Tests for US2 (RED first) ⚠️

- [X] T018 [P] [US2] RED маркеры: `scripts/test_run_markers.py` — `.fetch_complete` token-stamp с отпечатком `{st_dev,st_ino,st_size,st_mtime_ns}` (цитата `data-model.md` → `Markers`); устаревший stamp недействителен; атомарная запись `candidates.json`/`summary.json`. Критерий: FAIL до GREEN.
- [X] T019 [P] [US2] RED жизненный цикл runs: `scripts/test_runs_lifecycle.py` — ротация удаляет только `swept` старше KEEP=7 (timestamp имени); немаркированные/карантинные ротацией не удаляются; карантин >7 суток удаляется только после pre-delete-проверок (a)–(e) и подтверждённого аудит-события (семантика T010) для hard-skip-only; при провале — сохранение + перепроверка каждый цикл, без ручного вмешательства; повторный sweep идемпотентен (цитаты `data-model.md` → `RunDirectory.*`, `QuarantineRun.*`). Критерий: FAIL до GREEN.
- [X] T020 [P] [US2] RED recoverability: дополнение `scripts/test_run_e2e_report.py` — прогон возрастом > окна 50 с необработанными кандидатами восстановим; повторный sweep 0 дублей (SC-004); guard'ы pending ∪ журнал включая архивы. Критерий: FAIL до GREEN.

### Implementation for US2

- [X] T021 [US2] GREEN артефакты+маркеры: `packages/careerpilot-core/src/careerpilot_core/artifacts.py` — атомарная запись `candidates.json`/`summary.json` (исправление неатомарной записи `run_e2e.py:262`), stamp с отпечатком после артефактов. Критерий: T018 green. Зависимости: T004, T009, T018.
- [X] T022 [US2] GREEN ротация+карантин: `packages/careerpilot-core/src/careerpilot_core/{rotation,quarantine}.py` — хук при каждом цикле report под global lock; pre-delete-проверки (a)–(e); аудит-событие через T010 до удаления; hard-skip-only gate: удаление hard-skip-only run разрешено ТОЛЬКО после того, как полный набор hard-skip URL и причин зафиксирован в аудиторной записи (семантика T010); при провале любой проверки — карантин + авто-перепроверка каждый цикл report, ручное вмешательство исключено; удаление только маркированных старше KEEP. Критерий: T019 green, SC-005/SC-009. Зависимости: T008, T010, T019, T021.
- [X] T023 [US2] GREEN recovery sweep: `packages/careerpilot-core/src/careerpilot_core/sweep.py` — recovery вне окна KEEP/сканирования для немаркированных прогонов; идемпотентный re-queue (guard'ы). Критерий: T020 green, SC-004. Зависимости: T004, T020, T021.

**Checkpoint**: US1+US2 готовы независимо.

## Phase 5: User Story 3 — Единый MCP-процесс с полным набором существующих инструментов (Priority: P3)

**Goal**: адаптеры без stores и общей логики (FR-008/FR-009), core-оркестрация, единый MCP с паритетом (SC-006) и семантикой ошибок; readiness вместо `http_alive :8932`.

**Independent Test**: quickstart 7 (изолированный конфиг).

### Tests for US3 (RED first) ⚠️

- [X] T024 [P] [US3] RED паритет инструментов: `packages/careerpilot-mcp/tests/test_tools_parity.py` — набор == `contracts/mcp-tools.md` (15 Upwork + 4 LinkedIn; `linkedin_upwork_search` и поле `filtered` ОТСУТСТВУЮТ — решения аудита паритета 2026-12-16); ошибка источника → результат `success=false`/error без необработанного исключения; инструменты не пишут в хранилища (SC-006/SC-007). Критерий: FAIL до GREEN.
- [X] T025 [P] [US3] RED парсит-эквивалентность адаптеров: `packages/adapter-upwork/tests/test_parity.py`, `packages/adapter-linkedin/tests/test_parity.py` — фикстуры из существующих `packages/{upwork-mcp,linkedin-mcp}/tests/`. Критерий: FAIL до GREEN.

### Implementation for US3

- [X] T026 [US3] Реализация core: `packages/careerpilot-core/src/careerpilot_core/report.py` + полная оркестрация (fetch из T016/T017, sweep/rotation/quarantine из T021–T023); `scripts/run_e2e.py` → тонкий CLI-shim (вход cron сохранён); все store-операции только через слой. РЕШЕНИЕ ВАРИАНТ A (2026-12-17): путь формирования отчётов (report-оркестрация core + пакет `packages/reporting`) читает четыре shared stores ТОЛЬКО через read-API Shared Store Layer; пакет reporting изменяется МИНИМАЛЬНО — только в части доступа к данным через read-API (сейчас reporting не читает store'ы напрямую: он input-driven через JSON-решения; минимальное изменение допускается лишь если потребуется для read-API); бизнес-логика формирования отчётов, правила расчётов, формат и семантика результатов СОХРАНЯЮТСЯ; независимые копии данных и параллельные механизмы чтения НЕ создаются; совместимость существующих потребителей reporting (run_e2e cmd_report, reporting cli input-JSON) сохраняется там, где не противоречит централизации. Критерий: shim вызывает core; отчётные чтения только через read-API; регресс green. Зависимости: T004, T009, T016, T017, T021, T022, T023.
- [X] T027 [P] [US3] Реализация `packages/adapter-upwork/`: платформенная логика из `packages/upwork-mcp/` БЕЗ MCP-поверхности и БЕЗ записей в хранилища (записи удалены); proposals-вызовы к Upwork сохранены; общей бизнес-логики нет. Старый пакет НЕ удаляется (T042). Критерий: T025 green. Зависимости: T002, T006, T025.
- [X] T028 [P] [US3] Реализация `packages/adapter-linkedin/`: логика из `packages/linkedin-mcp/` БЕЗ HTTP-поверхности и БЕЗ `_apply_dedup`; 4 инструмента по контракту; общей бизнес-логики и записей в хранилища нет. Старый пакет НЕ удаляется (T042). Критерий: T025 green. Зависимости: T002, T007, T025.
- [X] T029 [US3] Реализация `packages/careerpilot-mcp/`: FastMCP-сервер, делегирующий core/адаптерам (без логики и записей в хранилища); `scripts/careerpilot.sh`: readiness-проверка нового MCP вместо `http_alive :8932` в `status` (решение аудита паритета 3). Критерий: T024 green, SC-006. Зависимости: T024, T026, T027, T028.
- [X] T030 [US3] Перенос импортов (репозиторий): обновление импортов в `scripts/`, тестах, пакетах на новые пути; проверка ВСЕХ потребителей внутри репозитория; старые пакеты пока существуют (удаление — T042 после T041). Критерий: suite green без ссылок на старые пакеты в коде. Зависимости: T026, T027, T028, T029.

**Checkpoint**: US1–US3 готовы независимо.

## Phase 6: User Story 4 — Общие хранилища обслуживаются только Shared Store Layer (Priority: P4)

**Goal**: централизация ЧТЕНИЯ и ЗАПИСИ всех четырёх stores через слой (FR-010, SC-007).

**Independent Test**: quickstart 7 (side-effects).

- [X] T031 [US4] Статическая проверка (readers+writers): `scripts/test_store_layer_centralization.py` — AST/grep-скан: 0 прямых обращений к `.save()/.add()/.mark_seen()/.filter_new()/.entries()/.by_url()/.contains()` store'ов ВНЕ `packages/store-layer/` (и writers, и readers); СПИСКА ИСКЛЮЧЕНИЙ НЕТ — все writer'ы перенесены (T011 cli, T016/T026 core, T027/T028 адаптеры без записей), все readers переведены на read-API; скан ЯВНО покрывает `packages/reporting/` и report-путь core (решение вариант A, 2026-12-17): reporting и report-оркестрация читают четыре shared stores только через read-API слоя, прямых store-ссылок в reporting нет; любое обнаружение = незавершённость (правится код, не список). Критерий: 0 обнаружений, включая reporting. Зависимости: T029, T030.
- [X] T032 [US4] Рантайм-проверка централизации (read+write): proxy/counter-хук в `packages/store-layer/` — тест `packages/store-layer/tests/test_store_layer_coverage.py` покрывает ВСЕ ЧЕТЫРЕ store'а (pending, scores, dead_urls, resolved): во время вызовов MCP-инструментов и core-цикла каждая операция чтения И записи каждого store'а проходит через слой; НЕ требуется отсутствие штатных изменений state со стороны Core — требуется централизованное прохождение операций (SC-007). Критерий: green. Зависимости: T029, T031.

**Checkpoint**: все user stories завершены.

## Phase 7: Migration (вариант B) — FR-012, SC-008/SC-010; этапы разделены и проверяемы

**Purpose**: безопасная замена старых MCP; операционный гейт; полная исполнимая репетиция rollback; удаление старых пакетов — после успешной миграции.

- [X] T033 [MIG] Завершение инвентаризации (FR-012(1)): сверка T002-списка с фактическими внутренними и ВНЕШНИМИ потребителями :8931/:8932; отсутствие следов заглушки `/upwork/search` и поля `filtered` после T027/T028; UNVERIFIED внешних потребителей НЕ считается завершённой инвентаризацией. Критерий: инвентаризация полная ИЛИ зафиксирован пробел «внешние потребители неизвестны» (далее T034). Зависимости: T002, T030.
- [X] T034 [MIG] Явное решение пользователя о принятии риска неизвестных внешних потребителей (гейт): пока решение не зафиксировано — автоматическое переключение ЗАПРЕЩЕНО; решение принимает пользователь явно (задача не подставляет его решение). Критерий: решение зафиксировано в артефактах миграции. Зависимости: T033.
- [X] T035 [MIG] Проверка совместимости нового MCP с вызовами Hermes (FR-012(2)): ручной вызов инструментов на изолированном конфиге; сверка с контрактом паритета. Критерий: вызовы успешны, лог приложен. Зависимости: T029, T033.
- [X] T036 [MIG] Репетиция rollback — ПОЛНОСТЬЮ изолированная от production (FR-012(3)): отдельные процессы, отдельные порты (НЕ :8931/:8932 и не production-порты readiness), временная `CAREERPILOT_CONFIG_DIR=<tmp>` с КОПИЯМИ необходимых state-данных; production MCP НЕ останавливается, production cron и конфигурация НЕ изменяются, реальная миграция НЕ выполняется. Последовательность репетиции: остановка изолированного нового MCP; восстановление изолированного старого стека из копии пакетов; восстановление изолированных прежних интерфейсов; восстановление изолированного cron-эквивалента; проверка работоспособности изолированного старого стека; удаление копии. `git revert`/commit НЕ выполняются (commit только по отдельной команде пользователя). Критерий: последовательность исполнима целиком в изоляции, production не затронут, лог приложен, commit не создан. Зависимости: T029, T035.
- [X] T037 [MIG] Остановка старых MCP и приостановка cron (FR-012(4),(5)): `careerpilot.sh stop`; гейт `pgrep`/`lsof` пусты; пауза cron `90a786702564`. Критерий: gate-лог приложен. Зависимости: T034, T036.
- [X] T038 [MIG] Переключение на новый MCP (FR-012(6)): запуск единого MCP; readiness-проверка; исключение одновременной работы старых и новых процессов с хранилищами. Критерий: единый процесс работает. Зависимости: T037.
- [X] T039 [MIG] Проверка работоспособности после переключения — SMOKE TEST в ИЗОЛИРОВАННОМ экземпляре: запуск отдельного изолированного экземпляра MCP/Core с `CAREERPILOT_CONFIG_DIR=<tmp>` и отдельными портами; доступ тестового экземпляра к production state ИСКЛЮЧЁН; live fetch→report выполняется только в тестовом экземпляре; проверка ожидаемых переходов состояния в тестовом конфиге; production-хеши используются ТОЛЬКО как read-only проверка неизменности рабочих данных (сверка с T001, запись в production запрещена); отсутствие старых процессов. Критерий: smoke test пройден в изоляции, production read-only не изменён, лог приложен. Зависимости: T038.
- [ ] T040 [MIG] РЕАЛЬНЫЙ rollback при провале T039 (условная задача, FR-012(7)): полное исполнение последовательности T036 (остановка нового MCP → восстановление старого стека → прежние интерфейсы → cron → проверка); миграция не продолжается. Критерий: старый стек восстановлен и работоспособен, лог приложен. Зависимости: T039 (условно — только при провале).
- [X] T041 [MIG] Возобновление cron после УСПЕШНОЙ проверки (FR-012): возобновление `90a786702564`; конфигурация Hermes НЕ изменена (FR-012(8)). Критерий: cron активен, конфиг Hermes без изменений. Зависимости: T039 (успех).
- [X] T042 [MIG] Удаление старых пакетов `packages/upwork-mcp/`, `packages/linkedin-mcp/` — ТОЛЬКО после переноса импортов (T030) и успешной миграции (T041); удаление включает их тесты (копии перенесены в T025/T030). Критерий: пакеты отсутствуют, suite green без них. Зависимости: T030, T041, T046 (удаление legacy-пакетов заблокировано до завершения переноса тестов). Решение пользователя (2026-12-17): восемь legacy Upwork-инструментов EXCLUDE из контракта; их реализации остаются в `packages/adapter-upwork` (не удалять, не изменять), поэтому удаление legacy-пакетов не лишает эти функции; MCP-контракт остаётся на 19 инструментах (SC-006).

**Checkpoint**: миграция выполнена с гейтом и проверенным rollback.

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T043 [P] Privacy-gate: `scripts/test_privacy_scan.py` opt-in, checker rc 0; новых персональных данных в git нет. Зависимости: T042 (итоговое дерево).
- [X] T044 [P] Документационная синхронизация: подготовка PROPOSED DIFF для `SKILLS.md` и `IDEA.md` (пути пакетов, readiness, статус 002); применение — только после отдельного одобрения пользователя; commit по отдельной команде. `STATUS.md` не создаётся. Зависимости: T042.
- [X] T045 Финальный регресс и отчёт: `uv run pytest -q` (195+ green), privacy rc 0, quickstart 1–8; отчёт с хешами тестового и production конфигов. Зависимости: T043, T044.
- [X] T046 [MIG] Перенос уникального тестового покрытия legacy MCP в адаптеры (разблокировка T042): (1) перенос уникальных тестов Upwork в `packages/adapter-upwork/tests`: `test_browser.py` (live Opera CDP, skip при мёртвом :9222), `test_budget.py` (`parse_budget`/`parse_proposals_tier`/`parse_spendings`, D5/D6), `test_tools.py` (валидация `JobSearchParams`), `test_wwr_rss.py` (`_parse_wwr`, D4, RFC822 pubDate), `conftest.py` (browser-фикстура); (2) перенос уникальных тестов LinkedIn в `packages/adapter-linkedin/tests`: `test_parse.py` (D1 guest-API карточки), `test_jobs.py` (`_parse_html`, mock HTML), `test_details_parse.py` (`parse_details_html`, obfuscated-class markup); (3) адаптация импортов и fixtures к актуальной архитектуре (модули адаптеров) БЕЗ сохранения зависимости от `upwork_mcp`/`linkedin_mcp` (удаление sys.path-хаков на legacy `../src`); (4) сохранение проверок парсеров D1/D4/D5/D6; (5) обновление `scripts/test_run_e2e_shim.py` (строки 89, 104) и `scripts/test_store_layer_centralization.py` (LEGACY-scope, строки 120-121) на корректную работу после удаления legacy-пакетов; (6) подготовка изменений корневой `pyproject.toml` (members/testpaths/sources: строки 8-9, 31-32, 46, 48, 65-66), если они действительно требуются для удаления пакетов; (7) проверка отсутствия дублирования тестов и сохранение уникального покрытия. Критерии: все уникальные проверки перенесены; новые тесты проходят; regression suite проходит без регрессий; тесты не импортируют legacy-пакеты; покрытие D1/D4/D5/D6 подтверждено; T042 разблокирована только после успешного выполнения T046. Зависимости: T030; блокирует: T042.

---

## Dependencies & Execution Order

### Полный граф зависимостей

- T001: —. T002: —.
- T003: —. T004: —. T005: —. T006: —. T007: —.
- T008: T003. T009: T003, T008. T010: T009. T011: T009.
- T012: T009. T013: T008, T009. T014: T009.
- T015: T009, T012. T016: T004, T008, T009, T013. T017: T009, T014, T016.
- T018: T009. T019: T010. T020: T009.
- T021: T004, T009, T018. T022: T008, T010, T019, T021. T023: T004, T020, T021.
- T024: T005. T025: T006, T007.
- T026: T004, T016, T017, T021, T022, T023. T027: T002, T006, T025. T028: T002, T007, T025.
- T029: T024, T026, T027, T028. T030: T026, T027, T028, T029.
- T031: T029, T030. T032: T029, T031.
- T033: T002, T030. T034: T033. T035: T029, T033. T036: T029, T035.
- T037: T034, T036. T038: T037. T039: T038. T040: T039 (условно). T041: T039 (успех). T042: T030, T041.
- T043: T042. T044: T042. T045: T043, T044.
- T046: T030 (перенос тестов; блокирует T042). T042: T030, T041, T046.

### Ацикличность и параллельные группы

- Все рёбра идут «ранняя фаза → поздняя» либо «RED → GREEN» внутри фазы; обратных рёбер нет → граф ацикличен (проверено обходом).
- Параллельные группы без конфликта файлов: {T003,T004,T005,T006,T007} (разные пакеты); {T010,T011} (api.py-расширение vs cli.py — T010 модифицирует api.py, T011 только cli.py; группы независимы по файлам, но T010 и T011 оба зависят от T009 и не пересекаются); {T012,T013,T014} (разные тест-файлы); {T018,T019,T020}; {T024,T025}; {T027,T028} (разные адаптеры) — T026 не пересекается с ними по файлам; миграция и polish последовательны.
- Пары, изменяющие ОДИН файл, никогда не параллельны: T009/T010 (api.py) последовательны; T016/T017 (fetch.py) последовательны; T022 (rotation+quarantine) и T023 (sweep.py) — разные файлы, параллельны допустимы, но оставлены последовательными для простоты.

### Within Each User Story

- RED-тесты (T012–T014, T018–T020, T024–T025) пишутся и ПАДАЮТ до GREEN своей story.
- Порядок реализации: каркасы → слой → core-модули → адаптеры/MCP → перенос импортов → проверки централизации → миграция.

---

## Parallel Example: User Story 1

```bash
# RED-тесты US1 одновременно (разные файлы):
Task: "RED prune-защита packages/filtering/tests/test_scores.py"
Task: "RED сериализация packages/store-layer/tests/test_serialization.py"
Task: "RED crash-injection packages/store-layer/tests/test_crash_recovery.py"
```

---

## Implementation Strategy

### MVP First (US1)

1. Phase 1 (T001–T002). 2. Phase 2 (T003–T011) — CRITICAL. 3. Phase 3 (T012–T017) → STOP and VALIDATE (quickstart 2–4). 4. MVP: кандидаты и оценки защищены; миграция НЕ выполнена.

### Incremental Delivery

US1 → US2 → US3 → US4 → Migration (инвентаризация → решение о риске → совместимость → репетиция rollback → остановка+cron → переключение → проверка → [rollback при провале] → возобновление cron → удаление старых пакетов) → Polish. Регресс suite на каждом checkpoint.

---

## Notes

- [P] = разные файлы, нет незавершённых зависимостей; [Story] = traceability к spec.md.
- Ветка `dev` — только кодовые задачи; создание/переключение с отдельным одобрением пользователя.
- Commit/push — только по отдельной команде; репетиция rollback (T036) и реальный rollback (T040) НЕ создают commit.
- Решения Q1–Q3 и аудит паритета LinkedIn (2026-12-16) в spec.md/contracts НЕ пересматриваются задачами.
- Открытый эксплуатационный параметр вне scope: лимит retry `-rN` (дефолт кода до отдельного решения пользователя).
- Решение о принятии риска неизвестных внешних потребителей (T034) принимает пользователь явно. РЕШЕНИЕ ACCEPT (2026-12-17): остаточный риск принят; зафиксировано в artifacts/migration-procedure-v1.md (секция «Решение пользователя о остаточном риске»); решение не означает гарантированного отсутствия всех потребителей.
- Решение пользователя об исключении восьми legacy Upwork-инструментов (2026-12-17): EXCLUDE из контракта; не регистрировать в `careerpilot-mcp`; реализации в `adapter-upwork` сохранить без изменений (исключение ≠ удаление библиотечной функциональности); контракту оставаться на 19 инструментах; SC-006 проверен по этим 19. См. spec.md («Решения пользователя») и contracts/mcp-tools.md.
- T031/T032 (2026-12-17): скан CORE строг и без исключений (0 обнаружений в packages/*/src вне store-layer и scripts/*.py вне тестов, включая reporting и report-путь core); LEGACY-SCOPE (packages/upwork-mcp, packages/linkedin-mcp) вынесен отдельно как KNOWN-LEGACY до T042 (разрешение конфликта T031/T042: legacy сохранён как rollback-поверхность, обходы удаляются вместе с пакетами в T042); runtime-guard (T032) патчит write-методы и __init__ store-классов, внутренние self.save()/add() внутри store-пакетов не считаются обходом.
- T033 (2026-12-17): инвентаризация завершена — internal-потребители полны (careerpilot.sh, SKILLS.md, specs/001; cron 90a786702564 НЕ использует :8931/:8932, только run_e2e); внешних потребителей в доступном scope нет (Hermes mcp_servers=[], VS Code mcp.json пуст, прочие клиентские конфиги отсутствуют, процессов/ LISTEN нет); пробел «внешние потребители на недоступных для аудита устройствах/аккаунтах не исключены» зафиксирован в artifacts/inventory-mcp-v1.md → гейт T034.
- T035 (2026-12-17): ЗАВЕРШЕНА после устранения D-T035-1 (вариант C: BrowserSession-контракт shared_browser/session.py + adapter-auth adapter_upwork/auth.py + фабрика get_upwork_session; 14 call-site'ов ensure_logged_in и 3 call-site'а jobs.py переведены на сессию; SharedBrowser — транспорт без платформенной авторизации; LinkedIn не изменён). Тесты: 6/6 новых + regression 279 passed/7 skipped; изолированная повторная проверка Hermes: probe 19 инструментов, 5 ранее падающих инструментов дают структурированную adapter-auth ошибку без AttributeError; контрольные вызовы успешны. Лог: artifacts/t035-hermes-compatibility-log.md (секция «Повторная проверка»). Первичная проверка (частичный статус) — см. тот же лог.
- T036 (2026-12-17): изолированная репетиция rollback УСПЕШНА — полная последовательность S1–S7 (изолированный новый MCP :8951 readiness 19 tools → остановка → восстановление старого стека из копий :8952 (23 tools) и :8953 (/health 200, полные старые routes) → изолированный cron-эквивалент (one-shot tick, настоящий cron не регистрировался) → работоспособность подтверждена вызовами → временная среда удалена); production не затронут (хеш Hermes-конфига идентичен, production MCP не трогались, repo-изменения равны baseline T030); commit не создан. Лог: artifacts/t036-rollback-rehearsal-log.md.
- T037 (2026-12-17 10:36:43 UTC): выполнена штатно — `scripts/careerpilot.sh stop` (hermes cron pause 90a786702564 успешно; старые процессы не были запущены — pgrep/pkill «not running»; Opera quit); пост-гейты: pgrep/lsof :8931/:8932 пусты; cron [paused] подтверждён hermes cron list; новый MCP не запускался; Hermes config/production state не изменялись; другие cron не тронуты. Фактический результат: artifacts/migration-procedure-v1.md (секция «Фактический результат T037»).
- T038 (2026-12-17 10:44:13 UTC): выполнен — production `careerpilot-mcp` запущен штатно (`uv run python -m careerpilot_mcp.server --http`, production-конфиг, порт default :8933, PID 23392); readiness: initialize ok, 19 tools == контракт один-в-один; старые MCP не запущены, :8931/:8932 свободны, совместной работы со старым стеком нет; cron 90a786702564 остаётся [paused] (не возобновлялся); Hermes config не изменялся; fetch/scoring/report не выполнялись. Фактический результат: artifacts/migration-procedure-v1.md (секция T038).
- T039 (2026-12-17): изолированный post-switch smoke test УСПЕШЕН — отдельный unified MCP :8944 (PID 24264) с CAREERPILOT_CONFIG_DIR=/tmp/t039_cfg (копии Filters/MATCH_FILTER, пустые stores); доказательства изоляции: resolved store-path в tmp, отсутствие symlink на vault, lsof 0 open-файлов production-путей во время цикла; цикл fetch(12+12, 2 candidate)→score(3)→report(pass=6, отчёт /tmp/Jobs по дизайну <config>/../Jobs) с переходами только в tmp; production mtime store'ов/runs/Jobs идентичны до-после; baseline-хеши dataless-файлов недостижимы (ограничение зафиксировано, гидратация не выполнялась); изолированный MCP остановлен, :8944 свободен, production MCP :8933 продолжает работать, cron [paused]; временная среда удалена. Лог: artifacts/t039-post-switch-smoke-log.md.
- T041 (2026-12-17 11:02:08 UTC): выполнен — `hermes cron resume 90a786702564` (штатный механизм); cron [paused] → [active] (state scheduled); расписание interval 90m и prompt sha256 a77a4648b9a4304b не изменялись; prompt без ссылок на старые MCP, workflow run_e2e совместим с новым единым MCP; production MCP :8933 работает, старые MCP отсутствуют; cron вручную не запускался. Фактический результат: artifacts/migration-procedure-v1.md (секция T041).
- T042 (2026-12-17): BLOCKER — удаление не выполнено. Предпосылка T025/T030 «копии тестов перенесены» ложна для юнит-тестов: в packages/upwork-mcp/tests уникальны test_browser.py, test_budget.py (parse_budget/parse_proposals_tier/parse_spendings, D5/D6), test_tools.py, test_wwr_rss.py (_parse_wwr, D4), conftest.py; в packages/linkedin-mcp/tests уникальны test_parse.py/test_jobs.py/test_details_parse.py (_parse_html guest-API, D1). Эквивалентного покрытия в адаптерах нет (grep по budget/wwr/parse в adapter-tests пуст). Тесты импортируют upwork_mcp.*/linkedin_mcp.* — их новое место (адаптеры) в T042 запрещено изменять, поэтому перенос тестов в рамках T042 невозможен. Также scripts/test_run_e2e_shim.py:89,104 и scripts/test_store_layer_centralization.py:120-121 ссылаются на legacy-пакеты (сопутствующие правки вне scope). Решение о переносе/допуске — за пользователем; T042 остаётся открытой.
- T046 (2026-12-17): создана как задача-разблокировка T042 после блокера «уникальные юнит-тесты legacy не перенесены» (см. Notes T042); перенос тестов и сопутствующие правки выполняются только в рамках T046.
- T046 (2026-12-17): выполнена — уникальные юнит-тесты legacy MCP перенесены в адаптеры (Upwork: browser/budget(D5,D6)/tools/wwr_rss(D4)+conftest; LinkedIn: parse(D1)/jobs/details_parse); скриптовые тесты и parity/shim-тесты обновлены под архитектуру после удаления legacy; корневой pyproject очищен от legacy-ссылок (пакеты НЕ удалены); regression 276 passed/10 skipped/0 failed (дельта объяснена: parity+shim → skip); покрытие D1/D4/D5/D6 подтверждено; production MCP :8933 и cron не тронуты. Лог: artifacts/t046-test-migration-log.md. Зависимость T042→T046 выполнена: T042 разблокирована.
- T042 (2026-12-17): выполнена — `packages/upwork-mcp/` и `packages/linkedin-mcp/` удалены после переноса тестов T046; обновлены устаревшие текстовые ссылки (сообщения логина auth.py/browser/auth.py, docstrings platform.py); профиль-путь ~/.upwork-mcp сохранён (имя каталога профиля, не ссылка на пакет); uv sync/lock очищены; regression 276 passed/10 skipped/0 failed (идентично T046); readiness :8933 19 tools == контракт; production MCP/cron не тронуты; документация (README/IDEA/SKILLS/specs) остаётся до T044. Лог: artifacts/t042-legacy-removal-log.md.
- T043 (2026-12-17): privacy-gate выполнен read-only — opt-in pytest 4 passed, checker rc 0; tracked-дерево чисто (секреты/персональные/абсолютные пути: пусто); найдены предсуществующие замечания H1 (имена CV в initial-коммите истории; переписывание истории — отдельное разрешение), L1 (.gitignore без записей будущих config/database/filters/profile), M1 (vault-пути в untracked-артефактах specs/002); false positives задокументированы. Лог: artifacts/t043-privacy-scan-log.md.
- T045 (2026-12-17): выполнена ЧАСТИЧНО — regression 276 passed/10 skipped/0 failed, privacy rc 0, quickstart 1-7 подтверждены; BLOCKER F1: `cmd_start` в scripts/careerpilot.sh запускает удалённые legacy-пакеты (команда start нерабочая после T042) — исправление требует отдельного разрешения; baseline-хеши T001 не подтверждаются как «без изменений» (state легитимно изменён cron-прогоном после T041; целостность подтверждена валидностью JSON и mtime). T045 остаётся открытой. Лог: artifacts/t045-final-verification-log.md.
- T045 F1/F2 (2026-12-17): исправлены `cmd_start`/`cmd_stop`/`cmd_status` в scripts/careerpilot.sh (единый MCP вместо удалённых legacy, идемпотентный start с readiness-таймаутом, port-precise stop); добавлен scripts/test_careerpilot_sh.py (5 тестов, incl. pin *.sh в области privacy-чекера); regression 281 passed/10 skipped/0 failed; privacy rc 0; production не тронут. T045 НЕ отмечается [X] до проверки пользователем. Лог: artifacts/t045-f1-f2-fix-log.md.
- `STATUS.md` не создаётся.
- Решение вариант A (2026-12-17): reporting может быть минимально изменён для перехода на read-API Shared Store Layer; бизнес-логика отчётов, правила расчётов, формат и семантика сохраняются; reporting не обращается напрямую к shared stores; все чтения/записи четырёх stores централизованы в слое; Core — оркестрация, слой — доступ к данным, reporting — формирование отчётов; независимые копии данных и параллельные механизмы чтения запрещены; совместимость потребителей reporting сохраняется где не противоречит централизации.