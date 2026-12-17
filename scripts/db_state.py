#!/usr/bin/env python3
"""Manage SQL Server table backups, rollbacks, and deployment history tracking."""

import argparse
from datetime import datetime, timezone
import json
import os
import sys

import pyodbc

TARGET_CONFIG = {
    "dev": {
        "server_env": "DBT_SQL_SERVER",
        "database_env": "DBT_SQL_DATABASE",
        "user_env": "DBT_SQL_USER",
        "password_env": "DBT_SQL_PASSWORD",
        "base_schema": "dbo",
    },
    "test": {
        "server_env": "TEST_SQL_SERVER",
        "database_env": "TEST_SQL_DATABASE",
        "user_env": "TEST_SQL_USER",
        "password_env": "TEST_SQL_PASSWORD",
        "base_schema": "test_dbo",
    },
    "prod": {
        "server_env": "PROD_SQL_SERVER",
        "database_env": "PROD_SQL_DATABASE",
        "user_env": "PROD_SQL_USER",
        "password_env": "PROD_SQL_PASSWORD",
        "base_schema": "prod_dbo",
    },
}

MANAGED_TABLES = [
    ("silver", "slvr_customers"),
    ("silver", "slvr_products"),
    ("silver", "slvr_sales_orders"),
    ("gold", "gld_customer_metrics"),
    ("gold", "gld_product_performance"),
    ("gold", "gld_sales_summary"),
]


def resolve_connection_params(target: str) -> dict:
    """Resolve SQL Server connection parameters for the given DBT target."""
    cfg = TARGET_CONFIG.get(target, TARGET_CONFIG["dev"])
    return {
        "server": os.environ.get(cfg["server_env"])
        or os.environ.get("DBT_SQL_SERVER", "localhost"),
        "database": os.environ.get(cfg["database_env"])
        or os.environ.get("DBT_SQL_DATABASE", "AdventureWorks2014"),
        "user": os.environ.get(cfg["user_env"]) or os.environ.get("DBT_SQL_USER", "imrandbtnew"),
        "password": os.environ.get(cfg["password_env"])
        or os.environ.get("DBT_SQL_PASSWORD", "Imran@12345"),
        "base_schema": cfg["base_schema"],
    }


def layer_schema(base_schema: str, layer: str) -> str:
    """Resolve SQL Server schema name matching dbt-sqlserver naming."""
    if not base_schema or base_schema == "dbo":
        return layer
    return f"{base_schema}_{layer}"


def connect_db(params: dict) -> pyodbc.Connection:
    """Open an autocommit pyodbc connection to SQL Server."""
    conn_str = (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        f"SERVER={params['server']};"
        f"DATABASE={params['database']};"
        f"UID={params['user']};"
        f"PWD={params['password']};"
        "TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str, timeout=20, autocommit=True)


def table_exists(cursor: pyodbc.Cursor, schema: str, table: str) -> bool:
    """Check whether a base table exists in SQL Server."""
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? AND TABLE_TYPE = 'BASE TABLE'
        """,
        (schema, table),
    )
    return cursor.fetchone()[0] > 0


def ensure_schema(cursor: pyodbc.Cursor, schema: str) -> None:
    """Create schema if it does not already exist."""
    cursor.execute(
        f"IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = '{schema}') "
        f"EXEC('CREATE SCHEMA [{schema}]')"
    )


def backup_tables(target: str, backup_dir: str) -> int:
    """Snapshot existing Silver and Gold tables into a backup schema."""
    params = resolve_connection_params(target)
    backup_schema = f"backup_{target}"
    manifest = {"target": target, "backup_schema": backup_schema, "tables": []}

    conn = connect_db(params)
    try:
        cursor = conn.cursor()
        ensure_schema(cursor, backup_schema)

        for layer, table in MANAGED_TABLES:
            src_schema = layer_schema(params["base_schema"], layer)
            if not table_exists(cursor, src_schema, table):
                continue

            bkp_table = f"{layer}__{table}"
            cursor.execute(f"DROP TABLE IF EXISTS [{backup_schema}].[{bkp_table}]")
            cursor.execute(
                f"SELECT * INTO [{backup_schema}].[{bkp_table}] " f"FROM [{src_schema}].[{table}]"
            )
            cursor.execute(f"SELECT COUNT(*) FROM [{backup_schema}].[{bkp_table}]")
            row_count = cursor.fetchone()[0]
            manifest["tables"].append(
                {
                    "layer": layer,
                    "schema": src_schema,
                    "table": table,
                    "backup_table": bkp_table,
                    "rows": row_count,
                }
            )
            print(
                f"[BACKUP] {src_schema}.{table} -> {backup_schema}.{bkp_table} ({row_count} rows)"
            )
    finally:
        conn.close()

    os.makedirs(backup_dir, exist_ok=True)
    manifest_path = os.path.join(backup_dir, "db_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    print(f"[BACKUP] Wrote SQL manifest to {manifest_path} ({len(manifest['tables'])} tables)")
    return 0


def restore_tables(target: str, backup_dir: str) -> int:
    """Restore Silver and Gold tables from the backup schema."""
    manifest_path = os.path.join(backup_dir, "db_manifest.json")
    if not os.path.exists(manifest_path):
        print(f"[WARN] No SQL backup manifest at {manifest_path}; skipping database restore.")
        return 0

    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    tables = manifest.get("tables", [])
    if not tables:
        print("[INFO] Backup manifest contains 0 pre-existing tables; nothing to restore.")
        return 0

    params = resolve_connection_params(target)
    backup_schema = manifest.get("backup_schema", f"backup_{target}")

    conn = connect_db(params)
    try:
        cursor = conn.cursor()
        for entry in tables:
            dst_schema = entry["schema"]
            dst_table = entry["table"]
            bkp_table = entry["backup_table"]
            if not table_exists(cursor, backup_schema, bkp_table):
                print(f"[WARN] Missing backup table {backup_schema}.{bkp_table}; skipping.")
                continue

            ensure_schema(cursor, dst_schema)
            cursor.execute(f"DROP TABLE IF EXISTS [{dst_schema}].[{dst_table}]")
            cursor.execute(
                f"SELECT * INTO [{dst_schema}].[{dst_table}] "
                f"FROM [{backup_schema}].[{bkp_table}]"
            )
            print(f"[RESTORE] {backup_schema}.{bkp_table} -> {dst_schema}.{dst_table}")
    finally:
        conn.close()

    return 0


def record_deploy(
    target: str,
    environment: str,
    status: str,
    duration_seconds: float,
    notes: str,
    csv_path: str,
) -> int:
    """Record deployment history in SQL Server and CSV, then print success-rate metrics."""
    deployed_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    git_sha = os.environ.get("GITHUB_SHA", "local")[:12]

    os.makedirs(os.path.dirname(csv_path) or ".", exist_ok=True)
    write_header = not os.path.exists(csv_path)
    with open(csv_path, "a", encoding="utf-8") as fh:
        if write_header:
            fh.write("deployed_at_utc,environment,dbt_target,git_sha,status,duration_s,notes\n")
        clean_notes = notes.replace(",", ";").replace("\n", " ")
        fh.write(
            f"{deployed_at},{environment},{target},{git_sha},{status},"
            f"{duration_seconds:.1f},{clean_notes}\n"
        )

    params = resolve_connection_params(target)
    try:
        conn = connect_db(params)
        try:
            cursor = conn.cursor()
            cursor.execute("""
                IF OBJECT_ID('dbo.dataops_deployment_history', 'U') IS NULL
                CREATE TABLE dbo.dataops_deployment_history (
                    deployment_id INT IDENTITY(1,1) PRIMARY KEY,
                    deployed_at_utc DATETIME2 NOT NULL,
                    environment NVARCHAR(50) NOT NULL,
                    dbt_target NVARCHAR(20) NOT NULL,
                    git_sha NVARCHAR(40) NOT NULL,
                    status NVARCHAR(20) NOT NULL,
                    duration_seconds FLOAT NOT NULL,
                    notes NVARCHAR(500) NULL
                )
                """)
            cursor.execute(
                """
                INSERT INTO dbo.dataops_deployment_history (
                    deployed_at_utc, environment, dbt_target,
                    git_sha, status, duration_seconds, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (deployed_at, environment, target, git_sha, status, duration_seconds, notes[:500]),
            )
            cursor.execute(
                """
                SELECT
                    COUNT(*) AS total_deploys,
                    SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS successful_deploys
                FROM dbo.dataops_deployment_history
                WHERE dbt_target = ?
                """,
                (target,),
            )
            total, ok_count = cursor.fetchone()
            rate = (ok_count / total * 100.0) if total else 0.0
            print(
                f"[HISTORY] Recorded {status} for target={target} | "
                f"target_success_rate={rate:.1f}% ({ok_count}/{total})"
            )
        finally:
            conn.close()
    except Exception as exc:
        print(f"[WARN] Could not persist deployment history to SQL Server: {exc}")

    return 0


def main() -> int:
    """CLI entry point for SQL backup, restore, and deployment history."""
    parser = argparse.ArgumentParser(description="SQL Server backup, rollback, and deploy history")
    subparsers = parser.add_subparsers(dest="command", required=True)

    bkp = subparsers.add_parser("backup", help="Backup target Silver/Gold tables")
    bkp.add_argument("--target", required=True, choices=["dev", "test", "prod"])
    bkp.add_argument("--backup-dir", required=True)

    rst = subparsers.add_parser("restore", help="Restore target Silver/Gold tables")
    rst.add_argument("--target", required=True, choices=["dev", "test", "prod"])
    rst.add_argument("--backup-dir", required=True)

    rec = subparsers.add_parser("record-deploy", help="Record deployment outcome & success rate")
    rec.add_argument("--target", required=True, choices=["dev", "test", "prod"])
    rec.add_argument("--environment", required=True)
    rec.add_argument("--status", required=True, choices=["SUCCESS", "FAILED", "ROLLED_BACK"])
    rec.add_argument("--duration", type=float, default=0.0)
    rec.add_argument("--notes", default="")
    rec.add_argument("--csv-path", default="logs/deployment_history.csv")

    args = parser.parse_args()
    if args.command == "backup":
        return backup_tables(args.target, args.backup_dir)
    if args.command == "restore":
        return restore_tables(args.target, args.backup_dir)
    if args.command == "record-deploy":
        return record_deploy(
            args.target,
            args.environment,
            args.status,
            args.duration,
            args.notes,
            args.csv_path,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
