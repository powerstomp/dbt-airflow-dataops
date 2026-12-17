# AdventureWorks DataOps Pipeline

[![DBT CI Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml)
[![Deploy Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml)

Containerized DataOps pipeline extracting **AdventureWorks2014** from **SQL Server 2019**, transforming it across **Bronze -> Silver -> Gold** layers with **DBT**, orchestrating quality-gated execution with **Apache Airflow**, and automating testing, SQL backup/rollback, and deployment via **GitHub Actions**.

## Architecture

![Architecture Diagram](docs/architecture_diagram.svg)

* [Architecture & Data Lineage](docs/ARCHITECTURE.md)
* [Testing & Freshness Strategy](docs/TESTING_STRATEGY.md)
* [Query Performance Benchmarks](docs/PERFORMANCE_BENCHMARKS.md)
* [Deployment Runbook](docs/DEPLOYMENT_RUNBOOK.md)

## Quick Start

**Prerequisites:** Docker & Docker Compose v2 (>= 3 GB RAM for SQL Server), Git.

### 1. Start Services
```bash
docker compose up -d --build
```

### 2. Restore AdventureWorks2014 & Create DBT User
```bash
docker compose exec sqlserver /tmp/restore_db.sh
docker compose exec sqlserver /opt/mssql-tools/bin/sqlcmd -S localhost -U sa -P "YourStrong@Passw0rd" -Q "CREATE LOGIN imrandbtnew WITH PASSWORD = 'Imran@12345'; USE AdventureWorks2014; CREATE USER imrandbtnew FOR LOGIN imrandbtnew; ALTER ROLE db_owner ADD MEMBER imrandbtnew;"
```

### 3. Run DBT & Interactive Lineage Docs
```bash
docker compose exec dbt dbt deps --profiles-dir .
docker compose exec dbt dbt source freshness --profiles-dir .
docker compose exec dbt dbt run --profiles-dir .
docker compose exec dbt dbt test --profiles-dir .
docker compose exec dbt dbt docs generate --profiles-dir .
docker compose exec -d dbt dbt docs serve --profiles-dir . --port 8081 --host 0.0.0.0
```
Interactive DBT lineage and docs are then available at `http://localhost:8081`.

### 4. Run via Airflow
Open `http://localhost:8080` (`admin` / `admin`), unpause, and trigger **`dbt_transform`**:

```text
dbt_deps -> dbt_source_freshness -> dbt_run_bronze -> dbt_test_bronze
         -> dbt_run_silver -> dbt_test_silver -> dbt_run_gold
         -> dbt_test_all -> dbt_docs_generate
```

Set `AIRFLOW_ALERT_WEBHOOK_URL` in `.env` to forward failure and completion notifications to Slack or Discord.

## Data Models & Tests

| Layer | Materialization | Models | Key Tests |
| :--- | :--- | :--- | :--- |
| **Bronze** | `view` | `brnz_customers`, `brnz_products`, `brnz_sales_orders` | `unique`, `not_null`, `relationships`, composite PK, source `freshness` |
| **Silver** | `table` + indexes | `slvr_customers`, `slvr_products`, `slvr_sales_orders` | `unique`, `not_null`, `relationships`, `accepted_values`, `positive_value`, `non_negative_value`, `date_in_range`, `valid_date_sequence` |
| **Gold** | `table` + indexes | `gld_customer_metrics`, `gld_product_performance`, `gld_sales_summary` | `unique`, `not_null`, `relationships`, `positive_value`, `non_negative_value`, singular reconciliation tests |

## Environments & CI/CD

| Trigger / Branch | Environment | DBT Target | SQL Server Schemas |
| :--- | :--- | :--- | :--- |
| `develop` | `development` | `dev` | `bronze`, `silver`, `gold` |
| `workflow_dispatch` (`test`) | `testing` | `test` | `test_dbo_bronze`, `test_dbo_silver`, `test_dbo_gold` |
| `main` | `production` | `prod` | `prod_dbo_bronze`, `prod_dbo_silver`, `prod_dbo_gold` |

* **CI ([ci.yml](.github/workflows/ci.yml)):** PR validation (Conventional Commits, conflict markers, file size <= 5 MB), Python linting (`py_compile`, `flake8`, `black --check`), SQL linting (`sqlfluff`), and live DBT execution (`deps`, `parse`, `source freshness`, `compile`, `run`, `test`, `docs generate`) against a containerized SQL Server 2019 instance or remote secrets.
* **CD ([deploy.yml](.github/workflows/deploy.yml)):** Runs [deploy.sh](scripts/deploy.sh) (backups `dbt/target/` and Silver/Gold SQL tables via [db_state.py](scripts/db_state.py), executes models/tests/docs, records history in `dbo.dataops_deployment_history`, rolls back automatically on failure) followed by 16 checks in [smoke_tests.py](scripts/smoke_tests.py).

## Troubleshooting

* **SQL Server fails on memory (< 2000 MB):** Increase Docker/WSL2 RAM to >= 3 GB (`memory=3GB` in `.wslconfig`).
* **DBT connection refused:** Wait 15–30s after starting `sqlserver` and confirm `restore_db.sh` and login creation succeeded (`docker compose exec dbt dbt debug --profiles-dir .`).
* **Airflow slow on low-RAM hosts:** Check `docker compose logs -f airflow-scheduler`; `docker-compose.yml` pins `AIRFLOW__WEBSERVER__WORKERS=1`, `AIRFLOW__CORE__PARALLELISM=2`, and `MSSQL_MEMORY_LIMIT_MB=2048`.
