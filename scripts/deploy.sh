#!/usr/bin/env bash
set -euo pipefail

ENVIRONMENT="${1:-dev}"
TARGET="${2:-$ENVIRONMENT}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_DIR="$ROOT_DIR/backups/${ENVIRONMENT}_${TIMESTAMP}"
LOG_DIR="$ROOT_DIR/logs"
LOG_FILE="$LOG_DIR/deploy_${ENVIRONMENT}_${TIMESTAMP}.log"

mkdir -p "$BACKUP_DIR" "$LOG_DIR"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"
}

rollback_on_failure() {
    local exit_code=$?
    if [ "$exit_code" -ne 0 ]; then
        log "ERROR: Deployment failed (exit=$exit_code). Restoring previous target state from $BACKUP_DIR..."
        if [ -d "$BACKUP_DIR/target" ]; then
            rm -rf "$ROOT_DIR/dbt/target"
            cp -r "$BACKUP_DIR/target" "$ROOT_DIR/dbt/target"
            log "Restored dbt/target backup from $BACKUP_DIR/target"
        fi
    fi
}
trap rollback_on_failure EXIT

log "Starting deployment | environment=$ENVIRONMENT target=$TARGET"

cd "$ROOT_DIR/dbt"

log "Step 1/5: Installing DBT dependencies..."
dbt deps --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"

log "Step 2/5: Pre-deployment compile validation..."
dbt compile --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"

if [ -d "$ROOT_DIR/dbt/target" ]; then
    log "Step 3/5: Backing up current target artifacts to $BACKUP_DIR..."
    cp -r "$ROOT_DIR/dbt/target" "$BACKUP_DIR/target"
fi

log "Step 4/5: Running DBT models (target=$TARGET)..."
dbt run --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"

log "Step 5/5: Running DBT data quality tests and generating docs..."
dbt test --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"
dbt docs generate --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"

log "Deployment completed successfully | environment=$ENVIRONMENT target=$TARGET"
