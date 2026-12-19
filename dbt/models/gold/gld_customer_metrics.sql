{{
    config(
        materialized='table',
        post_hook=[
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_gld_customer_metrics_customer' AND object_id = OBJECT_ID('{{ this }}')) CREATE UNIQUE NONCLUSTERED INDEX idx_gld_customer_metrics_customer ON {{ this }} (customer_id) INCLUDE (full_name, territory_id, total_orders, total_revenue)",
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_gld_customer_metrics_territory' AND object_id = OBJECT_ID('{{ this }}')) CREATE NONCLUSTERED INDEX idx_gld_customer_metrics_territory ON {{ this }} (territory_id) INCLUDE (customer_id, total_orders, total_revenue)"
        ]
    )
}}

with customers as (
    select
        customer_id,
        full_name,
        territory_id
    from {{ ref('slvr_customers') }}
),

sales as (
    select
        customer_id,
        sales_order_id,
        order_date,
        order_qty,
        line_total,
        has_discount
    from {{ ref('slvr_sales_orders') }}
),

customer_sales as (
    select
        c.customer_id,
        c.full_name,
        c.territory_id,
        count(distinct s.sales_order_id) as total_orders,
        coalesce(sum(s.line_total), 0) as total_revenue,
        coalesce(
            sum(s.line_total) / nullif(count(distinct s.sales_order_id), 0),
            0
        ) as avg_order_value,
        coalesce(sum(s.order_qty), 0) as total_items_purchased,
        min(s.order_date) as first_order_date,
        max(s.order_date) as last_order_date,
        count(distinct case when s.has_discount = 1 then s.sales_order_id end) as orders_with_discount
    from customers as c
    left join sales as s
        on c.customer_id = s.customer_id
    group by
        c.customer_id,
        c.full_name,
        c.territory_id
)

select
    customer_id,
    full_name,
    territory_id,
    total_orders,
    total_revenue,
    avg_order_value,
    total_items_purchased,
    first_order_date,
    last_order_date,
    orders_with_discount
from customer_sales
