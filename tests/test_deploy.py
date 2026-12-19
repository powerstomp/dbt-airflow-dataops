"""Unit tests for scripts/deploy.py (no live SQL Server required)."""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import deploy  # noqa: E402


def test_validate_identifier_accepts_safe_names():
    assert deploy.validate_identifier("prod_dbo_silver") == "prod_dbo_silver"
    assert (
        deploy.validate_identifier("backup_test_20261219_090000") == "backup_test_20261219_090000"
    )


@pytest.mark.parametrize("bad", ["dbo]; DROP TABLE x;--", "foo bar", "123abc", ""])
def test_validate_identifier_rejects_unsafe_names(bad):
    with pytest.raises(ValueError):
        deploy.validate_identifier(bad)


def test_layer_schema_isolation():
    assert deploy.layer_schema("dbo", "bronze") == "bronze"
    assert deploy.layer_schema("test_dbo", "silver") == "test_dbo_silver"
    assert deploy.layer_schema("prod_dbo", "gold") == "prod_dbo_gold"


def test_resolve_connection_params_prod_requires_password(monkeypatch):
    monkeypatch.delenv("PROD_SQL_PASSWORD", raising=False)
    monkeypatch.delenv("DBT_SQL_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="PROD_SQL_PASSWORD"):
        deploy.resolve_connection_params("prod")


def test_build_connection_string_quotes_odbc_values():
    params = {
        "server": "sql;host",
        "database": "Adventure Works",
        "user": "user;1",
        "password": "p;a}ss",
    }
    conn_str = deploy.build_connection_string(params)
    assert "SERVER={sql;host};" in conn_str
    assert "DATABASE={Adventure Works};" in conn_str
    assert "UID={user;1};" in conn_str
    assert "PWD={p;a}}ss};" in conn_str


def test_resolve_database_respects_target_override(monkeypatch):
    monkeypatch.setenv("DBT_SQL_DATABASE", "AdventureWorks_Dev")
    monkeypatch.setenv("TEST_SQL_DATABASE", "AdventureWorks_Test")
    monkeypatch.setenv("PROD_SQL_DATABASE", "AdventureWorks_Prod")
    assert deploy.resolve_database("dev") == "AdventureWorks_Dev"
    assert deploy.resolve_database("test") == "AdventureWorks_Test"
    assert deploy.resolve_database("prod") == "AdventureWorks_Prod"
    monkeypatch.delenv("TEST_SQL_DATABASE")
    assert deploy.resolve_database("test") == "AdventureWorks_Dev"


def test_execute_deploy_rolls_back_on_smoke_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(deploy, "DBT_DIR", tmp_path / "dbt")
    (tmp_path / "dbt").mkdir()

    restore = MagicMock()
    history = MagicMock()

    code = deploy.execute_deploy(
        environment="testing",
        target="test",
        dbt_runner=lambda args: None,
        backup_fn=lambda target, bdir, ts: {"views": [], "tables": [{"table": "slvr_customers"}]},
        restore_fn=restore,
        smoke_fn=lambda target: False,
        history_fn=history,
    )

    assert code == 1
    restore.assert_called_once()
    assert history.call_args[0][2] == "ROLLED_BACK"


def test_execute_deploy_records_rollback_failed_when_restore_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(deploy, "DBT_DIR", tmp_path / "dbt")
    (tmp_path / "dbt").mkdir()

    restore = MagicMock(side_effect=RuntimeError("restore boom"))
    history = MagicMock()

    code = deploy.execute_deploy(
        environment="testing",
        target="test",
        dbt_runner=lambda args: None,
        backup_fn=lambda target, bdir, ts: {"views": [], "tables": [{"table": "slvr_customers"}]},
        restore_fn=restore,
        smoke_fn=lambda target: False,
        history_fn=history,
    )

    assert code == 1
    restore.assert_called_once()
    assert history.call_args[0][2] == "ROLLBACK_FAILED"
    notes = history.call_args[0][4]
    assert "restore boom" in notes
    assert "smoke tests failed" in notes


def test_execute_deploy_marks_failed_when_backup_has_zero_objects(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(deploy, "DBT_DIR", tmp_path / "dbt")
    (tmp_path / "dbt").mkdir()

    restore = MagicMock()
    history = MagicMock()

    code = deploy.execute_deploy(
        environment="testing",
        target="test",
        dbt_runner=lambda args: None,
        backup_fn=lambda target, bdir, ts: {"views": [], "tables": []},
        restore_fn=restore,
        smoke_fn=lambda target: False,
        history_fn=history,
    )

    assert code == 1
    restore.assert_not_called()
    assert history.call_args[0][2] == "FAILED"


def test_execute_deploy_marks_failed_without_rollback_before_backup(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(deploy, "DBT_DIR", tmp_path / "dbt")
    (tmp_path / "dbt").mkdir()

    restore = MagicMock()
    history = MagicMock()

    def fail_compile(args):
        if args[0] == "compile":
            raise RuntimeError("syntax error")

    code = deploy.execute_deploy(
        environment="testing",
        target="test",
        dbt_runner=fail_compile,
        backup_fn=MagicMock(),
        restore_fn=restore,
        smoke_fn=lambda target: True,
        history_fn=history,
    )

    assert code == 1
    restore.assert_not_called()
    assert history.call_args[0][2] == "FAILED"


def test_execute_deploy_success_only_after_smoke_and_docs(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(deploy, "DBT_DIR", tmp_path / "dbt")
    (tmp_path / "dbt").mkdir()

    events = []

    def dbt_runner(args):
        events.append(args[0])

    def smoke_fn(target):
        events.append("smoke")
        return True

    def history_fn(target, env, status, duration, notes):
        events.append(status)

    code = deploy.execute_deploy(
        environment="testing",
        target="test",
        dbt_runner=dbt_runner,
        backup_fn=lambda t, b, ts: events.append("backup") or {"views": [], "tables": []},
        restore_fn=MagicMock(),
        smoke_fn=smoke_fn,
        history_fn=history_fn,
    )

    assert code == 0
    assert events == [
        "deps",
        "source",
        "compile",
        "backup",
        "run",
        "test",
        "smoke",
        "docs",
        "SUCCESS",
    ]


def test_expected_objects_match_medallion_layers():
    assert len(deploy.MANAGED_VIEWS) == 6
    assert len(deploy.MANAGED_TABLES) == 6
    assert len(deploy.EXPECTED_OBJECTS) == 12


def test_rewrite_view_ddl_replaces_dbt_tmp_header():
    raw = (
        '\n create view "test_dbo_bronze"."brnz_customers__dbt_tmp" as '
        "with s as (select 1 as x) select x from s;"
    )
    rewritten = deploy.rewrite_view_ddl("test_dbo_bronze", "brnz_customers", raw)
    assert rewritten.startswith("CREATE OR ALTER VIEW [test_dbo_bronze].[brnz_customers] AS ")
    assert "__dbt_tmp" not in rewritten
    assert "select x from s;" in rewritten


def test_restore_state_recreates_cci_and_restores_target_after_commit(tmp_path, monkeypatch):
    dbt_dir = tmp_path / "dbt"
    live_target = dbt_dir / "target"
    live_target.mkdir(parents=True)
    (live_target / "marker.txt").write_text("new", encoding="utf-8")

    backup_dir = tmp_path / "backup"
    bkp_target = backup_dir / "target"
    bkp_target.mkdir(parents=True)
    (bkp_target / "marker.txt").write_text("old", encoding="utf-8")

    manifest = {
        "target": "test",
        "backup_schema": "backup_test_20261219_100000",
        "views": [],
        "tables": [
            {
                "layer": "gold",
                "schema": "test_dbo_gold",
                "table": "gld_customer_metrics",
                "backup_table": "gold__gld_customer_metrics",
                "has_cci": True,
                "cci_name": "cci_gld_customer_metrics",
                "indexes": [
                    "CREATE UNIQUE NONCLUSTERED INDEX [idx_cust] "
                    "ON [test_dbo_gold].[gld_customer_metrics] ([customer_id] ASC)"
                ],
            }
        ],
    }
    (backup_dir / "db_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    events = []
    fake_cursor = MagicMock()
    fake_cursor.execute.side_effect = lambda sql, *args: events.append(sql)
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cursor

    def fake_commit():
        assert (live_target / "marker.txt").read_text(encoding="utf-8") == "new"
        events.append("COMMIT")

    fake_conn.commit.side_effect = fake_commit

    monkeypatch.setattr(deploy, "DBT_DIR", dbt_dir)
    monkeypatch.setattr(deploy, "_object_exists", lambda *args: True)
    monkeypatch.setattr(deploy, "connect_db", lambda *args, **kwargs: fake_conn)

    deploy.restore_state("test", backup_dir)

    cci_idx = next(i for i, s in enumerate(events) if "CLUSTERED COLUMNSTORE INDEX" in s)
    nc_idx = next(i for i, s in enumerate(events) if "NONCLUSTERED INDEX" in s)
    commit_idx = events.index("COMMIT")
    assert cci_idx < nc_idx < commit_idx
    assert (live_target / "marker.txt").read_text(encoding="utf-8") == "old"


def test_restore_state_leaves_target_untouched_when_sql_fails(tmp_path, monkeypatch):
    dbt_dir = tmp_path / "dbt"
    live_target = dbt_dir / "target"
    live_target.mkdir(parents=True)
    (live_target / "marker.txt").write_text("new", encoding="utf-8")

    backup_dir = tmp_path / "backup"
    bkp_target = backup_dir / "target"
    bkp_target.mkdir(parents=True)
    (bkp_target / "marker.txt").write_text("old", encoding="utf-8")

    manifest = {
        "target": "test",
        "backup_schema": "backup_test_20261219_100000",
        "views": [],
        "tables": [
            {
                "layer": "gold",
                "schema": "test_dbo_gold",
                "table": "gld_customer_metrics",
                "backup_table": "gold__gld_customer_metrics",
                "has_cci": True,
                "cci_name": "cci_gld_customer_metrics",
                "indexes": [],
            }
        ],
    }
    (backup_dir / "db_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    fake_cursor = MagicMock()
    fake_cursor.execute.side_effect = RuntimeError("SQL failure")
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cursor

    monkeypatch.setattr(deploy, "DBT_DIR", dbt_dir)
    monkeypatch.setattr(deploy, "_object_exists", lambda *args: True)
    monkeypatch.setattr(deploy, "connect_db", lambda *args, **kwargs: fake_conn)

    with pytest.raises(RuntimeError, match="SQL failure"):
        deploy.restore_state("test", backup_dir)

    fake_conn.rollback.assert_called_once()
    assert (live_target / "marker.txt").read_text(encoding="utf-8") == "new"
