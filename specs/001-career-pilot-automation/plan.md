# Implementation Plan: CareerPilot Job-Search Automation

**Branch**: `001-career-pilot-automation` (spec directory only; work on `main`) | **Date**: 2026-12-15 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-career-pilot-automation/spec.md`

**Note**: Brownfield-план: код уже реализован (Baseline верифицирован в spec.md); план описывает существующую архитектуру как технический контекст и целевой контракт для оставшегося scope. Пункт C (Q1) закрыт 2026-12-16 (этапы 2–9: Pending на fetch, Recovery-sweep, журнал разрешений); пункт E (Q2) ВНЕ текущего scope.

## Summary

Плановый конвейер поиска вакансий для единственного кандидата: опрос четырёх источников по настраиваемому расписанию, дедупликация, hard-фильтрация по MD-канону пользователя, agent-scored Match (порог из канона), статусы Pass/Skip/Pending с очередью, отчёт один-файл-на-дату в vault с дозаписью, компактная сводка в мессенджер-канал, черновики откликов (target), отказоустойчивость (ретрай→skip, degraded-режим, автоперезапуск браузера) и единая команда управления стеком. Технический подход: uv-workspace из семи Python-пакетов, браузер Opera через CDP, LLM-суждение внутри Hermes Agent, state в JSON/MD vault, планировщик — Hermes cron.

## Technical Context

**Language/Version**: Python 3.12+ (uv workspace; interpreter 3.14 в `.venv`); bash для скрипта управления стеком.

**Primary Dependencies**: patchright/playwright (CDP-клиент к Opera), fastmcp + fastapi + uvicorn (HTTP-серверы upwork-mcp/linkedin-mcp), pydantic; Hermes Agent (agent-side LLM-суждение); `hermes` CLI (управление cron).

**Storage**: локальные файлы: state-JSON в vault (`Config/dead_urls.json`, `Config/pending.json`, `Config/scores.json`, `Config/resolved.json` + архивы `Config/resolved_archive_YYYY-MM.json` с 2026-12-16), MD-канон пользователя (правила/промпты/профиль/настройки — только чтение), отчёты `Jobs/<date>.md`, артефакты прогонов `Config/runs/<YYYY-MM-DD_HH-MM>/`. БД отсутствует.

**Testing**: pytest (+pytest-asyncio), 199 тестов (192 passed + 7 skipped: privacy-gate opt-in и browser-тесты Opera CDP); live-тесты браузера под skipif при отсутствии CDP; suite зелёный без живой среды.

**Target Platform**: macOS (машина кандидата), Opera с отладочным портом :9222; cron-прогоны через Hermes gateway.

**Project Type**: CLI/automation pipeline (uv workspace, 7 пакетов) + планировщик Hermes cron; HTTP-серверы MCP — опциональный слой.

**Performance Goals**: плановый прогон ≤ 10 минут включая degraded-режим (SC-001); сводка в канал ≤ 1 мин после завершения (SC-004).

**Constraints**: отказоустойчивость (1 ретрай на источник → skip + `error=1`; degraded без браузера; прогон не прерывается ни одним сервисом); privacy — никаких персональных данных в публичном репозитории (FR-014/SC-006); канон-документы пользователя только на чтение (FR-015); suite зелёный без среды (SC-007).

**Scale/Scope**: единственный кандидат; 4 источника; интервал расписания настраиваем (текущая конфигурация — 90 мин, факт среды); vault-state: dead_urls ≤ 5000 URL, scores ≤ 2000 записей (prune — открытый пункт E).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

`.specify/memory/constitution.md` — unfilled-шаблон (placeholder-принципы без содержимого). Проверка по конституции **пропущена штатно** (skip gracefully): нормативных MUST-принципов нет. Операционные ограничения проекта (privacy, read-only канон, отказоустойчивость) зафиксированы в spec (FR-009/014/015) и верифицированы в Baseline (B8/B11/B12/B13).

**Gates**: PASS ( constitution skipped — template; project constraints верифицированы в Baseline).

## Project Structure

### Documentation (this feature)

```text
specs/001-career-pilot-automation/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output (/speckit-plan command)
├── data-model.md        # Phase 1 output (/speckit-plan command)
├── quickstart.md        # Phase 1 output (/speckit-plan command)
├── contracts/           # Phase 1 output (/speckit-plan command)
├── checklists/requirements.md
└── tasks.md             # Phase 2 output (/speckit-tasks command - NOT created by /speckit-plan)
```

### Source Code (repository root)

```text
packages/
├── shared-browser/      # CDP-клиент к Opera (patchright), CF-guard
├── dedup/               # журнал виденных ссылок (dead_urls.json)
├── filtering/           # hard-фильтры из MD-канона, parser/, engine, match, scores, pending, cli
├── reporting/           # writer.py (Jobs/<date>.md), summary.py, cli.py
├── notify/              # send_telegram (env-креды, never raise)
├── upwork-mcp/          # тулы Upwork + remote boards (FastMCP server :8931)
└── linkedin-mcp/        # тулы LinkedIn guest-API (FastAPI server :8932, standalone src/server.py)
scripts/
├── run_e2e.py           # оркестратор: фазы fetch / report
├── ensure_opera.py      # автоперезапуск Opera с CDP при мёртвом :9222
├── careerpilot.sh       # единая команда start|stop|status
└── test_ensure_opera.py # тесты гейта/degraded
tests/                   # per-package tests (pytest testpaths в корневом pyproject.toml)
```

**Structure Decision**: uv-workspace monorepo (существующий, не менялся): packages = изолированные домены с собственными tests; scripts = точка входа оркестрации и управления стеком; specs/ = артефакты spec-kit. Новый код в рамках оставшегося scope (валидация FR-008/Q4) добавляется в существующие пакеты/скрипты без перестройки структуры.

## Complexity Tracking

> Violations не зафиксированы (Constitution Check пропущен как unfilled-template; операционные ограничения верифицированы в Baseline). Таблица пуста.

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| — | — | — |