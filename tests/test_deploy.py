"""Unit tests for scripts/deploy.py (no live SQL Server required)."""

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
        backup_fn=lambda target, bdir, ts: {"views": [], "tables": []},
        restore_fn=restore,
        smoke_fn=lambda target: False,
        history_fn=history,
    )

    assert code == 1
    restore.assert_called_once()
    assert history.call_args[0][2] == "ROLLED_BACK"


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
        backup_fn=lambda t, b, ts: events.append("backup") or {},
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
