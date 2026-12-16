# Contract: vault artifacts (report & state files)

**Storage**: Obsidian vault `Agent/CareerPilot/` (system-owned vs user-owned разделено жёстко: система пишет только system-owned).

## `Jobs/<YYYY-MM-DD>.md` (system-owned, append-only across runs)

- Frontmatter (порядок): `date`, `created time` (фикс), `Vacancies: "N"` (сумма), свойство истории `"HH:MM": N` на каждый прогон (время окончания, дельта добавленных вакансий). NO `updated time`, NO per-platform counters (решения 2026-12-15).
- Body: блоки `## <Platform>` только при наличии Pass-вакансий (LinkedIn, Upwork, RemoteOK, We Work Remotely), разделители `---`; строки `- HH:MM [Title](url) — Match NN%`; внутри блока сортировка по Match desc.
- Дубли url пропускаются; день с 0 Pass всё равно имеет файл (frontmatter-only).

## `Config/dead_urls.json` (system-owned)

`{last_search: ISO, urls: [...]}`, cap 5000; OSError при чтении ≠ повреждение (save отклоняется); JSONDecodeError → `.bak` + fresh.

## `Config/pending.json` (system-owned)

`{updated_at, entries: [{url, source, stage, reasons, job, attempts, added_at}]}`; дедуп по url; разрешение на фазе report по скорам.

## `Config/scores.json` (system-owned)

`{url: {match_percent, reason, blockers, scored_at}}`; cap 2000 prune by scored_at (защита pending-URL — открытый пункт E).

## `Config/runs/<YYYY-MM-DD_HH-MM>/` (system-owned)

`candidates.json` (hard-pass находки для agent score), `summary.json` (счётчики по источникам, включая `error=1`); ротация каталога — открытый пункт E.

## User-owned (read-only, FR-015)

`Config/settings.md` (Query-паттерны), `Config/Filters/*.md`, `Config/MATCH_FILTER.md`, `Config/prompts/*`, `Profile/*` — система только читает; канон формата отчёта живёт в коде (`reporting/writer.py`) + тестах, шаблон в vault удалён 2026-12-15.