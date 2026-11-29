-- Business validation: discounted line_total should never exceed gross_amount (unit_price * order_qty).
select
    sales_order_id,
    order_detail_id,
    gross_amount,
    line_total,
    effective_unit_price
from {{ ref('slvr_sales_orders') }}
where effective_unit_price < 0
   or line_total > gross_amount + 0.01
