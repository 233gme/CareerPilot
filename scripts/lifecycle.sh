#!/usr/bin/env bash
# CareerPilot lifecycle orchestrator (внешние зависимости).
#
# Универсальный механизм lifecycle-компонентов: каждая зависимость описана
# отдельным скриптом scripts/lifecycle/<name>.sh с действиями up/down/check;
# состав и порядок компонентов — явная конфигурация в scripts/lifecycle.conf.
# Никаких специальных условий под конкретное приложение в оркестраторе нет.
#
# usage: scripts/lifecycle.sh {up|down|status} [component...]
set -u
cd "$(dirname "$0")/.." || exit 1

# shellcheck disable=SC1091
source scripts/lifecycle.conf

action="${1:-status}"
case "$action" in
    up|down|status) ;;
    *)
        echo "lifecycle: unknown action '$action' (up|down|status)"
        exit 2
        ;;
esac
if [ $# -gt 0 ]; then shift; fi
names=("$@")
if [ "${#names[@]}" -eq 0 ]; then
    # shellcheck disable=SC2206
    names=(${COMPONENTS})
fi

rc=0
for name in "${names[@]}"; do
    # Безопасный формат имени компонента: только строчные буквы/цифры/_/-;
    # '/' и '.' запрещены — path traversal исключён.
    case "$name" in
        ''|*[!a-z0-9_-]*)
            echo "lifecycle: invalid component name '$name' (allowed: [a-z0-9_-])"
            rc=1
            continue
            ;;
    esac
    comp="scripts/lifecycle/${name}.sh"
    if [ ! -f "$comp" ]; then
        echo "lifecycle: component '$name' not found ($comp)"
        rc=1
        continue
    fi
    # Оркестраторное действие status соответствует компонентному check.
    comp_action="$action"
    if [ "$action" = "status" ]; then comp_action="check"; fi
    echo "== lifecycle: $name ($action) =="
    bash "$comp" "$comp_action" || rc=1
done
exit "$rc"