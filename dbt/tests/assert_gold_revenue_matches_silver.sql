-- Business validation: total revenue in Gold daily sales summary must reconcile with Silver sales orders.
with silver_total as (
    select coalesce(sum(line_total), 0) as revenue
    from {{ ref('slvr_sales_orders') }}
),

gold_total as (
    select coalesce(sum(total_revenue), 0) as revenue
    from {{ ref('gld_sales_summary') }}
)

select
    s.revenue as silver_revenue,
    g.revenue as gold_revenue,
    abs(s.revenue - g.revenue) as discrepancy
from silver_total s
cross join gold_total g
where abs(s.revenue - g.revenue) > 0.01
