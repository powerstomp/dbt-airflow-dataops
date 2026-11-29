#!/usr/bin/env bash
set -euo pipefail

ENVIRONMENT="${1:-}"
BACKUP_DIR="${2:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ -z "$ENVIRONMENT" ] || [ -z "$BACKUP_DIR" ]; then
    echo "Usage: $0 <environment> <backup_directory>"
    echo "Example: $0 dev backups/dev_20260101_120000"
    exit 1
fi

if [ ! -d "$BACKUP_DIR/target" ]; then
    echo "ERROR: Backup target directory not found at $BACKUP_DIR/target"
    exit 1
fi

echo "Starting rollback for environment=$ENVIRONMENT from $BACKUP_DIR"

cd "$ROOT_DIR/dbt"
rm -rf target
cp -r "$BACKUP_DIR/target" ./target

dbt deps --profiles-dir . --target "$ENVIRONMENT"
dbt run --profiles-dir . --target "$ENVIRONMENT"
dbt test --profiles-dir . --target "$ENVIRONMENT"

echo "Rollback completed successfully for environment=$ENVIRONMENT"
