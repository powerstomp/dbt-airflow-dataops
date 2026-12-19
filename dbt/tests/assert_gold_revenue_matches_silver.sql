-- Business validation: total revenue in all 3 Gold marts must reconcile with Silver sales orders.
with silver_total as (
    select coalesce(sum(line_total), 0) as revenue
    from {{ ref('slvr_sales_orders') }}
),

gold_totals as (
    select
        'gld_sales_summary' as mart_name,
        coalesce(sum(total_revenue), 0) as revenue
    from {{ ref('gld_sales_summary') }}

    union all

    select
        'gld_customer_metrics' as mart_name,
        coalesce(sum(total_revenue), 0) as revenue
    from {{ ref('gld_customer_metrics') }}

    union all

    select
        'gld_product_performance' as mart_name,
        coalesce(sum(total_revenue), 0) as revenue
    from {{ ref('gld_product_performance') }}
)

select
    g.mart_name,
    s.revenue as silver_revenue,
    g.revenue as gold_revenue,
    abs(s.revenue - g.revenue) as discrepancy
from silver_total as s
cross join gold_totals as g
where abs(s.revenue - g.revenue) > 0.01
