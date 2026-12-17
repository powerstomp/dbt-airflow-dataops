# Automated Testing & Data Freshness Strategy

## 1. Testing Pyramid

| Test Layer | Location | Purpose | Execution |
| :--- | :--- | :--- | :--- |
| **Source Freshness** | [src_adventureworks.yml](../dbt/models/bronze/src_adventureworks.yml) | Monitors OLTP source table `ModifiedDate` latency | `dbt source freshness` / Airflow `dbt_source_freshness` |
| **Schema Tests** | `dbt/models/{bronze,silver,gold}/schema.yml` | Enforces `unique`, `not_null`, `relationships`, `accepted_values`, and composite keys (`dbt_utils.unique_combination_of_columns`) | Layer-gated in Airflow (`dbt_test_bronze`, `dbt_test_silver`, `dbt_test_all`) |
| **Custom Generic Tests** | [dbt/tests/generic/](../dbt/tests/generic) | Reusable domain invariants across models | Included in `dbt test` |
| **Singular Business Tests** | [dbt/tests/](../dbt/tests) | End-to-end cross-layer financial and pricing reconciliation | Included in `dbt test` (`dbt_test_all`) |
| **Post-Deploy Smoke Tests** | [smoke_tests.py](../scripts/smoke_tests.py) | Verifies object existence, non-empty tables, and zero `NULL` primary keys in target schemas | Executed after `scripts/deploy.sh` in CD |

---

## 2. Custom Generic Tests (`dbt/tests/generic/`)

1. **`positive_value`** (`test_positive_value.sql`): Asserts column values are strictly `> 0` (e.g., `slvr_sales_orders.order_qty`, `gld_sales_summary.total_orders`, `unique_customers`, `total_items_sold`).
2. **`non_negative_value`** (`test_non_negative_value.sql`): Asserts column values are `>= 0` (e.g., prices, discounts, revenues, costs, weights, order counts).
3. **`date_in_range`** (`test_date_in_range.sql`): Asserts dates fall within `[min_date, max_date]` (`2010-01-01` to `2030-01-01` on `order_date`).
4. **`valid_date_sequence`** (`test_valid_date_sequence.sql`): Asserts chronological consistency (`due_date >= order_date`, `ship_date >= order_date`, `last_order_date >= first_order_date`).

## 3. Singular Business Validation Tests (`dbt/tests/`)

1. **`assert_gold_revenue_matches_silver.sql`**: Reconciles total revenue across `gld_sales_summary` against `slvr_sales_orders` (`abs(silver_revenue - gold_revenue) <= 0.01`).
2. **`assert_silver_sales_effective_price_valid.sql`**: Verifies `effective_unit_price >= 0` and `line_total <= gross_amount + 0.01` for every order line.

---

## 4. Source Freshness & Expected Data Latency

All 6 source tables across 3 schemas (`adventureworks`, `adventureworks_production`, `adventureworks_person`) configure freshness checks on `ModifiedDate`:

* **`warn_after`: `24 hours`** — Surfaces stale-data warnings when source tables have not received updates in the past 24 hours.
* **`error_after`: `8000 days`** — Prevents pipeline blocking on the static `AdventureWorks2014` sample snapshot (~2014 timestamps) while preserving automated failure alerting if corrupted/invalid dates appear beyond threshold.
* **Expected Production Latency SLA:** In an active OLTP environment, daily batch ingestion expects `ModifiedDate` lag `< 24 hours` before the `@daily` Airflow DAG run; `WARN` status triggers review while allowing idempotent downstream rebuilds unless `error_after` is breached.
