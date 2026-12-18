#!/usr/bin/env bash
# CareerPilot unified MCP control: start / stop / status.
#
# SCOPE: единый CareerPilot MCP только. Внешние зависимости (Opera CDP,
# Hermes cron и прочие сервисы) НЕ запускаются и НЕ останавливаются этими
# командами — ими управляет универсальный оркестратор lifecycle-компонентов
# scripts/lifecycle.sh (компоненты: scripts/lifecycle/<name>.sh, конфигурация:
# scripts/lifecycle.conf).
#
# Manual two-phase runs are NOT touched by this script:
#   uv run python scripts/run_e2e.py fetch --limit N --query "..."
#   uv run python scripts/run_e2e.py report --notify
set -u
cd "$(dirname "$0")/.." || exit 1

MCP_PORT="${CAREERPILOT_MCP_PORT:-8933}"
READINESS_TIMEOUT="${CAREERPILOT_MCP_READINESS_TIMEOUT:-30}"
LOG_DIR="${TMPDIR:-/tmp}"
MCP_MODULE="careerpilot_mcp.server"

# Валидация порта до любого использования: пустое/нечисловое значение не должно
# доходить до `lsof -ti tcp:` (ошибка "unacceptable port specification") и до
# URL readiness-пробы. Проверка одна на все команды (start/stop/status).
case "$MCP_PORT" in
    ''|*[!0-9]*) echo "FATAL: invalid MCP port: '$MCP_PORT' (CAREERPILOT_MCP_PORT)"; exit 1 ;;
esac
if [ "$MCP_PORT" -lt 1 ] || [ "$MCP_PORT" -gt 65535 ]; then
    echo "FATAL: MCP port out of range: $MCP_PORT"
    exit 1
fi

# Readiness единого CareerPilot MCP: HTTP-проба /mcp на порту транспорта.
# Сервер отвечает на GET /mcp кодом 200/405/406; 404/000 = readiness не пройден.
mcp_http_alive() {
    code=$(curl -s -m 2 -o /dev/null -w "%{http_code}" "http://127.0.0.1:$MCP_PORT/mcp" 2>/dev/null || echo 000)
    case "$code" in
        200|405|406) return 0 ;;
        *) return 1 ;;
    esac
}

cmd_start() {
    if mcp_http_alive; then
        echo "careerpilot-mcp :$MCP_PORT already running"
        return 0
    fi
    nohup uv run python -m "$MCP_MODULE" --http --port "$MCP_PORT" \
        >"$LOG_DIR/careerpilot-mcp.log" 2>&1 &
    started_pid=$!
    ready=0
    for _ in $(seq 1 "$READINESS_TIMEOUT"); do
        if mcp_http_alive; then ready=1; break; fi
        sleep 1
    done
    if [ "$ready" -eq 1 ]; then
        echo "careerpilot-mcp :$MCP_PORT started (pid $started_pid)"
    else
        echo "FATAL: careerpilot-mcp readiness timeout (${READINESS_TIMEOUT}s)"
        exit 1
    fi
}

cmd_stop() {
    pids=$(lsof -nP -t -iTCP:"$MCP_PORT" -sTCP:LISTEN 2>/dev/null || true)
    if [ -z "$pids" ]; then
        echo "careerpilot-mcp :$MCP_PORT not running"
        return 0
    fi
    stopped=0
    for pid in $pids; do
        # Идентичность подтверждается хелпером по ТРЕМ argv процесса (sysctl
        # KERN_PROCARGS2 на macOS), element-wise, плюс pid обязан слушать порт.
        if uv run python scripts/proc_check.py mcp "$pid" "$MCP_PORT" 2>/dev/null; then
            if kill "$pid" 2>/dev/null; then
                echo "careerpilot-mcp :$MCP_PORT stopped (pid $pid)"
                stopped=1
            else
                echo "WARN: kill failed (pid $pid)"
            fi
        else
            # Идентичность не подтверждена (аргументы/порт) — не трогаем процесс.
            echo "WARN: pid $pid on :$MCP_PORT is not a confirmed unified MCP — refusing to kill"
        fi
    done
    [ "$stopped" -eq 1 ] || echo "WARN: no unified MCP process stopped on :$MCP_PORT"
}

cmd_status() {
    mcp_http_alive && echo "careerpilot-mcp: UP (:${MCP_PORT})" || echo "careerpilot-mcp: DOWN (:${MCP_PORT})"
}

case "${1:-}" in
    start) cmd_start ;;
    stop) cmd_stop ;;
    status) cmd_status ;;
    *) echo "usage: scripts/careerpilot.sh {start|stop|status}"; exit 2 ;;
esac