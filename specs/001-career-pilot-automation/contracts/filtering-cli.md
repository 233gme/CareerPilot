# Contract: filtering CLI (scoring & queue)

**File**: `packages/filtering/src/filtering/cli.py` | **Type**: CLI (`python -m filtering.cli`)

## `score`

```
uv run python -m filtering.cli score --url URL --match N [--reason TEXT] [--blockers "a;b"]
```

- Writes/updates `Config/scores.json` entry (url key, match_percent, reason, blockers, scored_at); atomic write; buffer cap 2000 (prune by scored_at; pending-URL protection = открытый пункт E).
- Used by Hermes Agent during a run to record Match judgments (FR-004).

## `retry`

- Re-evaluates pending queue entries against recorded scores; resolved entries leave the queue; skip → seen ledger.
- Журнал разрешений (этап 7): разрешение (pass/skip) пишется в `Config/resolved.json` ДО удаления из очереди; после успешного разрешения Seen синхронизируется (`dead_urls.json`); при ошибке записи журнала запись остаётся в Pending (выводит warning в stderr и попадает в `still_pending` с причиной отказа).

## `list`

- Prints pending queue entries (url, source, stage, reasons, attempts); agent scores entries whose reasons contain `awaiting agent score`.

## Rules source (read-only, FR-003/FR-015)

- Hard filters and Match weights/thresholds parsed at runtime from `Config/Filters/*.md` + `Config/MATCH_FILTER.md` (mtime cache); CLI never writes user MD docs.