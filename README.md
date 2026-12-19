# AdventureWorks DataOps Pipeline

[![DBT CI Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml)
[![Deploy Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml)

> **Note:** `Deploy Pipeline` on `main` intentionally fails closed when `PROD_SQL_SERVER` is unset; `develop` runs green against an isolated `ci-sandbox` SQL Server container.

Containerized DataOps pipeline extracting **AdventureWorks2014** from **SQL Server 2019**, transforming it across **1:1 Bronze -> Silver -> Gold** layers with **DBT**, orchestrating quality-gated runs in **Apache Airflow**, and automating testing, timestamped backup/rollback, and deployment via **GitHub Actions** and a unified Python CLI (`scripts/deploy.py`).

![System Architecture](docs/architecture_diagram.png)

## Quick Start

**Prerequisites:** Docker & Docker Compose v2 (>= 3 GB RAM for SQL Server), Git.

```bash
# 1. Optional: copy .env.example to .env and configure overrides (e.g., AIRFLOW_ALERT_WEBHOOK_URL)
cp .env.example .env

# 2. Start services
docker compose up -d --build

# 3. Restore AdventureWorks2014 & create DBT user (least-privilege example)
docker compose exec sqlserver /tmp/restore_db.sh
docker compose exec sqlserver /opt/mssql-tools/bin/sqlcmd -S localhost -U sa -P "YourStrong@Passw0rd" -Q "CREATE LOGIN imrandbtnew WITH PASSWORD = 'Imran@12345'; USE AdventureWorks2014; CREATE USER imrandbtnew FOR LOGIN imrandbtnew; ALTER ROLE db_datareader ADD MEMBER imrandbtnew; ALTER ROLE db_datawriter ADD MEMBER imrandbtnew; ALTER ROLE db_ddladmin ADD MEMBER imrandbtnew;"

# 4. Run DBT pipeline & serve interactive lineage docs (:8081)
docker compose exec dbt dbt deps --profiles-dir .
docker compose exec dbt dbt source freshness --profiles-dir .
docker compose exec dbt dbt run --profiles-dir .
docker compose exec dbt dbt test --profiles-dir .
docker compose exec dbt dbt docs generate --profiles-dir .
docker compose exec -d dbt dbt docs serve --profiles-dir . --port 8081 --host 0.0.0.0
```

* **Airflow UI:** `http://localhost:8080` (`admin` / `admin`) — unpause and trigger **`dbt_transform`**. Airflow builds in `/tmp/dbt_target` and publishes the served docs artifacts (`manifest.json`, `catalog.json`, `index.html`, `run_results.json`) to `dbt/target/` for `:8081`.
* **DBT Lineage UI:** `http://localhost:8081`

## Documentation

* [Architecture & Data Lineage](docs/ARCHITECTURE.md)
* [Testing & Freshness Strategy](docs/TESTING_STRATEGY.md)
* [Query Performance Benchmarks](docs/PERFORMANCE_BENCHMARKS.md)
* [Deployment Runbook](docs/DEPLOYMENT_RUNBOOK.md)
* [Troubleshooting Guide](TROUBLESHOOTING.md)

## Team

| Student ID | Member | Role |
| :--- | :--- | :--- |
| `23127014` | Nguyễn Tường Huy | Orchestration, CI/CD & Optimization |
| `23127021` | Bùi Thế Anh | Data Models, Testing & Docs |

*AI disclosure: AI coding assistants used for implementation, analysis, and testing; all changes reviewed and verified live.*
