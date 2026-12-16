# Contract: run_e2e CLI (orchestrator)

**File**: `scripts/run_e2e.py` | **Type**: CLI (uv run python)

## `fetch`

```
uv run python scripts/run_e2e.py fetch [--limit N] [--query TEXT]
```

- Gating: `scripts/ensure_opera.py` (CDP :9222); rc=1 → degraded mode (remoteok + weworkremotely only) + Telegram notify; прогон не прерывается.
- Per source: 1 retry, final failure → skip + `error=1` in summary.
- Writes: `Config/runs/<YYYY-MM-DD_HH-MM>/candidates.json` (hard-pass находки), `summary.json`; mutates `dead_urls.json` (skip), `pending.json` (hard-pending); hard-pass candidates → Pending queue до `mark_seen`/save (вариант B, этап 5; fails-safe: сбой Pending-add → URL остаётся unseen, сбой Seen-save не роняет fetch).
- Prints: per-job lines, FETCH SUMMARY per source, run dir path.
- Exit: 0 on completion; nonzero only on fatal config errors.

## `report`

```
uv run python scripts/run_e2e.py report [--run-dir DIR] [--notify]
```

- Resolves: run candidates + pending queue against `Config/scores.json` (score → pass/skip; no score → stays pending); skip → seen ledger.
- Recovery-sweep (этап 6): перед разрешением скан последних 50 `runs/*/candidates.json`; кандидаты, отсутствующие в Pending и в журнале разрешений (включая архивы), re-queue'ятся с причиной `recovered: awaiting agent score`; отсутствующие/повреждённые `candidates.json` пропускаются с диагностикой; нечитаемый `Config/resolved.json` → sweep отключён полностью.
- Журнал разрешений (этап 7): все разрешения (цикл кандидатов, разрешение Pending) пишутся в `Config/resolved.json` ДО удаления из Pending; при ошибке записи журнала запись остаётся в очереди; resolved-кандидаты не ре-queue'ятся.
- Appends passed jobs to `Jobs/<YYYY-MM-DD>.md` (writer contract: `contracts/vault-artifacts.md`); creates date file on first run of day even with 0 passes.
- `--notify`: отправляет компактную сводку (формат — data-model.md, «Run notification») через `notify`; ошибки notify не роняют прогон.
- Prints REPORT SUMMARY + report path; exit 0.

## Manual two-phase independence (FR-011, US1/AC4)

Работает при любом состоянии стека-команды start/stop: fetch → (agent scoring через `filtering.cli score`) → report.