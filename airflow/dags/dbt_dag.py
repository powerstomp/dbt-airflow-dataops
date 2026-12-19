"""Airflow DAG orchestrating the AdventureWorks Medallion DBT pipeline."""

from datetime import datetime, timedelta
import json
import logging
import os
import urllib.error
import urllib.request

from airflow import DAG
from airflow.operators.bash import BashOperator

logger = logging.getLogger(__name__)

DBT_PROJECT_DIR = "/opt/airflow/dbt"
DBT_TARGET = os.environ.get("DBT_TARGET", "dev")


def _post_webhook(payload: dict) -> None:
    """Send an optional JSON alert payload if AIRFLOW_ALERT_WEBHOOK_URL is configured."""
    webhook_url = os.environ.get("AIRFLOW_ALERT_WEBHOOK_URL")
    if not webhook_url:
        return

    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            logger.info("Alert webhook responded with status %s", resp.status)
    except urllib.error.URLError as exc:
        logger.warning("Failed to send alert webhook notification: %s", exc)


def on_task_failure(context: dict) -> None:
    """Log detailed failure context and dispatch optional webhook notification."""
    ti = context.get("task_instance")
    dag_id = ti.dag_id if ti else "unknown"
    task_id = ti.task_id if ti else "unknown"
    execution_date = str(context.get("logical_date", "unknown"))
    log_url = ti.log_url if ti else ""
    exception = str(context.get("exception", ""))

    message = (
        f"[ALERT] Airflow task failed | dag={dag_id} task={task_id} "
        f"logical_date={execution_date} error={exception} log={log_url}"
    )
    logger.error(message)
    _post_webhook({"text": message, "content": message})


def on_pipeline_success(context: dict) -> None:
    """Log pipeline completion and dispatch optional webhook notification."""
    ti = context.get("task_instance")
    dag_id = ti.dag_id if ti else "unknown"
    execution_date = str(context.get("logical_date", "unknown"))
    message = (
        f"[OK] DBT pipeline completed successfully | dag={dag_id} "
        f"logical_date={execution_date} target={DBT_TARGET}"
    )
    logger.info(message)
    _post_webhook({"text": message, "content": message})


default_args = {
    "owner": "dataops-team",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=10),
    "execution_timeout": timedelta(minutes=15),
    "on_failure_callback": on_task_failure,
}

DAG_DOCS = """
### DBT Medallion Pipeline (`dbt_transform`)

Orchestrates the end-to-end AdventureWorks2014 ELT transformation pipeline on SQL Server:

1. **Dependencies & Freshness:** Installs DBT packages and checks source freshness.
2. **Bronze Layer:** Materializes staging views and validates primary/foreign key tests.
3. **Silver Layer:** Materializes cleaned/enriched tables and validates quality gates.
4. **Gold Layer:** Materializes analytics marts and executes all schema + singular tests.
5. **Documentation:** Generates updated DBT catalog and lineage artifacts.
"""

with DAG(
    dag_id="dbt_transform",
    default_args=default_args,
    description="Orchestrate DBT Medallion pipeline (Bronze -> Silver -> Gold) with quality gates",
    doc_md=DAG_DOCS,
    schedule_interval="@daily",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    max_active_runs=1,
    tags=["dbt", "sqlserver", "dataops", "medallion"],
) as dag:
    dbt_cmd_prefix = (
        f"cd {DBT_PROJECT_DIR} && "
        "mkdir -p /home/airflow/dbt_packages /tmp/dbt_target /tmp/dbt_logs && "
        "export DBT_PACKAGES_INSTALL_PATH=/home/airflow/dbt_packages "
        "DBT_TARGET_PATH=/tmp/dbt_target "
        "DBT_LOG_PATH=/tmp/dbt_logs && "
        "dbt --no-use-colors"
    )
    dbt_flags = f"--profiles-dir {DBT_PROJECT_DIR} --target {DBT_TARGET}"

    dbt_deps = BashOperator(
        task_id="dbt_deps",
        bash_command=f"{dbt_cmd_prefix} deps {dbt_flags}",
        doc_md="Install external DBT package dependencies (`dbt_utils`).",
    )

    dbt_source_freshness = BashOperator(
        task_id="dbt_source_freshness",
        bash_command=f"{dbt_cmd_prefix} source freshness {dbt_flags}",
        doc_md="Validate AdventureWorks2014 source table freshness thresholds.",
    )

    dbt_run_bronze = BashOperator(
        task_id="dbt_run_bronze",
        bash_command=f"{dbt_cmd_prefix} run --select bronze {dbt_flags}",
        doc_md="Build Bronze staging views from AdventureWorks2014 sources.",
    )

    dbt_test_bronze = BashOperator(
        task_id="dbt_test_bronze",
        bash_command=f"{dbt_cmd_prefix} test --select bronze {dbt_flags}",
        doc_md="Run data quality tests on Bronze layer before promoting to Silver.",
    )

    dbt_run_silver = BashOperator(
        task_id="dbt_run_silver",
        bash_command=f"{dbt_cmd_prefix} run --select silver {dbt_flags}",
        doc_md="Build Silver cleaned and joined tables.",
    )

    dbt_test_silver = BashOperator(
        task_id="dbt_test_silver",
        bash_command=f"{dbt_cmd_prefix} test --select silver {dbt_flags}",
        doc_md="Run schema and custom generic tests on Silver layer.",
    )

    dbt_run_gold = BashOperator(
        task_id="dbt_run_gold",
        bash_command=f"{dbt_cmd_prefix} run --select gold {dbt_flags}",
        doc_md="Build Gold analytics-ready aggregate marts.",
    )

    dbt_test_gold = BashOperator(
        task_id="dbt_test_gold",
        bash_command=f"{dbt_cmd_prefix} test --select gold test_type:singular {dbt_flags}",
        doc_md="Execute Gold schema tests and singular cross-layer reconciliation tests.",
    )

    dbt_docs_generate = BashOperator(
        task_id="dbt_docs_generate",
        bash_command=(
            f"{dbt_cmd_prefix} docs generate {dbt_flags} && "
            f"mkdir -p {DBT_PROJECT_DIR}/target && "
            "for f in manifest.json catalog.json index.html run_results.json; do "
            f'rm -f "{DBT_PROJECT_DIR}/target/$f" && '
            f'cp "/tmp/dbt_target/$f" "{DBT_PROJECT_DIR}/target/$f"; done'
        ),
        on_success_callback=on_pipeline_success,
        doc_md=(
            "Generate DBT docs in /tmp/dbt_target (avoiding root-owned bind-mount clashes) "
            "and publish the served artifacts to /opt/airflow/dbt/target."
        ),
    )

    (
        dbt_deps
        >> dbt_source_freshness
        >> dbt_run_bronze
        >> dbt_test_bronze
        >> dbt_run_silver
        >> dbt_test_silver
        >> dbt_run_gold
        >> dbt_test_gold
        >> dbt_docs_generate
    )
