{{
    config(
        materialized='table',
        post_hook=[
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_slvr_sales_orders_customer' AND object_id = OBJECT_ID('{{ this }}')) CREATE NONCLUSTERED INDEX idx_slvr_sales_orders_customer ON {{ this }} (customer_id) INCLUDE (sales_order_id, order_date, line_total, order_qty, has_discount)",
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_slvr_sales_orders_product' AND object_id = OBJECT_ID('{{ this }}')) CREATE NONCLUSTERED INDEX idx_slvr_sales_orders_product ON {{ this }} (product_id) INCLUDE (sales_order_id, order_qty, line_total, unit_price)"
        ]
    )
}}

with order_details as (
    select
        order_detail_id,
        sales_order_id,
        product_id,
        order_qty,
        unit_price,
        unit_price_discount,
        line_total
    from {{ ref('brnz_sales_order_details') }}
),

order_headers as (
    select
        sales_order_id,
        order_date,
        due_date,
        ship_date,
        status,
        online_order_flag,
        sales_order_number,
        purchase_order_number,
        customer_id,
        sales_person_id,
        territory_id
    from {{ ref('brnz_sales_order_headers') }}
),

customers as (
    select
        customer_id,
        full_name as customer_name
    from {{ ref('slvr_customers') }}
),

products as (
    select
        product_id,
        product_name,
        subcategory_name,
        standard_cost
    from {{ ref('slvr_products') }}
),

cleaned as (
    select
        h.sales_order_id,
        d.order_detail_id,
        h.order_date,
        h.due_date,
        h.ship_date,
        h.status,
        case
            when h.online_order_flag = 1 then 'Online'
            else 'Offline'
        end as order_channel,
        h.sales_order_number,
        h.purchase_order_number,
        h.customer_id,
        c.customer_name,
        h.sales_person_id,
        h.territory_id,
        d.product_id,
        p.product_name,
        p.subcategory_name,
        d.order_qty,
        d.unit_price,
        d.unit_price_discount,
        d.line_total,
        d.unit_price * d.order_qty as gross_amount,
        d.line_total / nullif(d.order_qty, 0) as effective_unit_price,
        d.line_total - (d.order_qty * coalesce(p.standard_cost, 0)) as estimated_profit,
        case
            when d.unit_price_discount > 0 then 1
            else 0
        end as has_discount
    from order_details as d
    inner join order_headers as h
        on d.sales_order_id = h.sales_order_id
    left join products as p
        on d.product_id = p.product_id
    left join customers as c
        on h.customer_id = c.customer_id
)

select
    sales_order_id,
    order_detail_id,
    order_date,
    due_date,
    ship_date,
    status,
    order_channel,
    sales_order_number,
    purchase_order_number,
    customer_id,
    customer_name,
    sales_person_id,
    territory_id,
    product_id,
    product_name,
    subcategory_name,
    order_qty,
    unit_price,
    unit_price_discount,
    line_total,
    gross_amount,
    effective_unit_price,
    estimated_profit,
    has_discount
from cleaned
