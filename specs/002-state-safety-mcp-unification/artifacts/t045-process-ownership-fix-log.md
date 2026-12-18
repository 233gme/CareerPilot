# T045 — Process ownership fix log (2026-12-17)

СТАТУС: **РЕАЛИЗОВАНО И ПРОВЕРЕНО**; T045 НЕ закрывается (по указанию пользователя).

## Выбранные механизмы идентификации и почему они надёжны

### MCP (`scripts/careerpilot.sh` + `scripts/proc_check.py`)
- Новый хелпер `scripts/proc_check.py` получает **истинный argv** процесса через
  sysctl `KERN_PROCARGS2` (macOS) — без разбора строковой команды и без потери
  границ аргументов; при любой ошибке (неверный pid, сбой sysctl, парсинг) — rc 1
  (fail-safe: вызывающая сторона отказывается останавливать).
- Режимы: `argv PID` (JSON argv), `mcp PID PORT` (rc 0 iff argv == [<exe>, `-m`,
  `careerpilot_mcp.server`, `--http`, `--port`, PORT] element-wise И pid слушает
  PORT), `opera-arg PID ARG` (rc 0 iff ARG — точный элемент argv).
- Проверено на живом production-процессе: argv =
  `[.venv/bin/python, -m, careerpilot_mcp.server, --http, --port, 8933]`, rc 0;
  неверный порт — rc 1; несуществующий pid — rc 1.
- `cmd_stop` вызывает хелпер на каждый pid из `lsof -ti tcp:$MCP_PORT`; bash-функция
  `is_unified_mcp_pid` (разбор `ps -o command=` через `read -ra`) удалена. Родитель
  `uv run` не останавливается: подтверждается и убивается только слушающий pid-владеец.

### Opera (`scripts/lifecycle/opera.sh` + record в `scripts/ensure_opera.py`)
- Один pid или CDP-порт доказательством НЕ являются. Механизм явной идентификации:
  `ensure_opera.py` при фактическом перезапуске Opera пишет ownership-рекорд
  (`pid`, `lstart` процесса, `port`, `launched_at`; путь `${TMPDIR}/careerpilot-opera-instance`,
  override `CAREERPILOT_OPERA_RECORD`).
- `down` останавливает только при совпадении ВСЕХ проверок: запись существует;
  port записи == CDP-порт; pid жив; `ps -o lstart=` процесса == record (защита от
  PID reuse); pid слушает CDP-порт; argv содержит точный токен
  `--remote-debugging-port=<port>` (через `proc_check.py opera-arg`). Иначе — WARN +
  отказ (rc 0), процесс не трогается; после успешной остановки запись удаляется.
- Пользовательский Opera (даже с тем же CDP-флагом, но без записи) не останавливается;
  глобальные `pkill`/`osascript` в `down` отсутствуют; профиль Opera не меняется.
- Отдельный профиль/изменение способа запуска браузера НЕ потребовались — рекорд покрывает
  идентификацию; последствия изменения профиля не исследовались и не применялись.

## Изменённые файлы
- `scripts/proc_check.py` (новый) — sysctl argv + identity checks, fail-safe.
- `scripts/careerpilot.sh` — удалён bash `is_unified_mcp_pid`; `cmd_stop` использует
  `proc_check.py mcp`.
- `scripts/lifecycle/opera.sh` — `down` переписан на record-механизм с полными проверками.
- `scripts/ensure_opera.py` — запись ownership-рекорда при фактическом запуске.
- `scripts/test_careerpilot_sh.py` — +8 тестов (Opera record: no-record/pid-mismatch/
  PID-reuse/port-mismatch/confirmed-stop; MCP: substring-arg, args-with-spaces,
  wrong-arg-order; плюс проверка, что после stop не остаётся ни дочернего MCP, ни
  родителя uv).

## Ключевые hunks diff
```diff
 # careerpilot.sh cmd_stop:
-        if is_unified_mcp_pid "$pid"; then
+        if uv run python scripts/proc_check.py mcp "$pid" "$MCP_PORT" 2>/dev/null; then
 # opera.sh down (было: pids по порту + токен в ps-строке):
+        record="${CAREERPILOT_OPERA_RECORD:-${TMPDIR:-/tmp}/careerpilot-opera-instance}"
+        [ -f "$record" ] || { WARN refusing; exit 0; }
+        rec_pid/rec_lstart/rec_port из record; port==CDP_PORT; kill -0; lstart==record;
+        lsof содержит pid; proc_check opera-arg --remote-debugging-port=$CDP_PORT
+        → kill rec_pid; rm record; иначе WARN refusing
 # ensure_opera.py:
+    proc = subprocess.Popen([OPERA_BIN, "--remote-debugging-port=9222"], ...)
     ... if cdp_alive():
+        _record_instance(proc.pid)   # pid + lstart + port + launched_at
```

## Результаты
- Targeted `scripts/test_careerpilot_sh.py`: **30 passed**.
- Regression: **306 passed, 10 skipped, 0 failed**.
- Privacy: opt-in гейт **4 passed**; `check_privacy.sh` **rc 0**.
- Production до/после идентично: MCP :8933 LISTEN (PID 42599); Opera running; cron
  `[paused]` (наблюдение с предыдущего раунда, не менялся); Hermes config не тронут;
  fetch/scoring/report не выполнялись; тестовые порты 8953–8955 свободны.

## Оставшиеся ограничения
- Record пишется только при фактическом перезапуске Opera через `ensure_opera.py`; если
  CDP-порт был поднят заранее (пользовательский запуск), записи нет → `down` отказывает
  (fail-safe by design). Таймаут-ветка `restart_opera` (CDP поднялся после deadline)
  record не пишет → отказ `down`.
- `proc_check.py` опирается на sysctl KERN_PROCARGS2 (macOS); на других ОС хелпер
  вернёт rc 1 → остановка отказывает (безопасно).
- Пользовательский Opera с тем же CDP-флагом без записи не останавливается (требование);
  сценарий «record существует, но Opera пользовательский» покрыт проверками lstart/listen/argv.
- Cron остаётся `[paused]` (внешнее наблюдение 13:18 UTC); по ограничению не трогался.