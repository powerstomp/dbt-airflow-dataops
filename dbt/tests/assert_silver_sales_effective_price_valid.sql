-- Business validation: effective unit price must be present, non-negative, and <= gross amount.
select
    sales_order_id,
    order_detail_id,
    gross_amount,
    line_total,
    effective_unit_price
from {{ ref('slvr_sales_orders') }}
where effective_unit_price is null
    or effective_unit_price < 0
    or line_total > gross_amount + 0.01
