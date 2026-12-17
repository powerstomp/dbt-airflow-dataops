# AdventureWorks DataOps Pipeline

[![DBT CI Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/ci.yml)
[![Deploy Pipeline](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml/badge.svg)](https://github.com/powerstomp/dbt-airflow-dataops/actions/workflows/deploy.yml)

Containerized DataOps pipeline extracting **AdventureWorks2014** from **SQL Server 2019**, transforming it across **Bronze -> Silver -> Gold** layers with **DBT**, orchestrating quality-gated runs in **Apache Airflow**, and automating testing, backup/rollback, and deployment via **GitHub Actions**.

![System Architecture](docs/architecture_diagram.png)

## Quick Start

**Prerequisites:** Docker & Docker Compose v2 (>= 3 GB RAM for SQL Server), Git.

```bash
# 1. Start services
docker compose up -d --build

# 2. Restore AdventureWorks2014 & create DBT user
docker compose exec sqlserver /tmp/restore_db.sh
docker compose exec sqlserver /opt/mssql-tools/bin/sqlcmd -S localhost -U sa -P "YourStrong@Passw0rd" -Q "CREATE LOGIN imrandbtnew WITH PASSWORD = 'Imran@12345'; USE AdventureWorks2014; CREATE USER imrandbtnew FOR LOGIN imrandbtnew; ALTER ROLE db_owner ADD MEMBER imrandbtnew;"

# 3. Run DBT pipeline & serve interactive lineage docs (:8081)
docker compose exec dbt dbt deps --profiles-dir .
docker compose exec dbt dbt source freshness --profiles-dir .
docker compose exec dbt dbt run --profiles-dir .
docker compose exec dbt dbt test --profiles-dir .
docker compose exec dbt dbt docs generate --profiles-dir .
docker compose exec -d dbt dbt docs serve --profiles-dir . --port 8081 --host 0.0.0.0
```

* **Airflow UI:** `http://localhost:8080` (`admin` / `admin`) — unpause and trigger **`dbt_transform`**. Set `AIRFLOW_ALERT_WEBHOOK_URL` in `.env` for failure/completion alerts.
* **DBT Lineage UI:** `http://localhost:8081`

## Documentation

* [Architecture & Data Lineage](docs/ARCHITECTURE.md)
* [Testing & Freshness Strategy](docs/TESTING_STRATEGY.md)
* [Query Performance Benchmarks](docs/PERFORMANCE_BENCHMARKS.md)
* [Deployment Runbook](docs/DEPLOYMENT_RUNBOOK.md)
