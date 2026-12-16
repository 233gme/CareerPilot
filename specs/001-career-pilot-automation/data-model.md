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

- **Fields**: `url`, `source`, `stage`, `reasons`, `job` (исходная находка), `attempts`, `added_at`.
- **Validation**: дедуп по url (add заменяет запись); разрешение на фазе report: скор есть → pass/skip (skip → seen ledger), скора нет → остаётся; hard-pending без деталей остаётся до загрузки деталей.
- **State transitions**: pending → resolved (removed) | pending → retry (+attempts).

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