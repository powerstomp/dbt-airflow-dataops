# Deployment Runbook

## 1. Environments & Targets

Defined in [dbt/profiles.yml](../dbt/profiles.yml):

| Branch / Trigger | Environment | DBT Target | Target Base Schema |
| :--- | :--- | :--- | :--- |
| `develop` push/merge | `development` | `dev` | `dbo` (`dbo_bronze`, `dbo_silver`, `dbo_gold`) |
| `workflow_dispatch` (`test`) | `testing` | `test` | `test_dbo` |
| `main` push/merge | `production` | `prod` | `prod_dbo` |

## 2. Deployment Procedure

### Automated (GitHub Actions)
1. Open a Pull Request into `develop` or `main`.
2. Verify all jobs in **DBT CI Pipeline** (`.github/workflows/ci.yml`) pass:
   * `pr-validation`
   * `lint-python` (`flake8`, `black`)
   * `lint-sql` (`sqlfluff`)
   * `dbt-compile-and-test`
3. Merge the PR. **Deploy Pipeline** (`.github/workflows/deploy.yml`) runs automatically:
   * Runs `dbt deps` and `dbt compile` for the target environment.
   * When remote SQL Server secrets (`DBT_SQL_SERVER` / `PROD_SQL_SERVER`) are configured, executes `scripts/deploy.sh` and `scripts/smoke_tests.py`.
   * Without remote SQL Server secrets, validates compilation and generates offline docs (`dbt docs generate --empty-catalog`).
   * Uploads deployment logs and `dbt/target/` artifacts (retained 14 days) and posts a run summary.

### Local / Manual Execution
```bash
chmod +x scripts/deploy.sh scripts/rollback.sh scripts/smoke_tests.py
DBT_SQL_SERVER=localhost ./scripts/deploy.sh development dev
python scripts/smoke_tests.py --server localhost --schema dbo
```

## 3. Rollback Procedure

`scripts/deploy.sh` automatically backs up `dbt/target/` into `backups/<env>_<timestamp>/` before running models and restores `dbt/target/` on failure.

To perform a manual rollback to a previous backup:
```bash
./scripts/rollback.sh dev backups/development_20261129_140000
```
Or revert the offending commit on Git:
```bash
git revert <bad-commit-sha>
git push origin main
```

## 4. Monitoring & Verification

* **GitHub Actions:** Check the **Actions** tab and README badges for workflow pass/fail history and downloadable deployment logs.
* **Airflow UI (`http://localhost:8080`):** Monitor DAG run duration, Grid/Graph views, and task logs for `dbt_transform`. Set `AIRFLOW_ALERT_WEBHOOK_URL` in container environment variables to forward task failure/success alerts to Slack or Teams.
* **Smoke Tests:** Run `python scripts/smoke_tests.py` after any manual deployment to confirm table existence, non-empty Gold marts, and zero NULL primary keys.
