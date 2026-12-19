with source as (
    select
        BusinessEntityID as business_entity_id,
        FirstName as first_name,
        LastName as last_name,
        EmailPromotion as email_promotion,
        ModifiedDate as last_modified_date
    from {{ source('adventureworks_person', 'Person') }}
)

select
    business_entity_id,
    first_name,
    last_name,
    email_promotion,
    last_modified_date
from source
