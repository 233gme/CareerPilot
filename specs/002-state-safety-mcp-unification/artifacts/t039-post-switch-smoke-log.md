# T039 — Лог изолированного post-switch smoke test (2026-12-17)

СТАТУС: **УСПЕШЕН** — полный цикл fetch→score→report выполнен в изолированной среде;
production не затронут; временная среда удалена; production MCP на :8933 продолжает работать.
T039 отмечена `[X]` в tasks.md.

## Предварительные проверки
- T038 `[X]` ✓; production MCP на :8933: PID 23392 (обёртка 23133), LISTEN подтверждён.
- Старые MCP не запущены (`pgrep` пуст); :8931/:8932 свободны; cron `90a786702564` `[paused]`.

## Временная среда и порт
- Каталог: `/tmp/t039_cfg` (копии necessary-конфигурации: Filters/UPWORK.md, LINKEDIN.md,
  REMOTEOK.md, WE_WORK_REMOTELY.md, MATCH_FILTER.md из production Config; stores — пустые
  эквиваленты pending/scores/dead_urls/resolved; runs/).
- Порт изолированного unified MCP: **:8944** (не :8931/:8932/:8933).
- PID изолированного процесса: 24264 (обёртка 24005).

## Доказательства изоляции (до и во время цикла)
1. До запуска: `CAREERPILOT_CONFIG_DIR=/tmp/t039_cfg` → resolved `PendingStore.path =
   /tmp/t039_cfg/pending.json` (store-layer резолвит конфиг в tmp).
2. До запуска: в `/tmp/t039_cfg` нет symlink/ссылок на vault/iCloud (grep пуст).
3. Во время работы: `lsof -p` обоих изолированных процессов — **0 open-файлов** по путям
   `iCloud|Agent/CareerPilot` (production-пути не открывались).
4. После цикла: production mtime store'ов и runs/ идентичны «до» (см. ниже); production Jobs
   mtime не изменился.

## Результаты цикла (изолированная среда)
- **Readiness**: MCP `initialize` ok; `list_tools()` = **19 инструментов**.
- **Fetch** (`run_e2e fetch --limit 3 --query backend`, degraded-режим без браузера):
  remoteok 12 fetched/12 skip; weworkremotely 12 fetched/2 candidate; run dir
  `/tmp/t039_cfg/runs/2026-12-17_13-48`; pending=2, seen=2 в tmp-конфиге.
- **Score**: 3 кандидата оценены через `filtering.cli.cmd_score` (запись scores в tmp).
- **Report** (`run_e2e report`, без `--notify`; TG-креды удалены из env): pass=6 (linkedin 3);
  отчёт записан в `/tmp/Jobs/2026-12-17.md` (дизайн: `Jobs = <config>/../Jobs`,
  `reporting/config.py:23` — sibling временного config-каталога, внутри /tmp-песочницы);
  resolved entries в tmp = 2.
- **Переходы состояния** (исключительно в tmp-среде): pending 0→2→(score)→resolved 0→2;
  seen 0→2; отчёт создан; production store'ы и Jobs не тронуты.

## Проверка неизменности production
- mtime до и после цикла идентичны: pending/dead_urls/resolved `Dec 16 21:42:45`, scores
  `Dec 16 21:42:00`, runs `Dec 17 01:39:43`; production Jobs `Dec 16 21:42:49` (содержимое:
  последний отчёт 2026-12-16).
- **Ограничение**: production store-файлы iCloud-dataless — baseline-хеши T001 для них
  недостижимы; `shasum` dataless-файла возвращает пустой хеш `e3b0c442…` (не содержимое).
  Гидратация не выполнялась (запрет); неизменность подтверждена metadata-проверкой (mtime) и
  lsof-доказательством отсутствия обращений.
- Тестовый экземпляр не обращался к production-путям (lsof 0 open-файлов).

## Завершение
- Изолированный MCP остановлен (kill по PID); `pgrep` пуст; порт :8944 свободен.
- Production MCP :8933 НЕ остановлен (LISTEN подтверждён после очистки).
- Временная среда удалена: `/tmp/t039_cfg`, `/tmp/Jobs` отсутствуют.
- Cron `90a786702564` остаётся `[paused]` (не возобновлялся).
- Commit/push не создавались; Hermes config не изменялся; старые MCP не запускались.