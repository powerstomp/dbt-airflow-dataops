#!/usr/bin/env python3
"""Post-deployment smoke tests for AdventureWorks Medallion tables in SQL Server."""

import argparse
import os
import sys

import pyodbc

TARGET_DEFAULTS = {
    "dev": {
        "server_env": "DBT_SQL_SERVER",
        "database_env": "DBT_SQL_DATABASE",
        "user_env": "DBT_SQL_USER",
        "password_env": "DBT_SQL_PASSWORD",
        "schema": "dbo",
    },
    "test": {
        "server_env": "TEST_SQL_SERVER",
        "database_env": "TEST_SQL_DATABASE",
        "user_env": "TEST_SQL_USER",
        "password_env": "TEST_SQL_PASSWORD",
        "schema": "test_dbo",
    },
    "prod": {
        "server_env": "PROD_SQL_SERVER",
        "database_env": "PROD_SQL_DATABASE",
        "user_env": "PROD_SQL_USER",
        "password_env": "PROD_SQL_PASSWORD",
        "schema": "prod_dbo",
    },
}


class SmokeTests:
    """Validates schema presence, row counts, and key integrity after deployment."""

    def __init__(self, server: str, database: str, user: str, password: str, schema: str = "dbo"):
        self.schema = schema
        self.conn_string = (
            "DRIVER={ODBC Driver 17 for SQL Server};"
            f"SERVER={server};"
            f"DATABASE={database};"
            f"UID={user};"
            f"PWD={password};"
            "TrustServerCertificate=yes;"
        )
        self.connection = None

    def connect(self) -> bool:
        """Open connection to SQL Server."""
        try:
            self.connection = pyodbc.connect(self.conn_string, timeout=15)
            print(f"[OK] Connected to SQL Server (base_schema={self.schema})")
            return True
        except Exception as exc:
            print(f"[FAIL] Database connection failed: {exc}")
            return False

    def check_object_exists(self, schema: str, name: str) -> bool:
        """Check whether a table or view exists in INFORMATION_SCHEMA.TABLES."""
        query = """
            SELECT COUNT(*)
            FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ?
        """
        cursor = self.connection.cursor()
        cursor.execute(query, (schema, name))
        exists = cursor.fetchone()[0] > 0
        status = "OK" if exists else "FAIL"
        print(f"[{status}] Object {schema}.{name} exists={exists}")
        return exists

    def _layer_schema(self, layer: str) -> str:
        """Resolve SQL Server schema name matching dbt-sqlserver default-schema behavior."""
        if not self.schema or self.schema == "dbo":
            return layer
        return f"{self.schema}_{layer}"

    def check_min_rows(self, schema: str, table: str, min_rows: int = 1) -> bool:
        """Verify table/view has at least min_rows rows."""
        try:
            cursor = self.connection.cursor()
            cursor.execute(f"SELECT COUNT(*) FROM [{schema}].[{table}]")
            count = cursor.fetchone()[0]
            passed = count >= min_rows
            status = "OK" if passed else "FAIL"
            print(f"[{status}] {schema}.{table} row_count={count} (min={min_rows})")
            return passed
        except pyodbc.Error as exc:
            print(f"[FAIL] {schema}.{table} query error: {exc}")
            return False

    def check_no_nulls(self, schema: str, table: str, column: str) -> bool:
        """Verify primary key column contains zero NULL values."""
        try:
            cursor = self.connection.cursor()
            cursor.execute(f"SELECT COUNT(*) FROM [{schema}].[{table}] WHERE [{column}] IS NULL")
            null_count = cursor.fetchone()[0]
            passed = null_count == 0
            status = "OK" if passed else "FAIL"
            print(f"[{status}] {schema}.{table}.{column} null_count={null_count}")
            return passed
        except pyodbc.Error as exc:
            print(f"[FAIL] {schema}.{table}.{column} null check error: {exc}")
            return False

    def run(self) -> bool:
        """Execute full post-deployment smoke test suite across Bronze, Silver, and Gold."""
        bronze = self._layer_schema("bronze")
        silver = self._layer_schema("silver")
        gold = self._layer_schema("gold")
        checks = [
            self.check_object_exists(bronze, "brnz_customers"),
            self.check_object_exists(bronze, "brnz_products"),
            self.check_object_exists(bronze, "brnz_sales_orders"),
            self.check_object_exists(silver, "slvr_customers"),
            self.check_object_exists(silver, "slvr_products"),
            self.check_object_exists(silver, "slvr_sales_orders"),
            self.check_object_exists(gold, "gld_customer_metrics"),
            self.check_object_exists(gold, "gld_product_performance"),
            self.check_object_exists(gold, "gld_sales_summary"),
            self.check_min_rows(silver, "slvr_sales_orders", min_rows=1),
            self.check_min_rows(gold, "gld_sales_summary", min_rows=1),
            self.check_min_rows(gold, "gld_customer_metrics", min_rows=1),
            self.check_min_rows(gold, "gld_product_performance", min_rows=1),
            self.check_no_nulls(gold, "gld_customer_metrics", "customer_id"),
            self.check_no_nulls(gold, "gld_product_performance", "product_id"),
            self.check_no_nulls(gold, "gld_sales_summary", "order_date"),
        ]
        passed = sum(1 for c in checks if c)
        print(f"Smoke tests summary: {passed}/{len(checks)} passed")
        return all(checks)

    def close(self) -> None:
        """Close SQL Server connection."""
        if self.connection:
            self.connection.close()


def main() -> int:
    """CLI entry point for post-deployment smoke tests."""
    parser = argparse.ArgumentParser(description="Run post-deployment SQL Server smoke tests")
    parser.add_argument("--target", choices=["dev", "test", "prod"], default="dev")
    parser.add_argument("--server", default=None)
    parser.add_argument("--database", default=None)
    parser.add_argument("--user", default=None)
    parser.add_argument("--password", default=None)
    parser.add_argument(
        "--schema", default=None, help="Base schema prefix (dbo, test_dbo, prod_dbo)"
    )
    args = parser.parse_args()

    cfg = TARGET_DEFAULTS[args.target]
    server = (
        args.server
        or os.environ.get(cfg["server_env"])
        or os.environ.get("DBT_SQL_SERVER", "localhost")
    )
    database = (
        args.database
        or os.environ.get(cfg["database_env"])
        or os.environ.get("DBT_SQL_DATABASE", "AdventureWorks2014")
    )
    user = (
        args.user
        or os.environ.get(cfg["user_env"])
        or os.environ.get("DBT_SQL_USER", "imrandbtnew")
    )
    password = (
        args.password
        or os.environ.get(cfg["password_env"])
        or os.environ.get("DBT_SQL_PASSWORD", "Imran@12345")
    )
    schema = args.schema or cfg["schema"]

    runner = SmokeTests(server, database, user, password, schema)
    if not runner.connect():
        return 1

    try:
        return 0 if runner.run() else 1
    finally:
        runner.close()


if __name__ == "__main__":
    sys.exit(main())
