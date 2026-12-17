# Deployment Runbook

## 1. Environments & Targets

Defined in [dbt/profiles.yml](../dbt/profiles.yml) and isolated by [dbt/macros/generate_schema_name.sql](../dbt/macros/generate_schema_name.sql):

| Branch / Trigger | Environment | DBT Target | Base Schema | Generated Schemas |
| :--- | :--- | :--- | :--- | :--- |
| `develop` push/merge | `development` | `dev` | `dbo` | `bronze`, `silver`, `gold` |
| `workflow_dispatch` (`test`) | `testing` | `test` | `test_dbo` | `test_dbo_bronze`, `test_dbo_silver`, `test_dbo_gold` |
| `main` push/merge | `production` | `prod` | `prod_dbo` | `prod_dbo_bronze`, `prod_dbo_silver`, `prod_dbo_gold` |

## 2. Deployment Procedure

### Automated (GitHub Actions)
1. Open a Pull Request into `develop` or `main` using a Conventional Commits title (e.g., `feat(dbt): add gold index`).
2. Verify all jobs in **DBT CI Pipeline** (`.github/workflows/ci.yml`) pass:
   * `pr-validation` (Conventional Commits title, conflict markers, file size `<= 5MB`)
   * `lint-python` (`py_compile`, `flake8`, `black --check`)
   * `lint-sql` (`sqlfluff`)
   * `dbt-compile-and-test` (`dbt deps`, `parse`, `source freshness`, `compile`, `run`, `test`, `docs generate` against remote SQL Server secrets or an ephemeral SQL Server 2019 AdventureWorks2014 container)
3. Merge the PR. **Deploy Pipeline** (`.github/workflows/deploy.yml`) runs automatically:
   * Uses remote environment secrets (`DBT_SQL_SERVER`, `TEST_SQL_SERVER`, `PROD_SQL_SERVER`) when configured, or launches a containerized SQL Server 2019 instance (`ci-container` mode).
   * Executes [scripts/deploy.sh](../scripts/deploy.sh) (`dbt deps`, `source freshness`, `compile`, SQL & artifact backup, `run`, `test`, `docs generate`, deployment history logging).
   * Executes [scripts/smoke_tests.py](../scripts/smoke_tests.py) (`--target "$TARGET"`) to validate all 9 Medallion objects, row counts, and primary-key `NULL` checks in target-isolated schemas.
   * Uploads `dbt/target/` and `logs/` (retained 14 days), publishes a Step Summary with deployment history, and notifies Slack if `SLACK_WEBHOOK_URL` is configured.

### Local / Manual Execution
```bash
chmod +x scripts/deploy.sh scripts/rollback.sh scripts/smoke_tests.py scripts/db_state.py
DBT_SQL_SERVER=localhost ./scripts/deploy.sh development dev
python3 scripts/smoke_tests.py --target dev --server localhost
```

## 3. Rollback Procedure

Before executing `dbt run`, [scripts/deploy.sh](../scripts/deploy.sh) backs up both:
1. `dbt/target/` artifacts into `backups/<env>_<timestamp>/target/`
2. Existing Silver and Gold tables in SQL Server into `backup_<target>` schema via [scripts/db_state.py](../scripts/db_state.py) (`db_manifest.json`)

If any step in `deploy.sh` fails, the `EXIT` trap automatically restores `dbt/target/`, restores the SQL Server backup tables, and records a `ROLLED_BACK` entry.

To perform a manual rollback to a previous backup:
```bash
./scripts/rollback.sh dev backups/development_20261217_003307
```
Or revert the offending commit on Git:
```bash
git revert <bad-commit-sha>
git push origin main
```

## 4. Monitoring, History & Verification

* **Deployment History & Success Rate:** Every deployment and rollback is recorded in SQL Server (`dbo.dataops_deployment_history`) and `logs/deployment_history.csv`, with cumulative target success rates printed in logs and GitHub Actions Step Summaries.
* **GitHub Actions:** Check the **Actions** tab and README badges for workflow pass/fail history and downloadable logs/docs artifacts.
* **Airflow UI (`http://localhost:8080`):** Monitor `dbt_transform` DAG runs, Grid/Graph views, and task logs. Set `AIRFLOW_ALERT_WEBHOOK_URL` in `.env` or container environment variables to forward task failure/success alerts to Slack/Discord/Teams.
* **Smoke Tests:** Run `python3 scripts/smoke_tests.py --target <dev|test|prod>` after any manual deployment to confirm all 16 post-deploy checks pass.
