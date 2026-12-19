#!/usr/bin/env bash
set -euo pipefail

SA_PASSWORD="${SA_PASSWORD:-YourStrong@Passw0rd}"
BAK_FILE="/tmp/AdventureWorks2014.bak"

# Wait for SQL Server to accept connections
for i in $(seq 1 30); do
    if /opt/mssql-tools/bin/sqlcmd -S localhost -U sa -P "$SA_PASSWORD" -Q "SELECT 1" >/dev/null 2>&1; then
        echo "SQL Server is ready (attempt $i)"
        break
    fi
    if [ "$i" -eq 30 ]; then
        echo "ERROR: SQL Server did not become ready in time." >&2
        exit 1
    fi
    echo "Waiting for SQL Server ($i/30)..."
    sleep 2
done

# Restore AdventureWorks2014 if it does not already exist
if /opt/mssql-tools/bin/sqlcmd -S localhost -U sa -P "$SA_PASSWORD" -h -1 -W \
    -Q "SET NOCOUNT ON; SELECT COUNT(*) FROM sys.databases WHERE name = 'AdventureWorks2014'" | grep -q '^1$'; then
    echo "AdventureWorks2014 already exists; skipping restore."
    exit 0
fi

if [ ! -f "$BAK_FILE" ]; then
    echo "ERROR: Backup file not found at $BAK_FILE" >&2
    exit 1
fi

/opt/mssql-tools/bin/sqlcmd -S localhost -U sa -P "$SA_PASSWORD" -Q \
    "RESTORE DATABASE AdventureWorks2014 FROM DISK = '$BAK_FILE' WITH MOVE 'AdventureWorks2014_Data' TO '/var/opt/mssql/data/AdventureWorks2014.mdf', MOVE 'AdventureWorks2014_Log' TO '/var/opt/mssql/data/AdventureWorks2014_log.ldf';"

rm -f "$BAK_FILE"
