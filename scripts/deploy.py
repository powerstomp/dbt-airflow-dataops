#!/usr/bin/env python3
"""Unified DataOps deployment CLI: deploy, smoke-test, backup, and rollback."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Callable, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
DBT_DIR = ROOT_DIR / "dbt"
IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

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

MANAGED_VIEWS = [
    ("bronze", "brnz_customers"),
    ("bronze", "brnz_persons"),
    ("bronze", "brnz_products"),
    ("bronze", "brnz_product_subcategories"),
    ("bronze", "brnz_sales_order_headers"),
    ("bronze", "brnz_sales_order_details"),
]

MANAGED_TABLES = [
    ("silver", "slvr_customers"),
    ("silver", "slvr_products"),
    ("silver", "slvr_sales_orders"),
    ("gold", "gld_customer_metrics"),
    ("gold", "gld_product_performance"),
    ("gold", "gld_sales_summary"),
]

EXPECTED_OBJECTS = MANAGED_VIEWS + MANAGED_TABLES

SMOKE_MIN_ROWS = [
    ("silver", "slvr_sales_orders", 1),
    ("gold", "gld_sales_summary", 1),
    ("gold", "gld_customer_metrics", 1),
    ("gold", "gld_product_performance", 1),
]

SMOKE_NOT_NULL_KEYS = [
    ("gold", "gld_customer_metrics", "customer_id"),
    ("gold", "gld_product_performance", "product_id"),
    ("gold", "gld_sales_summary", "order_date"),
]


def validate_identifier(name: str) -> str:
    """Allow only plain SQL Server identifiers to prevent unsafe interpolation."""
    if not IDENT_RE.match(name):
        raise ValueError(f"Unsafe SQL identifier: {name!r}")
    return name


def layer_schema(base_schema: str, layer: str) -> str:
    """Resolve schema name matching dbt/macros/generate_schema_name.sql."""
    validate_identifier(layer)
    if not base_schema or base_schema == "dbo":
        return layer
    return validate_identifier(f"{base_schema}_{layer}")


def resolve_database(target: str) -> str:
    """Resolve SQL Server database name for a target without requiring credentials."""
    if target not in TARGET_CONFIG:
        raise ValueError(f"Unsupported target: {target!r}")
    cfg = TARGET_CONFIG[target]
    return (
        os.environ.get(cfg["database_env"])
        or os.environ.get("DBT_SQL_DATABASE")
        or "AdventureWorks2014"
    )


def resolve_connection_params(target: str) -> dict:
    """Resolve SQL Server connection parameters; fail fast if prod password is missing."""
    if target not in TARGET_CONFIG:
        raise ValueError(f"Unsupported target: {target!r}")
    cfg = TARGET_CONFIG[target]

    server = os.environ.get(cfg["server_env"]) or os.environ.get("DBT_SQL_SERVER") or "localhost"
    database = resolve_database(target)
    user = os.environ.get(cfg["user_env"]) or os.environ.get("DBT_SQL_USER") or "imrandbtnew"
    password = os.environ.get(cfg["password_env"]) or os.environ.get("DBT_SQL_PASSWORD")

    if not password:
        if target == "prod":
            raise RuntimeError("PROD_SQL_PASSWORD (or DBT_SQL_PASSWORD) must be set for prod.")
        password = "Imran@12345"

    return {
        "server": server,
        "database": database,
        "user": user,
        "password": password,
        "base_schema": validate_identifier(cfg["base_schema"]),
    }


def _odbc_quote(value: str) -> str:
    return "{" + value.replace("}", "}}") + "}"


def build_connection_string(params: dict) -> str:
    return (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        f"SERVER={_odbc_quote(params['server'])};"
        f"DATABASE={_odbc_quote(params['database'])};"
        f"UID={_odbc_quote(params['user'])};"
        f"PWD={_odbc_quote(params['password'])};"
        "TrustServerCertificate=yes;"
    )


def connect_db(params: dict, autocommit: bool = True):
    """Open a pyodbc connection to SQL Server (imported lazily for unit testing)."""
    import pyodbc

    return pyodbc.connect(build_connection_string(params), timeout=20, autocommit=autocommit)


def _object_exists(cursor, schema: str, name: str, obj_type: str) -> bool:
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? AND TABLE_TYPE = ?
        """,
        (schema, name, obj_type),
    )
    return cursor.fetchone()[0] > 0


def _ensure_schema(cursor, schema: str) -> None:
    safe = validate_identifier(schema)
    cursor.execute(
        "IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = ?) "
        f"EXEC('CREATE SCHEMA [{safe}]')",
        (safe,),
    )


def _fetch_cci_name(cursor, schema: str, table: str) -> Optional[str]:
    """Return the Clustered Columnstore Index name if the table uses one."""
    cursor.execute(
        """
        SELECT i.name
        FROM sys.indexes i
        JOIN sys.tables t ON i.object_id = t.object_id
        JOIN sys.schemas s ON t.schema_id = s.schema_id
        WHERE s.name = ? AND t.name = ? AND i.type = 5
        """,
        (schema, table),
    )
    row = cursor.fetchone()
    return validate_identifier(row[0]) if row and row[0] else None


def _fetch_nonclustered_index_ddls(cursor, schema: str, table: str) -> list:
    """Capture CREATE NONCLUSTERED INDEX statements so rollbacks preserve indexes."""
    cursor.execute(
        """
        SELECT i.index_id, i.name, i.is_unique
        FROM sys.indexes i
        JOIN sys.tables t ON i.object_id = t.object_id
        JOIN sys.schemas s ON t.schema_id = s.schema_id
        WHERE s.name = ? AND t.name = ? AND i.type = 2 AND i.is_primary_key = 0
        """,
        (schema, table),
    )
    indexes = cursor.fetchall()
    ddls = []
    for index_id, index_name, is_unique in indexes:
        cursor.execute(
            """
            SELECT c.name, ic.is_included_column, ic.is_descending_key
            FROM sys.index_columns ic
            JOIN sys.columns c ON ic.object_id = c.object_id AND ic.column_id = c.column_id
            JOIN sys.tables t ON ic.object_id = t.object_id
            JOIN sys.schemas s ON t.schema_id = s.schema_id
            WHERE s.name = ? AND t.name = ? AND ic.index_id = ?
            ORDER BY ic.is_included_column, ic.key_ordinal, ic.index_column_id
            """,
            (schema, table, index_id),
        )
        cols = cursor.fetchall()
        key_cols = [
            f"[{validate_identifier(c)}] {'DESC' if desc else 'ASC'}"
            for c, is_inc, desc in cols
            if not is_inc
        ]
        inc_cols = [f"[{validate_identifier(c)}]" for c, is_inc, _ in cols if is_inc]
        if not key_cols:
            continue
        unique_kw = "UNIQUE " if is_unique else ""
        safe_idx = validate_identifier(index_name)
        safe_schema = validate_identifier(schema)
        safe_table = validate_identifier(table)
        ddl = (
            f"CREATE {unique_kw}NONCLUSTERED INDEX [{safe_idx}] "
            f"ON [{safe_schema}].[{safe_table}] ({', '.join(key_cols)})"
        )
        if inc_cols:
            ddl += f" INCLUDE ({', '.join(inc_cols)})"
        ddls.append(ddl)
    return ddls


def backup_state(target: str, backup_dir: Path, timestamp: str) -> dict:
    """Snapshot Bronze view DDLs, Silver/Gold tables, and nonclustered indexes."""
    params = resolve_connection_params(target)
    backup_schema = validate_identifier(f"backup_{target}_{timestamp}")
    manifest = {
        "target": target,
        "backup_schema": backup_schema,
        "views": [],
        "tables": [],
    }

    conn = connect_db(params, autocommit=True)
    try:
        cursor = conn.cursor()
        _ensure_schema(cursor, backup_schema)

        for layer, view in MANAGED_VIEWS:
            src_schema = layer_schema(params["base_schema"], layer)
            if not _object_exists(cursor, src_schema, view, "VIEW"):
                continue
            cursor.execute("SELECT OBJECT_DEFINITION(OBJECT_ID(?))", (f"[{src_schema}].[{view}]",))
            definition = cursor.fetchone()[0]
            if definition:
                manifest["views"].append(
                    {
                        "layer": layer,
                        "schema": src_schema,
                        "view": view,
                        "definition": definition,
                    }
                )
                print(f"[BACKUP] Saved view DDL: {src_schema}.{view}")

        for layer, table in MANAGED_TABLES:
            src_schema = layer_schema(params["base_schema"], layer)
            if not _object_exists(cursor, src_schema, table, "BASE TABLE"):
                continue
            bkp_table = validate_identifier(f"{layer}__{table}")
            cursor.execute(f"DROP TABLE IF EXISTS [{backup_schema}].[{bkp_table}]")
            cursor.execute(
                f"SELECT * INTO [{backup_schema}].[{bkp_table}] FROM [{src_schema}].[{table}]"
            )
            cursor.execute(f"SELECT COUNT(*) FROM [{backup_schema}].[{bkp_table}]")
            row_count = cursor.fetchone()[0]
            cci_name = _fetch_cci_name(cursor, src_schema, table)
            indexes = _fetch_nonclustered_index_ddls(cursor, src_schema, table)
            manifest["tables"].append(
                {
                    "layer": layer,
                    "schema": src_schema,
                    "table": table,
                    "backup_table": bkp_table,
                    "rows": row_count,
                    "has_cci": cci_name is not None,
                    "cci_name": cci_name,
                    "indexes": indexes,
                }
            )
            storage = "CCI" if cci_name else "heap"
            print(
                f"[BACKUP] {src_schema}.{table} -> {backup_schema}.{bkp_table} "
                f"({row_count} rows, {storage}, {len(indexes)} indexes)"
            )
    finally:
        conn.close()

    backup_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = backup_dir / "db_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"[BACKUP] Wrote manifest to {manifest_path} "
        f"({len(manifest['views'])} views, {len(manifest['tables'])} tables)"
    )
    return manifest


def rewrite_view_ddl(schema: str, view: str, definition: str) -> str:
    """Replace stale __dbt_tmp view header left by SQL Server sp_rename with target name."""
    safe_schema = validate_identifier(schema)
    safe_view = validate_identifier(view)
    match = re.search(
        r"^\s*create\s+(?:or\s+alter\s+)?view\s+.*?\bas\b\s*",
        definition,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        raise ValueError(f"Could not parse CREATE VIEW header for {safe_schema}.{safe_view}")
    body = definition[match.end() :]
    return f"CREATE OR ALTER VIEW [{safe_schema}].[{safe_view}] AS {body}"


def _restore_target_dir(backup_dir: Path) -> None:
    """Restore backed-up dbt/target artifacts after database state is safely committed."""
    target_backup = backup_dir / "target"
    if not target_backup.is_dir():
        return
    dbt_target = DBT_DIR / "target"
    if dbt_target.exists():
        shutil.rmtree(dbt_target)
    shutil.copytree(target_backup, dbt_target)
    print(f"[RESTORE] Restored dbt/target from {target_backup}")


def restore_state(target: str, backup_dir: Path) -> None:
    """Restore Bronze views, Silver/Gold tables (with CCI + indexes), then dbt/target."""
    manifest_path = backup_dir / "db_manifest.json"
    if not manifest_path.is_file():
        print(f"[WARN] No SQL backup manifest at {manifest_path}; skipping DB restore.")
        _restore_target_dir(backup_dir)
        return

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    views = manifest.get("views", [])
    tables = manifest.get("tables", [])
    if not views and not tables:
        print("[INFO] Backup manifest contains 0 pre-existing objects; nothing to restore.")
        _restore_target_dir(backup_dir)
        return

    params = resolve_connection_params(target)
    backup_schema = validate_identifier(manifest["backup_schema"])

    conn = connect_db(params, autocommit=False)
    try:
        cursor = conn.cursor()

        for entry in views:
            dst_schema = validate_identifier(entry["schema"])
            dst_view = validate_identifier(entry["view"])
            view_sql = rewrite_view_ddl(dst_schema, dst_view, entry["definition"])
            _ensure_schema(cursor, dst_schema)
            cursor.execute(view_sql)
            print(f"[RESTORE] Restored view {dst_schema}.{dst_view}")

        for entry in tables:
            dst_schema = validate_identifier(entry["schema"])
            dst_table = validate_identifier(entry["table"])
            bkp_table = validate_identifier(entry["backup_table"])
            if not _object_exists(cursor, backup_schema, bkp_table, "BASE TABLE"):
                print(f"[WARN] Missing backup table {backup_schema}.{bkp_table}; skipping.")
                continue

            _ensure_schema(cursor, dst_schema)
            staging_table = validate_identifier(f"{dst_table}__rollback_tmp")
            cursor.execute(f"DROP TABLE IF EXISTS [{dst_schema}].[{staging_table}]")
            cursor.execute(
                f"SELECT * INTO [{dst_schema}].[{staging_table}] "
                f"FROM [{backup_schema}].[{bkp_table}]"
            )
            cursor.execute(f"DROP TABLE IF EXISTS [{dst_schema}].[{dst_table}]")
            cursor.execute(
                f"EXEC sp_rename '[{dst_schema}].[{staging_table}]', '{dst_table}', 'OBJECT'"
            )
            if entry.get("has_cci"):
                cci_name = validate_identifier(entry.get("cci_name") or f"cci_{dst_table}")
                cursor.execute(
                    f"CREATE CLUSTERED COLUMNSTORE INDEX [{cci_name}] "
                    f"ON [{dst_schema}].[{dst_table}]"
                )
            for idx_ddl in entry.get("indexes", []):
                cursor.execute(idx_ddl)
            storage = "CCI" if entry.get("has_cci") else "heap"
            print(
                f"[RESTORE] {backup_schema}.{bkp_table} -> {dst_schema}.{dst_table} "
                f"({storage}, {len(entry.get('indexes', []))} indexes)"
            )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    # Restore local dbt/target artifacts only after the DB transaction commits.
    _restore_target_dir(backup_dir)


def run_smoke_tests(target: str) -> bool:
    """Validate object existence, non-empty rows, and non-null primary keys."""
    params = resolve_connection_params(target)
    base_schema = params["base_schema"]
    conn = connect_db(params, autocommit=True)
    checks = []
    try:
        cursor = conn.cursor()
        for layer, obj in EXPECTED_OBJECTS:
            schema = layer_schema(base_schema, layer)
            expected_type = "VIEW" if (layer, obj) in MANAGED_VIEWS else "BASE TABLE"
            ok = _object_exists(cursor, schema, obj, expected_type)
            print(f"[{'OK' if ok else 'FAIL'}] {schema}.{obj} ({expected_type}) exists={ok}")
            checks.append(ok)

        for layer, table, min_rows in SMOKE_MIN_ROWS:
            schema = layer_schema(base_schema, layer)
            cursor.execute(f"SELECT COUNT(*) FROM [{schema}].[{table}]")
            count = cursor.fetchone()[0]
            ok = count >= min_rows
            print(f"[{'OK' if ok else 'FAIL'}] {schema}.{table} rows={count} (min={min_rows})")
            checks.append(ok)

        for layer, table, col in SMOKE_NOT_NULL_KEYS:
            schema = layer_schema(base_schema, layer)
            cursor.execute(f"SELECT COUNT(*) FROM [{schema}].[{table}] WHERE [{col}] IS NULL")
            nulls = cursor.fetchone()[0]
            ok = nulls == 0
            print(f"[{'OK' if ok else 'FAIL'}] {schema}.{table}.{col} nulls={nulls}")
            checks.append(ok)
    finally:
        conn.close()

    passed = sum(1 for c in checks if c)
    print(f"[SMOKE] {passed}/{len(checks)} checks passed for target={target}")
    return all(checks)


def record_deploy(
    target: str,
    environment: str,
    status: str,
    duration_seconds: float,
    notes: str,
    csv_path: Optional[Path] = None,
) -> None:
    """Append deployment result to CSV and target-scoped SQL Server history table."""
    csv_file = csv_path or (ROOT_DIR / "logs" / "deployment_history.csv")
    csv_file.parent.mkdir(parents=True, exist_ok=True)
    deployed_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    git_sha = os.environ.get("GITHUB_SHA", "local")[:12]
    clean_notes = notes.replace(",", ";").replace("\n", " ")[:500]

    write_header = not csv_file.exists()
    with csv_file.open("a", encoding="utf-8") as fh:
        if write_header:
            fh.write("deployed_at_utc,environment,dbt_target,git_sha,status,duration_s,notes\n")
        fh.write(
            f"{deployed_at},{environment},{target},{git_sha},{status},"
            f"{duration_seconds:.1f},{clean_notes}\n"
        )

    try:
        params = resolve_connection_params(target)
        history_schema = params["base_schema"]
        conn = connect_db(params, autocommit=True)
        try:
            cursor = conn.cursor()
            _ensure_schema(cursor, history_schema)
            cursor.execute(f"""
                IF OBJECT_ID('[{history_schema}].dataops_deployment_history', 'U') IS NULL
                CREATE TABLE [{history_schema}].dataops_deployment_history (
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
                f"""
                INSERT INTO [{history_schema}].dataops_deployment_history (
                    deployed_at_utc, environment, dbt_target,
                    git_sha, status, duration_seconds, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (deployed_at, environment, target, git_sha, status, duration_seconds, clean_notes),
            )
            cursor.execute(
                f"""
                SELECT
                    COUNT(*),
                    SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END)
                FROM [{history_schema}].dataops_deployment_history
                WHERE dbt_target = ?
                """,
                (target,),
            )
            total, ok_count = cursor.fetchone()
            rate = (ok_count / total * 100.0) if total else 0.0
            print(
                f"[HISTORY] {history_schema}.dataops_deployment_history: {status} | "
                f"success_rate={rate:.1f}% ({ok_count}/{total})"
            )
        finally:
            conn.close()
    except Exception as exc:
        print(f"[WARN] Could not persist deployment history to SQL Server: {exc}")


def _run_dbt(args: list, env_overrides: Optional[dict] = None) -> None:
    cmd = ["dbt", "--no-use-colors", *args, "--profiles-dir", "."]
    env = {**os.environ, **(env_overrides or {})}
    print(f"[DBT] {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=DBT_DIR, env=env, check=True)


def execute_deploy(
    environment: str,
    target: str,
    dbt_runner: Optional[Callable[[list], None]] = None,
    backup_fn: Callable[[str, Path, str], dict] = backup_state,
    restore_fn: Callable[[str, Path], None] = restore_state,
    smoke_fn: Callable[[str], bool] = run_smoke_tests,
    history_fn: Callable[..., None] = record_deploy,
) -> int:
    """Run full deployment with pre-compile artifact backup and smoke-test rollback gate."""
    start = time.monotonic()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_dir = ROOT_DIR / "backups" / f"{environment}_{timestamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_taken = False
    target_db = resolve_database(target)
    run_dbt = dbt_runner or (lambda args: _run_dbt(args, {"DBT_SQL_DATABASE": target_db}))

    print(
        f"[DEPLOY] Starting | environment={environment} target={target} "
        f"database={target_db} backup={backup_dir}"
    )

    # Save previous dbt/target artifacts before compile overwrites them.
    dbt_target = DBT_DIR / "target"
    if dbt_target.is_dir():
        shutil.copytree(dbt_target, backup_dir / "target")

    try:
        run_dbt(["deps"])
        run_dbt(["source", "freshness", "--target", target])
        run_dbt(["compile", "--target", target])

        manifest = backup_fn(target, backup_dir, timestamp) or {}
        backup_taken = bool(manifest.get("views") or manifest.get("tables"))

        run_dbt(["run", "--target", target])
        run_dbt(["test", "--target", target])

        if not smoke_fn(target):
            raise RuntimeError(f"Post-deployment smoke tests failed for target={target}")

        run_dbt(["docs", "generate", "--target", target])
    except Exception as exc:
        duration = time.monotonic() - start
        if backup_taken:
            print(f"[ERROR] {exc} — rolling back from {backup_dir}")
            try:
                restore_fn(target, backup_dir)
            except Exception as rst_exc:
                print(f"[ERROR] Rollback encountered an error: {rst_exc}")
                history_fn(
                    target,
                    environment,
                    "ROLLBACK_FAILED",
                    duration,
                    f"Auto-rollback failed ({rst_exc}); trigger: {exc}",
                )
            else:
                history_fn(target, environment, "ROLLED_BACK", duration, f"Auto-rollback: {exc}")
        else:
            print(f"[ERROR] Deployment failed (no pre-existing objects to roll back): {exc}")
            history_fn(target, environment, "FAILED", duration, f"Deploy failure: {exc}")
        return 1

    duration = time.monotonic() - start
    history_fn(target, environment, "SUCCESS", duration, "Deployed, tested, and smoke-verified")
    print(f"[DEPLOY] Completed cleanly in {duration:.1f}s")
    return 0


def main() -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="AdventureWorks DataOps deployment CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    dep = sub.add_parser("deploy", help="Deploy DBT pipeline with backup, smoke test & rollback")
    dep.add_argument("--env", dest="environment", required=True)
    dep.add_argument("--target", required=True, choices=["dev", "test", "prod"])

    rst = sub.add_parser("rollback", help="Manually restore a prior backup directory")
    rst.add_argument("--env", dest="environment", default=None)
    rst.add_argument("--target", required=True, choices=["dev", "test", "prod"])
    rst.add_argument("--backup-dir", required=True, type=Path)

    smk = sub.add_parser("smoke-test", help="Run post-deployment smoke tests")
    smk.add_argument("--target", required=True, choices=["dev", "test", "prod"])

    args = parser.parse_args()
    if args.command == "deploy":
        return execute_deploy(args.environment, args.target)
    if args.command == "smoke-test":
        return 0 if run_smoke_tests(args.target) else 1
    if args.command == "rollback":
        if not args.backup_dir.is_dir():
            print(f"[ERROR] Backup directory not found: {args.backup_dir}")
            return 1
        env_name = (
            args.environment
            or {
                "prod": "production",
                "test": "testing",
                "dev": "development",
            }[args.target]
        )
        start = time.monotonic()
        target_db = resolve_database(args.target)
        try:
            restore_state(args.target, args.backup_dir)
            if not run_smoke_tests(args.target):
                raise RuntimeError(f"Smoke tests failed after rollback for target={args.target}")
            _run_dbt(["deps"], {"DBT_SQL_DATABASE": target_db})
            _run_dbt(["test", "--target", args.target], {"DBT_SQL_DATABASE": target_db})
        except Exception as exc:
            duration = time.monotonic() - start
            record_deploy(args.target, env_name, "FAILED", duration, f"Manual rollback: {exc}")
            print(f"[ERROR] Manual rollback failed: {exc}")
            return 1
        duration = time.monotonic() - start
        record_deploy(args.target, env_name, "ROLLED_BACK", duration, f"Manual: {args.backup_dir}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
