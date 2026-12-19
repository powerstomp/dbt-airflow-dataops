# Automated Testing & Data Freshness Strategy

## 1. Testing Pyramid

| Test Layer | Location | Purpose | Execution |
| :--- | :--- | :--- | :--- |
| **Python Unit & DAG Tests** | [tests/](../tests) | Verifies `scripts/deploy.py` rollback gating, identifier validation, view DDL rewriting, and Airflow DAG structure | `pytest -v tests/` in CI (`lint-python`) |
| **Source Freshness** | [src_adventureworks.yml](../dbt/models/bronze/src_adventureworks.yml) | Monitors OLTP source table `ModifiedDate` latency | `dbt source freshness` / Airflow `dbt_source_freshness` |
| **Schema Tests** | `dbt/models/{bronze,silver,gold}/schema.yml` | Enforces `unique`, `not_null`, `relationships`, `accepted_values`, and composite keys (`dbt_utils.unique_combination_of_columns`) | Layer-gated in Airflow (`dbt_test_bronze`, `dbt_test_silver`, `dbt_test_gold`) |
| **Custom Generic Tests** | [dbt/tests/generic/](../dbt/tests/generic) | Reusable domain invariants across models | Included in `dbt test` |
| **Singular Business Tests** | [dbt/tests/](../dbt/tests) | End-to-end cross-layer financial reconciliation and pricing/discount invariants | Included in `dbt test` (`dbt_test_gold` via `test_type:singular`) |
| **Post-Deploy Smoke Tests** | [scripts/deploy.py](../scripts/deploy.py) | Verifies all 12 objects (with view/table type checks), row counts, and zero `NULL` primary keys **before** marking a deploy `SUCCESS` | Executed inside `deploy.py deploy` rollback gate |

---

## 2. Custom Generic Tests (`dbt/tests/generic/`)

1. **`positive_value`** (`test_positive_value.sql`): Asserts column values are strictly `> 0` (e.g., `slvr_sales_orders.order_qty`, `gld_sales_summary.total_orders`, `unique_customers`, `total_items_sold`).
2. **`non_negative_value`** (`test_non_negative_value.sql`): Asserts column values are `>= 0` (e.g., prices, discount rates, revenues, costs, weights, order counts).
3. **`date_in_range`** (`test_date_in_range.sql`): Asserts dates fall within `[min_date, max_date]` (`2010-01-01` to `2030-01-01` on `order_date`).
4. **`valid_date_sequence`** (`test_valid_date_sequence.sql`): Asserts chronological consistency (`due_date >= order_date`, `ship_date >= order_date`, `last_order_date >= first_order_date`).

## 3. Singular Business Validation Tests (`dbt/tests/`)

1. **`assert_gold_revenue_matches_silver.sql`**: Reconciles total revenue across **all three** Gold marts (`gld_sales_summary`, `gld_customer_metrics`, `gld_product_performance`) against `slvr_sales_orders` (`abs(silver_revenue - gold_revenue) <= 0.01`).
2. **`assert_silver_sales_effective_price_valid.sql`**: Verifies `effective_unit_price` is non-null, `>= 0`, and `line_total <= gross_amount + 0.01` for every order line.
3. **`assert_silver_discount_rate_valid.sql`**: Verifies `unit_price_discount` (stored as a decimal fraction in AdventureWorks) is non-null and within `[0.0, 1.0]`.
4. **`assert_gold_sales_channel_totals_match.sql`**: Verifies daily `online_orders + offline_orders = total_orders` in `gld_sales_summary`.

## 4. Python & DAG Integrity Tests (`tests/`)

* **`tests/test_deploy.py`** (16 tests): Covers SQL identifier allowlisting, target schema isolation, per-target database resolution, fail-fast `prod` password enforcement, rollback on smoke-test failure, skipping rollback when zero pre-existing objects exist, `SUCCESS` ordering after smoke checks, expected 12-object Medallion list, `__dbt_tmp` view DDL rewriting, and `dbt/target/` restore ordering after DB commit.
* **`tests/test_dag_integrity.py`** (2 tests): Stubs Airflow operators so CI validates `dbt_dag.py` syntax, linear dependency order, `retries`, `on_failure_callback`, deduplicated Gold test selector, and shared `/opt/airflow/dbt/target` docs path without needing a full Airflow install in the lint job.

---

## 5. Source Freshness & Expected Data Latency

All 6 source tables across 3 schemas (`adventureworks`, `adventureworks_production`, `adventureworks_person`) configure freshness checks on `ModifiedDate`:

* **`warn_after`: `24 hours`** — Surfaces stale-data warnings because `AdventureWorks2014` is a static sample snapshot from 2014 (all 6 tables emit expected `WARN` status during automated runs).
* **`error_after`: `8000 days`** — Prevents blocking automated runs on static 2014 sample data while keeping the freshness configuration active; in a live OLTP deployment this threshold would be tightened to match the daily batch SLA (e.g., `error_after: 48 hours`).
