#!/usr/bin/env bash
set -euo pipefail

# Supports both:
#   rollback.sh <target> <backup_directory>
#   rollback.sh <environment> <target> <backup_directory>
if [ "$#" -eq 3 ]; then
    ENVIRONMENT="$1"
    TARGET="$2"
    BACKUP_DIR="$3"
elif [ "$#" -eq 2 ]; then
    TARGET="$1"
    BACKUP_DIR="$2"
    case "$TARGET" in
        prod) ENVIRONMENT="production" ;;
        test) ENVIRONMENT="testing" ;;
        *) ENVIRONMENT="development" ;;
    esac
else
    echo "Usage: $0 [environment] <target> <backup_directory>"
    echo "Example: $0 dev backups/development_20261217_003000"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
HISTORY_CSV="$ROOT_DIR/logs/deployment_history.csv"

if [ ! -d "$BACKUP_DIR" ]; then
    echo "ERROR: Backup directory not found at $BACKUP_DIR"
    exit 1
fi

echo "Starting rollback for environment=$ENVIRONMENT target=$TARGET from $BACKUP_DIR"

if [ -d "$BACKUP_DIR/target" ]; then
    rm -rf "$ROOT_DIR/dbt/target"
    cp -r "$BACKUP_DIR/target" "$ROOT_DIR/dbt/target"
    echo "Restored dbt/target artifacts from $BACKUP_DIR/target"
fi

python3 "$SCRIPT_DIR/db_state.py" restore \
    --target "$TARGET" \
    --backup-dir "$BACKUP_DIR"

cd "$ROOT_DIR/dbt"
dbt deps --profiles-dir .
dbt test --profiles-dir . --target "$TARGET"

python3 "$SCRIPT_DIR/db_state.py" record-deploy \
    --target "$TARGET" \
    --environment "$ENVIRONMENT" \
    --status "ROLLED_BACK" \
    --duration 0 \
    --notes "Manual rollback from $BACKUP_DIR" \
    --csv-path "$HISTORY_CSV"

echo "Rollback completed successfully for target=$TARGET"
