{{
    config(
        materialized='table',
        post_hook=[
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_gld_product_performance_product' AND object_id = OBJECT_ID('{{ this }}')) CREATE UNIQUE NONCLUSTERED INDEX idx_gld_product_performance_product ON {{ this }} (product_id) INCLUDE (product_name, subcategory_name, total_orders, total_revenue, total_profit)",
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_gld_product_performance_subcat' AND object_id = OBJECT_ID('{{ this }}')) CREATE NONCLUSTERED INDEX idx_gld_product_performance_subcat ON {{ this }} (subcategory_name) INCLUDE (product_id, total_revenue, total_profit)"
        ]
    )
}}

with products as (
    select
        product_id,
        product_name,
        subcategory_name,
        color,
        list_price,
        standard_cost
    from {{ ref('slvr_products') }}
),

sales as (
    select
        product_id,
        sales_order_id,
        order_qty,
        line_total
    from {{ ref('slvr_sales_orders') }}
),

product_sales as (
    select
        p.product_id,
        p.product_name,
        p.subcategory_name,
        p.color,
        p.list_price,
        p.standard_cost,
        count(distinct s.sales_order_id) as total_orders,
        coalesce(sum(s.order_qty), 0) as total_quantity_sold,
        coalesce(sum(s.line_total), 0) as total_revenue,
        coalesce(sum(s.line_total) / nullif(sum(s.order_qty), 0), 0) as avg_selling_price,
        coalesce(sum(s.line_total) - (sum(s.order_qty) * p.standard_cost), 0) as total_profit,
        case
            when sum(s.order_qty) > 0 and sum(s.line_total) > 0
                then
                    (sum(s.line_total) - (sum(s.order_qty) * p.standard_cost))
                    / nullif(sum(s.line_total), 0) * 100
            else 0
        end as profit_margin_pct
    from products as p
    left join sales as s
        on p.product_id = s.product_id
    group by
        p.product_id,
        p.product_name,
        p.subcategory_name,
        p.color,
        p.list_price,
        p.standard_cost
)

select
    product_id,
    product_name,
    subcategory_name,
    color,
    list_price,
    standard_cost,
    total_orders,
    total_quantity_sold,
    total_revenue,
    avg_selling_price,
    total_profit,
    profit_margin_pct
from product_sales
