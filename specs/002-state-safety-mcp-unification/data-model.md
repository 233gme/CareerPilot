# Data Model: State Safety and MCP Unification (Phase 1)

Форматы существующих state-файлов не изменяются (Assumptions спеки); ниже — сущности, их поля, связи и переходы состояний, включая вводимые маркеры и аудит-события.

## RunDirectory (каталог прогона)

- Поля: имя `YYYY-MM-DD_HH-MM` (timestamp источника возраста); путь `Config/runs/<name>`; состояние (см. переходы).
- Состояния и переходы:
  - `reserved` — каталог зарезервирован per-run lock'ом, артефакты не записаны;
  - `artifacts-complete` — записаны `candidates.json` + `summary.json` + stamp `.fetch_complete` (валиден: отпечаток совпадает);
  - `swept` — recovery sweep обработал кандидатов и записал `.recovered` (маркер действителен);
  - `quarantined` — артефакты отсутствуют/повреждены/stamp невалиден/orphan temp: маркер не ставится, ротацией не удаляется;
  - `rotated` — каталог удалён (только из `swept` старше KEEP, либо из `quarantined` старше 7 суток после всех pre-delete-проверок и подтверждённого аудит-события).
- Валидация: возраст по timestamp имени; маркеры проверяются по отпечатку `{dev, ino, size, mtime_ns}`; устаревший маркер недействителен.

## Markers

- `.fetch_complete` (token-stamp): отпечаток заверяемого `candidates.json` `{st_dev, st_ino, st_size, st_mtime_ns}`; пишется после атомарной записи артефактов (D9); невалиден при несовпадении отпечатка.
- `.recovered` (маркер sweep): отпечаток обработанного `candidates.json`; пишется под global lock после потребления кандидатов; guard'ы re-queue — «не в pending ∪ не в журнале».

## Locks

- Global: `runs/.sweep.lock` — flock EX/NB; удерживается на фазу обновления store'ов (P5), sweep/report-фазу, ротацию и карантин-проверки; порядок захвата global → per-run.
- Per-run: `runs/.locks/<N>.lock` — flock EX/NB; удерживается на P3–P4 (резервация + артефакты); файл не удаляется никогда; ENOENT трактуется только под global lock.

## Store Entries (существующие форматы)

- PendingEntry (`pending.json`): url, source, reasons, attempts; персист на каждый `add()`; источник восстановления после краша.
- ScoreEntry (`scores.json`): url, match_percent, blockers, scored_at; prune защищён (FR-001/002: URL в active pending ∪ неразрешённом журнале не удаляется).
- SeenEntry (`dead_urls.json`): normalized url; исключает URL из повторного получения; НЕ доказательство сохранности кандидата (FR-005c).
- JournalEntry (`resolved.json`): status (pass/skip), resolved_at, run_dir, source, stage, match_percent, reason, events[] (append-only); guard повторной обработки; merge-on-save + anti-resurrection.

## AuditEvent (вводимое, FR-013)

- Поля: `type="audit_quarantine_delete"`, `run_dir`, `urls[]`, `reasons[]`, `created_at`.
- Хранение: существующий `resolved.json` (без отдельного хранилища); дедуп-ключ `(run_dir, url)`; повторная запись при ретраях/крашах не создаёт дублей.
- Переходы: `absent` → `written` (подтверждённая запись) → удаление каталога разрешено; краш между `written` и удалением → повторная проверка без дублей.

## QuarantineRun (карантинный прогон)

- Состояния: `quarantined` → (pre-delete-проверки: возраст > 7 суток; per-run lock свободен; сохранность кандидатов по pending/journal/другим данным, seen — не доказательство; `resolved.json` читается; temp безопасны) → `delete-approved` → `rotated`; при провале любой проверки — остаётся `quarantined`, перепроверка каждый цикл report; ручной разбор/эскалация не предусматриваются.
- Для прогонов только с hard-skip кандидатами: `delete-approved` только после `written` аудит-события.

## Компоненты целевой архитектуры (границы)

- `adapter-upwork` / `adapter-linkedin`: платформенная специфика (поиск, детали, proposals-вызовы к Upwork); без записи в общие хранилища; без серверной поверхности.
- `careerpilot-core`: оркестрация fetch/report/sweep/rotation/quarantine; общая обработка/нормализация/фильтрация/дедупликация; использует store-layer и adapters.
- `store-layer`: единая точка чтения/записи `pending/scores/dead_urls/resolved`; global-lock контекст; fresh-load-under-lock; атомарные save; аудит-события.
- `careerpilot-mcp`: интерфейс инструментов Hermes; делегирует core/adapters; без логики и без записи в хранилища.