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
    select * from {{ ref('slvr_customers') }}
),

sales as (
    select * from {{ ref('slvr_sales_orders') }}
),

customer_sales as (
    select
        c.customer_id,
        c.full_name,
        c.territory_id,
        count(distinct s.sales_order_id) as total_orders,
        coalesce(sum(s.line_total), 0) as total_revenue,
        coalesce(avg(s.line_total), 0) as avg_order_value,
        coalesce(sum(s.order_qty), 0) as total_items_purchased,
        min(s.order_date) as first_order_date,
        max(s.order_date) as last_order_date,
        coalesce(sum(case when s.has_discount = 1 then 1 else 0 end), 0) as orders_with_discount
    from customers c
    left join sales s
        on c.customer_id = s.customer_id
    group by c.customer_id, c.full_name, c.territory_id
)

select * from customer_sales
