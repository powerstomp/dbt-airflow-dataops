{{
    config(
        materialized='table'
    )
}}

with products as (
    select
        product_id,
        product_name,
        product_number,
        color,
        standard_cost,
        list_price,
        size,
        weight,
        product_line,
        class,
        style,
        product_subcategory_id,
        sell_start_date,
        sell_end_date,
        discontinued_date,
        last_modified_date
    from {{ ref('brnz_products') }}
),

subcategories as (
    select
        product_subcategory_id,
        product_category_id,
        subcategory_name
    from {{ ref('brnz_product_subcategories') }}
),

cleaned as (
    select
        p.product_id,
        p.product_name,
        p.product_number,
        coalesce(p.color, 'N/A') as color,
        p.standard_cost,
        p.list_price,
        coalesce(p.size, 'N/A') as size,
        coalesce(p.weight, 0) as weight,
        p.product_line,
        p.class,
        p.style,
        p.product_subcategory_id as subcategory_id,
        coalesce(ps.subcategory_name, 'Uncategorized') as subcategory_name,
        ps.product_category_id as category_id,
        p.sell_start_date,
        p.sell_end_date,
        case
            when p.discontinued_date is not null then 1
            else 0
        end as is_discontinued,
        p.last_modified_date
    from products as p
    left join subcategories as ps
        on p.product_subcategory_id = ps.product_subcategory_id
)

select
    product_id,
    product_name,
    product_number,
    color,
    standard_cost,
    list_price,
    size,
    weight,
    product_line,
    class,
    style,
    subcategory_id,
    subcategory_name,
    category_id,
    sell_start_date,
    sell_end_date,
    is_discontinued,
    last_modified_date
from cleaned
