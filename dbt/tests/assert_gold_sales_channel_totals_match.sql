-- Business validation: daily online + offline distinct orders must equal total_orders.
select
    order_date,
    total_orders,
    online_orders,
    offline_orders,
    online_orders + offline_orders as channel_sum
from {{ ref('gld_sales_summary') }}
where online_orders + offline_orders != total_orders
