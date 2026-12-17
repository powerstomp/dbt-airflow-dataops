{{
    config(
        materialized='table',
        post_hook=[
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_slvr_sales_orders_customer' AND object_id = OBJECT_ID('{{ this }}')) CREATE NONCLUSTERED INDEX idx_slvr_sales_orders_customer ON {{ this }} (customer_id) INCLUDE (sales_order_id, order_date, line_total, order_qty, has_discount)",
            "IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_slvr_sales_orders_product' AND object_id = OBJECT_ID('{{ this }}')) CREATE NONCLUSTERED INDEX idx_slvr_sales_orders_product ON {{ this }} (product_id) INCLUDE (sales_order_id, order_qty, line_total, unit_price)"
        ]
    )
}}

with bronze_sales as (
    select * from {{ ref('brnz_sales_orders') }}
),

bronze_products as (
    select
        ProductID,
        ProductName,
        SubcategoryName,
        StandardCost
    from {{ ref('brnz_products') }}
),

bronze_customers as (
    select
        CustomerID,
        concat(coalesce(FirstName, 'Unknown'), ' ', coalesce(LastName, 'Unknown')) as customer_name
    from {{ ref('brnz_customers') }}
),

cleaned as (
    select
        s.sales_order_id,
        s.order_detail_id,
        s.order_date,
        s.due_date,
        s.ship_date,
        s.status,
        case
            when s.online_order_flag = 1 then 'Online'
            else 'Offline'
        end as order_channel,
        s.sales_order_number,
        s.purchase_order_number,
        s.customer_id,
        c.customer_name,
        s.sales_person_id,
        s.territory_id,
        s.product_id,
        p.ProductName as product_name,
        coalesce(p.SubcategoryName, 'Uncategorized') as subcategory_name,
        s.order_qty,
        s.unit_price,
        s.unit_price_discount,
        s.line_total,
        -- Calculated fields
        s.unit_price * s.order_qty as gross_amount,
        s.line_total / nullif(s.order_qty, 0) as effective_unit_price,
        s.line_total - (s.order_qty * coalesce(p.StandardCost, 0)) as estimated_profit,
        case
            when s.unit_price_discount > 0 then 1
            else 0
        end as has_discount
    from bronze_sales s
    left join bronze_products p
        on s.product_id = p.ProductID
    left join bronze_customers c
        on s.customer_id = c.CustomerID
    where s.order_qty > 0
        and s.unit_price >= 0
)

select * from cleaned
