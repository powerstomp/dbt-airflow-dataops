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

```mermaid
flowchart LR
    S1["Sales.Customer"] --> BC["brnz_customers (view)"]
    S2["Person.Person"] --> BC
    S3["Production.Product"] --> BP["brnz_products (view)"]
    S4["Production.ProductSubcategory"] --> BP
    S5["Sales.SalesOrderHeader"] --> BSO["brnz_sales_orders (view)"]
    S6["Sales.SalesOrderDetail"] --> BSO

    BC --> SC["slvr_customers (table)"]
    BP --> SP["slvr_products (table)"]
    BSO --> SSO["slvr_sales_orders (table)"]
    BP --> SSO
    BC --> SSO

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
    RG --> TA["dbt_test_all"]
    TA --> DG["dbt_docs_generate"]
```

Quality gates between layers ensure that downstream Silver or Gold tables are never refreshed if upstream tests fail.
