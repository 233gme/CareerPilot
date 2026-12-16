# Phase 1 Data Model: CareerPilot Job-Search Automation

*Сущности существующей реализации (brownfield); поля и правила валидации — по коду пакетов и канону spec.*

## Vacancy (находка источника)

- **Fields**: `url` (required, нормализуемый ключ дедупа), `source` ∈ {upwork, linkedin, remoteok, weworkremotely}, `title`, `found_at` (HH:MM прогона), платформенные признаки (salary, posted_date/age, format, client-поля Upwork).
- **Validation**: url непустой; source из справочника SOURCES (`reporting/writer.py`); признаки могут отсутствовать → hard-стадия Pending, не Skip.
- **Relationships**: → FilterDecision (1:1 на прогон); → Pending entry (если не разрешён); → Seen URLs ledger (после обработки).

## FilterDecision (решение фильтра)

- **Fields**: `status` ∈ {pass, skip, pending}, `stage` ∈ {rules, hard, match}, `reasons` [str], `match` {match_percent, reason, blockers} (только match-стадия).
- **State transitions**: fetch → hard; hard-pass → pending(match) → candidate (ожидает agent score) → pass/skip по порогу; hard-pending → pending queue; pass/skip терминальны для прогона.
- **Validation**: без скора статус никогда не pass (FR-004); критический блокер → skip независимо от Match.

## Score entry (`Config/scores.json`)

- **Fields**: `url` (key), `match_percent`, `reason`, `blockers` [str], `scored_at` (ISO).
- **Validation/bounds**: буфер ≤ 2000 записей, prune по `scored_at` (открытый пункт E: защита pending-URL не реализована); запись атомарная (tempfile + os.replace), .bak при повреждении.

## Pending entry (`Config/pending.json`)

- **Fields**: `url`, `source`, `stage`, `reasons`, `job` (исходная находка), `attempts`, `added_at`, `last_retry_at`, `updated_at`.
- **Validation**: merge-add по нормализованному URL (этап 2, 2026-12-16): повторный add сохраняет `attempts`/`added_at`/`last_retry_at`, обновляет `job`/`stage`/`reasons`/`updated_at`; дубликатов нет; старые файлы без `updated_at` читаются. Eviction отсутствует: `MAX_PENDING=1000` — порог предупреждения (overflow-уведомление в stdout/сводку, записи не удаляются). Разрешение на фазе report: скор есть → pass/skip (skip → seen ledger), скора нет → остаётся; hard-pending без деталей остаётся до загрузки деталей.
- **State transitions**: pending → resolved (removed, после записи в журнал разрешений) | pending → retry (+attempts) | pending → recovered (Recovery-sweep, причина `recovered: awaiting agent score`).

## Resolved journal (`Config/resolved.json`, с 2026-12-16)

- **Fields**: корень `updated_at` + `resolved`; ключ — нормализованный URL; запись: `status` ∈ {pass, skip}, `resolved_at`, `run_dir`, `source`, `stage`, `match_percent`, `reason`, `events[]` (история повторных разрешений; последнее событие — актуальный статус).
- **Validation**: идентичное повторное разрешение (para `status`+`match_percent`) нового события не создаёт; атомарная запись (tmp + `os.replace`); merge-on-save с диском с anti-resurrection guard (архивная запись не возвращается устаревшим инстансом); JSONDecodeError → `.bak`; нечитаемый файл (OSError) → запись отклоняется и Recovery-sweep отключается.
- **Bounds/archive**: ротация при >30 000 активных записей или `resolved_at` старше 80 дней → `Config/resolved_archive_YYYY-MM.json` (по месяцу `resolved_at`); архивы участвуют в `contains`/`get` guard'ах; история не теряется; активный журнал ≤ 30 000.
- **Relationships**: единый источник истины о завершённой обработке; guard Recovery-sweep и цикла кандидатов report (resolved-вакансия не ре-queue'ится); пишется до удаления из Pending во всех трёх точках разрешения.

## Seen URLs ledger (`Config/dead_urls.json`)

- **Fields**: `last_search` (ISO), `urls` [str].
- **Validation/bounds**: ≤ 5000; OSError при чтении ≠ повреждение (save отклоняется, история сохраняется); JSONDecodeError → .bak + fresh.

## Daily report (`Jobs/<date>.md`, system-owned)

- **Frontmatter**: `date`, `created time` (фикс при первом создании), `Vacancies: "N"` (сумма), свойство истории `"HH:MM": N` на прогон (время окончания, дельта).
- **Body**: блоки `## <Platform>` только при наличии вакансий, разделители `---`; строки `- HH:MM [Title](url) — Match NN%`, внутри блока сортировка по Match desc.
- **Validation**: дубли url пропускаются; файл дня создаётся первым прогоном даже при нуле Pass (frontmatter-only).

## Run notification (мессенджер-канал)

- **Fields**: статус-строка (`CareerPilot - done`), дата+запрос, строки `- <source>: k=v …` на источник (включая `error=1`), строка `Pass: N | Report: ready`.
- **Validation**: канал опционален — при отсутствии кредов прогон продолжается (never raise).

## Cover letter draft (target, FR-008; B14 unverified)

- **Fields/paths**: `Jobs/<date>/drafts/<HH-MM>/<n>_<slug>.md`; канон — `Config/prompts/*` + профиль + одно CV; отправка только человеком.

## Run artifacts (`Config/runs/<YYYY-MM-DD_HH-MM>/`)

- **Fields**: `candidates.json` (hard-pass находки для agent score), `summary.json` (счётчики по источникам).
- **Bounds**: каталог растёт неограниченно (открытый пункт E: ротация не реализована).

## Stack layer (управление стеком)

- **Layers**: browser/CDP :9222; MCP-серверы :8931/:8932; cron-джоба.
- **States**: UP/DOWN (browser, servers), active/paused (cron); команды start/stop/status (`scripts/careerpilot.sh`).