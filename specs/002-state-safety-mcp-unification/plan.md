# Implementation Plan: State Safety and MCP Unification (CareerPilot)

**Branch**: `002-state-safety-mcp-unification` (spec directory only; работа на `main`) | **Date**: 2026-12-16 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/002-state-safety-mcp-unification/spec.md`

## Summary

Спецификация 002 объединяет два направления: (1) безопасность состояния — защита оценок при prune, жизненный цикл каталогов `runs/` (recovery, ротация, карантин, блокировки, crash recovery); (2) объединение двух существующих MCP-серверов (Upwork FastMCP :8931 и LinkedIn FastAPI HTTP :8932) в единый CareerPilot MCP с выделением CareerPilot Core и Shared Store Layer. Подход (brownfield): существующие store-классы (`DedupStore`, `PendingStore`, `ScoreStore`, `ResolvedStore`), filtering engine, notify и shared-browser **не переписываются**; пакет `reporting` также не переписывается, но по решению **вариант A (2026-12-17)** допускаются МИНИМАЛЬНЫЕ изменения — только в части доступа к данным через read-API Shared Store Layer (бизнес-логика формирования отчётов, правила расчётов, формат и семантика результатов сохраняются; независимые копии данных и параллельные механизмы чтения не создаются); поверх store'ов добавляется тонкий Shared Store Layer (сериализация + атомарность + fresh-load-under-lock), оркестрация из `scripts/run_e2e.py` переносится в новый пакет `careerpilot-core`, платформенные серверы превращаются в адаптеры-библиотеки без записи в общие хранилища, новый пакет `careerpilot-mcp` предоставляет единый интерфейс инструментов Hermes. Миграция — вариант B (остановка старых MCP до переключения, 8 условий FR-012). Решения Q1–Q3 приняты пользователем и не пересматриваются.

## Technical Context

**Language/Version**: Python 3.14, uv workspace (monorepo, `pyproject.toml` в корне)

**Primary Dependencies**: fastmcp (Upwork MCP), fastapi/uvicorn (LinkedIn HTTP), pytest; без новых внешних зависимостей, кроме переноса существующих

**Storage**: локальные JSON state-файлы в vault `Agent/CareerPilot/Config/` (`pending.json`, `scores.json`, `dead_urls.json`, `resolved.json`) + каталоги `runs/`; атомарная запись tmp+`os.replace`; блокировки `fcntl.flock` на стабильных lock-файлах (`runs/.sweep.lock`, `runs/.locks/<N>.lock`), per-run lock-файлы не удаляются

**Testing**: pytest (сейчас 195 passed / 4 skipped); план добавляет integration/crash-injection/contract-тесты (см. research.md D10)

**Target Platform**: macOS (APFS), Opera CDP :9222, Hermes agent runtime; cron-задача `90a786702564` (every 90m)

**Project Type**: uv-workspace monorepo: библиотеки + CLI-скрипты + MCP-сервер

**Performance Goals**: объёмы малы (runs ≈ 1.5 КБ/каталог, ≈16 каталогов/сутки); критична не производительность, а отсутствие lost update и потерь кандидатов

**Constraints**: решения Q1 (KEEP=7 суток, ротация по маркерам под global lock), Q2 (карантин 7 суток, pre-delete-проверки, аудиторное событие в существующем журнале, FR-013), Q3 (вариант B миграции, 8 условий); privacy-правила (ничего персонального в git, кроме email; креды только env); канонические MD правит пользователь; state-файлы вне scope тестов не изменяются

**Scale/Scope**: один кандидат, один cron-цикл 90 мин, ≤50 каталогов в окне sweep'а; единый MCP-процесс вместо двух серверов

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` — **незаполненный шаблон** (placeholder-принципы, нет ратифицированных принципов). Ратифицированных конституционных принципов нет; gate оценивается по действующим правилам проекта, зафиксированным в IDEA.md/SKILLS.md и аудитах: TDD-дисциплина (RED→GREEN), privacy-gate (скан на персональные данные, rc 0), запрет изменения канонических MD и state-файлов вне scope, отсутствие персональных данных в git, шаг за шагом с подтверждением пользователя. Нарушений gate не выявлено: план не вводит новых внешних зависимостей, не трогает конституционные документы и не расширяет scope без необходимости. Наблюдение (не violation): конституция не ратифицирована — зафиксировано в отчёте, изменение конституции вне scope этой задачи.

**Post-design re-check (после Phase 1)**: дизайн (store-layer поверх существующих store-классов, адаптеры без записи в хранилища, единый MCP) не нарушает перечисленные правила; privacy-gate и TDD учитывают в стратегии тестирования; ограничений Q1–Q3 не нарушает.

## Project Structure

### Documentation (this feature)

```text
specs/002-state-safety-mcp-unification/
├── plan.md              # этот файл (/speckit-plan)
├── research.md          # Phase 0
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1
├── contracts/           # Phase 1 (mcp-tools.md, store-layer.md, lock-protocol.md)
├── checklists/requirements.md
└── tasks.md             # Phase 2 — НЕ создаётся этой командой
```

### Source Code (repository root)

```text
packages/
├── dedup/                  # BEZMEN: DedupStore, normalize_url
├── filtering/              # BEZMEN: engine, pending, scores, resolved, cli, config
├── reporting/              # минимальные изменения (вариант A): доступ к данным через read-API слоя; бизнес-логика/формат/семантика сохранены
├── notify/                 # BEZMEN: Telegram
├── shared-browser/         # BEZMEN: Opera CDP + cloudflare guard
├── lmstudio/               # stub — вне scope
├── adapter-upwork/         # БЫЛО upwork-mcp: платформенные инструменты без MCP/HTTP-поверхности
│   └── src/adapter_upwork/ #   и без записи в общие хранилища (proposals-вызовы к Upwork сохранены)
├── adapter-linkedin/       # БЫЛО linkedin-mcp: гостевой API LinkedIn без HTTP-поверхности
│   └── src/adapter_linkedin/
├── careerpilot-core/       # НОВОЕ: оркестрация fetch/report/sweep/rotation/quarantine
│   └── src/careerpilot_core/
├── store-layer/            # НОВОЕ: Shared Store Layer — lock+atomicity поверх существующих store'ов
│   └── src/store_layer/
└── careerpilot-mcp/        # НОВОЕ: единый FastMCP-сервер (интерфейс инструментов Hermes)
    └── src/careerpilot_mcp/
scripts/
├── run_e2e.py              # тонкий CLI-shim над careerpilot-core (совместимость с cron)
├── ensure_opera.py         # BEZMEN
└── test_*.py               # существующие тесты + новые integration/crash/contract-тесты
```

**Structure Decision**: monorepo-вариант «библиотеки + CLI + MCP-сервер». Новые пакеты `careerpilot-core`, `store-layer`, `careerpilot-mcp`; существующие `upwork-mcp`/`linkedin-mcp` переименовываются в `adapter-upwork`/`adapter-linkedin` (имя «mcp» больше не соответствует роли библиотеки; переименование обосновано единой целью Q3 и обновляет импорты/тесты одним проходом). Оркестрация переносится из скрипта в core; `scripts/run_e2e.py` остаётся точкой входа для cron (обратная совместимость вызова). Store-классы filtering/dedup не переезжают — store-layer оборачивает их на месте (минимум переноса, максимум переиспользования 195 существующих тестов).

## Complexity Tracking

> Violations не выявлены (конституция не ратифицирована; правила проекта соблюдены). Таблица не заполняется.