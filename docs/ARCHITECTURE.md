# System Architecture & Data Lineage

![Architecture Diagram](architecture_diagram.png)

## 1. Container & Network Topology

All services run inside the isolated Docker bridge network `dbt_airflow_network`:

```mermaid
flowchart TB
    subgraph Host["Host Machine (Windows WSL2 / Linux)"]
        VS["VS Code mssql (:1433)"]
        BR["Browser Airflow UI (:8080)"]
    end

    subgraph Docker["dbt_airflow_network (Docker Compose)"]
        SQL["sqlserver<br/>SQL Server 2019 Express<br/>Port 1433 | AdventureWorks2014"]
        PG["postgres<br/>PostgreSQL 13<br/>Airflow Metadata"]
        AW["airflow-webserver<br/>Port 8080 | 1 Gunicorn Worker"]
        AS["airflow-scheduler<br/>LocalExecutor"]
        DBT["dbt<br/>dbt-core 1.8.7 + dbt-sqlserver"]
    end

    VS --> SQL
    BR --> AW
    AW --> PG
    AS --> PG
    AS -->|"Runs DBT CLI on /opt/airflow/dbt"| SQL
    DBT -->|"dbt run / test / docs"| SQL
```

## 2. Medallion Data Lineage

Bronze views are **1:1 typed projections** of each source table with zero joins; joins, cleaning, and enrichment happen in **Silver**; **Gold** builds aggregated, reconciled business marts.

```mermaid
flowchart LR
    S1["Sales.Customer"] --> BC["brnz_customers (view)"]
    S2["Person.Person"] --> BP2["brnz_persons (view)"]
    S3["Production.Product"] --> BP["brnz_products (view)"]
    S4["Production.ProductSubcategory"] --> BPS["brnz_product_subcategories (view)"]
    S5["Sales.SalesOrderHeader"] --> BSOH["brnz_sales_order_headers (view)"]
    S6["Sales.SalesOrderDetail"] --> BSOD["brnz_sales_order_details (view)"]

    BC --> SC["slvr_customers (table)"]
    BP2 --> SC
    BP --> SP["slvr_products (table)"]
    BPS --> SP

    BSOH --> SSO["slvr_sales_orders (table)"]
    BSOD --> SSO
    SC --> SSO
    SP --> SSO

    SC --> GCM["gld_customer_metrics (table)"]
    SSO --> GCM
    SP --> GPP["gld_product_performance (table)"]
    SSO --> GPP
    SSO --> GSS["gld_sales_summary (table)"]
```

## 3. Orchestration Flow (`dbt_transform` DAG)

```mermaid
flowchart LR
    D["dbt_deps"] --> F["dbt_source_freshness"]
    F --> RB["dbt_run_bronze"]
    RB --> TB["dbt_test_bronze"]
    TB --> RS["dbt_run_silver"]
    RS --> TS["dbt_test_silver"]
    TS --> RG["dbt_run_gold"]
    RG --> TG["dbt_test_gold"]
    TG --> DG["dbt_docs_generate"]
```

Quality gates between layers ensure downstream Silver or Gold tables are never refreshed if upstream tests fail. `dbt_test_gold` executes only Gold schema tests and singular cross-layer reconciliation tests (avoiding redundant re-runs of Bronze and Silver tests). `dbt_docs_generate` writes to the shared `/opt/airflow/dbt/target` mount so the lineage UI on `:8081` reflects the latest DAG run.
