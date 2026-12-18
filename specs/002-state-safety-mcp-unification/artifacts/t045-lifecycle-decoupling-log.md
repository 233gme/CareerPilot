# T045 — Lifecycle decoupling log (2026-12-17)

СТАТУС: **РЕАЛИЗОВАНО**; T045 НЕ закрывается (по указанию пользователя).

## Архитектура после разделения
- `scripts/careerpilot.sh` — **только unified MCP**: `start` (идемпотентный, readiness-цикл с
  таймаутом, FATAL при таймауте readiness), `stop` (защита чужого процесса: kill только pid с
  `careerpilot_mcp.server` в command-line; иначе WARN refusing), `status` (readiness-проба).
  Валидация порта сохранена (нечисловое/вне 1..65535 → FATAL до lsof/probe).
  Скрипт не содержит Opera/Hermes/osascript/ensure_opera и тестовых обходных переменных.
- `scripts/lifecycle.sh` — универсальный оркестратор lifecycle-компонентов:
  `lifecycle.sh {up|down|status} [component...]`; действие оркестратора `status` маппится в
  компонентное `check`; неизвестный компонент → rc 1.
- `scripts/lifecycle.conf` — явная конфигурация: `COMPONENTS="opera cron"`, `JOB_ID=...`.
- `scripts/lifecycle/opera.sh` и `scripts/lifecycle/cron.sh` — компоненты с действиями
  `up|down|check`; никаких специальных условий в оркестраторе под конкретное приложение.
- Удалены специальные тестовые переменные `CAREERPILOT_SKIP_OPERA` / `CAREERPILOT_SKIP_CRON`:
  команды MCP теперь не трогают внешние сервисы вообще, поэтому гейты не нужны.

## Diff (ключевые hunks)
```diff
-# start — Opera CDP :9222 (ensure_opera.py) + unified MCP (:8933) + cron resume
-# stop  — cron pause + unified MCP down + Opera quit
+# SCOPE: единый CareerPilot MCP только. Внешние зависимости ... управляет
+# scripts/lifecycle.sh (компоненты: scripts/lifecycle/<name>.sh, конфигурация:
+# scripts/lifecycle.conf).
-JOB_ID="90a786702564"
-cdp_alive() { ... }
 cmd_start() {
-    echo "== Opera CDP :9222 ==" ... ensure_opera ...
-    echo "== cron ==" hermes cron resume ...
     if mcp_http_alive; then ... already running ... else nohup uv run python -m "$MCP_MODULE" ... readiness loop ... fi
 }
 cmd_stop() {
-    if [ "${CAREERPILOT_SKIP_CRON:-0}" = "1" ]; then ... hermes cron pause ...
     pids=$(lsof -ti tcp:"$MCP_PORT" ...)
-    kill $pids ...
+    for pid in $pids; do proc_cmd=$(ps -p "$pid" -o command= ...); case ... refusing to kill ...
-    echo "== Opera ==" osascript quit ... (CAREERPILOT_SKIP_OPERA gate)
 }
 cmd_status() {
-    cdp_alive && ...; hermes cron list | grep ...
+    mcp_http_alive && echo "careerpilot-mcp: UP (:${MCP_PORT})" || ... DOWN ...
 }
+# новые файлы: scripts/lifecycle.sh, scripts/lifecycle.conf,
+# scripts/lifecycle/opera.sh, scripts/lifecycle/cron.sh
```

## Тестирование
- `scripts/test_careerpilot_sh.py`: **13 passed** (включая: отсутствие внешних ссылок в
  careerpilot.sh; наличие/conf/components lifecycle; `lifecycle.sh status` read-only rc 0;
  неизвестный компонент rc 1; start/повторный start/status/stop на изолированных портах;
  отказ stop чужому слушателю; production :8933 не затрагивается).
- Regression: **289 passed, 10 skipped, 0 failed** (285 + 4 новых lifecycle-теста).
- Тестовые обходные переменные из тестов удалены; функциональные stop-тесты теперь безопасны
  без гейтов (MCP-команды не трогают cron/Opera).

## Побочные эффекты
- Production MCP :8933 LISTEN (PID 42599) до и после; cron `90a786702564` `[active]` до и после;
  Opera running до и после; Hermes config не менялся; fetch/scoring/report не выполнялись;
  тестовые порты 8945/8947/8948 свободны после прогонов; commit/push нет; T044 не выполнялся;
  STATUS.md/IDEA.md/SKILLS.md не тронуты; `_archive` не тронут.