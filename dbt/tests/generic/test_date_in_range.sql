{% test date_in_range(model, column_name, min_date, max_date) %}

select
    {{ column_name }} as invalid_date
from {{ model }}
where {{ column_name }} is not null
  and (
      cast({{ column_name }} as date) < cast('{{ min_date }}' as date)
      or cast({{ column_name }} as date) > cast('{{ max_date }}' as date)
  )

{% endtest %}
