"""Lightweight DAG integrity checks (no Airflow installation required in CI)."""

import ast
from pathlib import Path
import sys
import types

DAG_FILE = Path(__file__).resolve().parent.parent / "airflow" / "dags" / "dbt_dag.py"


class _FakeDAG:
    instances = []

    def __init__(self, **kwargs):
        self.dag_id = kwargs.get("dag_id")
        self.default_args = kwargs.get("default_args", {})
        self.schedule_interval = kwargs.get("schedule_interval")
        self.catchup = kwargs.get("catchup")
        self.max_active_runs = kwargs.get("max_active_runs")
        self.tasks = []
        self.edges = []
        _FakeDAG.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _FakeBashOperator:
    def __init__(self, task_id, bash_command, **kwargs):
        self.task_id = task_id
        self.bash_command = bash_command
        self.kwargs = kwargs
        self.downstream = []
        if _FakeDAG.instances:
            _FakeDAG.instances[-1].tasks.append(self)

    def __rshift__(self, other):
        self.downstream.append(other)
        if _FakeDAG.instances:
            _FakeDAG.instances[-1].edges.append((self.task_id, other.task_id))
        return other


def _load_dag_with_stubs():
    _FakeDAG.instances.clear()
    airflow_mod = types.ModuleType("airflow")
    airflow_mod.DAG = _FakeDAG
    ops_mod = types.ModuleType("airflow.operators")
    bash_mod = types.ModuleType("airflow.operators.bash")
    bash_mod.BashOperator = _FakeBashOperator

    prev = {
        k: sys.modules.get(k) for k in ("airflow", "airflow.operators", "airflow.operators.bash")
    }
    sys.modules["airflow"] = airflow_mod
    sys.modules["airflow.operators"] = ops_mod
    sys.modules["airflow.operators.bash"] = bash_mod
    try:
        source = DAG_FILE.read_text(encoding="utf-8")
        ast.parse(source, filename=str(DAG_FILE))
        namespace = {"__name__": "dbt_dag_test"}
        exec(compile(source, str(DAG_FILE), "exec"), namespace)
        return _FakeDAG.instances[-1]
    finally:
        for k, v in prev.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_dag_structure_and_error_handling():
    dag = _load_dag_with_stubs()
    assert dag.dag_id == "dbt_transform"
    assert dag.catchup is False
    assert dag.max_active_runs == 1
    assert dag.default_args["retries"] >= 1
    assert callable(dag.default_args["on_failure_callback"])

    task_ids = [t.task_id for t in dag.tasks]
    assert task_ids == [
        "dbt_deps",
        "dbt_source_freshness",
        "dbt_run_bronze",
        "dbt_test_bronze",
        "dbt_run_silver",
        "dbt_test_silver",
        "dbt_run_gold",
        "dbt_test_gold",
        "dbt_docs_generate",
    ]
    assert len(dag.edges) == len(task_ids) - 1


def test_dag_avoids_duplicate_tests_and_publishes_docs():
    dag = _load_dag_with_stubs()
    by_id = {t.task_id: t for t in dag.tasks}

    assert "--select gold test_type:singular" in by_id["dbt_test_gold"].bash_command
    assert "DBT_TARGET_PATH=/tmp/dbt_target" in by_id["dbt_docs_generate"].bash_command
    assert "/opt/airflow/dbt/target" in by_id["dbt_docs_generate"].bash_command
    assert "manifest.json" in by_id["dbt_docs_generate"].bash_command
