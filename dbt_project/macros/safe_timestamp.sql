{% macro safe_timestamp(column_name) -%}
    case when pg_input_is_valid({{ column_name }}, 'timestamp without time zone')
         then {{ column_name }}::timestamp
    end
{%- endmacro %}
