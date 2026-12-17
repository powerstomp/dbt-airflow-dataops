#!/usr/bin/env bash
set -euo pipefail

ENVIRONMENT="${1:-development}"
TARGET="${2:-dev}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_DIR="$ROOT_DIR/backups/${ENVIRONMENT}_${TIMESTAMP}"
LOG_DIR="$ROOT_DIR/logs"
LOG_FILE="$LOG_DIR/deploy_${ENVIRONMENT}_${TIMESTAMP}.log"
HISTORY_CSV="$LOG_DIR/deployment_history.csv"
START_EPOCH="$(date +%s)"
DEPLOY_COMPLETED=0

mkdir -p "$BACKUP_DIR" "$LOG_DIR"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG_FILE"
}

rollback_on_failure() {
    local exit_code=$?
    local duration=$(( $(date +%s) - START_EPOCH ))
    if [ "$exit_code" -ne 0 ] && [ "$DEPLOY_COMPLETED" -eq 0 ]; then
        log "ERROR: Deployment failed (exit=$exit_code). Executing rollback from $BACKUP_DIR..."
        if [ -d "$BACKUP_DIR/target" ]; then
            rm -rf "$ROOT_DIR/dbt/target"
            cp -r "$BACKUP_DIR/target" "$ROOT_DIR/dbt/target"
            log "Restored dbt/target artifacts from $BACKUP_DIR/target"
        fi
        python3 "$SCRIPT_DIR/db_state.py" restore \
            --target "$TARGET" \
            --backup-dir "$BACKUP_DIR" 2>&1 | tee -a "$LOG_FILE" || true
        python3 "$SCRIPT_DIR/db_state.py" record-deploy \
            --target "$TARGET" \
            --environment "$ENVIRONMENT" \
            --status "ROLLED_BACK" \
            --duration "$duration" \
            --notes "Automatic rollback triggered (exit=$exit_code)" \
            --csv-path "$HISTORY_CSV" 2>&1 | tee -a "$LOG_FILE" || true
    fi
}
trap rollback_on_failure EXIT

log "Starting deployment | environment=$ENVIRONMENT target=$TARGET"

cd "$ROOT_DIR/dbt"

log "Step 1/6: Installing DBT dependencies..."
dbt deps --profiles-dir . 2>&1 | tee -a "$LOG_FILE"

log "Step 2/6: Pre-deployment compile & freshness validation..."
dbt source freshness --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"
dbt compile --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"

log "Step 3/6: Backing up dbt/target and SQL Server Silver/Gold tables to $BACKUP_DIR..."
if [ -d "$ROOT_DIR/dbt/target" ]; then
    cp -r "$ROOT_DIR/dbt/target" "$BACKUP_DIR/target"
fi
python3 "$SCRIPT_DIR/db_state.py" backup \
    --target "$TARGET" \
    --backup-dir "$BACKUP_DIR" 2>&1 | tee -a "$LOG_FILE"

log "Step 4/6: Running DBT models (target=$TARGET)..."
dbt run --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"

log "Step 5/6: Running DBT data quality tests and generating docs..."
dbt test --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"
dbt docs generate --profiles-dir . --target "$TARGET" 2>&1 | tee -a "$LOG_FILE"

log "Step 6/6: Recording deployment history..."
DURATION=$(( $(date +%s) - START_EPOCH ))
python3 "$SCRIPT_DIR/db_state.py" record-deploy \
    --target "$TARGET" \
    --environment "$ENVIRONMENT" \
    --status "SUCCESS" \
    --duration "$DURATION" \
    --notes "Deployed models, tests, and docs cleanly" \
    --csv-path "$HISTORY_CSV" 2>&1 | tee -a "$LOG_FILE"

DEPLOY_COMPLETED=1
log "Deployment completed successfully | environment=$ENVIRONMENT target=$TARGET duration=${DURATION}s"
