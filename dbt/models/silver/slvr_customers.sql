{{
    config(
        materialized='table'
    )
}}

with customers as (
    select
        customer_id,
        person_id,
        store_id,
        territory_id,
        last_modified_date
    from {{ ref('brnz_customers') }}
),

persons as (
    select
        business_entity_id,
        first_name,
        last_name,
        email_promotion
    from {{ ref('brnz_persons') }}
),

cleaned as (
    select
        c.customer_id,
        coalesce(p.first_name, 'Unknown') as first_name,
        coalesce(p.last_name, 'Unknown') as last_name,
        concat(
            coalesce(p.first_name, 'Unknown'),
            ' ',
            coalesce(p.last_name, 'Unknown')
        ) as full_name,
        p.email_promotion,
        c.store_id,
        c.territory_id,
        c.last_modified_date
    from customers as c
    left join persons as p
        on c.person_id = p.business_entity_id
)

select
    customer_id,
    first_name,
    last_name,
    full_name,
    email_promotion,
    store_id,
    territory_id,
    last_modified_date
from cleaned
