{% test valid_date_sequence(model, column_name, earlier_date_column) %}

select
    {{ earlier_date_column }} as start_date,
    {{ column_name }} as end_date
from {{ model }}
where {{ column_name }} is not null
  and {{ earlier_date_column }} is not null
  and cast({{ column_name }} as date) < cast({{ earlier_date_column }} as date)

{% endtest %}
