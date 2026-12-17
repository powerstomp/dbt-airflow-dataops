# AdventureWorks DataOps Pipeline (SQL Server + DBT + Airflow + GitHub Actions)

[![DBT CI Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml)
[![Deploy Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml)

End-to-end containerized DataOps pipeline that extracts **AdventureWorks2014** data from **Microsoft SQL Server**, transforms it through a Medallion architecture (**Bronze -> Silver -> Gold**) using **DBT**, orchestrates quality-gated execution with **Apache Airflow**, and automates multi-environment CI/CD, SQL backup/rollback, and smoke testing with **GitHub Actions**.

---

## Architecture Overview

![Architecture Diagram](docs/architecture_diagram.svg)

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed component and data lineage diagrams, and [docs/PERFORMANCE_BENCHMARKS.md](docs/PERFORMANCE_BENCHMARKS.md) for measured Silver/Gold query indexing results.

---

## Quick Start (Windows PowerShell or Linux Bash)

### Prerequisites
* Docker & Docker Compose v2 (with >= 3 GB RAM allocated to WSL2/Docker for SQL Server)
* Git
* VS Code with `ms-mssql.mssql` extension (optional, for querying Gold tables)

*(For first-time machine setup details, see [0. NEW_COMPUTER_SETUP.md](0.%20NEW_COMPUTER_SETUP.md).)*

### 1. Start the Containers
```bash
docker compose up -d --build
```
*(Low-memory tip: while developing DBT models only, you can run `docker compose up -d sqlserver dbt`.)*

### 2. Restore AdventureWorks2014 & Create DBT User
```bash
# Restore AdventureWorks2014 inside SQL Server container
docker compose exec sqlserver /tmp/restore_db.sh

# Create DBT login with db_owner permissions
docker compose exec sqlserver /opt/mssql-tools/bin/sqlcmd -S localhost -U sa -P "YourStrong@Passw0rd" -Q "CREATE LOGIN imrandbtnew WITH PASSWORD = 'Imran@12345'; USE AdventureWorks2014; CREATE USER imrandbtnew FOR LOGIN imrandbtnew; ALTER ROLE db_owner ADD MEMBER imrandbtnew;"
```

### 3. Verify, Run & Explore Interactive Lineage
```bash
docker compose exec dbt dbt deps --profiles-dir .
docker compose exec dbt dbt debug --profiles-dir .
docker compose exec dbt dbt source freshness --profiles-dir .
docker compose exec dbt dbt run --profiles-dir .
docker compose exec dbt dbt test --profiles-dir .
docker compose exec dbt dbt docs generate --profiles-dir .
```
To launch the **interactive DBT Data Lineage & Documentation UI** on port `8081`:
```bash
docker compose exec -d dbt dbt docs serve --profiles-dir . --port 8081 --host 0.0.0.0
```
Then open `http://localhost:8081` in your browser.

### 4. Access Airflow UI
* URL: `http://localhost:8080` (`admin` / `admin`)
* Unpause and trigger the **`dbt_transform`** DAG to run the full quality-gated pipeline (`dbt_deps -> dbt_source_freshness -> bronze -> test -> silver -> test -> gold -> test_all -> dbt_docs_generate`).
* Set `AIRFLOW_ALERT_WEBHOOK_URL` in `.env` to send Slack/Discord/Teams failure and completion alerts.

---

## Medallion Layers, Testing & Freshness

| Layer | Materialization | Models | Tests Applied |
| :--- | :--- | :--- | :--- |
| **Bronze** | `view` | `brnz_customers`, `brnz_products`, `brnz_sales_orders` | `unique`, `not_null`, `relationships`, `unique_combination_of_columns`, source `freshness` |
| **Silver** | `table` (+ nonclustered indexes) | `slvr_customers`, `slvr_products`, `slvr_sales_orders` | `unique`, `not_null`, `relationships`, `accepted_values`, `positive_value`, `non_negative_value`, `date_in_range`, `valid_date_sequence` |
| **Gold** | `table` (+ nonclustered indexes) | `gld_customer_metrics`, `gld_product_performance`, `gld_sales_summary` | `unique`, `not_null`, `relationships`, `positive_value`, `non_negative_value`, singular business-rule reconciliation tests |

* Custom generic tests live in [dbt/tests/generic/](dbt/tests/generic) and singular business reconciliation tests live in [dbt/tests/](dbt/tests).
* Source freshness (`warn_after: 24h`, `error_after: 8000d`) and expected data latency SLAs are documented in [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md).

---

## Multi-Environment CI/CD & Deployment Process

| Branch / Trigger | Environment | DBT Target | SQL Server Schemas |
| :--- | :--- | :--- | :--- |
| `develop` push/merge | `development` | `dev` | `bronze`, `silver`, `gold` |
| `workflow_dispatch` (`test`) | `testing` | `test` | `test_dbo_bronze`, `test_dbo_silver`, `test_dbo_gold` |
| `main` push/merge | `production` | `prod` | `prod_dbo_bronze`, `prod_dbo_silver`, `prod_dbo_gold` |

* **CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)):** Runs on pushes (`main`, `develop`, `feature/**`, `feat/**`) and pull requests (`main`, `develop`):
  * PR validation (Conventional Commits title enforcement, merge conflict check, `<= 5MB` file check)
  * Python quality (`py_compile`, `flake8`, `black --check`)
  * SQL linting (`sqlfluff` with `tsql` dialect + `jinja` templater)
  * Live DBT validation (`dbt deps`, `parse`, `source freshness`, `compile`, `run`, `test`, and `docs generate` against remote SQL Server secrets or an ephemeral SQL Server 2019 AdventureWorks2014 container)
* **CD ([.github/workflows/deploy.yml](.github/workflows/deploy.yml)):** Triggers on push to `develop` (`dev`), `main` (`prod`), or manual `workflow_dispatch` (`dev`, `test`, `prod`):
  * Runs [scripts/deploy.sh](scripts/deploy.sh) (backups `dbt/target/` + SQL Server Silver/Gold tables via [scripts/db_state.py](scripts/db_state.py), executes models/tests/docs, records deployment history & success rate in `dbo.dataops_deployment_history` and `logs/deployment_history.csv`, and rolls back automatically on failure)
  * Runs 16 post-deploy checks via [scripts/smoke_tests.py](scripts/smoke_tests.py)
  * Uploads artifacts (`dbt/target/`, `logs/`), publishes a Step Summary, and posts optional Slack notifications

For operational details and rollback commands, see [docs/DEPLOYMENT_RUNBOOK.md](docs/DEPLOYMENT_RUNBOOK.md).

---

## Troubleshooting

* **SQL Server exits with `requires at least 2000 megabytes of memory`:** Ensure Docker/WSL2 has at least `memory=3GB` configured in `.wslconfig` (Windows) or host RAM >= 3 GB (Linux).
* **DBT connection refused:** Wait 15–30s after starting `sqlserver`, verify `restore_db.sh` and the `imrandbtnew` login creation completed, and run `docker compose exec dbt dbt debug --profiles-dir .`.
* **Airflow DAG slow on low-RAM machines:** `docker-compose.yml` is tuned with `AIRFLOW__WEBSERVER__WORKERS=1`, `AIRFLOW__CORE__PARALLELISM=2`, and `MSSQL_MEMORY_LIMIT_MB=2048`. Check `docker compose logs -f airflow-scheduler`.

---

## Team Contributions

| Team Member | Primary Responsibilities |
| :--- | :--- |
| **Member 1 (Update Name)** | DBT Bronze/Silver/Gold models, schema & custom data quality tests, query indexing & benchmarks |
| **Member 2 (Update Name)** | Docker infrastructure, SQL Server AdventureWorks setup, Apache Airflow `dbt_transform` DAG & alerting |
| **Member 3 (Update Name)** | GitHub Actions CI/CD workflows, multi-environment deployment/rollback scripts, smoke tests & documentation |
