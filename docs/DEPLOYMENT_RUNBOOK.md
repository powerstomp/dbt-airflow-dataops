# Deployment Runbook

## 1. Environments & Targets

Defined in [dbt/profiles.yml](../dbt/profiles.yml) and isolated by [dbt/macros/generate_schema_name.sql](../dbt/macros/generate_schema_name.sql):

| Branch / Trigger | Environment | DBT Target | Base Schema | Generated Schemas |
| :--- | :--- | :--- | :--- | :--- |
| `develop` push/merge | `development` | `dev` | `dbo` | `bronze`, `silver`, `gold` |
| `workflow_dispatch` (`test`) | `testing` | `test` | `test_dbo` | `test_dbo_bronze`, `test_dbo_silver`, `test_dbo_gold` |
| `main` push/merge | `production` | `prod` | `prod_dbo` | `prod_dbo_bronze`, `prod_dbo_silver`, `prod_dbo_gold` |

`prod` requires `PROD_SQL_SERVER` and `PROD_SQL_PASSWORD` (no default fallback credentials or silent sandbox fallback). Source databases are parameterized via `DBT_SQL_DATABASE` in [src_adventureworks.yml](../dbt/models/bronze/src_adventureworks.yml).

## 2. Deployment Procedure

All deployments, smoke tests, backups, and rollbacks are executed through the unified Python CLI [scripts/deploy.py](../scripts/deploy.py) (cross-platform on Windows PowerShell and Ubuntu CI).

### Automated (GitHub Actions)
1. Open a Pull Request into `develop` or `main` using a Conventional Commits title (e.g., `feat(dbt): add gold index`).
2. Verify all jobs in **DBT CI Pipeline** (`.github/workflows/ci.yml`) pass:
   * `pr-validation` (Conventional Commits title, conflict markers, file size `<= 5MB`)
   * `lint-python` (`docker compose config --quiet`, `py_compile`, `flake8`, `black --check`, `pytest`)
   * `lint-sql` (`sqlfluff lint models/ tests/ macros/`)
   * `dbt-compile-and-test` (`dbt deps`, `parse`, `source freshness`, `compile`, `run`, `test`, `docs generate` against remote SQL Server secrets or a `ci-sandbox` SQL Server 2019 container)
3. Merge the PR. **Deploy Pipeline** (`.github/workflows/deploy.yml`) runs with `permissions: contents: read` and a `concurrency:` queue:
   * Fails immediately if `target == prod` and `PROD_SQL_SERVER` is unset.
   * Non-prod runs without remote secrets use an explicit `ci-sandbox` SQL Server 2019 container.
   * Runs `python3 scripts/deploy.py deploy --env "$ENVIRONMENT" --target "$TARGET"`, which executes:
     1. Save previous `dbt/target/` artifacts before compilation.
     2. `dbt deps`, `dbt source freshness`, `dbt compile`.
     3. Timestamped SQL backup (`backup_<target>_<timestamp>`): 6 Bronze view DDLs + 6 Silver/Gold tables + Clustered Columnstore Index metadata + nonclustered index DDLs into `backups/<env>_<timestamp>/db_manifest.json`.
     4. `dbt run` and `dbt test`.
     5. **19 post-deployment smoke checks** (12 objects, 4 row-count checks, 3 primary-key `NULL` checks) **inside the rollback gate**.
     6. `dbt docs generate` and `SUCCESS` history recording.
   * Uploads `dbt/target/` and `logs/` (14-day retention), publishes a Step Summary, and notifies Slack if `SLACK_WEBHOOK_URL` is configured.

### Local / Manual Execution
```bash
# Deploy
DBT_SQL_SERVER=localhost python scripts/deploy.py deploy --env development --target dev

# Standalone smoke tests (19 checks)
DBT_SQL_SERVER=localhost python scripts/deploy.py smoke-test --target dev
```

## 3. Rollback Procedure

* **Pre-backup or empty-state failure** (`deps`, `freshness`, `compile`, or first-ever deploy with zero pre-existing DB objects): records `FAILED` in history and does not run a bogus restore.
* **Post-backup failure** (`run`, `test`, `smoke-test`, or `docs generate` when prior objects existed): rewrites/restores Bronze view DDLs (handling SQL Server's stale `__dbt_tmp` header left by `sp_rename`), swaps Silver/Gold tables transactionally via staging table + `sp_rename`, recreates Clustered Columnstore Indexes and nonclustered B-tree indexes, restores pre-compile `dbt/target/` **after** the SQL commit succeeds, and records `ROLLED_BACK`.

To perform a manual rollback to a prior timestamped backup:
```bash
python scripts/deploy.py rollback --target dev --backup-dir backups/development_20261219_020828
```
Or revert the offending commit in Git:
```bash
git revert <bad-commit-sha>
git push origin main
```

## 4. Monitoring, History & Verification

* **Deployment History & Success Rate:** Recorded in target-scoped SQL Server tables (`<base_schema>.dataops_deployment_history`, e.g., `dbo`, `test_dbo`, `prod_dbo`) and `logs/deployment_history.csv`.
* **GitHub Actions:** Check the **Actions** tab and README badges for workflow status and downloadable artifacts.
* **Airflow UI (`http://localhost:8080`):** Monitor `dbt_transform` DAG runs and task logs. Set `AIRFLOW_ALERT_WEBHOOK_URL` in `.env` for task failure/success alerts.
* **Least-Privilege SQL Roles:** Grant transformation logins `db_datareader`, `db_datawriter`, and `db_ddladmin` instead of `db_owner` (see [README.md](../README.md)).
