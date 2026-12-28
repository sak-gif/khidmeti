#!/usr/bin/env bash
# Daily PostgreSQL backup wrapper for Khidmeti (used by cron and systemd).
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

PYTHON_BIN="${PYTHON_BIN:-$PROJECT_DIR/.venv/bin/python}"
LOCK_FILE="${BACKUP_LOCK_FILE:-/tmp/khidmeti_backup.lock}"

mkdir -p "$(dirname "$LOCK_FILE")" 2>/dev/null || true
exec 9>"$LOCK_FILE"
if command -v flock >/dev/null 2>&1; then
    if ! flock -n 9; then
        echo "Another Khidmeti backup is already running; exiting." >&2
        exit 0
    fi
fi

exec "$PYTHON_BIN" manage.py backup_db "$@"
