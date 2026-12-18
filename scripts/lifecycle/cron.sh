#!/usr/bin/env bash
# Lifecycle-компонент: Hermes cron-задача CareerPilot.
# Действия: up (resume), down (pause), check (read-only list).
# JOB_ID — из scripts/lifecycle.conf (явная конфигурация).
set -u
cd "$(dirname "$0")/../.." || exit 1

# shellcheck disable=SC1091
source scripts/lifecycle/cron.conf

action="${1:-check}"

case "$action" in
    up)
        if hermes cron resume "$JOB_ID" >/dev/null 2>&1; then
            echo "cron $JOB_ID resumed"
        else
            echo "WARN: cron resume failed (gateway down?)"
            exit 1
        fi
        ;;
    down)
        if hermes cron pause "$JOB_ID" >/dev/null 2>&1; then
            echo "cron $JOB_ID paused"
        else
            echo "WARN: cron pause failed (already paused? gateway down?)"
            exit 1
        fi
        ;;
    check)
        hermes cron list 2>/dev/null | grep -i "$JOB_ID" || echo "cron job $JOB_ID: not listed"
        ;;
    *)
        echo "lifecycle/cron: unknown action '$action' (up|down|check)"
        exit 2
        ;;
esac