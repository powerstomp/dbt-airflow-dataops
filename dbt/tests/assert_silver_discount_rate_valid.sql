-- Business validation: AdventureWorks UnitPriceDiscount is a fraction in [0.0, 1.0].
select
    sales_order_id,
    order_detail_id,
    unit_price_discount
from {{ ref('slvr_sales_orders') }}
where unit_price_discount is null
    or unit_price_discount < 0
    or unit_price_discount > 1
