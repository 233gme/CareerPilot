#!/usr/bin/env bash
# CareerPilot privacy check (SC-006 / FR-014).
#
# Scans Git-tracked files (or an explicit file list given as arguments) for
# personal identifiers. stdout prints ONLY category, match count and file
# names — match VALUES are never printed.
# Exit 0 = clean; exit 1 = matches found.
#
# The checker excludes itself by path (self-match guard) and assembles its
# sensitive literals at runtime, so this tracked file never contains a full
# personal identifier. No path allowlists besides the self-exclusion.
set -u
cd "$(dirname "$0")/.." || exit 1

SELF="scripts/check_privacy.sh"

# Sensitive literal (candidate name) assembled at runtime, never stored whole.
NAME_RE="Vad""im|Bark""ovski"
# Generic identifier shapes (not personal data by themselves):
EMAIL_RE='[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
PHONE_RE='(\+375|\+1|\+7|\+3[0-9]{2})[- ]?\(?\d{2,3}\)?[- ]?\d{3}[- ]?\d{2}[- ]?\d{2}'
HANDLE_RE='[A-Za-z0-9]+_hermes_bot'
TOKEN_RE='[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}'

files=()
if [ "$#" -gt 0 ]; then
    files=("$@")
else
    while IFS= read -r f; do
        [ "$f" != "$SELF" ] && files+=("$f")
    done < <(git ls-files)
fi

if [ "${#files[@]}" -eq 0 ]; then
    echo "no files to scan"
    exit 0
fi

FOUND=0
check() {
    label="$1"
    pat="$2"
    hits=0
    out=""
    for f in "${files[@]}"; do
        [ -f "$f" ] || continue
        n=$(grep -cE "$pat" -- "$f" 2>/dev/null || true)
        if [ "$n" -gt 0 ]; then
            hits=$((hits + n))
            out="$out $f"
        fi
    done
    echo "cat=$label matches=$hits files:$out"
    [ "$hits" -gt 0 ] && FOUND=1
    return 0
}

check name "$NAME_RE"
check email "$EMAIL_RE"
check phone "$PHONE_RE"
check handle "$HANDLE_RE"
check token "$TOKEN_RE"

[ "$FOUND" -eq 1 ] && exit 1
exit 0