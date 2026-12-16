# Quickstart Validation Guide: CareerPilot Job-Search Automation

*Runnable сценарии, доказывающие работу фичи end-to-end. Контракты — в `contracts/`, сущности — в `data-model.md`.*

## Prerequisites

- macOS, uv-окружение репозитория (`uv sync` в корне).
- Opera установлена; для полного режима — запущена с CDP :9222 (или поднимется через `scripts/careerpilot.sh start` / `ensure_opera.py`); degraded-режим работает и без браузера.
- Опционально: env-креды мессенджер-канала (`CAREERPILOT_TG_BOT_TOKEN`, `CAREERPILOT_TG_CHAT_ID`); без них прогон продолжается, сводка не отправляется.
- Vault-путь: `~/Library/Mobile Documents/iCloud~md~obsidian/Documents/Agent/CareerPilot` (для cron-прогонов — шаг `brctl download <vault>/Config`).

## V1. Suite green without live environment (SC-007, B12)

```bash
uv run pytest -q
```

**Expected**: 192 passed, 7 skipped, 0 failed при выключенном CDP (skipif: browser-тесты Opera CDP и privacy-gate opt-in).

## V2. Stack status (FR-010, B9)

```bash
./scripts/careerpilot.sh status
```

**Expected**: строки `opera-cdp: UP/DOWN`, `upwork-mcp: UP/DOWN`, `linkedin-mcp: UP/DOWN`, cron `active/paused`.

## V3. Manual two-phase run (FR-001/004/005/006/007, US1/AC4)

```bash
uv run python scripts/run_e2e.py fetch --limit 5 --query "Full Stack React Node"
# agent scoring hard-pass кандидатов:
uv run python -m filtering.cli score --url <url> --match <0-100> [--reason "..."] [--blockers "a;b"]
uv run python scripts/run_e2e.py report --run-dir <run dir> --notify
```

**Expected**: run dir `Config/runs/<YYYY-MM-DD_HH-MM>/` с candidates.json/summary.json; файл дня `Jobs/<YYYY-MM-DD>.md` создан/дополнен по контракту `contracts/vault-artifacts.md` (frontmatter + история `"HH:MM": N`; при 0 Pass — frontmatter-only); сводка отправлена в канал (при наличии кредов) в формате `contracts`/data-model «Run notification».

## V4. Fault tolerance (FR-009, US2)

- Выключить Opera и выполнить V3-fetch: **Expected** — автоперезапуск браузера и полный прогон; если браузер не поднялся — degraded-режим (только remoteok + weworkremotely) + notify, прогон не прерван.
- Недоступный источник (обрыв сети): **Expected** — 1 ретрай, затем `error=1` в сводке, остальные источники отработали.

## V5. Stack control cycle (FR-010, US3)

```bash
./scripts/careerpilot.sh stop && ./scripts/careerpilot.sh status && ./scripts/careerpilot.sh start
```

**Expected**: stop — cron paused, серверы DOWN, Opera quit; start — все слои UP/active (идемпотентно).

## V6. Rules change without code (SC-008, FR-003)

Изменить порог/критерий в `Config/MATCH_FILTER.md` или `Config/Filters/*.md` (только пользователь) → следующий прогон применяет новые правила; код не правится. **Expected**: поведение фильтрации меняется после правки канона.

## Out of scope for this guide

- Черновики cover letter (FR-008 target, B14 unverified): валидировать на первом Pass-дне (Q4) — появление `Jobs/<date>/drafts/<HH-MM>/<n>_<slug>.md`.
- Открытые пункты C/E (Q1/Q2): пункт C закрыт 2026-12-16 (этапы 2–7: Pending на fetch, Recovery-sweep, журнал разрешений); пункт E — вне текущего scope acceptance.