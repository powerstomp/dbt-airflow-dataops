# AdventureWorks DataOps Pipeline (SQL Server + DBT + Airflow + GitHub Actions)

[![DBT CI Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml)
[![Deploy Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml)

End-to-end containerized DataOps pipeline that extracts **AdventureWorks2014** data from **Microsoft SQL Server**, transforms it through a Medallion architecture (**Bronze -> Silver -> Gold**) using **DBT**, orchestrates quality-gated execution with **Apache Airflow**, and automates testing and deployment with **GitHub Actions**.

---

## Architecture Overview

```mermaid
flowchart LR
    SQL[(SQL Server 2019<br/>AdventureWorks2014)] -->|"Sources + Freshness"| BRNZ["Bronze Layer (Views)<br/>brnz_customers, brnz_products, brnz_sales_orders"]
    BRNZ -->|"Quality Gate Tests"| SLVR["Silver Layer (Tables)<br/>slvr_customers, slvr_products, slvr_sales_orders"]
    SLVR -->|"Quality Gate Tests"| GLD["Gold Layer (Tables)<br/>gld_customer_metrics, gld_product_performance, gld_sales_summary"]
    AF["Apache Airflow<br/>(Webserver + Scheduler)"] -->|"Orchestrates @daily"| BRNZ
    PG[(PostgreSQL 13<br/>Airflow Metadata)] <--> AF
    GH["GitHub Actions<br/>CI / CD"] -->|"Lint, Compile, Deploy, Smoke Tests"| SQL
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed component and data lineage diagrams.

---

## Quick Start (Windows PowerShell or Linux Bash)

### Prerequisites
* Docker & Docker Compose v2
* Git
* VS Code with `ms-mssql.mssql` extension (optional, for querying Gold tables)

### 1. Start the Containers
```bash
# Start full stack (SQL Server, Postgres, Airflow Webserver/Scheduler, DBT)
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

### 3. Verify & Run DBT Pipeline
```bash
docker compose exec dbt dbt deps --profiles-dir .
docker compose exec dbt dbt debug --profiles-dir .
docker compose exec dbt dbt source freshness --profiles-dir .
docker compose exec dbt dbt run --profiles-dir .
docker compose exec dbt dbt test --profiles-dir .
```

### 4. Access Airflow UI
* URL: `http://localhost:8080`
* Login: `admin` / `admin`
* Unpause and trigger the **`dbt_transform`** DAG to run the full quality-gated pipeline (`dbt_deps -> dbt_source_freshness -> bronze -> silver -> gold -> dbt_test_all -> dbt_docs_generate`).

---

## Medallion Layers & Testing

| Layer | Materialization | Models | Tests Applied |
| :--- | :--- | :--- | :--- |
| **Bronze** | `view` | `brnz_customers`, `brnz_products`, `brnz_sales_orders` | `unique`, `not_null`, `relationships`, `unique_combination_of_columns`, source `freshness` |
| **Silver** | `table` | `slvr_customers`, `slvr_products`, `slvr_sales_orders` | `unique`, `not_null`, `relationships`, `accepted_values`, `positive_value`, `non_negative_value`, `date_in_range`, `valid_date_sequence` |
| **Gold** | `table` | `gld_customer_metrics`, `gld_product_performance`, `gld_sales_summary` | `unique`, `not_null`, `relationships`, `positive_value`, `non_negative_value`, singular business-rule reconciliation tests |

Custom generic tests live in `dbt/tests/generic/` and singular business validation tests live in `dbt/tests/`.

---

## CI/CD & Deployment Process

* **CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)):** Runs on pushes (`main`, `develop`, `feature/**`) and pull requests (`main`, `develop`).
  * PR validation (Conventional Commits title check, merge conflict check, large file check)
  * Python linting (`flake8`, `black --check`, `py_compile`)
  * SQL linting (`sqlfluff` with `tsql` dialect + `dbt` templater)
  * DBT `deps`, `compile`, optional `test` (when `DBT_SQL_SERVER` secret is set), and `docs generate --empty-catalog`
* **CD ([.github/workflows/deploy.yml](.github/workflows/deploy.yml)):** Triggers on push to `develop` (`dev` target) or `main` (`prod` target), or manual `workflow_dispatch`.
  * Runs pre-deployment `dbt compile`, executes [scripts/deploy.sh](scripts/deploy.sh) (with automatic backup + failure rollback) and [scripts/smoke_tests.py](scripts/smoke_tests.py) when remote SQL Server secrets are set, uploads logs/artifacts, and publishes a step summary.

For operational details and rollback steps, see [docs/DEPLOYMENT_RUNBOOK.md](docs/DEPLOYMENT_RUNBOOK.md).

---

## Troubleshooting

* **SQL Server exits with `requires at least 2000 megabytes of memory`:** Ensure Docker/WSL2 has at least `memory=3GB` configured in `.wslconfig` (Windows) or host RAM >= 3 GB (Linux).
* **DBT connection refused:** Wait 15-30s after starting `sqlserver`, verify `restore_db.sh` and the `imrandbtnew` login creation completed, and run `docker compose exec dbt dbt debug --profiles-dir .`.
* **Airflow DAG stuck or slow on low-RAM machines:** `docker-compose.yml` is tuned with `AIRFLOW__WEBSERVER__WORKERS=1`, `AIRFLOW__CORE__PARALLELISM=2`, and `MSSQL_MEMORY_LIMIT_MB=2048`. Check `docker compose logs -f airflow-scheduler`.
