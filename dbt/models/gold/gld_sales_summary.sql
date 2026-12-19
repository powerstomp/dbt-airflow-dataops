{{
    config(
        materialized='table',
        post_hook=[
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_gld_sales_summary_date' AND object_id = OBJECT_ID('{{ this }}')) CREATE UNIQUE NONCLUSTERED INDEX idx_gld_sales_summary_date ON {{ this }} (order_date) INCLUDE (total_orders, unique_customers, total_items_sold, total_revenue)"
        ]
    )
}}

with sales as (
    select
        order_date,
        sales_order_id,
        customer_id,
        order_qty,
        line_total,
        order_channel,
        has_discount
    from {{ ref('slvr_sales_orders') }}
),

daily_summary as (
    select
        cast(order_date as date) as order_date,
        count(distinct sales_order_id) as total_orders,
        count(distinct customer_id) as unique_customers,
        sum(order_qty) as total_items_sold,
        sum(line_total) as total_revenue,
        avg(line_total) as avg_order_line_value,
        count(distinct case when order_channel = 'Online' then sales_order_id end) as online_orders,
        count(distinct case when order_channel = 'Offline' then sales_order_id end) as offline_orders,
        sum(case when has_discount = 1 then line_total else 0 end) as discounted_revenue
    from sales
    group by cast(order_date as date)
)

select
    order_date,
    total_orders,
    unique_customers,
    total_items_sold,
    total_revenue,
    avg_order_line_value,
    online_orders,
    offline_orders,
    discounted_revenue
from daily_summary
