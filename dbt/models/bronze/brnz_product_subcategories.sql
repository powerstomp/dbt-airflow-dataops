with source as (
    select
        ProductSubcategoryID as product_subcategory_id,
        ProductCategoryID as product_category_id,
        Name as subcategory_name,
        ModifiedDate as last_modified_date
    from {{ source('adventureworks_production', 'ProductSubcategory') }}
)

select
    product_subcategory_id,
    product_category_id,
    subcategory_name,
    last_modified_date
from source
