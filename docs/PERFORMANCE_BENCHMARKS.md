# Query Performance Optimization & Benchmarks

## Overview

In `dbt-sqlserver`, table models are materialized with a default **Clustered Columnstore Index (CCI)** (`*_dbt_tmp_cci`), which accelerates full-table analytical scans. However, point lookups, dimension joins, and narrow date-range filters still perform full columnstore segment scans when no B-tree index exists.

To optimize both **analytical aggregations** and **BI/API point lookups**, covering `NONCLUSTERED` B-tree indexes were added via idempotent `post_hook` statements on Silver and Gold tables, alongside `COALESCE(..., 0)` normalization on Gold customer/product aggregates.

---

## Indexes Added

| Layer | Model | Index Name | Key Columns | Included Columns |
| :--- | :--- | :--- | :--- | :--- |
| **Silver** | `slvr_sales_orders` | `idx_slvr_sales_orders_customer` | `customer_id` | `sales_order_id, order_date, line_total, order_qty, has_discount` |
| **Silver** | `slvr_sales_orders` | `idx_slvr_sales_orders_product` | `product_id` | `sales_order_id, order_qty, line_total, unit_price` |
| **Gold** | `gld_customer_metrics` | `idx_gld_customer_metrics_customer` *(UNIQUE)* | `customer_id` | `full_name, territory_id, total_orders, total_revenue` |
| **Gold** | `gld_customer_metrics` | `idx_gld_customer_metrics_territory` | `territory_id` | `customer_id, total_orders, total_revenue` |
| **Gold** | `gld_product_performance` | `idx_gld_product_performance_product` *(UNIQUE)* | `product_id` | `product_name, subcategory_name, total_orders, total_revenue, total_profit` |
| **Gold** | `gld_product_performance` | `idx_gld_product_performance_subcat` | `subcategory_name` | `product_id, total_revenue, total_profit` |
| **Gold** | `gld_sales_summary` | `idx_gld_sales_summary_date` *(UNIQUE)* | `order_date` | `total_orders, unique_customers, total_items_sold, total_revenue` |

---

## Measured Before vs. After Results (SQL Server 2019, AdventureWorks2014)

Measured using `SET STATISTICS IO ON; SET STATISTICS TIME ON;` on the live containerized `AdventureWorks2014` database (`121,317` order detail rows, `19,820` customers, `504` products, `1,124` daily summary rows).

| Query | Workload | Before (Ad-hoc Bronze View / CCI Segment Scan) | After (Gold + Covering Nonclustered Index) | Improvement |
| :--- | :--- | :--- | :--- | :--- |
| **Q1** | Customer point lookup (`customer_id = 29825`) on `gld_customer_metrics` | `18` LOB logical reads (`Scan count 1`, segment scan) | `2` logical reads (`Scan count 0`, index seek) | **88.9% fewer reads** |
| **Q2** | Territory revenue filter (`territory_id = 4`) on `gld_customer_metrics` | `12` LOB logical reads, `4 ms` CPU (`1 ms` elapsed) | `31` logical reads (B-tree seek, `0` LOB reads), `0 ms` CPU | **Eliminated segment scan (`0 ms` CPU)** |
| **Q3** | Product point lookup (`product_id = 782`) on `gld_product_performance` | `4` LOB logical reads (`Scan count 1`, segment scan) | `2` logical reads (`Scan count 0`, index seek) | **50.0% fewer reads** |
| **Q4** | 6-month daily revenue (`2013-01-01`..`2013-06-30`) vs. ad-hoc `brnz_sales_orders` | `1,187` logical reads (`689` header + `498` detail), `28 ms` CPU / `76 ms` elapsed | `3` logical reads on `gld_sales_summary`, `0 ms` CPU / `0 ms` elapsed | **99.7% fewer reads** |
| **Q5** | Customer order history (`customer_id = 29825`) on `slvr_sales_orders` (`121,317` rows) | `43` LOB logical reads, `2 ms` elapsed (segment scan) | `7` logical reads, `0 ms` elapsed (index seek) | **83.7% fewer reads** |

## Verification

* `dbt run --select silver gold --profiles-dir .`: `PASS=6 WARN=0 ERROR=0` (`14.56s`)
* `dbt test --profiles-dir .`: `PASS=108 WARN=0 ERROR=0` (`21.78s`)
