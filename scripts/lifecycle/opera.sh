#!/usr/bin/env bash
# Lifecycle-компонент: Opera CDP :9222 (браузерный транспорт CareerPilot).
# Действия: up (ensure CDP), down (quit Opera), check (read-only probe).
set -u
cd "$(dirname "$0")/../.." || exit 1

action="${1:-check}"
# Порт CDP браузера CareerPilot; переопределяется только для изолированных тестов.
CDP_PORT="${CAREERPILOT_CDP_PORT:-9222}"
# Opera-бинарь CareerPilot (kernel executable path для проверки идентичности).
# Переопределяется только для изолированных тестов (production default не меняется).
OPERA_BIN="${CAREERPILOT_OPERA_BIN:-/Applications/Opera.app/Contents/MacOS/Opera}"

cdp_alive() { curl -s -m 3 -o /dev/null "http://127.0.0.1:$CDP_PORT/json/version"; }

case "$action" in
    up)
        if cdp_alive; then
            echo "opera: already running with CDP"
        else
            uv run python scripts/ensure_opera.py || { echo "FATAL: Opera CDP not up"; exit 1; }
        fi
        ;;
    down)
        # Останавливаем только экземпляр, принадлежность которого CareerPilot
        # достоверно подтвердила: запись-рекорд, созданный ensure_opera.py при
        # фактическом запуске (pid + lstart + port), совпавшая по pid/времени
        # запуска/порту/слушению CDP-порта/аргументу --remote-debugging-port.
        # Один pid или CDP-порт доказательством НЕ являются; PID reuse ловится
        # сравнением lstart. Пользовательский Opera не затрагивается; глобальные
        # pkill/osascript не используются. Без подтверждения — отказ с WARN и
        # ненулевым кодом возврата; record при отказе НЕ удаляется.
        record="${CAREERPILOT_OPERA_RECORD:-${TMPDIR:-/tmp}/careerpilot-opera-instance}"
        if [ ! -f "$record" ]; then
            echo "WARN: no CareerPilot Opera instance record ($record) — refusing to stop"
            exit 0
        fi
        rec_pid=$(grep '^pid=' "$record" | cut -d= -f2-)
        rec_lstart=$(grep '^lstart=' "$record" | cut -d= -f2- | sed 's/[[:space:]]*$//')
        rec_port=$(grep '^port=' "$record" | cut -d= -f2-)
        if [ -z "$rec_pid" ] || [ "$rec_port" != "$CDP_PORT" ]; then
            echo "WARN: record pid/port mismatch (pid=$rec_pid port=$rec_port vs cdp=$CDP_PORT) — refusing to stop"
            exit 1
        fi
        if ! kill -0 "$rec_pid" 2>/dev/null; then
            echo "WARN: recorded pid $rec_pid not alive — refusing to stop"
            exit 1
        fi
        cur_lstart=$(ps -p "$rec_pid" -o lstart= 2>/dev/null | sed 's/[[:space:]]*$//')
        if [ "$cur_lstart" != "$rec_lstart" ]; then
            echo "WARN: pid $rec_pid start time mismatch (PID reused?) — refusing to stop"
            exit 1
        fi
        if ! lsof -nP -t -iTCP:"$CDP_PORT" -sTCP:LISTEN 2>/dev/null | grep -qx "$rec_pid"; then
            echo "WARN: pid $rec_pid not LISTENING on :$CDP_PORT — refusing to stop"
            exit 1
        fi
        rec_exe=$(uv run python scripts/proc_check.py exe "$rec_pid" 2>/dev/null)
        rec_exe=${rec_exe%\"}
        rec_exe=${rec_exe#\"}
        if [ "$rec_exe" != "$OPERA_BIN" ]; then
            echo "WARN: pid $rec_pid executable '$rec_exe' != $OPERA_BIN — refusing to stop"
            exit 1
        fi
        if ! uv run python scripts/proc_check.py opera-arg "$rec_pid" "--remote-debugging-port=$CDP_PORT" 2>/dev/null; then
            echo "WARN: pid $rec_pid argv lacks --remote-debugging-port=$CDP_PORT — refusing to stop"
            exit 1
        fi
        if kill "$rec_pid" 2>/dev/null; then
            echo "opera: CDP instance stopped (pid $rec_pid)"
            rm -f "$record"
        else
            echo "WARN: kill failed (pid $rec_pid)"
        fi
        ;;
    check)
        cdp_alive && echo "opera-cdp: UP (:${CDP_PORT})" || echo "opera-cdp: DOWN (:${CDP_PORT})"
        ;;
    *)
        echo "lifecycle/opera: unknown action '$action' (up|down|check)"
        exit 2
        ;;
esac