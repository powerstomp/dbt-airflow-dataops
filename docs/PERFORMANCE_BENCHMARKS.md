# Query Performance Optimization & Benchmarks

## Overview

In `dbt-sqlserver`, table models are materialized with a default **Clustered Columnstore Index (CCI)** (`INDEX(1)`), which accelerates full-table analytical scans. However, point lookups and narrow range filters still perform columnstore segment scans when no B-tree index exists.

Covering `NONCLUSTERED` B-tree indexes were added via idempotent `post_hook` statements on Silver and Gold tables. Note that adding wide `INCLUDE` indexes on top of a CCI increases storage and write overhead, so each index is justified against **same-table** CCI scans below.

---

## Indexes Kept (6 Active)

| Layer | Model | Index Name | Key Columns | Included Columns |
| :--- | :--- | :--- | :--- | :--- |
| **Silver** | `slvr_sales_orders` | `idx_slvr_sales_orders_customer` | `customer_id` | `sales_order_id, order_date, line_total, order_qty, has_discount` |
| **Silver** | `slvr_sales_orders` | `idx_slvr_sales_orders_product` | `product_id` | `sales_order_id, order_qty, line_total, unit_price` |
| **Gold** | `gld_customer_metrics` | `idx_gld_customer_metrics_customer` *(UNIQUE)* | `customer_id` | `full_name, territory_id, total_orders, total_revenue` |
| **Gold** | `gld_product_performance` | `idx_gld_product_performance_product` *(UNIQUE)* | `product_id` | `product_name, subcategory_name, total_orders, total_revenue, total_profit` |
| **Gold** | `gld_product_performance` | `idx_gld_product_performance_subcat` | `subcategory_name` | `product_id, total_revenue, total_profit` |
| **Gold** | `gld_sales_summary` | `idx_gld_sales_summary_date` *(UNIQUE)* | `order_date` | `total_orders, unique_customers, total_items_sold, total_revenue` |

> **Evaluated & Dropped:** `idx_gld_customer_metrics_territory` on `gld_customer_metrics (territory_id)` was benchmarked (see **Q2** below) and removed because SQL Server's compressed CCI outperformed the uncompressed B-tree index on low-selectivity territory filters.

---

## Measured Same-Table Results (SQL Server 2019, AdventureWorks2014)

Measured apples-to-apples using `SET STATISTICS IO ON; SET STATISTICS TIME ON;` comparing the table's **Clustered Columnstore Index (`WITH (INDEX(1))`)** vs. the **covering nonclustered B-tree index** on live `AdventureWorks2014` (`121,317` order detail rows, `19,820` customers, `504` products, `1,124` daily summary rows).

| Query | Workload | CCI Segment Scan (`WITH (INDEX(1))`) | Covering Nonclustered Index | Result |
| :--- | :--- | :--- | :--- | :--- |
| **Q1** | Customer point lookup (`customer_id = 29825`) on `gld_customer_metrics` | `68` LOB logical reads, `4 ms` CPU / `4 ms` elapsed | `2` logical reads, `2 ms` CPU / `3 ms` elapsed | **97.1% fewer reads** |
| **Q2** | Territory filter (`territory_id = 4`, low selectivity) on `gld_customer_metrics` | `22` LOB logical reads, `3 ms` CPU / `3 ms` elapsed | `31` logical reads, `17 ms` CPU / `20 ms` elapsed | **Regressed (+40.9% reads) — dropped** |
| **Q3** | Product point lookup (`product_id = 782`) on `gld_product_performance` | `17` LOB logical reads, `0 ms` CPU / `1 ms` elapsed | `2` logical reads, `0 ms` CPU / `0 ms` elapsed | **88.2% fewer reads** |
| **Q4** | 6-month daily range (`2013-01-01`..`2013-06-30`) on `gld_sales_summary` | `10` LOB logical reads, `5 ms` CPU / `2 ms` elapsed | `3` logical reads, `0 ms` CPU / `1 ms` elapsed | **70.0% fewer reads** |
| **Q5** | Customer order history (`customer_id = 29825`) on `slvr_sales_orders` | `108` LOB logical reads, `16 ms` CPU / `17 ms` elapsed | `7` logical reads, `4 ms` CPU / `3 ms` elapsed | **93.5% fewer reads** |

> **Takeaway:** Covering B-tree indexes deliver **70%–97% fewer logical reads** on high-selectivity point lookups and narrow date ranges (Q1, Q3, Q4, Q5). On broader filters like Q2 (`territory_id = 4`), SQL Server's compressed columnstore segment scan reads fewer pages and uses less CPU—so nonclustered indexes should be used selectively, not blindly on low-cardinality columns.

## Verification

* `dbt run --profiles-dir . --target dev`: `PASS=12 WARN=0 ERROR=0` (`32.21s`)
* `dbt test --profiles-dir . --target dev`: `PASS=119 WARN=0 ERROR=0`
