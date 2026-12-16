#!/usr/bin/env bash
# CareerPilot unified control: start / stop / status.
#
# start — Opera CDP :9222 (ensure_opera.py) + MCP servers :8931/:8932 + cron resume
# stop  — cron pause + MCP servers down + Opera quit
# status — состояние всех трёх слоёв
#
# Manual two-phase runs are NOT touched by this script:
#   uv run python scripts/run_e2e.py fetch --limit N --query "..."
#   uv run python scripts/run_e2e.py report --notify
set -u
cd "$(dirname "$0")/.." || exit 1

JOB_ID="90a786702564"
UPWORK_PORT=8931
LINKEDIN_PORT=8932
LOG_DIR="${TMPDIR:-/tmp}"

http_alive() { curl -s -m 2 -o /dev/null "http://127.0.0.1:$1/"; }
cdp_alive() { curl -s -m 3 -o /dev/null http://127.0.0.1:9222/json/version; }

cmd_start() {
    echo "== Opera CDP :9222 =="
    if cdp_alive; then
        echo "opera: already running with CDP"
    else
        uv run python scripts/ensure_opera.py || { echo "FATAL: Opera CDP not up"; exit 1; }
    fi

    echo "== MCP servers =="
    if http_alive "$UPWORK_PORT"; then
        echo "upwork-mcp :$UPWORK_PORT already running"
    else
        nohup uv run python -m upwork_mcp.server --http --port "$UPWORK_PORT" \
            >"$LOG_DIR/careerpilot-upwork-mcp.log" 2>&1 &
        echo "upwork-mcp :$UPWORK_PORT started (pid $!)"
    fi
    if http_alive "$LINKEDIN_PORT"; then
        echo "linkedin-mcp :$LINKEDIN_PORT already running"
    else
        nohup uv run python packages/linkedin-mcp/src/server.py \
            >"$LOG_DIR/careerpilot-linkedin-mcp.log" 2>&1 &
        echo "linkedin-mcp :$LINKEDIN_PORT started (pid $!)"
    fi

    echo "== cron =="
    if hermes cron resume "$JOB_ID" >/dev/null 2>&1; then
        echo "cron $JOB_ID resumed"
    else
        echo "WARN: cron resume failed (gateway down?)"
    fi
    sleep 2
    cmd_status
}

cmd_stop() {
    echo "== cron =="
    hermes cron pause "$JOB_ID" >/dev/null 2>&1 \
        && echo "cron $JOB_ID paused" \
        || echo "WARN: cron pause failed (already paused? gateway down?)"

    echo "== MCP servers =="
    pkill -f "upwork_mcp.server" 2>/dev/null && echo "upwork-mcp stopped" || echo "upwork-mcp not running"
    pkill -f "linkedin-mcp/src/server.py" 2>/dev/null && echo "linkedin-mcp stopped" || echo "linkedin-mcp not running"

    echo "== Opera =="
    osascript -e 'tell application "Opera" to quit' >/dev/null 2>&1
    sleep 2
    if pgrep -x Opera >/dev/null 2>&1; then
        pkill -x Opera 2>/dev/null && echo "opera: force-killed" || echo "opera: still running"
    else
        echo "opera: quit"
    fi
}

cmd_status() {
    cdp_alive && echo "opera-cdp: UP (:9222)" || echo "opera-cdp: DOWN"
    http_alive "$UPWORK_PORT" && echo "upwork-mcp: UP (:8931)" || echo "upwork-mcp: DOWN"
    http_alive "$LINKEDIN_PORT" && echo "linkedin-mcp: UP (:8932)" || echo "linkedin-mcp: DOWN"
    hermes cron list 2>/dev/null | grep -i "$JOB_ID" || echo "cron job $JOB_ID: not listed"
}

case "${1:-}" in
    start) cmd_start ;;
    stop) cmd_stop ;;
    status) cmd_status ;;
    *) echo "usage: scripts/careerpilot.sh {start|stop|status}"; exit 2 ;;
esac