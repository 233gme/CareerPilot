# Inventory v1 — точки чтения/записи shared stores и потребители MCP (T002, 2026-12-17)

Read-only scan: `packages/*/src`, `scripts/*.py`, `scripts/*.sh` (без tests/__pycache__).
Прикладывается к T033 (завершение инвентаризации). Production state не затрагивался.

## Writers (прямые вызовы store-методов записи)

| Файл:строки | Store | Методы |
|---|---|---|
| `packages/filtering/src/filtering/cli.py:35` | ScoreStore | `add` (cmd_score) |
| `packages/filtering/src/filtering/cli.py:59` | ResolvedStore | `add` (cmd_retry) |
| `packages/filtering/src/filtering/cli.py:77` | PendingStore | `remove` (cmd_retry) |
| `packages/filtering/src/filtering/cli.py:78–79` | DedupStore | `mark_seen` + `save` (cmd_retry) |
| `packages/filtering/src/filtering/cli.py:82` | PendingStore | `bump_attempts` (cmd_retry) |
| `packages/linkedin-mcp/src/server.py:56–57` | DedupStore | `mark_seen` + `save` (`_apply_dedup`) — УДАЛИТЬ в T028 |
| `packages/upwork-mcp/src/upwork_mcp/server.py:94–95` | DedupStore | `mark_seen` + `save` — УДАЛИТЬ в T027 |
| `packages/upwork-mcp/src/upwork_mcp/server.py:109` | PendingStore | `add` (`upwork_filter_jobs`) — УДАЛИТЬ в T027 |
| `packages/upwork-mcp/src/upwork_mcp/tools/remote_boards.py:251` | PendingStore | `add` — УДАЛИТЬ/перенести в T027 |
| `scripts/run_e2e.py:163,222,231,329` | PendingStore | `add` (sweep re-queue + fetch + report) |
| `scripts/run_e2e.py:237,243` | DedupStore | `mark_seen` + `save` (fetch) |
| `scripts/run_e2e.py:335,392,405` | ResolvedStore/DedupStore | `add`, `mark_seen`, `save` (report) |
| Внутренние `self.save()` в store-классами | pending.py:109/114/122; scores.py:93/98; resolved.py:365 | персист внутри store-классов (НЕ мигрируются; слой вызывает save через write-API) |

## Readers (прямые вызовы store-методов чтения)

| Файл:строки | Store | Методы |
|---|---|---|
| `packages/filtering/src/filtering/cli.py:47` | ScoreStore | `by_url` (cmd_retry) |
| `packages/filtering/src/filtering/cli.py:48,94` | PendingStore | `entries` (cmd_retry, cmd_list) |
| `packages/linkedin-mcp/src/server.py:55` | DedupStore | `filter_new` — УДАЛИТЬ в T028 |
| `packages/upwork-mcp/src/upwork_mcp/server.py:93` | DedupStore | `filter_new` — УДАЛИТЬ в T027 |
| `scripts/run_e2e.py:139,161,200,295,314,320,369` | Pending/Score/Dedup/Resolved | `entries`, `contains`, `filter_new`, `by_url` |

## Reporting

`packages/reporting/` — ПРЯМЫХ обращений к store'ам НЕТ (input-driven: JSON-решения на вход, `writer.py`/`summary.py` формируют отчёт). Решение вариант A (2026-12-17): изменения кода reporting не требуются; при появлении потребности в чтении store'ов — только через read-API слоя (T026/T031).

## Потребители MCP-поверхностей

- `packages/linkedin-mcp/src/server.py:174` — uvicorn :8932 (HTTP).
- `packages/upwork-mcp/src/upwork_mcp/server.py:444,482–483` — FastMCP streamable-HTTP :8931/mcp.
- `scripts/careerpilot.sh:4,15` — запуск обоих серверов; readiness-probe.
- Внешние потребители: НЕИЗВЕСТНЫ (UNVERIFIED) — гейт T034.

## Итог

Writers вне store-layer: cli (5 вызовов), linkedin server (2), upwork server (3), remote_boards (1), run_e2e (9). Readers вне store-layer: cli (3), linkedin server (1), upwork server (1), run_e2e (7). Миграция: T011 (cli), T016/T026 (core fetch/report), T027/T028 (адаптеры — удаления), T031/T032 (проверки).